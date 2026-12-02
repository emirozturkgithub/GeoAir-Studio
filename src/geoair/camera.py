import sys
from dataclasses import dataclass
from time import perf_counter_ns
from threading import Event

from .mailbox import LatestFrame


@dataclass(frozen=True)
class Camera:
    index: int
    backend: str

    @property
    def label(self):
        return f"Kamera {self.index} · {self.backend}"


@dataclass(frozen=True)
class CameraFormat:
    size: tuple[int, int]
    fps: float


def backends():
    return ("DSHOW", "MSMF") if sys.platform == "win32" else ("AUTO",)


def backend_id(cv, backend: str):
    return {"DSHOW": cv.CAP_DSHOW, "MSMF": cv.CAP_MSMF, "AUTO": cv.CAP_ANY}[backend]


def list_cameras(cancel: Event, max_indices: int = 5) -> list[Camera]:
    import cv2 as cv

    found = []
    for index in range(max_indices):
        for backend in backends():
            if cancel.is_set():
                return found
            cap = cv.VideoCapture(index, backend_id(cv, backend))
            try:
                if cap.isOpened():
                    found.append(Camera(index, backend))
            finally:
                cap.release()
    return found


class CameraEngine:
    def __init__(self, device: Camera, requested: CameraFormat):
        self.device = device
        self.requested = requested

    def run(self, stop: Event, frames: LatestFrame, on_format, on_frame):
        from contextlib import closing

        with closing(self.capture(stop, on_format)) as capture:
            for time_ns, pixels in capture:
                if frames.publish(time_ns, pixels) is not None:
                    on_frame(time_ns)

    def capture(self, stop: Event, on_format):
        import cv2 as cv

        cap = cv.VideoCapture(self.device.index, backend_id(cv, self.device.backend))
        try:
            if stop.is_set():
                return
            if not cap.isOpened():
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
                    on_format(CameraFormat(current_size, reported_fps))
                yield time_ns, pixels
        finally:
            cap.release()
