from dataclasses import dataclass
from typing import Literal

from .config import BOARD_SIZE, TRACKING_GAP_NS, Point
from .filtering import OneEuroFilter
from .geometry import Fit, pinch_ratio
from .observations import HandObservation

EventKind = Literal["begin", "point", "end"]


@dataclass(frozen=True)
class PenEvent:
    kind: EventKind
    time_ns: int
    point: Point | None = None
    ratio: float | None = None
    opening: bool = False


class GestureEngine:
    def __init__(self, sensitivity: float = 1.0, mirror: bool = True,
                 min_cutoff: float = 1.7, beta: float = 0.045):
        self.filter = OneEuroFilter(min_cutoff, beta)
        self.mirror = mirror
        self.sensitivity = sensitivity
        self.active = False
        self.reset()

    @property
    def thresholds(self):
        return 0.28 * self.sensitivity, 0.43 * self.sensitivity

    def reset(self, time_ns: int = 0) -> tuple[PenEvent, ...]:
        events = (PenEvent("end", time_ns),) if self.active else ()
        self.active = False
        self.armed = False
        self.close_since = self.open_since = self.last_time = None
        self.close_point = None
        self.cursor = None
        self.filter.reset()
        return events

    def update(self, observation: HandObservation) -> tuple[PenEvent, ...]:
        time_ns = observation.time_ns
        if self.last_time is not None and time_ns <= self.last_time:
            return ()
        events = ()
        if self.last_time is not None and time_ns - self.last_time > TRACKING_GAP_NS:
            events = self.reset(time_ns)
        width, height = observation.frame_size
        if width <= 0 or height <= 0:
            return events + self.reset(time_ns)
        ratio = pinch_ratio(observation.landmarks, width / height)
        if ratio is None:
            return events + self.reset(time_ns)

        self.last_time = time_ns
        index = observation.landmarks[8]
        fit = Fit.inside(observation.frame_size, BOARD_SIZE)
        index = tuple(max(0.0, min(1.0, coordinate)) for coordinate in index)
        self.cursor = self.filter.update(fit.project(index, self.mirror), time_ns)
        start, end = self.thresholds
        if not self.armed:
            self.armed = ratio >= end
            return events
        if self.active:
            if ratio >= end:
                if self.open_since is None:
                    self.open_since = time_ns
                elif time_ns - self.open_since >= 24_000_000:
                    self.active = False
                    self.open_since = None
                    return events + (PenEvent("end", time_ns, ratio=ratio, opening=True),)
                return events
            self.open_since = None
            return events + (PenEvent("point", time_ns, self.cursor, ratio),)
        if ratio > start:
            self.close_since = self.close_point = None
            return events
        if self.close_since is None:
            self.close_since = time_ns
            self.close_point = self.cursor
            return events
        if time_ns - self.close_since >= 24_000_000:
            self.active = True
            events += (PenEvent("begin", self.close_since, self.close_point, ratio),
                       PenEvent("point", time_ns, self.cursor, ratio))
            self.close_since = self.close_point = None
        return events
