from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MODEL_PATH = ROOT / "assets" / "models" / "hand_landmarker.task"
BOARD_SIZE = (1280, 720)
TRACKING_GAP_NS = 250_000_000

Point = tuple[float, float]
