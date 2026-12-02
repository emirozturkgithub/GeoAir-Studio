from collections import deque
from dataclasses import dataclass
from threading import Condition, Lock


@dataclass(frozen=True)
class Frame:
    sequence: int
    time_ns: int
    pixels: object


class LatestFrame:
    """Single shared frame slot supporting one claim consumer and non-blocking peek readers."""

    def __init__(self):
        self._condition = Condition()
        self._frame: Frame | None = None
        self._closed = False
        self._claimed = 0
        self._overwritten = 0

    def publish(self, time_ns: int, pixels) -> Frame | None:
        with self._condition:
            if self._closed:
                return None
            previous = self._frame.sequence if self._frame else 0
            if previous > self._claimed:
                self._overwritten += 1
            self._frame = Frame(previous + 1, time_ns, pixels)
            self._condition.notify_all()
            return self._frame

    def claim(self, after: int) -> Frame | None:
        with self._condition:
            self._condition.wait_for(
                lambda: self._closed or (self._frame is not None and self._frame.sequence > after)
            )
            if self._frame and self._frame.sequence > after:
                self._claimed = self._frame.sequence
                return self._frame
            return None

    def peek(self) -> Frame | None:
        with self._condition:
            return self._frame

    @property
    def overwritten(self) -> int:
        with self._condition:
            return self._overwritten

    def close(self):
        with self._condition:
            self._closed = True
            self._condition.notify_all()


class Observations:
    """Bound outgoing gesture samples independently of the video frame slot."""

    def __init__(self, capacity: int = 8):
        self._items = deque(maxlen=capacity)
        self._dropped = 0
        self._lock = Lock()

    def publish(self, observation):
        with self._lock:
            if len(self._items) == self._items.maxlen:
                self._dropped += 1
            self._items.append(observation)

    def drain(self):
        with self._lock:
            items = tuple(self._items)
            dropped = self._dropped
            self._items.clear()
            self._dropped = 0
            return items, dropped
