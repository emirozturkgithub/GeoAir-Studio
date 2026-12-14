import numpy as np
import sympy as sp

from ..config import Point
from .coords import MathCoordinateSystem
from .parser import ParsedEquation


def sample_equation(
    parsed: ParsedEquation,
    coords: MathCoordinateSystem,
    num_points: int = 1280,
) -> list[list[Point]]:
    """Sample a SymPy equation vectorized across x_range and split vertical asymptotes."""
    if num_points < 2:
        return []
    if not isinstance(parsed.expr, sp.Expr) or parsed.expr.has(sp.zoo, sp.oo, -sp.oo, sp.nan):
        return []

    bw, bh = coords.board_size
    x_min, x_max = coords.x_range
    xs = np.linspace(x_min, x_max, num_points, dtype=np.float64)

    try:
        fn = sp.lambdify(parsed.variable, parsed.expr, modules=["numpy"])
        with np.errstate(all="ignore"):
            raw_ys = fn(xs)

        if np.ndim(raw_ys) == 0:
            ys = np.full(xs.shape, complex(raw_ys), dtype=np.complex128)
        else:
            ys = np.asarray(raw_ys)
            if ys.shape != xs.shape:
                ys = np.broadcast_to(ys, xs.shape)

        if np.iscomplexobj(ys):
            real_mask = np.isfinite(ys.real) & np.isfinite(ys.imag) & (np.abs(ys.imag) < 1e-8)
            y_vals = np.where(real_mask, ys.real.astype(np.float64), np.nan)
        else:
            y_vals = ys.astype(np.float64, copy=False)
    except (KeyError, OverflowError, ValueError, TypeError, ZeroDivisionError, NameError, SyntaxError, MemoryError):
        return []

    ox, oy = coords.origin
    ppu = coords.pixels_per_unit
    pxs = ox + xs * ppu
    pys = oy - y_vals * ppu

    # Allow slight margin outside visible top/bottom so curves leave cleanly,
    # then split across asymptotes or NaN/Inf gaps.
    y_margin = bh * 1.25
    y_jump_limit = max(140.0, bh * 0.42)
    valid = np.isfinite(pys) & (pys >= -y_margin) & (pys <= bh + y_margin)

    branches: list[list[Point]] = []
    current: list[Point] = []
    prev_py: float | None = None
    prev_dy: float | None = None

    for i in range(num_points):
        if not valid[i]:
            if len(current) >= 2:
                branches.append(current)
            current = []
            prev_py = None
            prev_dy = None
            continue

        px = float(pxs[i])
        py = float(pys[i])
        if prev_py is not None:
            dy = py - prev_py
            jump = abs(dy)
            # Detect asymptote jumps (e.g. 1/x, tan(x)) where value leaps across canvas
            opposite_side = (prev_py < 0.35 * bh and py > 0.65 * bh) or (prev_py > 0.65 * bh and py < 0.35 * bh)
            slope_flip = prev_dy is not None and (dy * prev_dy < 0) and jump > bh * 0.25
            if jump > y_jump_limit or (opposite_side and jump > bh * 0.28) or slope_flip:
                if len(current) >= 2:
                    branches.append(current)
                current = [(px, py)]
                prev_py = py
                prev_dy = None
                continue
            prev_dy = dy

        current.append((px, py))
        prev_py = py

    if len(current) >= 2:
        branches.append(current)
    return branches
