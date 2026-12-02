from dataclasses import dataclass

from ..config import BOARD_SIZE, Point


@dataclass(frozen=True)
class MathCoordinateSystem:
    """Isotropic mapping between logical board pixels and mathematical (x, y) coordinates."""

    board_size: tuple[int, int] = BOARD_SIZE
    x_range: tuple[float, float] = (-10.0, 10.0)

    def __post_init__(self):
        bw, bh = self.board_size
        x_min, x_max = self.x_range
        if bw <= 0 or bh <= 0:
            raise ValueError("Tahta boyutu pozitif olmalıdır.")
        if x_max <= x_min:
            raise ValueError("x aralığı geçersiz.")

    @property
    def pixels_per_unit(self) -> float:
        return self.board_size[0] / (self.x_range[1] - self.x_range[0])

    @property
    def origin(self) -> Point:
        ppu = self.pixels_per_unit
        ox = -self.x_range[0] * ppu
        oy = self.board_size[1] * 0.5
        return (ox, oy)

    @property
    def y_range(self) -> tuple[float, float]:
        half_y = (self.board_size[1] * 0.5) / self.pixels_per_unit
        return (-half_y, half_y)

    def math_to_board(self, x: float, y: float) -> Point:
        ox, oy = self.origin
        ppu = self.pixels_per_unit
        return (ox + x * ppu, oy - y * ppu)

    def board_to_math(self, px: float, py: float) -> tuple[float, float]:
        ox, oy = self.origin
        ppu = self.pixels_per_unit
        return ((px - ox) / ppu, (oy - py) / ppu)
