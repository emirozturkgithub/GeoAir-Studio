from __future__ import annotations

from dataclasses import dataclass
from math import acos, atan2, degrees, hypot
from typing import Literal, Sequence

from .config import Point


@dataclass(frozen=True)
class MeasurementTag:
    text: str
    position: Point
    kind: Literal["length", "angle"] = "length"


def _interior_angle_deg(prev_pt: Point, vertex: Point, next_pt: Point) -> float:
    ax, ay = prev_pt[0] - vertex[0], prev_pt[1] - vertex[1]
    bx, by = next_pt[0] - vertex[0], next_pt[1] - vertex[1]
    la, lb = hypot(ax, ay), hypot(bx, by)
    if la <= 1e-6 or lb <= 1e-6:
        return 0.0
    cos_v = max(-1.0, min(1.0, (ax * bx + ay * by) / (la * lb)))
    return degrees(acos(cos_v))


def compute_shape_measurements(
    shape: str,
    start: Point,
    end: Point,
    samples: Sequence[Point] | None = None,
    *,
    px_per_unit: float = 64.0,
) -> list[MeasurementTag]:
    """Compute crisp length (br) and angle (°) overlay tags for geometric shapes."""
    scale = max(8.0, float(px_per_unit))
    tags: list[MeasurementTag] = []

    if shape in ("line", "dashed", "arrow"):
        dx = end[0] - start[0]
        dy = end[1] - start[1]
        dist_px = hypot(dx, dy)
        if dist_px < 18.0:
            return tags
        dist_u = dist_px / scale
        # Screen Y grows downward; invert dy for standard math angle in [0, 180]
        ang = abs(degrees(atan2(-dy, dx)))
        if ang > 90.0:
            ang = 180.0 - ang
        mx, my = (start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5
        nx, ny = -dy / dist_px, dx / dist_px
        if ny > 0:
            nx, ny = -nx, -ny
        tags.append(
            MeasurementTag(
                f"{dist_u:.1f} br • {round(ang)}°",
                (mx + nx * 18.0, my + ny * 18.0),
                "length",
            )
        )
        return tags

    if shape == "rect" and not (samples is not None and len(samples) >= 3):
        x0, x1 = min(start[0], end[0]), max(start[0], end[0])
        y0, y1 = min(start[1], end[1]), max(start[1], end[1])
        w_px, h_px = x1 - x0, y1 - y0
        if w_px < 20.0 and h_px < 20.0:
            return tags
        if w_px >= 20.0:
            tags.append(MeasurementTag(f"{w_px / scale:.1f} br", ((x0 + x1) * 0.5, y0 - 14.0), "length"))
        if h_px >= 20.0:
            tags.append(MeasurementTag(f"{h_px / scale:.1f} br", (x1 + 26.0, (y0 + y1) * 0.5), "length"))
        return tags

    if shape == "ellipse":
        rx = abs(end[0] - start[0]) * 0.5
        ry = abs(end[1] - start[1]) * 0.5
        if max(rx, ry) < 16.0:
            return tags
        cx, cy = (start[0] + end[0]) * 0.5, (start[1] + end[1]) * 0.5
        rx_u, ry_u = rx / scale, ry / scale
        if abs(rx_u - ry_u) / max(rx_u, ry_u, 1e-6) < 0.12:
            txt = f"r = {(rx_u + ry_u) * 0.5:.1f} br"
        else:
            txt = f"a={rx_u:.1f}  b={ry_u:.1f} br"
        tags.append(MeasurementTag(txt, (cx, cy - ry - 15.0), "length"))
        return tags

    # Triangle or polygon (explicit vertices or standard bounding triangle)
    verts: list[Point] = []
    if samples is not None and len(samples) >= 3:
        verts = list(samples)
    elif shape == "triangle":
        apex = ((start[0] + end[0]) * 0.5, start[1])
        left = (start[0], end[1])
        right = (end[0], end[1])
        verts = [apex, right, left]

    n = len(verts)
    if n < 3:
        return tags

    cx = sum(v[0] for v in verts) / n
    cy = sum(v[1] for v in verts) / n

    # Side lengths (placed slightly outside each edge midpoint)
    for i in range(n):
        a = verts[i]
        b = verts[(i + 1) % n]
        seg_px = hypot(b[0] - a[0], b[1] - a[1])
        if seg_px < 24.0:
            continue
        mx, my = (a[0] + b[0]) * 0.5, (a[1] + b[1]) * 0.5
        ox, oy = mx - cx, my - cy
        olen = hypot(ox, oy)
        if olen > 1e-4:
            ox, oy = ox / olen * 16.0, oy / olen * 16.0
        tags.append(MeasurementTag(f"{seg_px / scale:.1f} br", (mx + ox, my + oy), "length"))

    # Interior vertex angles (placed slightly toward centroid)
    raw_angles = [
        _interior_angle_deg(verts[(i - 1) % n], verts[i], verts[(i + 1) % n])
        for i in range(n)
    ]
    rounded = [round(a) for a in raw_angles]
    # Keep exact 180° sum for triangles after integer rounding
    if n == 3 and sum(rounded) != 180 and all(a > 0 for a in raw_angles):
        diff = 180 - sum(rounded)
        max_idx = max(range(3), key=lambda k: raw_angles[k])
        rounded[max_idx] += diff

    for i, deg_val in enumerate(rounded):
        if deg_val <= 0 or deg_val >= 180:
            continue
        vx, vy = verts[i]
        ix, iy = cx - vx, cy - vy
        ilen = hypot(ix, iy)
        if ilen < 26.0:
            continue
        shift = min(24.0, ilen * 0.34)
        tags.append(MeasurementTag(f"{deg_val}°", (vx + ix / ilen * shift, vy + iy / ilen * shift), "angle"))

    return tags
