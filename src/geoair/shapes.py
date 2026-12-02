from dataclasses import dataclass
from math import acos, atan2, cos, degrees, hypot, isfinite, pi, radians, sin
from typing import Literal, Sequence

from .config import Point
from .geometry import point_segment_distance

RecognizedKind = Literal["line", "triangle", "square", "rect", "circle", "ellipse"]


@dataclass(frozen=True)
class RecognizedShape:
    kind: RecognizedKind
    points: tuple[Point, ...]
    center: Point | None = None
    radii: tuple[float, float] | None = None
    angle: float = 0.0
    confidence: float = 1.0


def _dist(a: Point, b: Point) -> float:
    return hypot(b[0] - a[0], b[1] - a[1])


def _rdp(points: Sequence[Point], epsilon: float) -> list[Point]:
    if len(points) < 3:
        return list(points)
    start, end = points[0], points[-1]
    max_dist = -1.0
    max_idx = 0
    for idx in range(1, len(points) - 1):
        d = point_segment_distance(points[idx], start, end)
        if d > max_dist:
            max_dist = d
            max_idx = idx
    if max_dist > epsilon:
        left = _rdp(points[: max_idx + 1], epsilon)
        right = _rdp(points[max_idx:], epsilon)
        return left[:-1] + right
    return [start, end]


def _polygon_area(points: Sequence[Point]) -> float:
    if len(points) < 3:
        return 0.0
    total = 0.0
    n = len(points)
    for i in range(n):
        x1, y1 = points[i]
        x2, y2 = points[(i + 1) % n]
        total += x1 * y2 - x2 * y1
    return 0.5 * total


def _interior_angle_deg(prev_pt: Point, pt: Point, next_pt: Point) -> float:
    ux, uy = prev_pt[0] - pt[0], prev_pt[1] - pt[1]
    vx, vy = next_pt[0] - pt[0], next_pt[1] - pt[1]
    lu, lv = hypot(ux, uy), hypot(vx, vy)
    if lu <= 1e-9 or lv <= 1e-9:
        return 180.0
    cos_theta = max(-1.0, min(1.0, (ux * vx + uy * vy) / (lu * lv)))
    return degrees(acos(cos_theta))


def _polygon_mean_error(points: Sequence[Point], vertices: Sequence[Point]) -> float:
    edges = [(vertices[i], vertices[(i + 1) % len(vertices)]) for i in range(len(vertices))]
    total = 0.0
    for pt in points:
        total += min(point_segment_distance(pt, a, b) for a, b in edges)
    return total / len(points)


def _simplify_closed_polygon(points: Sequence[Point], perimeter: float, diagonal: float) -> list[Point]:
    cx = sum(p[0] for p in points) / len(points)
    cy = sum(p[1] for p in points) / len(points)
    anchor_idx = max(range(len(points)), key=lambda i: _dist(points[i], (cx, cy)))
    rotated = list(points[anchor_idx:]) + list(points[:anchor_idx])
    simplified = _rdp(rotated + [rotated[0]], 0.045 * perimeter)[:-1]

    # Merge vertices closer than 8% of bounding box diagonal
    merged: list[Point] = []
    min_sep = 0.08 * diagonal
    for pt in simplified:
        if not merged or _dist(merged[-1], pt) >= min_sep:
            merged.append(pt)
    if len(merged) > 2 and _dist(merged[0], merged[-1]) < min_sep:
        merged.pop()

    # Iteratively prune near-collinear bends (> 158 deg)
    while len(merged) > 3:
        n = len(merged)
        angles = [_interior_angle_deg(merged[(i - 1) % n], merged[i], merged[(i + 1) % n]) for i in range(n)]
        flattest = max(range(n), key=angles.__getitem__)
        if angles[flattest] <= 158.0:
            break
        merged.pop(flattest)
    return merged


def _canonical_quad(
    verts: Sequence[Point],
    m_pts: Sequence[Point],
    kind: Literal["square", "rect"],
    min_x: float,
    min_y: float,
    max_x: float,
    max_y: float,
) -> tuple[Point, Point, Point, Point]:
    edge_dx = verts[1][0] - verts[0][0]
    edge_dy = verts[1][1] - verts[0][1]
    angle = abs(degrees(atan2(edge_dy, edge_dx))) % 90.0
    if angle <= 12.0 or angle >= 78.0:
        if kind == "square":
            cx, cy = (min_x + max_x) / 2, (min_y + max_y) / 2
            half = (max_x - min_x + max_y - min_y) / 4
            return (
                (cx - half, cy - half),
                (cx + half, cy - half),
                (cx + half, cy + half),
                (cx - half, cy + half),
            )
        return ((min_x, min_y), (max_x, min_y), (max_x, max_y), (min_x, max_y))

    length = hypot(edge_dx, edge_dy)
    ux, uy = edge_dx / length, edge_dy / length
    vx, vy = -uy, ux
    proj_u = [p[0] * ux + p[1] * uy for p in m_pts]
    proj_v = [p[0] * vx + p[1] * vy for p in m_pts]
    min_u, max_u = min(proj_u), max(proj_u)
    min_v, max_v = min(proj_v), max(proj_v)
    cu, cv = (min_u + max_u) / 2, (min_v + max_v) / 2
    hu, hv = (max_u - min_u) / 2, (max_v - min_v) / 2
    if kind == "square":
        hu = hv = (hu + hv) / 2
    cx = cu * ux + cv * vx
    cy = cu * uy + cv * vy
    return (
        (cx - hu * ux - hv * vx, cy - hu * uy - hv * vy),
        (cx + hu * ux - hv * vx, cy + hu * uy - hv * vy),
        (cx + hu * ux + hv * vx, cy + hu * uy + hv * vy),
        (cx - hu * ux + hv * vx, cy - hu * uy + hv * vy),
    )


def _unscale(points: Sequence[Point], aspect_ratio: float) -> tuple[Point, ...]:
    return tuple((x / aspect_ratio, y) for x, y in points)


def recognize_shape(points: Sequence[Point], aspect_ratio: float = 1.0) -> RecognizedShape | None:
    if len(points) < 3 or not isfinite(aspect_ratio) or aspect_ratio <= 0:
        return None

    m_pts: list[Point] = []
    for x, y in points:
        if not (isfinite(x) and isfinite(y)):
            return None
        pt = (x * aspect_ratio, y)
        if not m_pts or _dist(m_pts[-1], pt) > 1e-6:
            m_pts.append(pt)
    if len(m_pts) < 3:
        return None

    path_len = sum(_dist(m_pts[i], m_pts[i + 1]) for i in range(len(m_pts) - 1))
    xs = [p[0] for p in m_pts]
    ys = [p[1] for p in m_pts]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    bw, bh = max_x - min_x, max_y - min_y
    diagonal = hypot(bw, bh)
    if path_len < 1e-4 or diagonal < 1e-4:
        return None

    # 1. Straight line check (with +-5 degree horizontal/vertical snap)
    p0, p1 = m_pts[0], m_pts[-1]
    chord = _dist(p0, p1)
    if chord > 1e-4 and chord / path_len >= 0.94:
        max_dev = max(point_segment_distance(pt, p0, p1) for pt in m_pts)
        if max_dev <= max(0.06 * chord, 1e-4):
            deg = degrees(atan2(p1[1] - p0[1], p1[0] - p0[0]))
            if abs(deg) <= 5.0 or abs(abs(deg) - 180.0) <= 5.0:
                ym = (p0[1] + p1[1]) / 2
                p0, p1 = (p0[0], ym), (p1[0], ym)
            elif abs(abs(deg) - 90.0) <= 5.0:
                xm = (p0[0] + p1[0]) / 2
                p0, p1 = (xm, p0[1]), (xm, p1[1])
            conf = max(0.5, min(1.0, chord / path_len))
            return RecognizedShape("line", _unscale((p0, p1), aspect_ratio), confidence=conf)

    # 2. Closure & non-self-intersection guard (rejects open letters such as S, M, 2)
    if len(m_pts) < 6 or bw <= 1e-4 or bh <= 1e-4:
        return None
    gap = _dist(p0, p1)
    if gap > 0.28 * diagonal or gap > 0.16 * path_len:
        return None

    area = abs(_polygon_area(m_pts))
    perimeter = path_len + gap
    circularity = 4.0 * pi * area / (perimeter * perimeter)
    if circularity < 0.25 or area / (bw * bh) < 0.25:
        return None

    # 3. Evaluate Circle / Oriented Ellipse candidate in isotropic space (PCA rotation-invariant)
    n_pts = len(m_pts)
    weights = [
        0.5 * (
            (_dist(m_pts[i - 1], m_pts[i]) if i > 0 else gap)
            + (_dist(m_pts[i], m_pts[i + 1]) if i + 1 < n_pts else gap)
        )
        for i in range(n_pts)
    ]
    w_sum = sum(weights) or float(n_pts)
    wcx = sum(w * pt[0] for w, pt in zip(weights, m_pts)) / w_sum
    wcy = sum(w * pt[1] for w, pt in zip(weights, m_pts)) / w_sum
    cxx = sum(w * (pt[0] - wcx) ** 2 for w, pt in zip(weights, m_pts)) / w_sum
    cyy = sum(w * (pt[1] - wcy) ** 2 for w, pt in zip(weights, m_pts)) / w_sum
    cxy = sum(w * (pt[0] - wcx) * (pt[1] - wcy) for w, pt in zip(weights, m_pts)) / w_sum

    theta = 0.5 * atan2(2.0 * cxy, cxx - cyy)
    if (
        abs(theta) <= radians(8.0)
        or abs(abs(theta) - pi / 2) <= radians(8.0)
        or abs(abs(theta) - pi) <= radians(8.0)
    ):
        theta = 0.0

    ca, sa = cos(theta), sin(theta)
    us = [x * ca + y * sa for x, y in m_pts]
    vs = [-x * sa + y * ca for x, y in m_pts]
    cu, cv = (min(us) + max(us)) / 2, (min(vs) + max(vs)) / 2
    rx, ry = max((max(us) - min(us)) / 2, 1e-6), max((max(vs) - min(vs)) / 2, 1e-6)
    cx = cu * ca - cv * sa
    cy = cu * sa + cv * ca
    devs = sorted(abs(hypot((u - cu) / rx, (v - cv) / ry) - 1.0) for u, v in zip(us, vs))
    mean_dev = sum(devs) / len(devs)
    p90_dev = devs[int(0.9 * (len(devs) - 1))]
    ellipse_area_ratio = area / (pi * rx * ry)
    ellipse_valid = (
        mean_dev <= 0.12
        and p90_dev <= 0.24
        and 0.78 <= ellipse_area_ratio <= 1.22
        and circularity >= 0.44
    )
    ellipse_err = mean_dev * ((rx + ry) / 2)

    # 4. Evaluate Polygon (Triangle / Square / Rectangle)
    verts = _simplify_closed_polygon(m_pts, perimeter, diagonal)
    if len(verts) == 3:
        angles = [_interior_angle_deg(verts[(i - 1) % 3], verts[i], verts[(i + 1) % 3]) for i in range(3)]
        tri_area = abs(_polygon_area(verts))
        poly_err = _polygon_mean_error(m_pts, verts)
        if (
            all(15.0 <= ang <= 150.0 for ang in angles)
            and max(tri_area, area) > 0
            and abs(tri_area - area) / max(tri_area, area) <= 0.24
            and poly_err <= 0.055 * diagonal
            and (not ellipse_valid or poly_err <= ellipse_err * 0.90)
        ):
            conf = max(0.5, min(1.0, 1.0 - poly_err / diagonal))
            return RecognizedShape("triangle", _unscale(verts, aspect_ratio), confidence=conf)

    if len(verts) == 4:
        angles = [_interior_angle_deg(verts[(i - 1) % 4], verts[i], verts[(i + 1) % 4]) for i in range(4)]
        sides = [_dist(verts[i], verts[(i + 1) % 4]) for i in range(4)]
        opp_a = min(sides[0], sides[2]) / max(sides[0], sides[2], 1e-9)
        opp_b = min(sides[1], sides[3]) / max(sides[1], sides[3], 1e-9)
        poly_err = _polygon_mean_error(m_pts, verts)
        if (
            all(66.0 <= ang <= 114.0 for ang in angles)
            and opp_a >= 0.70
            and opp_b >= 0.70
            and poly_err <= 0.055 * diagonal
            and circularity < 0.90
            and (not ellipse_valid or poly_err <= ellipse_err * 0.92)
        ):
            s02 = (sides[0] + sides[2]) / 2
            s13 = (sides[1] + sides[3]) / 2
            aspect = min(s02, s13) / max(s02, s13, 1e-9)
            kind: Literal["square", "rect"] = "square" if aspect >= 0.84 else "rect"
            corners = _canonical_quad(verts, m_pts, kind, min_x, min_y, max_x, max_y)
            conf = max(0.5, min(1.0, 1.0 - poly_err / diagonal))
            return RecognizedShape(kind, _unscale(corners, aspect_ratio), confidence=conf)

    # 5. Circle / Ellipse fallback if valid
    if ellipse_valid:
        ratio = min(rx, ry) / max(rx, ry)
        conf = max(0.5, min(1.0, 1.0 - mean_dev))
        if ratio >= 0.84:
            r = (rx + ry) / 2
            box = ((cx - r, cy - r), (cx + r, cy + r))
            return RecognizedShape(
                "circle",
                _unscale(box, aspect_ratio),
                center=(cx / aspect_ratio, cy),
                radii=(r / aspect_ratio, r),
                angle=0.0,
                confidence=conf,
            )
        box = ((cx - rx, cy - ry), (cx + rx, cy + ry))
        return RecognizedShape(
            "ellipse",
            _unscale(box, aspect_ratio),
            center=(cx / aspect_ratio, cy),
            radii=(rx / aspect_ratio, ry),
            angle=theta,
            confidence=conf,
        )

    return None
