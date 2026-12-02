from threading import Event, Lock, Thread
from time import perf_counter_ns

from .mailbox import LatestFrame, Observations
from .tracking import HandTrackingEngine


class CameraPipeline:
    def __init__(self, camera, tracking_width, model_path, metrics,
                 tracker_factory=HandTrackingEngine):
        self.frames = LatestFrame()
        self.output = Observations()
        self.camera = camera
        self.tracking_width = tracking_width
        self.model_path = model_path
        self.metrics = metrics
        self.tracker_factory = tracker_factory
        self.stop = Event()
        self._lock = Lock()
        self._error = self._actual = None
        self._threads = (
            Thread(target=self._capture, name="GeoAir-Camera", daemon=True),
            Thread(target=self._track, name="GeoAir-Tracking", daemon=True),
        )

    def start(self):
        for thread in self._threads:
            thread.start()

    @property
    def alive(self):
        return any(thread.is_alive() for thread in self._threads)

    def status(self):
        with self._lock:
            return self._actual, self._error

    def shutdown(self):
        self.stop.set()
        self.frames.close()

    def join(self, timeout=None):
        for thread in self._threads:
            if thread.ident is not None:
                thread.join(timeout)
        return not self.alive

    def _set_format(self, actual):
        with self._lock:
            self._actual = actual

    def _fail(self, context, error):
        with self._lock:
            if self._error is None and not self.stop.is_set():
                self._error = f"{context}: {error}"
        self.shutdown()

    def _capture(self):
        try:
            self.camera.run(self.stop, self.frames, self._set_format, self.metrics.captured)
        except Exception as error:
            self._fail("Kamera hatası", error)
        finally:
            self.frames.close()

    def _track(self):
        sequence = 0
        try:
            with self.tracker_factory(self.model_path) as tracker:
                while not self.stop.is_set():
                    frame = self.frames.claim(sequence)
                    if frame is None or self.stop.is_set():
                        break
                    started = perf_counter_ns()
                    observation, model_ms = tracker.detect(frame.pixels, frame.time_ns, self.tracking_width)
                    finished = perf_counter_ns()
                    self.metrics.tracked(finished, model_ms, (finished - started) / 1e6,
                                         observation.detected, frame.sequence - sequence - 1)
                    self.output.publish(observation)
                    sequence = frame.sequence
        except Exception as error:
            self._fail("El takibi hatası", error)
