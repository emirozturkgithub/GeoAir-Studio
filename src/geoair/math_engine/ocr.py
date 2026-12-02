from dataclasses import dataclass
from importlib.util import find_spec

import numpy as np


@dataclass(frozen=True)
class OcrResult:
    text: str
    ok: bool
    message: str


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
    rgb_img.fill(QColor(255, 255, 255, 255))
    painter = QPainter(rgb_img)
    try:
        # Render any bright ink strokes over dark, then convert to dark ink on white paper
        painter.fillRect(rgb_img.rect(), QColor(0, 0, 0, 255))
        painter.drawImage(0, 0, cropped)
    finally:
        painter.end()

    ptr = rgb_img.constBits()
    arr = np.frombuffer(ptr, dtype=np.uint8).reshape((rgb_img.height(), rgb_img.width(), 4))
    gray = (
        0.299 * arr[:, :, 0].astype(np.float32)
        + 0.587 * arr[:, :, 1].astype(np.float32)
        + 0.114 * arr[:, :, 2].astype(np.float32)
    )
    ink_mask = gray > 24.0
    if not np.any(ink_mask):
        return np.full((max(32, rgb_img.height()), max(32, rgb_img.width())), 255, dtype=np.uint8)

    bw = np.where(ink_mask, 0, 255).astype(np.uint8)
    ys, xs = np.where(ink_mask)
    pad = 12
    by0 = max(0, int(ys.min()) - pad)
    by1 = min(bw.shape[0], int(ys.max()) + pad + 1)
    bx0 = max(0, int(xs.min()) - pad)
    bx1 = min(bw.shape[1], int(xs.max()) + pad + 1)
    return np.ascontiguousarray(bw[by0:by1, bx0:bx1], dtype=np.uint8)


def recognize_equation_image(bw_image: np.ndarray) -> OcrResult:
    """Run local offline equation OCR if installed; never downloads models at runtime."""
    if bw_image is None or bw_image.size == 0 or not np.any(bw_image < 128):
        return OcrResult(
            text="",
            ok=False,
            message="Seçilen alanda okunabilir çizim bulunamadı.",
        )

    if find_spec("rapid_latex_ocr") is None:
        return OcrResult(
            text="",
            ok=False,
            message="Çevrimdışı OCR paketi (rapid-latex-ocr) kurulu değil; denklemi kutuya elle yazabilirsin.",
        )

    try:
        from io import BytesIO
        from PIL import Image
        from rapid_latex_ocr import LatexOCR

        buf = BytesIO()
        Image.fromarray(bw_image).save(buf, format="PNG")
        model = LatexOCR()
        result, _ = model(buf.getvalue())
        text = str(result).strip()
        if not text:
            return OcrResult(text="", ok=False, message="Denklem okunamadı; elle düzenleyin.")
        return OcrResult(text=text, ok=True, message="Denklem OCR ile okundu.")
    except Exception as error:
        return OcrResult(
            text="",
            ok=False,
            message=f"Yerel OCR çalıştırılamadı ({error}); elle denklem yazabilirsiniz.",
        )
