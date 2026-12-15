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
        prev_vx, prev_vy = self.velocity
        prev_speed = hypot(prev_vx, prev_vy)
        inst_speed = hypot(dx, dy)
        alpha = self._alpha(self.derivative_cutoff, dt)
        # Gently damp single-frame high-acceleration off-axis motion-blur spikes during fast
        # writing without adding lag to slow/fine handwriting or smooth curves.
        spike_damp = 1.0
        if prev_speed >= 260.0 and inst_speed >= 260.0:
            cos_dir = (dx * prev_vx + dy * prev_vy) / (inst_speed * prev_speed)
            perp_speed = abs(dx * prev_vy - dy * prev_vx) / prev_speed
            excess = 0.0
            if perp_speed > 550.0:
                excess = min(1.0, (perp_speed - 550.0) / 1100.0)
            if cos_dir < 0.0:
                excess = max(excess, min(1.0, -cos_dir))
            if excess > 0.0:
                spike_damp = 1.0 - 0.55 * excess
        vel_alpha = alpha * spike_damp
        vx = prev_vx + vel_alpha * (dx - prev_vx)
        vy = prev_vy + vel_alpha * (dy - prev_vy)
        # Use isotropic speed so X and Y experience equal phase lag on curved strokes.
        speed = hypot(vx, vy)
        ax = ay = self._alpha(self.min_cutoff + self.beta * speed, dt) * spike_damp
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

    def predict(
        self,
        time_ns: int,
        damping: float = 0.65,
        max_horizon_s: float = 0.10,
        max_displacement: float = 160.0,
    ) -> Point | None:
        """Predict a damped short-horizon cursor position for brief motion-blur dropouts."""
        if self.time_ns is None:
            return None
        dt = (time_ns - self.time_ns) * 1e-9
        if dt <= 0:
            return self.raw
        dt_eff = min(dt, max_horizon_s)
        dx = self.velocity[0] * dt_eff * damping
        dy = self.velocity[1] * dt_eff * damping
        disp = hypot(dx, dy)
        if disp > max_displacement > 0.0:
            scale = max_displacement / disp
            dx *= scale
            dy *= scale
        return (self.raw[0] + dx, self.raw[1] + dy)

SMOOTHING_PRESETS: dict[str, tuple[str, float, float]] = {
    "balanced": ("Dengeli El Yazısı (Önerilen)", 0.85, 0.030),
    "smooth": ("Ultra Pürüzsüz Kaligrafi", 0.75, 0.022),
    "fast": ("Hızlı Tepki", 2.20, 0.045),
    "classic": ("Klasik GeoAir", 1.85, 0.015),
}
