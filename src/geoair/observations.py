from dataclasses import dataclass

from .config import Point


@dataclass(frozen=True)
class HandObservation:
    time_ns: int
    frame_size: tuple[int, int]
    landmarks: tuple[Point, ...] = ()
    depths: tuple[float, ...] = ()

    @property
    def detected(self) -> bool:
        return len(self.landmarks) == 21
