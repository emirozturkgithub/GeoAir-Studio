from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .drawing import Stroke, StrokeEngine, UndoAction


@dataclass
class BoardPage:
    """Self-contained snapshot of a single GeoAir whiteboard page."""

    strokes: list["Stroke"] = field(default_factory=list)
    point_count: int = 0
    history: deque["UndoAction"] = field(default_factory=deque)
    history_weight: int = 0
    redo_stack: deque["UndoAction"] = field(default_factory=deque)
    redo_weight: int = 0
    bg_image: Any = None
    bg_image_path: str | None = None
    bg_image_rect: Any = None
    bg_image_scale: float = 1.0
    bg_image_angle: float = 0.0
    bg_image_opacity: float = 1.0
    guide: str = "grid"
    guide_scale: float = 1.0
    show_unit_circle_angles: bool = True
    title: str = ""


class PageManager:
    """Manages multi-page notebook state while preserving active tool settings across pages."""

    def __init__(self, initial_guide: str = "grid", initial_guide_scale: float = 1.0):
        self.pages: list[BoardPage] = [
            BoardPage(guide=initial_guide, guide_scale=initial_guide_scale)
        ]
        self.current_index: int = 0

    @property
    def count(self) -> int:
        return len(self.pages)

    @property
    def current(self) -> BoardPage:
        return self.pages[self.current_index]

    def snapshot_from(self, drawing: "StrokeEngine", board: Any) -> None:
        """Save live drawing & board page state into the active page slot."""
        drawing.finish()
        page = self.pages[self.current_index]
        page.strokes = list(drawing.strokes)
        page.point_count = drawing.point_count
        page.history = deque(drawing.history)
        page.history_weight = drawing.history_weight
        page.redo_stack = deque(drawing.redo_stack)
        page.redo_weight = drawing.redo_weight
        if board is not None:
            page.bg_image = board.bg_image
            page.bg_image_path = getattr(board, "bg_image_path", None)
            page.bg_image_rect = board.bg_image_rect
            page.bg_image_scale = board.bg_image_scale
            page.bg_image_angle = float(getattr(board, "bg_image_angle", 0.0))
            page.bg_image_opacity = board.bg_image_opacity
            page.guide = board.guide
            page.guide_scale = board.guide_scale
            page.show_unit_circle_angles = bool(getattr(board, "show_unit_circle_angles", True))

    def restore_to(self, index: int, drawing: "StrokeEngine", board: Any) -> None:
        """Load target page into live drawing & board without altering tool/color/width."""
        clamped = max(0, min(len(self.pages) - 1, index))
        self.current_index = clamped
        page = self.pages[clamped]
        drawing.finish()
        drawing.strokes = list(page.strokes)
        drawing.point_count = page.point_count
        drawing.history = deque(page.history)
        drawing.history_weight = page.history_weight
        drawing.redo_stack = deque(page.redo_stack)
        drawing.redo_weight = page.redo_weight
        drawing.erased.clear()
        if hasattr(drawing, "erased_added"):
            drawing.erased_added.clear()
        if hasattr(drawing, "clear_selection"):
            drawing.clear_selection()
        drawing.revision += 1
        if board is not None:
            board.bg_image = page.bg_image
            if hasattr(board, "bg_image_path"):
                board.bg_image_path = page.bg_image_path
            board.bg_image_rect = page.bg_image_rect
            board.bg_image_scale = page.bg_image_scale
            if hasattr(board, "bg_image_angle"):
                board.bg_image_angle = float(getattr(page, "bg_image_angle", 0.0))
            board.bg_image_opacity = page.bg_image_opacity
            board.bg_image_selected = False
            if page.bg_image is not None and not page.bg_image.isNull():
                from .config import BOARD_SIZE
                from .geometry import Fit
                base_fit = Fit.inside((page.bg_image.width(), page.bg_image.height()), BOARD_SIZE)
                board._bg_base_size = (base_fit.width, base_fit.height)
            else:
                board._bg_base_size = None
            board.guide = page.guide
            board.guide_scale = page.guide_scale
            if hasattr(board, "show_unit_circle_angles"):
                board.show_unit_circle_angles = bool(page.show_unit_circle_angles)
            if hasattr(board, "clear_laser"):
                board.clear_laser()
            board.update()

    def switch_to(self, index: int, drawing: "StrokeEngine", board: Any) -> bool:
        if index < 0 or index >= len(self.pages) or index == self.current_index:
            return False
        self.snapshot_from(drawing, board)
        self.restore_to(index, drawing, board)
        return True

    def add_page(
        self,
        drawing: "StrokeEngine",
        board: Any,
        *,
        bg_image: Any = None,
        insert_after_current: bool = True,
        title: str = "",
    ) -> int:
        self.snapshot_from(drawing, board)
        cur = self.pages[self.current_index]
        new_page = BoardPage(
            bg_image=bg_image,
            guide=cur.guide,
            guide_scale=cur.guide_scale,
            title=title.strip(),
        )
        new_idx = (self.current_index + 1) if insert_after_current else len(self.pages)
        self.pages.insert(new_idx, new_page)
        self.restore_to(new_idx, drawing, board)
        return new_idx

    def prev_page(self, drawing: "StrokeEngine", board: Any) -> bool:
        return self.switch_to(self.current_index - 1, drawing, board)

    def next_page(self, drawing: "StrokeEngine", board: Any) -> bool:
        return self.switch_to(self.current_index + 1, drawing, board)

    def delete_current_page(self, drawing: "StrokeEngine", board: Any) -> bool:
        if len(self.pages) <= 1:
            drawing.clear()
            if board is not None:
                board.update()
            return False
        self.pages.pop(self.current_index)
        target = min(self.current_index, len(self.pages) - 1)
        self.restore_to(target, drawing, board)
        return True

    def rename_page(self, index: int, title: str) -> bool:
        if index < 0 or index >= len(self.pages):
            return False
        self.pages[index].title = title.strip()[:60]
        return True

    def delete_page(self, index: int, drawing: "StrokeEngine", board: Any) -> bool:
        if index < 0 or index >= len(self.pages):
            return False
        if len(self.pages) <= 1:
            drawing.clear()
            self.pages[0].title = ""
            if board is not None:
                board.update()
            return False
        if index == self.current_index:
            return self.delete_current_page(drawing, board)
        self.snapshot_from(drawing, board)
        self.pages.pop(index)
        if index < self.current_index:
            self.current_index -= 1
        return True


def render_pdf_to_qimages(pdf_path: str | Path, max_pages: int = 30) -> tuple[list[Any], str | None]:
    """Render PDF pages to QImage list using pypdfium2 or PyMuPDF if available."""
    from PySide6.QtGui import QImage

    path_str = str(pdf_path)
    # Try pypdfium2 first
    try:
        import pypdfium2 as pdfium  # type: ignore

        doc = pdfium.PdfDocument(path_str)
        try:
            images = []
            n = min(len(doc), max_pages)
            for i in range(n):
                page = None
                bitmap = None
                pil_raw = None
                pil_img = None
                try:
                    page = doc[i]
                    bitmap = page.render(scale=1.75)
                    pil_raw = bitmap.to_pil()
                    pil_img = pil_raw.convert("RGBA")
                    w, h = pil_img.size
                    raw = pil_img.tobytes("raw", "RGBA")
                    qimg = QImage(raw, w, h, w * 4, QImage.Format.Format_RGBA8888).copy()
                    images.append(qimg)
                finally:
                    for obj in (pil_img, pil_raw, bitmap, page):
                        if obj is not None and hasattr(obj, "close"):
                            try:
                                obj.close()
                            except Exception:
                                pass
            return images, None
        finally:
            if hasattr(doc, "close"):
                try:
                    doc.close()
                except Exception:
                    pass
    except ImportError:
        pass
    except Exception as exc:
        return [], f"PDF okunamadı: {exc}"

    # Try PyMuPDF (fitz)
    try:
        import fitz  # type: ignore

        with fitz.open(path_str) as doc:
            images = []
            n = min(len(doc), max_pages)
            for i in range(n):
                pix = doc[i].get_pixmap(matrix=fitz.Matrix(1.75, 1.75), alpha=False)
                qimg = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format.Format_RGB888).copy()
                images.append(qimg)
            return images, None
    except ImportError:
        return [], "PDF içe aktarmak için 'pip install pypdfium2' kurabilir veya birden fazla PNG/JPG seçebilirsin."
    except Exception as exc:
        return [], f"PDF okunamadı: {exc}"


def export_pages_to_pdf(
    pdf_path: str | Path,
    pages: list[BoardPage],
    *,
    light_theme: bool = False,
    board_mode: str = "pip_board",
    show_measurements: bool = True,
) -> None:
    """Export all notebook pages to a razor-sharp multi-page vector PDF using QPdfWriter."""
    from PySide6.QtCore import QMarginsF, QRectF, QSizeF, Qt
    from PySide6.QtGui import QColor, QFont, QPageLayout, QPageSize, QPainter, QPdfWriter, QPen

    from .config import BOARD_SIZE
    from .geometry import Fit
    from .raster import draw_graph_label, draw_guides, draw_samples, draw_shape, draw_keypoint_stroke, draw_text_stroke, layout_label_rects, pen_for

    writer = QPdfWriter(str(pdf_path))
    writer.setResolution(144)
    # 16:9 widescreen page matching 1280x720 board aspect ratio (256mm x 144mm)
    page_size = QPageSize(QSizeF(144.0, 256.0), QPageSize.Unit.Millimeter, "GeoAir16x9")
    layout = QPageLayout(page_size, QPageLayout.Orientation.Landscape, QMarginsF(0, 0, 0, 0))
    writer.setPageLayout(layout)

    painter = QPainter(writer)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        if board_mode == "chalkboard_green":
            bg_col = QColor("#162B22")
            guide_light = False
        elif board_mode == "chalkboard_dark":
            bg_col = QColor("#141416")
            guide_light = False
        elif light_theme:
            bg_col = QColor("#ffffff")
            guide_light = True
        else:
            bg_col = QColor("#0d0f13")
            guide_light = False

        for idx, page in enumerate(pages):
            if idx > 0:
                writer.newPage()
            pw = float(writer.width())
            ph = float(writer.height())
            painter.save()
            painter.fillRect(QRectF(0, 0, pw, ph), bg_col)
            painter.scale(pw / BOARD_SIZE[0], ph / BOARD_SIZE[1])

            # Background image if present
            if page.bg_image is not None and not page.bg_image.isNull():
                rect = page.bg_image_rect
                if rect is None:
                    fit = Fit.inside((page.bg_image.width(), page.bg_image.height()), BOARD_SIZE)
                    sw = fit.width * page.bg_image_scale
                    sh = fit.height * page.bg_image_scale
                    rect = QRectF((BOARD_SIZE[0] - sw) * 0.5, (BOARD_SIZE[1] - sh) * 0.5, sw, sh)
                painter.save()
                painter.setOpacity(page.bg_image_opacity)
                angle = getattr(page, "bg_image_angle", 0.0)
                if abs(angle) > 1e-3:
                    center = rect.center()
                    painter.translate(center)
                    painter.rotate(angle)
                    painter.translate(-center)
                painter.drawImage(rect, page.bg_image)
                painter.restore()

            # Crisp vector guides
            if page.guide != "none":
                draw_guides(
                    painter,
                    page.guide,  # type: ignore[arg-type]
                    light_background=guide_light,
                    camera_backdrop=False,
                    guide_scale=page.guide_scale,
                )

            # Crisp vector strokes, shapes & graph labels
            label_rects = layout_label_rects(page.strokes)
            for stroke in page.strokes:
                if stroke.shape == "text":
                    draw_text_stroke(
                        painter,
                        getattr(stroke, "label", "") or "",
                        stroke.samples[0].point,
                        stroke.samples[-1].point,
                        stroke.color,
                        stroke.width,
                    )
                elif stroke.shape == "keypoint":
                    draw_keypoint_stroke(
                        painter,
                        stroke.samples[0].point,
                        getattr(stroke, "label", "") or "",
                        stroke.color,
                        light_background=guide_light,
                    )
                elif stroke.shape is not None:
                    draw_shape(
                        painter,
                        stroke.shape,
                        stroke.samples[0].point,
                        stroke.samples[-1].point,
                        stroke.color,
                        stroke.width,
                        stroke.pen_type,
                        stroke.samples,
                        getattr(stroke, "angle", 0.0),
                    )
                else:
                    draw_samples(
                        painter,
                        stroke.samples,
                        pen_for(stroke.color, stroke.width),
                        color=stroke.color,
                        width=stroke.width,
                        pen_type=stroke.pen_type,
                    )
                lbl = getattr(stroke, "label", None)
                rect_tuple = label_rects.get(stroke.uid)
                if lbl and rect_tuple is not None:
                    draw_graph_label(
                        painter,
                        rect_tuple,
                        lbl,
                        stroke.color,
                        light_background=guide_light,
                    )

            # Crisp vector geometry measurement badges (br / °)
            if show_measurements:
                from .measurements import compute_shape_measurements
                px_per_unit = 64.0 * max(0.5, float(page.guide_scale))
                mtags = []
                for stroke in page.strokes:
                    if stroke.shape is None or len(stroke.samples) < 2:
                        continue
                    pts = [s.point for s in stroke.samples]
                    mtags.extend(
                        compute_shape_measurements(
                            stroke.shape,
                            pts[0],
                            pts[-1],
                            pts if len(pts) >= 3 else None,
                            px_per_unit=px_per_unit,
                        )
                    )
                if mtags:
                    painter.save()
                    mfont = QFont("Segoe UI", 8)
                    mfont.setBold(True)
                    painter.setFont(mfont)
                    fm = painter.fontMetrics()
                    for tag in mtags:
                        tw = fm.horizontalAdvance(tag.text) + 12.0
                        th = 18.0
                        tx = max(4.0, min(BOARD_SIZE[0] - tw - 4.0, tag.position[0] - tw * 0.5))
                        ty = max(4.0, min(BOARD_SIZE[1] - th - 4.0, tag.position[1] - th * 0.5))
                        mrect = QRectF(tx, ty, tw, th)
                        if tag.kind == "angle":
                            bg = QColor(254, 243, 199, 235) if guide_light else QColor(245, 158, 11, 215)
                            fg = QColor("#0f172a")
                            bd = QColor("#fbbf24")
                        else:
                            bg = QColor(241, 245, 249, 235) if guide_light else QColor(15, 23, 42, 205)
                            fg = QColor("#0369a1") if guide_light else QColor("#38bdf8")
                            bd = QColor(56, 189, 248, 120)
                        painter.setPen(QPen(bd, 1.0))
                        painter.setBrush(bg)
                        painter.drawRoundedRect(mrect, 6.0, 6.0)
                        painter.setPen(fg)
                        painter.drawText(mrect, Qt.AlignmentFlag.AlignCenter, tag.text)
                    painter.restore()

            # Subtle page number footer
            foot_font = QFont("Segoe UI", 8)
            painter.setFont(foot_font)
            painter.setPen(QColor(100, 116, 139, 180))
            painter.drawText(
                QRectF(16, BOARD_SIZE[1] - 24, BOARD_SIZE[0] - 32, 18),
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter,
                f"GeoAir Studio • Sayfa {idx + 1} / {len(pages)}",
            )
            painter.restore()
    finally:
        painter.end()


def render_page_thumbnail(
    page: BoardPage,
    width: int = 236,
    height: int = 116,
    light_theme: bool = False,
) -> Any:
    """Render a crisp 16:9 QPixmap preview thumbnail of a BoardPage."""
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPainter, QPixmap

    from .config import BOARD_SIZE
    from .geometry import Fit
    from .raster import (
        draw_guides,
        draw_keypoint_stroke,
        draw_samples,
        draw_shape,
        draw_text_stroke,
        pen_for,
    )

    dpr = 2.0
    pm = QPixmap(int(width * dpr), int(height * dpr))
    pm.setDevicePixelRatio(dpr)
    bg = QColor("#F8F7F3") if light_theme else QColor("#161618")
    pm.fill(bg)
    painter = QPainter(pm)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        sx = width / float(BOARD_SIZE[0])
        sy = height / float(BOARD_SIZE[1])
        painter.scale(sx, sy)

        if page.bg_image is not None and not page.bg_image.isNull():
            rect = page.bg_image_rect
            if rect is None:
                fit = Fit.inside((page.bg_image.width(), page.bg_image.height()), BOARD_SIZE)
                scaled_w = fit.width * page.bg_image_scale
                scaled_h = fit.height * page.bg_image_scale
                rect = QRectF(
                    (BOARD_SIZE[0] - scaled_w) * 0.5,
                    (BOARD_SIZE[1] - scaled_h) * 0.5,
                    scaled_w,
                    scaled_h,
                )
            painter.save()
            painter.setOpacity(page.bg_image_opacity)
            painter.drawImage(rect, page.bg_image)
            painter.restore()

        if page.guide and page.guide != "none":
            draw_guides(
                painter,
                page.guide,
                light_background=light_theme,
                camera_backdrop=False,
                guide_scale=page.guide_scale,
            )

        for stroke in page.strokes:
            if not stroke.samples:
                continue
            shp = getattr(stroke, "shape", None)
            if shp == "text":
                draw_text_stroke(
                    painter,
                    getattr(stroke, "label", "") or "",
                    stroke.samples[0].point,
                    stroke.samples[-1].point,
                    stroke.color,
                    stroke.width,
                )
            elif shp == "keypoint":
                draw_keypoint_stroke(
                    painter,
                    stroke.samples[0].point,
                    getattr(stroke, "label", "") or "",
                    stroke.color,
                    light_background=light_theme,
                )
            elif shp is not None:
                draw_shape(
                    painter,
                    shp,
                    stroke.samples[0].point,
                    stroke.samples[-1].point,
                    stroke.color,
                    stroke.width,
                    stroke.pen_type,
                    stroke.samples,
                    getattr(stroke, "angle", 0.0),
                )
            else:
                draw_samples(
                    painter,
                    stroke.samples,
                    pen=pen_for(stroke.color, stroke.width),
                    color=stroke.color,
                    width=stroke.width,
                    pen_type=stroke.pen_type,
                )
    finally:
        painter.end()
    return pm
