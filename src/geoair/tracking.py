from math import isfinite
from pathlib import Path
from time import perf_counter_ns

from .config import MODEL_PATH
from .observations import HandObservation


def require_model(path: Path = MODEL_PATH) -> Path:
    if not path.is_file():
        raise FileNotFoundError(
            f"El takip modeli bulunamadı. hand_landmarker.task dosyasını "
            f"{path.parent} klasörüne koy veya setup.bat ile kur."
        )
    return path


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
    def __init__(self, path: Path = MODEL_PATH):
        path = require_model(path)
        import cv2
        import mediapipe as mp

        self.cv = cv2
        self.mp = mp
        self.timestamps = VideoTimestamps()
        options = mp.tasks.vision.HandLandmarkerOptions(
            base_options=mp.tasks.BaseOptions(
                model_asset_buffer=path.read_bytes(),
                delegate=mp.tasks.BaseOptions.Delegate.CPU,
            ),
            running_mode=mp.tasks.vision.RunningMode.VIDEO,
            num_hands=2,
            min_hand_detection_confidence=0.45,
            min_hand_presence_confidence=0.45,
            min_tracking_confidence=0.35,
        )
        self.landmarker = mp.tasks.vision.HandLandmarker.create_from_options(options)

    def __enter__(self):
        return self

    def __exit__(self, *_):
        self.landmarker.close()

    def detect(self, frame, time_ns: int, tracking_width: int):
        if (
            frame is None
            or not hasattr(frame, "shape")
            or len(frame.shape) < 2
            or frame.shape[0] <= 0
            or frame.shape[1] <= 0
            or getattr(frame, "size", 1) == 0
        ):
            return HandObservation(time_ns, (0, 0), ()), 0.0
        cv, mp = self.cv, self.mp
        height, width = frame.shape[:2]
        if width > tracking_width:
            tracking_height = max(1, round(tracking_width * height / width))
            frame = cv.resize(frame, (tracking_width, tracking_height), interpolation=cv.INTER_AREA)
        ndim = getattr(frame, "ndim", len(frame.shape))
        if ndim == 2:
            rgb = cv.cvtColor(frame, cv.COLOR_GRAY2RGB)
        elif ndim == 3 and frame.shape[2] == 4:
            rgb = cv.cvtColor(frame, cv.COLOR_BGRA2RGB)
        elif ndim == 3 and frame.shape[2] == 3:
            rgb = cv.cvtColor(frame, cv.COLOR_BGR2RGB)
        else:
            return HandObservation(time_ns, (width, height), ()), 0.0
        image = mp.Image(image_format=mp.ImageFormat.SRGB, data=rgb)
        timestamp = self.timestamps.next(time_ns)
        started = perf_counter_ns()
        result = self.landmarker.detect_for_video(image, timestamp)
        model_ms = (perf_counter_ns() - started) / 1_000_000
        hand = result.hand_landmarks[0] if result.hand_landmarks else ()
        landmarks = tuple((point.x, point.y) for point in hand)
        depths = tuple(float(getattr(point, "z", 0.0)) for point in hand)
        if not all(isfinite(x) and isfinite(y) for x, y in landmarks):
            landmarks = ()
            depths = ()
        elif not landmarks or not all(isfinite(z) for z in depths):
            depths = ()
        secondary_landmarks = ()
        if len(result.hand_landmarks) >= 2:
            hand2 = result.hand_landmarks[1]
            cand2 = tuple((point.x, point.y) for point in hand2)
            if len(cand2) == 21 and all(isfinite(x) and isfinite(y) for x, y in cand2):
                secondary_landmarks = cand2
        return HandObservation(time_ns, (width, height), landmarks, depths, secondary_landmarks), model_ms
