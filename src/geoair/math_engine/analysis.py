"""Key-point analysis (roots, y-intercept, local extrema) & parametric evaluation for GeoAir math graphs."""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Callable

import numpy as np
import sympy as sp

from .coords import MathCoordinateSystem
from .parser import ParsedEquation


@dataclass(frozen=True)
class KeyPoint:
    kind: str  # "root" | "y_intercept" | "extrema"
    x: float
    y: float
    label: str


def _fmt_num(val: float) -> str:
    if abs(val) < 1e-4:
        return "0"
    rounded = round(val, 2)
    if abs(rounded - round(rounded)) < 1e-3:
        return str(int(round(rounded)))
    return f"{rounded:.2f}".rstrip("0").rstrip(".")


def _make_scalar_fn(expr: sp.Expr, var: sp.Symbol) -> Callable[[float], float | None]:
    try:
        fn = sp.lambdify(var, expr, modules=["numpy"])
    except Exception:
        return lambda _v: None

    def _eval(x_val: float) -> float | None:
        try:
            res = fn(float(x_val))
            if isinstance(res, complex):
                if abs(res.imag) > 1e-6:
                    return None
                res = res.real
            val = float(res)
            if not math.isfinite(val):
                return None
            return val
        except Exception:
            return None

    return _eval


def _bisect_zero(fn: Callable[[float], float | None], a: float, b: float, fa: float, fb: float, steps: int = 28) -> float | None:
    lo, hi = a, b
    flo, fhi = fa, fb
    for _ in range(steps):
        mid = 0.5 * (lo + hi)
        fmid = fn(mid)
        if fmid is None:
            return None
        if abs(fmid) < 1e-7:
            return mid
        if (flo > 0 and fmid > 0) or (flo < 0 and fmid < 0):
            lo, flo = mid, fmid
        else:
            hi, fhi = mid, fmid
    return 0.5 * (lo + hi)


def _find_zeros_in_range(
    fn: Callable[[float], float | None],
    x_min: float,
    x_max: float,
    samples: int = 600,
    max_hits: int = 6,
) -> list[float]:
    xs = np.linspace(x_min, x_max, samples)
    vals: list[float | None] = [fn(float(x)) for x in xs]
    hits: list[float] = []

    def _add(xv: float):
        if any(abs(xv - prev) < 0.08 for prev in hits):
            return
        hits.append(xv)

    for i in range(len(xs) - 1):
        if len(hits) >= max_hits:
            break
        v0, v1 = vals[i], vals[i + 1]
        if v0 is None:
            continue
        if abs(v0) < 1e-4:
            _add(float(xs[i]))
            continue
        if v1 is None:
            continue
        # Reject jump discontinuities / vertical asymptotes
        if abs(v1 - v0) > 40.0:
            continue
        if (v0 < 0.0 < v1) or (v1 < 0.0 < v0):
            root = _bisect_zero(fn, float(xs[i]), float(xs[i + 1]), v0, v1)
            if root is not None:
                check = fn(root)
                if check is not None and abs(check) < 0.25:
                    _add(root)
    return hits


def analyze_function_key_points(
    parsed: ParsedEquation,
    coords: MathCoordinateSystem,
) -> list[KeyPoint]:
    """Compute visible roots (K), y-intercept (Y), and local extrema/vertex (T) within coords."""
    x_min, x_max = coords.x_range
    y_min, y_max = coords.y_range
    # Keep markers comfortably inside visible canvas
    pad_x = (x_max - x_min) * 0.03
    pad_y = (y_max - y_min) * 0.05
    vx_min, vx_max = x_min + pad_x, x_max - pad_x
    vy_min, vy_max = y_min + pad_y, y_max - pad_y

    f_eval = _make_scalar_fn(parsed.expr, parsed.variable)
    points: list[KeyPoint] = []

    def _near_existing(px: float, py: float) -> bool:
        return any(math.hypot(px - p.x, py - p.y) < 0.14 for p in points)

    # 1. Local extrema / vertex via f'(x) = 0
    try:
        deriv = sp.diff(parsed.expr, parsed.variable)
        if deriv != 0:
            df_eval = _make_scalar_fn(deriv, parsed.variable)
            for ex in _find_zeros_in_range(df_eval, vx_min, vx_max, samples=500, max_hits=4):
                ey = f_eval(ex)
                if ey is not None and vy_min <= ey <= vy_max and not _near_existing(ex, ey):
                    points.append(KeyPoint("extrema", ex, ey, f"T({_fmt_num(ex)}, {_fmt_num(ey)})"))
    except Exception:
        pass

    # 2. Y-intercept (x = 0)
    if vx_min <= 0.0 <= vx_max:
        y0 = f_eval(0.0)
        if y0 is not None and vy_min <= y0 <= vy_max and not _near_existing(0.0, y0):
            points.append(KeyPoint("y_intercept", 0.0, y0, f"Y(0, {_fmt_num(y0)})"))

    # 3. X-axis roots (f(x) = 0)
    if vy_min <= 0.0 <= vy_max:
        for rx in _find_zeros_in_range(f_eval, vx_min, vx_max, samples=600, max_hits=6):
            if not _near_existing(rx, 0.0):
                points.append(KeyPoint("root", rx, 0.0, f"K({_fmt_num(rx)}, 0)"))

    return points
