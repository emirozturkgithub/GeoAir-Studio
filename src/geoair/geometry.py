from dataclasses import dataclass
from math import hypot, isfinite

from .config import Point

Point3D = tuple[float, float, float]

# Pure V0.6-style 2D image-space pinch (with mild image-space z_weight);
# 3D world_landmarks contribution is disabled to eliminate monocular Z-jitter.
WORLD_PINCH_WEIGHT = 0.0
WORLD_PINCH_MAX_DELTA = 0.0
MIN_WORLD_PALM_M = 0.025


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

    @classmethod
    def cover(cls, source: tuple[int, int], target: tuple[int, int]):
        sw, sh = source
        tw, th = target
        scale = max(tw / sw, th / sh)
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


@dataclass(frozen=True)
class PinchMetrics:
    palm: float
    tip_distance: float
    hold_distance: float
    world_tip_ratio: float | None = None
    world_hold_ratio: float | None = None


@dataclass(frozen=True)
class FingerPosture:
    only_index_start: bool
    release_now: bool
    opening_tendency: bool
    index_ext: float
    thumb_spread: float
    clear_release: bool = False


def distance(a: Point, b: Point) -> float:
    return hypot(a[0] - b[0], a[1] - b[1])


def _iso_distance(
    landmarks: tuple[Point, ...],
    depths: tuple[float, ...],
    i: int,
    j: int,
    aspect: float,
    z_weight: float = 0.38,
) -> float:
    a, b = landmarks[i], landmarks[j]
    dx = (a[0] - b[0]) * aspect
    dy = a[1] - b[1]
    if len(depths) == 21:
        dz = (depths[i] - depths[j]) * aspect * z_weight
        return hypot(dx, dy, dz)
    return hypot(dx, dy)


def _world_distance(world_landmarks: tuple[Point3D, ...], i: int, j: int) -> float:
    a, b = world_landmarks[i], world_landmarks[j]
    return hypot(a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _world_pinch_ratios(
    world_landmarks: tuple[Point3D, ...],
) -> tuple[float, float] | None:
    """Compute metric 3D (tip_ratio, hold_ratio) from MediaPipe hand_world_landmarks."""
    if len(world_landmarks) != 21:
        return None
    indices = (0, 4, 8, 9)
    if not all(
        len(world_landmarks[idx]) == 3 and all(isfinite(c) for c in world_landmarks[idx])
        for idx in indices
    ):
        return None
    world_palm = _world_distance(world_landmarks, 0, 9)
    if all(
        len(world_landmarks[idx]) == 3 and all(isfinite(c) for c in world_landmarks[idx])
        for idx in (5, 17)
    ):
        world_palm = max(world_palm, _world_distance(world_landmarks, 5, 17) * 1.25)
    if not isfinite(world_palm) or world_palm < MIN_WORLD_PALM_M:
        return None

    tip_dist = _world_distance(world_landmarks, 4, 8)
    hold_dist = tip_dist
    if all(
        len(world_landmarks[idx]) == 3 and all(isfinite(c) for c in world_landmarks[idx])
        for idx in (6, 7)
    ):
        d67 = _world_distance(world_landmarks, 6, 7)
        d78 = _world_distance(world_landmarks, 7, 8)
        d68 = _world_distance(world_landmarks, 6, 8)
        i_ext = _world_distance(world_landmarks, 0, 8) / max(
            _world_distance(world_landmarks, 0, 6), 1e-6
        )
        if (
            0.02 * world_palm < d78 < 0.45 * world_palm
            and (d67 + d78) <= 1.35 * max(d68, 1e-6)
            and i_ext < 1.28
        ):
            ax, ay, az = world_landmarks[7]
            bx, by, bz = world_landmarks[8]
            px, py, pz = world_landmarks[4]
            abx, aby, abz = bx - ax, by - ay, bz - az
            seg_len_sq = abx * abx + aby * aby + abz * abz
            t = (
                max(
                    0.0,
                    min(
                        1.0,
                        ((px - ax) * abx + (py - ay) * aby + (pz - az) * abz) / seg_len_sq,
                    ),
                )
                if seg_len_sq > 1e-12
                else 1.0
            )
            d_seg = hypot(px - (ax + t * abx), py - (ay + t * aby), pz - (az + t * abz))
            hold_dist = 0.5 * (tip_dist + d_seg)
    return tip_dist / world_palm, hold_dist / world_palm


def blend_pinch_ratio(ratio_2d: float, ratio_3d: float | None) -> float:
    """Return the V0.6-style 2D pinch ratio without 3D world_landmarks contribution."""
    return ratio_2d


def pinch_metrics(
    landmarks: tuple[Point, ...],
    aspect: float,
    depths: tuple[float, ...] = (),
    z_weight: float = 0.38,
    world_landmarks: tuple[Point3D, ...] = (),
) -> PinchMetrics | None:
    """Measure palm scale, thumb-index tip distance, and DIP-assisted hold distance."""
    if len(landmarks) != 21 or not isfinite(aspect) or aspect <= 0:
        return None
    indices = (0, 4, 8, 9)
    if not all(isfinite(coord) for idx in indices for coord in landmarks[idx]):
        return None
    valid_depths = (
        depths
        if len(depths) == 21 and all(isfinite(depths[idx]) for idx in indices)
        else ()
    )
    palm = _iso_distance(landmarks, valid_depths, 0, 9, aspect, z_weight)
    if all(isfinite(coord) for idx in (5, 17) for coord in landmarks[idx]):
        width_depths = (
            valid_depths
            if valid_depths and isfinite(depths[5]) and isfinite(depths[17])
            else ()
        )
        palm_w = _iso_distance(landmarks, width_depths, 5, 17, aspect, z_weight)
        palm_w_scale = 1.35 if landmarks[0][1] > 0.88 else 1.25
        palm = max(palm, palm_w * palm_w_scale)
    if palm < 0.012:
        return None

    tip_distance = _iso_distance(landmarks, valid_depths, 4, 8, aspect, z_weight)
    hold_distance = tip_distance
    if all(isfinite(coord) for idx in (6, 7) for coord in landmarks[idx]):
        hd = valid_depths if valid_depths and isfinite(depths[6]) and isfinite(depths[7]) else ()
        d67 = _iso_distance(landmarks, hd, 6, 7, aspect, z_weight)
        d78 = _iso_distance(landmarks, hd, 7, 8, aspect, z_weight)
        d68 = _iso_distance(landmarks, hd, 6, 8, aspect, z_weight)
        i_ext = _iso_distance(landmarks, hd, 0, 8, aspect, z_weight) / max(
            _iso_distance(landmarks, hd, 0, 6, aspect, z_weight),
            1e-6,
        )
        if (
            0.02 * palm < d78 < 0.45 * palm
            and (d67 + d78) <= 1.35 * max(d68, 1e-6)
            and i_ext < 1.28
        ):
            ax, ay = landmarks[7][0] * aspect, landmarks[7][1]
            bx, by = landmarks[8][0] * aspect, landmarks[8][1]
            px, py = landmarks[4][0] * aspect, landmarks[4][1]
            az = depths[7] * aspect * z_weight if hd else 0.0
            bz = depths[8] * aspect * z_weight if hd else 0.0
            pz = depths[4] * aspect * z_weight if hd else 0.0
            abx, aby, abz = bx - ax, by - ay, bz - az
            seg_len_sq = abx * abx + aby * aby + abz * abz
            t = (
                max(
                    0.0,
                    min(1.0, ((px - ax) * abx + (py - ay) * aby + (pz - az) * abz) / seg_len_sq),
                )
                if seg_len_sq > 1e-12
                else 1.0
            )
            d_seg = hypot(px - (ax + t * abx), py - (ay + t * aby), pz - (az + t * abz))
            hold_distance = 0.5 * (tip_distance + d_seg)
    return PinchMetrics(
        palm=palm,
        tip_distance=tip_distance,
        hold_distance=hold_distance,
        world_tip_ratio=None,
        world_hold_ratio=None,
    )


def pinch_ratio(
    landmarks: tuple[Point, ...],
    aspect: float,
    depths: tuple[float, ...] = (),
    z_weight: float = 0.38,
    world_landmarks: tuple[Point3D, ...] = (),
) -> float | None:
    metrics = pinch_metrics(landmarks, aspect, depths, z_weight)
    if metrics is None:
        return None
    return metrics.tip_distance / metrics.palm


def finger_posture(
    landmarks: tuple[Point, ...],
    aspect: float,
    depths: tuple[float, ...] = (),
    z_weight: float = 0.38,
) -> FingerPosture | None:
    if len(landmarks) != 21 or not isfinite(aspect) or aspect <= 0:
        return None
    indices = (0, 3, 4, 5, 6, 8, 9, 10, 12, 14, 16, 18, 20)
    if not all(isfinite(coord) for idx in indices for coord in landmarks[idx]):
        return None
    valid_depths = (
        depths
        if len(depths) == 21 and all(isfinite(depths[idx]) for idx in indices)
        else ()
    )
    palm = _iso_distance(landmarks, valid_depths, 0, 9, aspect, z_weight)
    if all(isfinite(coord) for coord in landmarks[17]):
        width_depths = (
            valid_depths
            if valid_depths and isfinite(depths[5]) and isfinite(depths[17])
            else ()
        )
        palm_w = _iso_distance(landmarks, width_depths, 5, 17, aspect, z_weight)
        palm_w_scale = 1.35 if landmarks[0][1] > 0.88 else 1.25
        palm = max(palm, palm_w * palm_w_scale)
    if palm < 0.012:
        return None

    def d(i: int, j: int) -> float:
        return _iso_distance(landmarks, valid_depths, i, j, aspect, z_weight)

    thumb_spread = d(4, 5) / palm
    has_mcp_landmarks = all(isfinite(coord) for idx in (2, 13, 17) for coord in landmarks[idx])
    wrist_cropped = has_mcp_landmarks and (
        landmarks[0][1] > 0.86
        or any(landmarks[idx][1] > 0.94 for idx in (9, 13, 17))
    )
    if wrist_cropped:
        mcp_depths = (
            valid_depths
            if valid_depths and all(isfinite(depths[idx]) for idx in (2, 13, 17))
            else ()
        )

        def _joint_cos(mcp: int, pip: int, tip: int) -> float:
            ax, ay = landmarks[mcp][0] * aspect, landmarks[mcp][1]
            bx, by = landmarks[pip][0] * aspect, landmarks[pip][1]
            cx, cy = landmarks[tip][0] * aspect, landmarks[tip][1]
            if mcp_depths:
                az = mcp_depths[mcp] * aspect * z_weight
                bz = mcp_depths[pip] * aspect * z_weight
                cz = mcp_depths[tip] * aspect * z_weight
            else:
                az = bz = cz = 0.0
            v1x, v1y, v1z = bx - ax, by - ay, bz - az
            v2x, v2y, v2z = cx - bx, cy - by, cz - bz
            n1 = hypot(v1x, v1y, v1z)
            n2 = hypot(v2x, v2y, v2z)
            return (v1x * v2x + v1y * v2y + v1z * v2z) / max(n1 * n2, 1e-6)

        index_cos = _joint_cos(5, 6, 8)
        index_open = (index_cos >= 0.35) or (
            landmarks[8][1] < landmarks[6][1] - 0.025
            and d(5, 8) >= max(d(5, 6), 1e-6) * 1.45
        )

        any_other_open = False
        any_other_clearly_open = False
        for mcp, pip, tip in ((9, 10, 12), (13, 14, 16), (17, 18, 20)):
            tip_y = landmarks[tip][1]
            pip_y = landmarks[pip][1]
            if tip_y >= 0.93 or (tip_y > landmarks[8][1] + 0.14 and tip_y >= pip_y - 0.01):
                continue
            c = _joint_cos(mcp, pip, tip)
            if c >= 0.45 and tip_y < pip_y - 0.02:
                any_other_open = True
                if c >= 0.70 and tip_y < pip_y - 0.03:
                    any_other_clearly_open = True

        thumb_open = (
            landmarks[4][1] < 0.93
            and thumb_spread >= 0.88
            and (d(4, 9) / palm) >= 0.95
        )
        thumb_clearly_open = (
            landmarks[4][1] < 0.93
            and thumb_spread >= 0.94
            and (d(4, 9) / palm) >= 1.05
        )
        other_open = any_other_open or thumb_open
        any_other_clearly_open = any_other_clearly_open or thumb_clearly_open

        only_index_start = index_open and (not other_open)
        release_now = (not index_open) or other_open
        clear_release = (not index_open) or any_other_clearly_open
        opening_tendency = release_now
        index_ext = (
            max(1.25, 0.95 + 0.40 * max(0.0, min(1.0, (index_cos - 0.15) / 0.35)))
            if index_open
            else 0.95
        )
    else:
        index_ext = d(0, 8) / max(d(0, 6), 1e-6)
        middle_ext = d(0, 12) / max(d(0, 10), 1e-6)
        ring_ext = d(0, 16) / max(d(0, 14), 1e-6)
        pinky_ext = d(0, 20) / max(d(0, 18), 1e-6)
        thumb_ext = d(0, 4) / max(d(0, 3), 1e-6)

        thumb_open = thumb_spread >= 0.86 and thumb_ext >= 1.22
        thumb_closed_start = not (thumb_spread >= 0.82 and thumb_ext >= 1.20)
        other_open = any(ext >= 1.26 for ext in (middle_ext, ring_ext, pinky_ext)) or thumb_open
        other_closed_start = all(ext <= 1.18 for ext in (middle_ext, ring_ext, pinky_ext)) and thumb_closed_start

        only_index_start = (index_ext >= 1.20) and other_closed_start
        release_now = (index_ext < 1.08) or other_open
        clear_release = (
            (index_ext < 1.02)
            or any(ext >= 1.31 for ext in (middle_ext, ring_ext, pinky_ext))
            or (thumb_spread >= 0.90 and thumb_ext >= 1.22)
        )
        opening_tendency = (
            release_now
            or index_ext < 1.16
            or any(ext >= 1.20 for ext in (middle_ext, ring_ext, pinky_ext))
            or (thumb_spread >= 0.78 and thumb_ext >= 1.16)
        )
    return FingerPosture(
        only_index_start=only_index_start,
        release_now=release_now,
        opening_tendency=opening_tendency,
        index_ext=index_ext,
        thumb_spread=thumb_spread,
        clear_release=clear_release,
    )


def is_fist(
    landmarks: tuple[Point, ...],
    aspect: float,
    depths: tuple[float, ...] = (),
    z_weight: float = 0.38,
) -> bool:
    """Detect a closed fist when all four fingers are curled into the palm."""
    if len(landmarks) != 21 or not isfinite(aspect) or aspect <= 0:
        return False
    indices = (0, 5, 6, 8, 9, 10, 12, 13, 14, 16, 17, 18, 20)
    if not all(isfinite(coord) for idx in indices for coord in landmarks[idx]):
        return False
    valid_depths = (
        depths
        if len(depths) == 21 and all(isfinite(depths[idx]) for idx in indices)
        else ()
    )
    palm = _iso_distance(landmarks, valid_depths, 0, 9, aspect, z_weight)
    palm_w = _iso_distance(landmarks, valid_depths, 5, 17, aspect, z_weight)
    palm = max(palm, palm_w * 1.25)
    if palm < 0.012:
        return False

    def d(i: int, j: int) -> float:
        return _iso_distance(landmarks, valid_depths, i, j, aspect, z_weight)

    # Guard against degenerate synthetic test fixtures where finger joints collapse to a single point
    if d(6, 8) < 0.05 * palm:
        return False

    index_ext = d(0, 8) / max(d(0, 6), 1e-6)
    middle_ext = d(0, 12) / max(d(0, 10), 1e-6)
    ring_ext = d(0, 16) / max(d(0, 14), 1e-6)
    pinky_ext = d(0, 20) / max(d(0, 18), 1e-6)

    # Require all four fingertips genuinely curled well inside PIP joints so natural
    # front-facing / side-angled pencil-grip postures (arched index + curled other fingers)
    # are never misclassified as closed fists.
    all_curled = (
        index_ext < 0.88
        and middle_ext < 0.92
        and ring_ext < 0.92
        and pinky_ext < 0.92
    )
    if not all_curled:
        return False
    return (
        d(5, 8) < 0.55 * palm
        and d(9, 12) < 0.65 * palm
        and d(13, 16) < 0.65 * palm
        and d(17, 20) < 0.65 * palm
        and d(0, 8) < 1.28 * palm
        and d(0, 12) < 1.32 * palm
        and d(0, 16) < 1.32 * palm
        and d(0, 20) < 1.32 * palm
    )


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

def is_open_palm(
    landmarks: tuple[Point, ...],
    aspect: float,
    depths: tuple[float, ...] = (),
    z_weight: float = 0.38,
) -> bool:
    """Detect an open hand with all five fingers clearly extended."""
    if len(landmarks) != 21 or not isfinite(aspect) or aspect <= 0:
        return False
    indices = (0, 3, 4, 5, 6, 8, 9, 10, 12, 14, 16, 17, 18, 20)
    if not all(isfinite(coord) for idx in indices for coord in landmarks[idx]):
        return False
    valid_depths = (
        depths
        if len(depths) == 21 and all(isfinite(depths[idx]) for idx in indices)
        else ()
    )
    palm = _iso_distance(landmarks, valid_depths, 0, 9, aspect, z_weight)
    palm_w = _iso_distance(landmarks, valid_depths, 5, 17, aspect, z_weight)
    palm = max(palm, palm_w * 1.25)
    if palm < 0.012:
        return False

    def d(i: int, j: int) -> float:
        return _iso_distance(landmarks, valid_depths, i, j, aspect, z_weight)

    return (
        d(0, 8) / max(d(0, 6), 1e-6) >= 1.16
        and d(0, 12) / max(d(0, 10), 1e-6) >= 1.16
        and d(0, 16) / max(d(0, 14), 1e-6) >= 1.14
        and d(0, 20) / max(d(0, 18), 1e-6) >= 1.12
        and d(4, 5) / palm >= 0.45
        and d(4, 8) / palm >= 0.45
    )


def is_relaxed_closed_palm(
    landmarks: tuple[Point, ...],
    aspect: float,
    depths: tuple[float, ...] = (),
    z_weight: float = 0.38,
) -> bool:
    """Detect either a tight fist or a natural relaxed closed hand (at most 1 finger extended)."""
    if is_fist(landmarks, aspect, depths, z_weight):
        return True
    if len(landmarks) != 21 or not isfinite(aspect) or aspect <= 0:
        return False
    indices = (0, 5, 6, 8, 9, 10, 12, 13, 14, 16, 17, 18, 20)
    if not all(isfinite(coord) for idx in indices for coord in landmarks[idx]):
        return False
    valid_depths = (
        depths
        if len(depths) == 21 and all(isfinite(depths[idx]) for idx in indices)
        else ()
    )
    palm = _iso_distance(landmarks, valid_depths, 0, 9, aspect, z_weight)
    palm_w = _iso_distance(landmarks, valid_depths, 5, 17, aspect, z_weight)
    palm = max(palm, palm_w * 1.25)
    if palm < 0.012:
        return False

    def d(i: int, j: int) -> float:
        return _iso_distance(landmarks, valid_depths, i, j, aspect, z_weight)

    if d(6, 8) < 0.05 * palm:
        return False

    exts = (
        d(0, 8) / max(d(0, 6), 1e-6),
        d(0, 12) / max(d(0, 10), 1e-6),
        d(0, 16) / max(d(0, 14), 1e-6),
        d(0, 20) / max(d(0, 18), 1e-6),
    )
    open_count = sum(1 for ext in exts if ext >= 1.14)
    closed_count = sum(1 for ext in exts if ext < 1.06)
    return open_count <= 1 and closed_count >= 3
