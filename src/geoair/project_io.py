from __future__ import annotations

import base64
import json
from pathlib import Path
from typing import Any

from .drawing import Sample, Stroke
from .pages import BoardPage

PROJECT_FORMAT_VERSION = 1


def _encode_qimage(qimg: Any) -> str | None:
    if qimg is None:
        return None
    try:
        if qimg.isNull():
            return None
        from PySide6.QtCore import QBuffer, QByteArray, QIODevice

        arr = QByteArray()
        buf = QBuffer(arr)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        ok = qimg.save(buf, "PNG")
        buf.close()
        if not ok:
            return None
        return base64.b64encode(bytes(arr)).decode("ascii")
    except Exception:
        return None


def _decode_qimage(b64: str | None) -> Any:
    if not b64:
        return None
    try:
        from PySide6.QtGui import QImage

        raw = base64.b64decode(b64.encode("ascii"))
        img = QImage.fromData(raw, "PNG")
        return None if img.isNull() else img
    except Exception:
        return None


def _serialize_stroke(stroke: Stroke) -> dict[str, Any]:
    return {
        "uid": stroke.uid,
        "samples": [
            [round(float(s.point[0]), 2), round(float(s.point[1]), 2), int(s.time_ns)]
            for s in stroke.samples
        ],
        "color": stroke.color,
        "width": int(stroke.width),
        "bounds": [round(float(b), 2) for b in stroke.bounds],
        "pen_type": stroke.pen_type,
        "shape": stroke.shape,
        "angle": round(float(stroke.angle), 5),
        "label": stroke.label,
        "label_point": (
            [round(float(stroke.label_point[0]), 2), round(float(stroke.label_point[1]), 2)]
            if stroke.label_point is not None
            else None
        ),
        "is_graph": bool(stroke.is_graph),
        "graph_id": stroke.graph_id,
    }


def _deserialize_stroke(data: dict[str, Any]) -> Stroke:
    samples = tuple(
        Sample((float(pt[0]), float(pt[1])), int(pt[2]) if len(pt) > 2 else 0)
        for pt in data.get("samples", ())
        if len(pt) >= 2
    )
    b = data.get("bounds", [0.0, 0.0, 0.0, 0.0])
    lp = data.get("label_point")
    return Stroke(
        uid=int(data["uid"]),
        samples=samples,
        color=str(data.get("color", "#1d4ed8")),
        width=int(data.get("width", 5)),
        bounds=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
        pen_type=data.get("pen_type", "marker"),
        shape=data.get("shape"),
        angle=float(data.get("angle", 0.0)),
        label=data.get("label"),
        label_point=(float(lp[0]), float(lp[1])) if lp is not None and len(lp) >= 2 else None,
        is_graph=bool(data.get("is_graph", False)),
        graph_id=data.get("graph_id"),
    )


def serialize_pages(
    pages: list[BoardPage],
    *,
    current_index: int = 0,
    workspace_mode: str = "work",
) -> dict[str, Any]:
    out_pages = []
    for page in pages:
        rect_data = None
        if page.bg_image_rect is not None:
            r = page.bg_image_rect
            rect_data = [
                round(float(r.x()), 2),
                round(float(r.y()), 2),
                round(float(r.width()), 2),
                round(float(r.height()), 2),
            ]
        out_pages.append(
            {
                "title": page.title,
                "strokes": [_serialize_stroke(s) for s in page.strokes],
                "guide": page.guide,
                "guide_scale": round(float(page.guide_scale), 3),
                "bg_image_b64": _encode_qimage(page.bg_image),
                "bg_image_rect": rect_data,
                "bg_image_scale": round(float(page.bg_image_scale), 3),
                "bg_image_opacity": round(float(page.bg_image_opacity), 3),
            }
        )
    return {
        "format": "geoair-project",
        "version": PROJECT_FORMAT_VERSION,
        "workspace_mode": workspace_mode,
        "current_index": max(0, min(len(out_pages) - 1, int(current_index))) if out_pages else 0,
        "pages": out_pages,
    }


def deserialize_pages(payload: dict[str, Any]) -> tuple[list[BoardPage], int, str]:
    if not isinstance(payload, dict) or payload.get("format") != "geoair-project":
        raise ValueError("Geçersiz GeoAir proje dosyası.")
    raw_pages = payload.get("pages")
    if not isinstance(raw_pages, list) or not raw_pages:
        raise ValueError("Proje dosyasında sayfa bulunamadı.")

    pages: list[BoardPage] = []
    for pdata in raw_pages:
        strokes = [
            s for s in (_deserialize_stroke(item) for item in pdata.get("strokes", ()))
            if s.samples
        ]
        bg_img = _decode_qimage(pdata.get("bg_image_b64"))
        bg_rect = None
        if bg_img is not None and isinstance(pdata.get("bg_image_rect"), list) and len(pdata["bg_image_rect"]) == 4:
            try:
                from PySide6.QtCore import QRectF

                rx, ry, rw, rh = pdata["bg_image_rect"]
                bg_rect = QRectF(float(rx), float(ry), float(rw), float(rh))
            except Exception:
                bg_rect = None
        pages.append(
            BoardPage(
                strokes=strokes,
                point_count=sum(len(s.samples) for s in strokes),
                bg_image=bg_img,
                bg_image_rect=bg_rect,
                bg_image_scale=float(pdata.get("bg_image_scale", 1.0)),
                bg_image_opacity=float(pdata.get("bg_image_opacity", 1.0)),
                title=str(pdata.get("title", "") or ""),
                guide=str(pdata.get("guide", "grid")),
                guide_scale=float(pdata.get("guide_scale", 1.0)),
            )
        )
    cur_idx = max(0, min(len(pages) - 1, int(payload.get("current_index", 0))))
    ws_mode = str(payload.get("workspace_mode", "work"))
    if ws_mode not in ("work", "free"):
        ws_mode = "work"
    return pages, cur_idx, ws_mode


def save_project(
    path: str | Path,
    pages: list[BoardPage],
    *,
    current_index: int = 0,
    workspace_mode: str = "work",
) -> Path:
    dest = Path(path)
    if dest.suffix.lower() != ".geoair":
        dest = dest.with_suffix(".geoair")
    payload = serialize_pages(pages, current_index=current_index, workspace_mode=workspace_mode)
    dest.write_text(json.dumps(payload, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    return dest


def load_project(path: str | Path) -> tuple[list[BoardPage], int, str]:
    raw = Path(path).read_text(encoding="utf-8")
    payload = json.loads(raw)
    return deserialize_pages(payload)
