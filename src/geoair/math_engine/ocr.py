from dataclasses import dataclass
from importlib.util import find_spec
from pathlib import Path

import numpy as np

from ..config import BOARD_SIZE, ROOT

OCR_MODEL_DIR = ROOT / "assets" / "models" / "latex_ocr"
OCR_MODEL_FILES = (
    "image_resizer.onnx",
    "encoder.onnx",
    "decoder.onnx",
    "tokenizer.json",
)
_OCR_CACHE: dict[Path, object] = {}


@dataclass(frozen=True)
class OcrResult:
    text: str
    ok: bool
    message: str


def is_ocr_ready(model_dir: Path = OCR_MODEL_DIR) -> tuple[bool, str]:
    if find_spec("rapid_latex_ocr") is None:
        return (
            False,
            "Yerel OCR paketi kurulu değil. Kurmak için: setup.bat --with-ocr (veya denklemi elle yazın).",
        )
    missing = [name for name in OCR_MODEL_FILES if not (model_dir / name).is_file() or (model_dir / name).stat().st_size <= 0]
    if missing:
        return (
            False,
            "Yerel OCR model ağırlıkları eksik. Kurmak için: setup.bat --with-ocr (veya denklemi elle yazın).",
        )
    return True, ""


def extract_roi_bw_image(layer_image, roi_rect: tuple[float, float, float, float]) -> np.ndarray:
    """Extract a clean black-on-white uint8 image from the static ink QImage inside roi_rect."""
    from PySide6.QtCore import QRect
    from PySide6.QtGui import QColor, QImage, QPainter

    img_w, img_h = layer_image.width(), layer_image.height()
    if img_w <= 0 or img_h <= 0:
        return np.full((64, 64), 255, dtype=np.uint8)

    x0, y0, x1, y1 = roi_rect
    left = max(0, min(img_w - 1, int(min(x0, x1))))
    top = max(0, min(img_h - 1, int(min(y0, y1))))
    right = max(left + 1, min(img_w, int(round(max(x0, x1)))))
    bottom = max(top + 1, min(img_h, int(round(max(y0, y1)))))
    crop_rect = QRect(left, top, right - left, bottom - top)

    cropped = layer_image.copy(crop_rect)
    rgb_img = QImage(cropped.size(), QImage.Format.Format_RGBA8888)
    rgb_img.fill(QColor(0, 0, 0, 0))
    painter = QPainter(rgb_img)
    try:
        painter.drawImage(0, 0, cropped)
    finally:
        painter.end()

    ptr = rgb_img.constBits()
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape((rgb_img.height(), rgb_img.width(), 4))
    alpha = arr[:, :, 3]
    if np.any(alpha < 250):
        ink_mask = alpha > 24
    else:
        gray = (
            0.299 * arr[:, :, 0].astype(np.float32)
            + 0.587 * arr[:, :, 1].astype(np.float32)
            + 0.114 * arr[:, :, 2].astype(np.float32)
        )
        bg_luma = float(np.median(gray[[0, -1], :]))
        ink_mask = (gray < 200.0) if bg_luma > 127.0 else (gray > 24.0)
    if not np.any(ink_mask):
        return np.full((max(32, rgb_img.height()), max(32, rgb_img.width())), 255, dtype=np.uint8)

    bw = np.where(ink_mask, 0, 255).astype(np.uint8)
    ys, xs = np.where(ink_mask)
    pad = 14
    by0 = max(0, int(ys.min()) - pad)
    by1 = min(bw.shape[0], int(ys.max()) + pad + 1)
    bx0 = max(0, int(xs.min()) - pad)
    bx1 = min(bw.shape[1], int(xs.max()) + pad + 1)
    return np.ascontiguousarray(bw[by0:by1, bx0:bx1], dtype=np.uint8)


def render_handwriting_roi_bw(
    strokes,
    roi_rect: tuple[float, float, float, float],
    board_size: tuple[int, int] = BOARD_SIZE,
) -> np.ndarray:
    """Render only freehand/user strokes inside roi_rect onto a clean black-on-white uint8 array."""
    from ..raster import draw_samples, draw_shape, draw_text_stroke, pen_for
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QImage, QPainter

    layer = QImage(*board_size, QImage.Format.Format_ARGB32_Premultiplied)
    layer.fill(Qt.GlobalColor.transparent)
    painter = QPainter(layer)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        for stroke in strokes:
            if getattr(stroke, "is_graph", False) or not getattr(stroke, "samples", None):
                continue
            shp = getattr(stroke, "shape", None)
            if shp == "keypoint":
                continue
            if shp == "text":
                draw_text_stroke(
                    painter,
                    getattr(stroke, "label", "") or "",
                    stroke.samples[0].point,
                    stroke.samples[-1].point,
                    "#ffffff",
                    stroke.width,
                )
            elif shp is not None:
                draw_shape(
                    painter,
                    shp,
                    stroke.samples[0].point,
                    stroke.samples[-1].point,
                    "#ffffff",
                    max(4, stroke.width),
                    "marker",
                    stroke.samples,
                    getattr(stroke, "angle", 0.0),
                )
            else:
                draw_samples(
                    painter,
                    stroke.samples,
                    pen_for("#ffffff", max(4, stroke.width)),
                    color="#ffffff",
                    width=max(4, stroke.width),
                    pen_type="marker",
                )
    finally:
        painter.end()
    return extract_roi_bw_image(layer, roi_rect)


def recognize_equation_image(
    bw_image: np.ndarray,
    model_dir: Path = OCR_MODEL_DIR,
) -> OcrResult:
    """Run strictly local offline LaTeX OCR; never triggers network downloads at runtime."""
    if bw_image is None or bw_image.size == 0 or not np.any(bw_image < 128):
        return OcrResult(
            text="",
            ok=False,
            message="Seçilen alanda okunabilir el yazısı bulunamadı.",
        )

    ready, reason = is_ocr_ready(model_dir)
    if not ready:
        return OcrResult(text="", ok=False, message=reason)

    try:
        from io import BytesIO
        from PIL import Image
        from rapid_latex_ocr import LaTeXOCR

        engine = _OCR_CACHE.get(model_dir)
        if engine is None:
            engine = LaTeXOCR(
                image_resizer_path=str(model_dir / "image_resizer.onnx"),
                encoder_path=str(model_dir / "encoder.onnx"),
                decoder_path=str(model_dir / "decoder.onnx"),
                tokenizer_json=str(model_dir / "tokenizer.json"),
            )
            _OCR_CACHE[model_dir] = engine

        buf = BytesIO()
        Image.fromarray(bw_image).save(buf, format="PNG")
        result, _ = engine(buf.getvalue())
        text = str(result).strip()
        if not text:
            return OcrResult(text="", ok=False, message="Denklem okunamadı; elle düzenleyin.")
        return OcrResult(text=text, ok=True, message="Denklem yerel OCR ile okundu.")
    except Exception as error:
        return OcrResult(
            text="",
            ok=False,
            message=f"Yerel OCR çalıştırılamadı ({error}); denklemi elle yazabilirsiniz.",
        )
