from collections import deque
from threading import Event, Lock, Thread
from time import perf_counter_ns

from .mailbox import LatestFrame, Observations
from .tracking import HandTrackingEngine, normalize_dominant_hand


class CameraPipeline:
    def __init__(
        self,
        camera,
        tracking_width,
        model_path,
        metrics,
        tracker_factory=HandTrackingEngine,
        dominant_hand="auto",
        mirror_handedness=False,
    ):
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
        self._dominant_hand = normalize_dominant_hand(dominant_hand)
        self._mirror_handedness = bool(mirror_handedness)
        self._pending_dominant_hand = None
        self._stroke_locked = False
        self._tracking_mode = "pinch"
        self._tracker = None
        self._tracked_frames = deque(maxlen=8)
        self._threads = (
            Thread(target=self._capture, name="GeoAir-Camera", daemon=True),
            Thread(target=self._track, name="GeoAir-Tracking", daemon=True),
        )

    def set_dominant_hand(self, dominant_hand, mirror_handedness=None):
        with self._lock:
            self._dominant_hand = normalize_dominant_hand(dominant_hand)
            if mirror_handedness is not None:
                self._mirror_handedness = bool(mirror_handedness)
            self._pending_dominant_hand = (self._dominant_hand, self._mirror_handedness)

    def set_stroke_lock(self, locked: bool):
        with self._lock:
            self._stroke_locked = bool(locked)

    def set_tracking_mode(self, mode: str):
        with self._lock:
            self._tracking_mode = "index" if str(mode).strip().lower() == "index" else "pinch"

    def start(self):
        for thread in self._threads:
            thread.start()

    @property
    def alive(self):
        return any(thread.is_alive() for thread in self._threads)

    def status(self):
        with self._lock:
            return self._actual, self._error

    def tracked_frame(self, time_ns=None):
        with self._lock:
            if not self._tracked_frames:
                return None
            if time_ns is None:
                return self._tracked_frames[-1]
            matched = None
            for candidate in reversed(self._tracked_frames):
                if candidate.time_ns == time_ns:
                    matched = candidate
                    break
            if matched is None:
                return None
            while len(self._tracked_frames) > 1 and self._tracked_frames[0].sequence < matched.sequence:
                self._tracked_frames.popleft()
            return matched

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
                with self._lock:
                    self._tracker = tracker
                    dom = self._dominant_hand
                    mirror = self._mirror_handedness
                    tracking_mode = self._tracking_mode
                    self._pending_dominant_hand = None
                if hasattr(tracker, "set_dominant_hand"):
                    tracker.set_dominant_hand(dom, mirror_handedness=mirror)
                if hasattr(tracker, "set_tracking_mode"):
                    tracker.set_tracking_mode(tracking_mode)
                try:
                    while not self.stop.is_set():
                        frame = self.frames.claim(sequence)
                        if frame is None or self.stop.is_set():
                            break
                        with self._lock:
                            pending = self._pending_dominant_hand
                            self._pending_dominant_hand = None
                            stroke_locked = self._stroke_locked
                            tracking_mode = self._tracking_mode
                        if pending is not None and hasattr(tracker, "set_dominant_hand"):
                            tracker.set_dominant_hand(pending[0], mirror_handedness=pending[1])
                        if hasattr(tracker, "set_tracking_mode"):
                            tracker.set_tracking_mode(tracking_mode)
                        if hasattr(tracker, "set_stroke_lock"):
                            tracker.set_stroke_lock(stroke_locked)
                        started = perf_counter_ns()
                        observation, model_ms = tracker.detect(frame.pixels, frame.time_ns, self.tracking_width)
                        finished = perf_counter_ns()
                        self.metrics.tracked(finished, model_ms, (finished - started) / 1e6,
                                             observation.detected, frame.sequence - sequence - 1)
                        with self._lock:
                            self._tracked_frames.append(frame)
                        self.output.publish(observation)
                        sequence = frame.sequence
                finally:
                    with self._lock:
                        self._tracker = None
        except Exception as error:
            self._fail("El takibi hatası", error)
