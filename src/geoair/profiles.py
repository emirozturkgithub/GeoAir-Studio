from dataclasses import dataclass


@dataclass(frozen=True)
class Profile:
    name: str
    camera_size: tuple[int, int]
    tracking_width: int
    camera_fps: int
    display_fps: int


PROFILES = {
    "Lite": Profile("Lite", (640, 480), 320, 30, 30),
    "Balanced": Profile("Balanced", (1280, 720), 480, 30, 45),
    "Studio": Profile("Studio", (1920, 1080), 640, 60, 60),
}

CAMERA_SIZES = ((640, 480), (1280, 720), (1920, 1080))
