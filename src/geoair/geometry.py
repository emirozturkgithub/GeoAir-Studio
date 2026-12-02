from dataclasses import dataclass
from math import hypot, isfinite

from .config import Point


@dataclass(frozen=True)
class Fit:
    x: float
    y: float
    width: float
    height: float

    @classmethod
    def inside(cls, source: tuple[int, int], target: tuple[int, int]):
        sw, sh = source
        tw, th = target
        scale = min(tw / sw, th / sh)
        width, height = sw * scale, sh * scale
        return cls((tw - width) / 2, (th - height) / 2, width, height)

    def project(self, point: Point, mirror: bool = False) -> Point:
        x, y = point
        return (self.x + (1 - x if mirror else x) * self.width,
                self.y + y * self.height)

    def unproject(self, point: Point, mirror: bool = False) -> Point:
        x = (point[0] - self.x) / self.width
        y = (point[1] - self.y) / self.height
        return (1 - x if mirror else x, y)


def distance(a: Point, b: Point) -> float:
    return hypot(a[0] - b[0], a[1] - b[1])


def pinch_ratio(landmarks: tuple[Point, ...], aspect: float) -> float | None:
    if len(landmarks) != 21 or not isfinite(aspect) or aspect <= 0:
        return None
    wrist, thumb, index, middle = (landmarks[i] for i in (0, 4, 8, 9))
    if not all(isfinite(coord) for point in (wrist, thumb, index, middle) for coord in point):
        return None
    palm = hypot((wrist[0] - middle[0]) * aspect, wrist[1] - middle[1])
    if palm < 0.012:
        return None
    return hypot((thumb[0] - index[0]) * aspect, thumb[1] - index[1]) / palm


def point_segment_distance(p: Point, a: Point, b: Point) -> float:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    if not length:
        return distance(p, a)
    fraction = ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / length
    fraction = max(0.0, min(1.0, fraction))
    return distance(p, (a[0] + dx * fraction, a[1] + dy * fraction))


def segment_distance(a: Point, b: Point, c: Point, d: Point) -> float:
    def side(p: Point, q: Point, r: Point) -> float:
        return (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])

    if side(a, b, c) * side(a, b, d) < 0 and side(c, d, a) * side(c, d, b) < 0:
        return 0.0
    return min(point_segment_distance(a, c, d), point_segment_distance(b, c, d),
               point_segment_distance(c, a, b), point_segment_distance(d, a, b))
