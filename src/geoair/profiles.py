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

PROFILE_ORDER: tuple[str, ...] = ("Lite", "Balanced", "Studio")
DEFAULT_PROFILE: str = "Balanced"

PROFILE_LABELS: dict[str, str] = {
    "Lite": "Hızlı · 480p (Düşük CPU)",
    "Balanced": "Dengeli · 720p (Önerilen)",
    "Studio": "Yüksek · 1080p",
}

CAMERA_SIZES = ((640, 480), (1280, 720), (1920, 1080))
