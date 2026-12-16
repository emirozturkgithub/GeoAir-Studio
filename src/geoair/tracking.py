from dataclasses import dataclass
from math import hypot, isfinite
from pathlib import Path
from time import perf_counter_ns
from typing import Literal

from .config import MODEL_PATH, Point
from .observations import HandObservation, Point3D

DominantHand = Literal["auto", "right", "left"]
DOMINANT_HAND_MODES: tuple[DominantHand, ...] = ("auto", "right", "left")
DOMINANT_HAND_LABELS: dict[DominantHand, str] = {
    "auto": "Otomatik",
    "right": "Sağ El",
    "left": "Sol El",
}

RoiBox = tuple[int, int, int, int]

LOW_LIGHT_LUMA_THRESHOLD = 78.0
VERY_DARK_LUMA_THRESHOLD = 46.0
ROI_FULL_REFRESH_INTERVAL = 16
ROI_IDLE_REFRESH_INTERVAL = 3
MAX_LOCK_MISS_FRAMES = 15
FLICKER_KEEP_DIST = 0.08
STROKE_LOCK_MAX_DIST = 0.28
DUPLICATE_HAND_IOU = 0.45
DUPLICATE_HAND_MIN_DIST = 0.09
MIN_HAND_DETECTION_CONFIDENCE = 0.48
MIN_HAND_PRESENCE_CONFIDENCE = 0.40
MIN_TRACKING_CONFIDENCE = 0.26
HAND_ONSET_CONFIRM_FRAMES = 2
HAND_ONSET_MAX_DIST = 0.20
ONSET_REACQUIRE_GRACE_FRAMES = 4
OPTICAL_FLOW_MIN_Y = 0.68
OPTICAL_FLOW_MAX_FRAMES = 36
OPTICAL_FLOW_MAX_STEP_NORM = 0.09
OPTICAL_FLOW_MAX_ERR = 28.0
OPTICAL_FLOW_WORK_WIDTH = 320


def normalize_dominant_hand(value: object) -> DominantHand:
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in DOMINANT_HAND_MODES:
            return lowered  # type: ignore[return-value]
    return "auto"


def require_model(path: Path = MODEL_PATH) -> Path:
    if not path.is_file():
        raise FileNotFoundError(
            f"El takip modeli bulunamadı. hand_landmarker.task dosyasını "
            f"{path.parent} klasörüne koy veya setup.bat ile kur."
        )
    return path


def compute_roi_box(
    landmarks: tuple[Point, ...],
    frame_size: tuple[int, int],
    prev_roi: RoiBox | None = None,
    pad_scale: float = 3.2,
    min_fraction: float = 0.48,
    max_fraction: float = 0.80,
) -> RoiBox | None:
    """Compute a padded pixel ROI (x0, y0, x1, y1) around the tracked hand."""
    width, height = frame_size
    if len(landmarks) != 21 or width < 64 or height < 64:
        return None
    xs = [p[0] for p in landmarks]
    ys = [p[1] for p in landmarks]
    min_x, max_x = min(xs), max(xs)
    min_y, max_y = min(ys), max(ys)
    if not (isfinite(min_x) and isfinite(max_x) and isfinite(min_y) and isfinite(max_y)):
        return None
    # Prefer full-frame tracking whenever the hand approaches the outer frame border.
    if min_x < 0.06 or max_x > 0.94 or min_y < 0.06 or max_y > 0.94:
        return None

    # Hysteresis: keep previous ROI steady if hand still has comfortable margin inside it.
    if prev_roi is not None:
        px0, py0, px1, py1 = prev_roi
        pw = px1 - px0
        ph = py1 - py0
        if 0 <= px0 < px1 <= width and 0 <= py0 < py1 <= height and pw > 0 and ph > 0:
            hx0 = min_x * width
            hx1 = max_x * width
            hy0 = min_y * height
            hy1 = max_y * height
            hand_w = max(1.0, hx1 - hx0)
            hand_h = max(1.0, hy1 - hy0)
            margin_x = pw * 0.22
            margin_y = ph * 0.22
            inside_safe = (
                hx0 >= px0 + margin_x
                and hx1 <= px1 - margin_x
                and hy0 >= py0 + margin_y
                and hy1 <= py1 - margin_y
            )
            scale_ok = (hand_w * 1.8 <= pw <= max(hand_w * 4.2, width * 0.55)) and (
                hand_h * 1.8 <= ph <= max(hand_h * 4.2, height * 0.55)
            )
            if inside_safe and scale_ok:
                return prev_roi

    hw = max(1.0, (max_x - min_x) * width)
    hh = max(1.0, (max_y - min_y) * height)
    cx = 0.5 * (min_x + max_x) * width
    cy = 0.5 * (min_y + max_y) * height

    roi_w = max(hw * pad_scale, width * min_fraction)
    roi_h = max(hh * pad_scale, height * min_fraction)
    if roi_w >= width * max_fraction or roi_h >= height * max_fraction:
        return None

    w_int = max(48, min(width, int(round(roi_w))))
    h_int = max(48, min(height, int(round(roi_h))))
    x0 = max(0, min(width - w_int, int(round(cx - 0.5 * w_int))))
    y0 = max(0, min(height - h_int, int(round(cy - 0.5 * h_int))))
    return (x0, y0, x0 + w_int, y0 + h_int)


def remap_roi_landmarks(
    landmarks: tuple[Point, ...],
    depths: tuple[float, ...],
    roi_box: RoiBox,
    frame_size: tuple[int, int],
) -> tuple[tuple[Point, ...], tuple[float, ...]]:
    """Map normalized [0, 1] ROI coordinates and width-relative depths back to full frame."""
    width, height = frame_size
    x0, y0, x1, y1 = roi_box
    crop_w = x1 - x0
    crop_h = y1 - y0
    if width <= 0 or height <= 0 or crop_w <= 0 or crop_h <= 0:
        return landmarks, depths
    scale_x = crop_w / width
    scale_y = crop_h / height
    off_x = x0 / width
    off_y = y0 / height
    full_landmarks = tuple((off_x + lx * scale_x, off_y + ly * scale_y) for lx, ly in landmarks)
    full_depths = tuple(lz * scale_x for lz in depths)
    return full_landmarks, full_depths


def _build_gamma_lut(gamma: float):
    import numpy as np

    table = np.empty(256, dtype=np.uint8)
    for idx in range(256):
        table[idx] = min(255, max(0, int(round(((idx / 255.0) ** gamma) * 255.0))))
    return table


def enhance_low_light_rgb(
    rgb,
    cv,
    clahe=None,
    gamma_lut=None,
    brightness_threshold: float = LOW_LIGHT_LUMA_THRESHOLD,
):
    """Apply lightweight LAB-L CLAHE (and fast gamma LUT if very dark) only on dark frames."""
    if (
        rgb is None
        or not hasattr(rgb, "dtype")
        or not hasattr(rgb, "__getitem__")
        or getattr(rgb, "ndim", 0) != 3
        or len(rgb.shape) != 3
        or rgb.shape[2] != 3
        or rgb.shape[0] <= 0
        or rgb.shape[1] <= 0
    ):
        return rgb, False
    if not (
        hasattr(cv, "cvtColor")
        and hasattr(cv, "COLOR_RGB2LAB")
        and hasattr(cv, "COLOR_LAB2RGB")
        and (clahe is not None or hasattr(cv, "createCLAHE"))
    ):
        return rgb, False

    sample = rgb[::4, ::4]
    mean_luma = float(sample.mean()) if sample.size else float(rgb.mean())
    if mean_luma >= brightness_threshold:
        return rgb, False

    work = rgb
    if mean_luma < VERY_DARK_LUMA_THRESHOLD and hasattr(cv, "LUT"):
        lut = gamma_lut if gamma_lut is not None else _build_gamma_lut(0.68)
        work = cv.LUT(work, lut)

    lab = cv.cvtColor(work, cv.COLOR_RGB2LAB)
    local_clahe = clahe if clahe is not None else cv.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
    l_chan = lab[:, :, 0]
    lab[:, :, 0] = local_clahe.apply(l_chan)
    enhanced = cv.cvtColor(lab, cv.COLOR_LAB2RGB)
    return enhanced, True


def _palm_center(landmarks: tuple[Point, ...]) -> Point:
    return (
        0.5 * (landmarks[0][0] + landmarks[9][0]),
        0.5 * (landmarks[0][1] + landmarks[9][1]),
    )


def _aspect_dist(a: Point, b: Point, aspect: float) -> float:
    return hypot((a[0] - b[0]) * aspect, a[1] - b[1])


@dataclass(frozen=True)
class _HandCandidate:
    index: int
    landmarks: tuple[Point, ...]
    depths: tuple[float, ...]
    world_landmarks: tuple[Point3D, ...]
    handedness: str
    score: float
    center: Point
    raw_landmarks: tuple[Point, ...]


def _landmarks_bbox_iou(a: tuple[Point, ...], b: tuple[Point, ...]) -> float:
    if not a or not b:
        return 0.0
    ax0 = min(p[0] for p in a)
    ax1 = max(p[0] for p in a)
    ay0 = min(p[1] for p in a)
    ay1 = max(p[1] for p in a)
    bx0 = min(p[0] for p in b)
    bx1 = max(p[0] for p in b)
    by0 = min(p[1] for p in b)
    by1 = max(p[1] for p in b)
    ix0, iy0 = max(ax0, bx0), max(ay0, by0)
    ix1, iy1 = min(ax1, bx1), min(ay1, by1)
    if ix1 <= ix0 or iy1 <= iy0:
        return 0.0
    inter = (ix1 - ix0) * (iy1 - iy0)
    area_a = max(0.0, ax1 - ax0) * max(0.0, ay1 - ay0)
    area_b = max(0.0, bx1 - bx0) * max(0.0, by1 - by0)
    union = area_a + area_b - inter
    return inter / union if union > 1e-9 else 0.0


def _deduplicate_candidates(candidates: list[_HandCandidate]) -> list[_HandCandidate]:
    """Suppress overlapping duplicate MediaPipe detections of the same single hand."""
    if len(candidates) <= 1:
        return candidates
    ordered = sorted(candidates, key=lambda c: (c.score, -c.index), reverse=True)
    kept: list[_HandCandidate] = []
    for cand in ordered:
        is_dup = False
        for ref in kept:
            palm_dist = hypot(cand.center[0] - ref.center[0], cand.center[1] - ref.center[1])
            wrist_dist = hypot(
                cand.landmarks[0][0] - ref.landmarks[0][0],
                cand.landmarks[0][1] - ref.landmarks[0][1],
            )
            iou = _landmarks_bbox_iou(cand.landmarks, ref.landmarks)
            if (
                (palm_dist < DUPLICATE_HAND_MIN_DIST and wrist_dist < 0.12)
                or (iou > DUPLICATE_HAND_IOU and palm_dist < 0.14)
            ):
                is_dup = True
                break
        if not is_dup:
            kept.append(cand)
    return kept


def _extract_handedness(result, idx: int, mirror_handedness: bool) -> tuple[str, float]:
    handedness_list = getattr(result, "handedness", None)
    if not handedness_list or idx >= len(handedness_list):
        return "", 0.0
    categories = handedness_list[idx]
    if not categories:
        return "", 0.0
    cat = categories[0]
    raw_name = getattr(cat, "category_name", None) or getattr(cat, "display_name", "") or ""
    label = str(raw_name).strip().lower()
    if label not in ("left", "right"):
        label = ""
    elif mirror_handedness:
        label = "right" if label == "left" else "left"
    raw_score = getattr(cat, "score", 0.0)
    score = float(raw_score) if isinstance(raw_score, (int, float)) and isfinite(float(raw_score)) else 0.0
    return label, score


def _extract_world_landmarks(result, idx: int) -> tuple[Point3D, ...]:
    world_list = getattr(result, "hand_world_landmarks", None)
    if not world_list or idx >= len(world_list):
        return ()
    hand_world = world_list[idx]
    cand = tuple(
        (float(p.x), float(p.y), float(getattr(p, "z", 0.0)))
        for p in hand_world
    )
    if len(cand) != 21 or not all(
        isfinite(x) and isfinite(y) and isfinite(z) for x, y, z in cand
    ):
        return ()
    return cand


class VideoTimestamps:
    def __init__(self):
        self.last_ms = -1
        self.origin_ns = None

    def next(self, time_ns: int) -> int:
        if self.origin_ns is None:
            self.origin_ns = time_ns
        self.last_ms = max(self.last_ms + 1, (time_ns - self.origin_ns) // 1_000_000)
        return self.last_ms


class HandTrackingEngine:
    def __init__(
        self,
        path: Path = MODEL_PATH,
        dominant_hand: DominantHand = "auto",
        mirror_handedness: bool = False,
        num_hands: int = 2,
        enable_dynamic_roi: bool = True,
        enable_low_light: bool = True,
        onset_confirm_frames: int = HAND_ONSET_CONFIRM_FRAMES,
        tracking_mode: str = "pinch",
    ):
        path = require_model(path)
        import cv2
        import mediapipe as mp

        self.cv = cv2
        self.mp = mp
        self.timestamps = VideoTimestamps()
        self.dominant_hand: DominantHand = normalize_dominant_hand(dominant_hand)
        self.mirror_handedness: bool = bool(mirror_handedness)
        self.num_hands: int = max(1, min(2, int(num_hands)))
        self.enable_dynamic_roi: bool = bool(enable_dynamic_roi)
        self.enable_low_light: bool = bool(enable_low_light)
        self.onset_confirm_frames: int = max(1, int(onset_confirm_frames))
        self._tracking_mode: str = "index" if str(tracking_mode).strip().lower() == "index" else "pinch"
        self._clahe = (
            cv2.createCLAHE(clipLimit=2.2, tileGridSize=(8, 8))
            if hasattr(cv2, "createCLAHE")
            else None
        )
        self._gamma_lut = None
        self._roi: RoiBox | None = None
        self._roi_streak: int = 0
        self._prev_primary_center: Point | None = None
        self._prev_primary_handedness: str = ""
        self._stroke_locked: bool = False
        self._miss_frames: int = 0
        self._hand_confirmed: bool = False
        self._onset_streak: int = 0
        self._onset_center: Point | None = None
        self._last_primary_landmarks: tuple[Point, ...] = ()
        self._last_primary_depths: tuple[float, ...] = ()
        self._last_primary_world: tuple[Point3D, ...] = ()
        self._last_primary_handedness: str = ""
        self._prev_gray = None
        self._of_frames: int = 0
        self.last_optical_flow_used: bool = False
        self.last_roi: RoiBox | None = None
        self.last_low_light_enhanced: bool = False

        options = mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(
                model_asset_buffer=path.read_bytes(),
                delegate=mp.tasks.BaseOptions.Delegate.CPU,
            ),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=self.num_hands,
            min_hand_detection_confidence=MIN_HAND_DETECTION_CONFIDENCE,
            min_hand_presence_confidence=MIN_HAND_PRESENCE_CONFIDENCE,
            min_tracking_confidence=MIN_TRACKING_CONFIDENCE,
        )
        self.landmarker = mp.tasks.vision.HandLandmarker.create_from_options(options)

    def set_dominant_hand(
        self,
        dominant_hand: DominantHand,
        mirror_handedness: bool | None = None,
    ) -> None:
        new_mode = normalize_dominant_hand(dominant_hand)
        changed = new_mode != self.dominant_hand
        self.dominant_hand = new_mode
        if mirror_handedness is not None:
            new_mirror = bool(mirror_handedness)
            if new_mirror != self.mirror_handedness:
                changed = True
            self.mirror_handedness = new_mirror
        if changed:
            self._roi = None
            self._roi_streak = 0
            self._prev_primary_center = None
            self._prev_primary_handedness = ""
            self._hand_confirmed = False
            self._onset_streak = 0
            self._onset_center = None
            self._last_primary_landmarks = ()
            self._reset_optical_flow()

    def set_tracking_mode(self, mode: str) -> None:
        new_mode = "index" if str(mode).strip().lower() == "index" else "pinch"
        if new_mode != self._tracking_mode:
            self._tracking_mode = new_mode
            self._reset_optical_flow()

    def set_stroke_lock(self, locked: bool) -> None:
        was_locked = bool(getattr(self, "_stroke_locked", False))
        new_locked = bool(locked)
        self._stroke_locked = new_locked
        if was_locked and not new_locked:
            # Immediately trigger a full-frame scan after stroke end so a waiting
            # second hand is detected without waiting for ROI refresh.
            self._roi = None
            self._roi_streak = 0
            self._reset_optical_flow()

    def _reset_optical_flow(self) -> None:
        self._of_frames = 0
        self._prev_gray = None
        self.last_optical_flow_used = False

    def _to_flow_gray(self, frame):
        cv = self.cv
        if (
            frame is None
            or not hasattr(frame, "dtype")
            or not hasattr(frame, "shape")
            or len(frame.shape) < 2
            or not hasattr(cv, "cvtColor")
        ):
            return None
        fh, fw = frame.shape[:2]
        if fw < 16 or fh < 16:
            return None
        work = frame
        if fw > OPTICAL_FLOW_WORK_WIDTH and hasattr(cv, "resize"):
            target_h = max(16, int(round(OPTICAL_FLOW_WORK_WIDTH * fh / fw)))
            work = cv.resize(
                frame,
                (OPTICAL_FLOW_WORK_WIDTH, target_h),
                interpolation=getattr(cv, "INTER_AREA", 3),
            )
        ndim = getattr(work, "ndim", len(work.shape))
        if ndim == 2:
            return work.copy() if hasattr(work, "copy") else work
        if ndim == 3 and work.shape[2] == 3 and hasattr(cv, "COLOR_BGR2GRAY"):
            return cv.cvtColor(work, cv.COLOR_BGR2GRAY)
        if ndim == 3 and work.shape[2] == 4 and hasattr(cv, "COLOR_BGRA2GRAY"):
            return cv.cvtColor(work, cv.COLOR_BGRA2GRAY)
        return None

    def _try_optical_flow_fallback(
        self,
        frame,
        time_ns: int,
        width: int,
        height: int,
    ) -> HandObservation | None:
        last_landmarks = getattr(self, "_last_primary_landmarks", ())
        if (
            getattr(self, "_tracking_mode", "pinch") != "index"
            or not getattr(self, "_stroke_locked", False)
            or len(last_landmarks) != 21
            or getattr(self, "_of_frames", 0) >= OPTICAL_FLOW_MAX_FRAMES
            or getattr(self, "_prev_gray", None) is None
        ):
            return None
        last_tip = last_landmarks[8]
        if not (isfinite(last_tip[0]) and isfinite(last_tip[1])) or last_tip[1] < OPTICAL_FLOW_MIN_Y:
            return None
        cv = self.cv
        if not hasattr(cv, "calcOpticalFlowPyrLK"):
            return None
        curr_gray = self._to_flow_gray(frame)
        if curr_gray is None or curr_gray.shape != self._prev_gray.shape:
            return None

        import numpy as np

        gh, gw = curr_gray.shape[:2]
        if gw < 16 or gh < 16:
            return None
        px = max(2.0, min(float(gw - 3), last_tip[0] * gw))
        py = max(2.0, min(float(gh - 3), last_tip[1] * gh))
        off = 3.0
        seed_pts = (
            (px, py),
            (max(1.0, px - off), py),
            (min(float(gw - 2), px + off), py),
            (px, max(1.0, py - off)),
            (px, min(float(gh - 2), py + off)),
        )
        p0 = np.array(seed_pts, dtype=np.float32).reshape(-1, 1, 2)
        term_eps = getattr(cv, "TERM_CRITERIA_EPS", 2)
        term_cnt = getattr(cv, "TERM_CRITERIA_COUNT", 1)
        try:
            p1, st, err = cv.calcOpticalFlowPyrLK(
                self._prev_gray,
                curr_gray,
                p0,
                None,
                winSize=(17, 17),
                maxLevel=2,
                criteria=(term_eps | term_cnt, 12, 0.03),
            )
        except Exception:
            return None
        if p1 is None or st is None:
            return None
        st_flat = np.asarray(st).reshape(-1)
        p0_flat = p0.reshape(-1, 2)
        p1_flat = np.asarray(p1, dtype=np.float32).reshape(-1, 2)
        err_flat = np.asarray(err, dtype=np.float32).reshape(-1) if err is not None else None
        valid_deltas: list[tuple[float, float]] = []
        for i in range(len(st_flat)):
            if int(st_flat[i]) != 1:
                continue
            if err_flat is not None and i < len(err_flat):
                err_val = float(err_flat[i])
                if not isfinite(err_val) or err_val > OPTICAL_FLOW_MAX_ERR:
                    continue
            nx, ny = float(p1_flat[i, 0]), float(p1_flat[i, 1])
            if not (isfinite(nx) and isfinite(ny)):
                continue
            dx_n = (nx - float(p0_flat[i, 0])) / gw
            dy_n = (ny - float(p0_flat[i, 1])) / gh
            if hypot(dx_n, dy_n) <= OPTICAL_FLOW_MAX_STEP_NORM:
                valid_deltas.append((dx_n, dy_n))
        if not valid_deltas:
            return None
        dxs = sorted(d[0] for d in valid_deltas)
        dys = sorted(d[1] for d in valid_deltas)
        mid = len(valid_deltas) // 2
        dx_norm = dxs[mid]
        dy_norm = dys[mid]
        new_tip_x = last_tip[0] + dx_norm
        new_tip_y = last_tip[1] + dy_norm
        if not (0.0 <= new_tip_x <= 1.0 and 0.0 <= new_tip_y <= 1.0):
            return None

        shifted = tuple((lx + dx_norm, ly + dy_norm) for lx, ly in self._last_primary_landmarks)
        self._last_primary_landmarks = shifted
        self._prev_primary_center = _palm_center(shifted)
        self._prev_gray = curr_gray
        self._of_frames += 1
        self._miss_frames = 0
        self._roi = None
        self._roi_streak = 0
        self.last_optical_flow_used = True
        return HandObservation(
            time_ns,
            (width, height),
            shifted,
            self._last_primary_depths,
            (),
            self._last_primary_world,
            self._last_primary_handedness,
        )

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.landmarker.close()

    def _select_hands(
        self,
        candidates: list[_HandCandidate],
        aspect: float,
    ) -> tuple[_HandCandidate | None, _HandCandidate | None]:
        if not candidates:
            return None, None

        dom = self.dominant_hand
        prev_center = (
            self._prev_primary_center
            if self._miss_frames <= MAX_LOCK_MISS_FRAMES
            else None
        )
        prev_hand = self._prev_primary_handedness if prev_center is not None else ""

        def pick_nearest(pool: list[_HandCandidate]) -> _HandCandidate:
            if prev_center is not None:
                def score_fn(cand: _HandCandidate) -> float:
                    dist = _aspect_dist(cand.center, prev_center, aspect)
                    # Mild handedness affinity prevents swap when hands cross closely.
                    if prev_hand and cand.handedness == prev_hand:
                        dist = max(0.0, dist - 0.015)
                    return dist

                return min(pool, key=score_fn)
            return max(pool, key=lambda c: (c.score, -c.index))

        primary: _HandCandidate | None = None
        stroke_locked = bool(getattr(self, "_stroke_locked", False))
        if stroke_locked and prev_center is not None:
            # During an active single-hand stroke, stay strictly locked to the writing hand
            # nearest to prev_center and never jump to a newly entering second hand.
            nearest = min(
                candidates,
                key=lambda c: max(
                    0.0,
                    _aspect_dist(c.center, prev_center, aspect)
                    - (0.03 if prev_hand and c.handedness == prev_hand else 0.0),
                ),
            )
            if _aspect_dist(nearest.center, prev_center, aspect) <= STROKE_LOCK_MAX_DIST:
                return nearest, None
            return None, None

        if dom in ("right", "left"):
            matching = [c for c in candidates if c.handedness == dom]
            if matching:
                primary = pick_nearest(matching)
            else:
                ambiguous = [c for c in candidates if not c.handedness or c.score < 0.65]
                if ambiguous:
                    primary = pick_nearest(ambiguous)
                elif prev_center is not None and self._miss_frames <= 2:
                    # Keep locked hand during a 1-2 frame MediaPipe handedness flicker.
                    nearest = min(
                        candidates,
                        key=lambda c: _aspect_dist(c.center, prev_center, aspect),
                    )
                    if _aspect_dist(nearest.center, prev_center, aspect) < FLICKER_KEEP_DIST:
                        primary = nearest
        else:
            primary = pick_nearest(candidates)

        if primary is None:
            return None, None
        if stroke_locked:
            return primary, None
        secondary = next((c for c in candidates if c.index != primary.index), None)
        return primary, secondary

    def detect(self, frame, time_ns: int, tracking_width: int):
        self.last_roi = None
        self.last_low_light_enhanced = False
        self.last_optical_flow_used = False
        if (
            frame is None
            or not hasattr(frame, "shape")
            or len(frame.shape) < 2
            or frame.shape[0] <= 0
            or frame.shape[1] <= 0
            or getattr(frame, "size", 1) == 0
        ):
            self._roi = None
            self._roi_streak = 0
            self._hand_confirmed = False
            self._onset_streak = 0
            self._onset_center = None
            self._last_primary_landmarks = ()
            self._reset_optical_flow()
            return HandObservation(time_ns, (0, 0), ()), 0.0

        onset_required = max(1, int(getattr(self, "onset_confirm_frames", 1)))
        hand_confirmed = bool(getattr(self, "_hand_confirmed", True))

        cv, mp = self.cv, self.mp
        height, width = frame.shape[:2]
        aspect = width / max(1, height)

        stroke_locked = bool(getattr(self, "_stroke_locked", False))
        active_roi: RoiBox | None = None
        work_frame = frame
        can_slice = self.enable_dynamic_roi and hasattr(frame, "__getitem__")
        roi = self._roi
        if can_slice and roi is not None:
            x0, y0, x1, y1 = roi
            # While idle (not drawing), refresh full-frame frequently so a second hand
            # entering anywhere in the frame is detected promptly; while actively drawing,
            # stay focused on the writing hand's ROI.
            need_full_refresh = (
                not stroke_locked
                and self.num_hands > 1
                and self._roi_streak >= ROI_IDLE_REFRESH_INTERVAL
            )
            if (
                not need_full_refresh
                and 0 <= x0 < x1 <= width
                and 0 <= y0 < y1 <= height
            ):
                active_roi = roi
                work_frame = frame[y0:y1, x0:x1]
                self._roi_streak += 1
            else:
                self._roi_streak = 0

        work_h, work_w = work_frame.shape[:2]
        if work_w > tracking_width:
            tracking_height = max(1, round(tracking_width * work_h / work_w))
            work_frame = cv.resize(
                work_frame,
                (tracking_width, tracking_height),
                interpolation=cv.INTER_AREA,
            )

        ndim = getattr(work_frame, "ndim", len(work_frame.shape))
        if ndim == 2:
            rgb = cv.cvtColor(work_frame, cv.COLOR_GRAY2RGB)
        elif ndim == 3 and work_frame.shape[2] == 4:
            rgb = cv.cvtColor(work_frame, cv.COLOR_BGRA2RGB)
        elif ndim == 3 and work_frame.shape[2] == 3:
            rgb = cv.cvtColor(work_frame, cv.COLOR_BGR2RGB)
        else:
            return HandObservation(time_ns, (width, height), ()), 0.0

        if self.enable_low_light:
            if self._gamma_lut is None and hasattr(rgb, "dtype") and hasattr(cv, "LUT"):
                self._gamma_lut = _build_gamma_lut(0.68)
            rgb, enhanced = enhance_low_light_rgb(
                rgb,
                cv,
                clahe=self._clahe,
                gamma_lut=self._gamma_lut,
            )
            self.last_low_light_enhanced = enhanced

        self.last_roi = active_roi
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        timestamp = self.timestamps.next(time_ns)
        started = perf_counter_ns()
        result = self.landmarker.detect_for_video(image, timestamp)
        model_ms = (perf_counter_ns() - started) / 1_000_000

        raw_hands = getattr(result, "hand_landmarks", None) or ()
        candidates: list[_HandCandidate] = []
        for idx, hand in enumerate(raw_hands):
            raw_pts = tuple((float(p.x), float(p.y)) for p in hand)
            if len(raw_pts) != 21 or not all(isfinite(x) and isfinite(y) for x, y in raw_pts):
                continue
            raw_depths = tuple(float(getattr(p, "z", 0.0)) for p in hand)
            if not all(isfinite(z) for z in raw_depths):
                raw_depths = ()
            if active_roi is not None:
                pts, depths = remap_roi_landmarks(raw_pts, raw_depths, active_roi, (width, height))
            else:
                pts, depths = raw_pts, raw_depths
            world_pts = _extract_world_landmarks(result, idx)
            label, score = _extract_handedness(result, idx, self.mirror_handedness)
            candidates.append(
                _HandCandidate(
                    index=idx,
                    landmarks=pts,
                    depths=depths,
                    world_landmarks=world_pts,
                    handedness=label,
                    score=score,
                    center=_palm_center(pts),
                    raw_landmarks=raw_pts,
                )
            )

        candidates = _deduplicate_candidates(candidates)
        primary, secondary = self._select_hands(candidates, aspect)
        if primary is None:
            fallback_obs = self._try_optical_flow_fallback(frame, time_ns, width, height)
            if fallback_obs is not None:
                return fallback_obs, model_ms
            self._reset_optical_flow()
            self._miss_frames += 1
            self._onset_streak = 0
            self._onset_center = None
            if self._miss_frames > MAX_LOCK_MISS_FRAMES:
                self._prev_primary_center = None
                self._prev_primary_handedness = ""
                self._last_primary_landmarks = ()
            if self._miss_frames > ONSET_REACQUIRE_GRACE_FRAMES:
                self._hand_confirmed = False
            # Immediately revert to full-frame search on miss so recovery is instant.
            self._roi = None
            self._roi_streak = 0
            return HandObservation(time_ns, (width, height), ()), model_ms

        if not hand_confirmed and onset_required > 1:
            onset_center = getattr(self, "_onset_center", None)
            if (
                onset_center is not None
                and _aspect_dist(primary.center, onset_center, aspect) <= HAND_ONSET_MAX_DIST
            ):
                onset_streak = int(getattr(self, "_onset_streak", 0)) + 1
            else:
                onset_streak = 1
            self._onset_center = primary.center
            self._onset_streak = onset_streak
            if onset_streak < onset_required:
                self._roi = None
                self._roi_streak = 0
                return HandObservation(time_ns, (width, height), ()), model_ms
            self._hand_confirmed = True
            self._onset_streak = 0
            self._onset_center = None
        else:
            self._hand_confirmed = True

        self._prev_primary_center = primary.center
        if primary.handedness:
            self._prev_primary_handedness = primary.handedness
        self._miss_frames = 0
        self._last_primary_landmarks = primary.landmarks
        self._last_primary_depths = primary.depths
        self._last_primary_world = primary.world_landmarks
        self._last_primary_handedness = primary.handedness
        self._of_frames = 0
        if (
            getattr(self, "_tracking_mode", "pinch") == "index"
            and primary.landmarks[8][1] >= OPTICAL_FLOW_MIN_Y - 0.08
        ):
            self._prev_gray = self._to_flow_gray(frame)
        else:
            self._prev_gray = None

        # Update dynamic ROI for the next frame: disable while 2 hands are visible (two-hand zoom)
        # or if any landmark clipped close to the current ROI border.
        if not can_slice or secondary is not None:
            self._roi = None
            self._roi_streak = 0
        else:
            clipped = active_roi is not None and any(
                lx < 0.08 or lx > 0.92 or ly < 0.08 or ly > 0.92
                for lx, ly in primary.raw_landmarks
            )
            if clipped:
                self._roi = None
                self._roi_streak = 0
            else:
                next_roi = compute_roi_box(primary.landmarks, (width, height), prev_roi=active_roi)
                if next_roi != active_roi:
                    self._roi_streak = 0
                self._roi = next_roi

        return (
            HandObservation(
                time_ns,
                (width, height),
                primary.landmarks,
                primary.depths,
                secondary.landmarks if secondary is not None else (),
                primary.world_landmarks,
                primary.handedness,
            ),
            model_ms,
        )
