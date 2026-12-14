import sys
from dataclasses import dataclass, field
from time import perf_counter_ns, sleep
from threading import Event

from .mailbox import LatestFrame

MSMF_RETRY_DELAY_S = 0.20


@dataclass(frozen=True)
class Camera:
    index: int
    backend: str = "AUTO"

    @property
    def label(self):
        if self.backend == "AUTO":
            return f"Kamera {self.index}"
        return f"Kamera {self.index} · {self.backend}"


@dataclass(frozen=True)
class CameraFormat:
    size: tuple[int, int]
    fps: float
    backend: str = field(default="", compare=False)


def backends():
    # Prefer Windows Media Foundation (MSMF) first for smooth MJPG/NV12 frame rates,
    # while keeping DirectShow (DSHOW) available in the selector for legacy webcams.
    return ("MSMF", "DSHOW") if sys.platform == "win32" else ("AUTO",)


def backend_id(cv, backend: str):
    return {"DSHOW": cv.CAP_DSHOW, "MSMF": cv.CAP_MSMF, "AUTO": cv.CAP_ANY}.get(backend, cv.CAP_ANY)


def list_cameras(cancel: Event, max_indices: int = 5) -> list[Camera]:
    """Discover cameras across supported backends, stopping early after empty indices."""
    import cv2 as cv

    found: list[Camera] = []
    consecutive_misses = 0
    for index in range(max_indices):
        if cancel.is_set():
            return found
        opened_any = False
        for backend in backends():
            if cancel.is_set():
                return found
            cap = cv.VideoCapture(index, backend_id(cv, backend))
            try:
                if cap.isOpened():
                    found.append(Camera(index, backend))
                    opened_any = True
            finally:
                cap.release()
        if opened_any:
            consecutive_misses = 0
        else:
            consecutive_misses += 1
            if consecutive_misses >= 2:
                break
    return found


class CameraEngine:
    def __init__(
        self,
        device: Camera,
        requested: CameraFormat,
        msmf_retry_delay: float = MSMF_RETRY_DELAY_S,
    ):
        self.device = device
        self.requested = requested
        self.msmf_retry_delay = max(0.0, float(msmf_retry_delay))
        self.actual_backend: str = ""

    def _candidate_backends(self) -> tuple[str, ...]:
        if self.device.backend == "AUTO":
            return backends()
        if sys.platform == "win32" and self.device.backend in ("DSHOW", "MSMF"):
            other = "DSHOW" if self.device.backend == "MSMF" else "MSMF"
            return (self.device.backend, other)
        return (self.device.backend,)

    def _open_capture(self, cv, stop: Event | None = None):
        self.actual_backend = ""
        for backend in self._candidate_backends():
            attempts = 2 if backend == "MSMF" else 1
            for attempt in range(attempts):
                if stop is not None and stop.is_set():
                    return None
                cap = cv.VideoCapture(self.device.index, backend_id(cv, backend))
                if cap.isOpened():
                    self.actual_backend = backend
                    return cap
                cap.release()
                if attempt + 1 < attempts and self.msmf_retry_delay > 0:
                    if stop is not None:
                        stop.wait(self.msmf_retry_delay)
                    else:
                        sleep(self.msmf_retry_delay)
        return None

    def run(self, stop: Event, frames: LatestFrame, on_format, on_frame):
        from contextlib import closing

        with closing(self.capture(stop, on_format)) as capture:
            for time_ns, pixels in capture:
                if frames.publish(time_ns, pixels) is not None:
                    on_frame(time_ns)

    def capture(self, stop: Event, on_format):
        import cv2 as cv

        cap = self._open_capture(cv, stop)
        try:
            if stop.is_set():
                return
            if cap is None or not cap.isOpened():
                raise OSError(f"{self.device.label} açılamadı. Başka bir kamera veya arka uç seç.")
            cap.set(cv.CAP_PROP_BUFFERSIZE, 1)
            if (
                (self.requested.size[0] >= 1280 or self.requested.fps > 30)
                and hasattr(cv, "VideoWriter_fourcc")
                and hasattr(cv, "CAP_PROP_FOURCC")
            ):
                cap.set(cv.CAP_PROP_FOURCC, cv.VideoWriter_fourcc(*"MJPG"))
            cap.set(cv.CAP_PROP_FRAME_WIDTH, self.requested.size[0])
            cap.set(cv.CAP_PROP_FRAME_HEIGHT, self.requested.size[1])
            cap.set(cv.CAP_PROP_FPS, self.requested.fps)
            reported_fps = cap.get(cv.CAP_PROP_FPS)
            current_size = None
            failures = 0
            while not stop.is_set():
                ok, pixels = cap.read()
                time_ns = perf_counter_ns()
                invalid = (
                    not ok
                    or pixels is None
                    or not hasattr(pixels, "shape")
                    or len(pixels.shape) < 2
                    or pixels.shape[0] <= 0
                    or pixels.shape[1] <= 0
                    or getattr(pixels, "size", 1) == 0
                )
                if invalid:
                    failures += 1
                    if failures >= 5 and not stop.is_set():
                        raise OSError("Kamera görüntüsü kesildi. Kamerayı yeniden açabilirsin.")
                    stop.wait(0.04)
                    continue
                if hasattr(pixels, "ndim"):
                    if pixels.ndim == 2:
                        pixels = cv.cvtColor(pixels, cv.COLOR_GRAY2BGR)
                    elif pixels.ndim == 3 and pixels.shape[2] == 4:
                        pixels = cv.cvtColor(pixels, cv.COLOR_BGRA2BGR)
                    elif pixels.ndim != 3 or pixels.shape[2] != 3:
                        failures += 1
                        if failures >= 5 and not stop.is_set():
                            raise OSError("Kamera desteklenmeyen kare biçimi döndürdü.")
                        stop.wait(0.04)
                        continue
                failures = 0
                height, width = pixels.shape[:2]
                if (width, height) != current_size:
                    if not reported_fps or reported_fps <= 0:
                        reported_fps = cap.get(cv.CAP_PROP_FPS)
                    current_size = width, height
                    on_format(CameraFormat(current_size, reported_fps, backend=self.actual_backend))
                yield time_ns, pixels
        finally:
            if cap is not None:
                cap.release()
