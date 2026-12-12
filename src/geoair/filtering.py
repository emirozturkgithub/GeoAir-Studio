from math import hypot, pi

from .config import Point


class OneEuroFilter:
    def __init__(self, min_cutoff: float = 1.85, beta: float = 0.015,
                 derivative_cutoff: float = 1.0, deadband: float = 1.0):
        if min_cutoff <= 0 or derivative_cutoff <= 0 or beta < 0 or deadband < 0:
            raise ValueError("Filtre parametreleri geçersiz.")
        self.min_cutoff = min_cutoff
        self.beta = beta
        self.derivative_cutoff = derivative_cutoff
        self.deadband = deadband
        self.reset()

    def reset(self):
        self.time_ns = None
        self.raw = self.value = (0.0, 0.0)
        self.velocity = (0.0, 0.0)

    @staticmethod
    def _alpha(cutoff: float, dt: float) -> float:
        rate = 2 * pi * cutoff * dt
        return rate / (1 + rate)

    def update(self, point: Point, time_ns: int) -> Point:
        if self.time_ns is None:
            self.time_ns = time_ns
            self.raw = self.value = point
            return point
        dt = (time_ns - self.time_ns) * 1e-9
        if dt <= 0:
            return self.value
        dx = (point[0] - self.raw[0]) / dt
        dy = (point[1] - self.raw[1]) / dt
        alpha = self._alpha(self.derivative_cutoff, dt)
        vx = self.velocity[0] + alpha * (dx - self.velocity[0])
        vy = self.velocity[1] + alpha * (dy - self.velocity[1])
        ax = self._alpha(self.min_cutoff + self.beta * abs(vx), dt)
        ay = self._alpha(self.min_cutoff + self.beta * abs(vy), dt)
        if self.deadband > 0:
            dist = hypot(point[0] - self.value[0], point[1] - self.value[1])
            if 0.0 < dist < self.deadband:
                atten = dist / self.deadband
                ax *= atten
                ay *= atten
        self.value = (self.value[0] + ax * (point[0] - self.value[0]),
                      self.value[1] + ay * (point[1] - self.value[1]))
        self.velocity = vx, vy
        self.raw = point
        self.time_ns = time_ns
        return self.value

SMOOTHING_PRESETS: dict[str, tuple[str, float, float]] = {
    "balanced": ("Dengeli El Yazısı (Önerilen)", 1.20, 0.040),
    "smooth": ("Ultra Pürüzsüz Kaligrafi", 0.75, 0.025),
    "fast": ("Hızlı Tepki", 2.20, 0.050),
    "classic": ("Klasik GeoAir", 1.85, 0.015),
}
