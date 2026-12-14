from dataclasses import dataclass

from .config import Point

Point3D = tuple[float, float, float]


@dataclass(frozen=True)
class HandObservation:
    time_ns: int
    frame_size: tuple[int, int]
    landmarks: tuple[Point, ...] = ()
    depths: tuple[float, ...] = ()
    secondary_landmarks: tuple[Point, ...] = ()
    world_landmarks: tuple[Point3D, ...] = ()
    handedness: str = ""

    @property
    def detected(self) -> bool:
        return len(self.landmarks) == 21

    @property
    def two_hands_detected(self) -> bool:
        return len(self.landmarks) == 21 and len(self.secondary_landmarks) == 21
