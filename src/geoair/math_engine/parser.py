from dataclasses import dataclass
import math
import re

import sympy as sp
from sympy.parsing.sympy_parser import (
    convert_xor,
    implicit_multiplication_application,
    parse_expr,
    standard_transformations,
)


class EquationParseError(ValueError):
    """Raised when an equation string is invalid, unsupported, or unsafe."""


@dataclass(frozen=True)
class ParsedEquation:
    raw: str
    normalized: str
    expr: sp.Expr
    variable: sp.Symbol


_X = sp.Symbol("x", real=True)

_FORBIDDEN_PATTERNS = (
    "__",
    "import",
    "eval",
    "exec",
    "open",
    "lambda",
    "compile",
    "globals",
    "locals",
    "getattr",
    "setattr",
    "delattr",
    "breakpoint",
    "input",
    "os.",
    "sys.",
)

_SAFE_LOCALS: dict[str, object] = {
    "x": _X,
    "sin": sp.sin,
    "cos": sp.cos,
    "tan": sp.tan,
    "cot": sp.cot,
    "sec": sp.sec,
    "csc": sp.csc,
    "asin": sp.asin,
    "acos": sp.acos,
    "atan": sp.atan,
    "sinh": sp.sinh,
    "cosh": sp.cosh,
    "tanh": sp.tanh,
    "log": sp.log,
    "ln": sp.log,
    "log10": lambda v: sp.log(v, 10),
    "exp": sp.exp,
    "abs": sp.Abs,
    "Abs": sp.Abs,
    "sqrt": sp.sqrt,
    "pi": sp.pi,
    "e": sp.E,
    "E": sp.E,
}

_SAFE_GLOBALS: dict[str, object] = {
    "__builtins__": {},
    "Integer": sp.Integer,
    "Float": sp.Float,
    "Rational": sp.Rational,
    "Symbol": sp.Symbol,
    "Add": sp.Add,
    "Mul": sp.Mul,
    "Pow": sp.Pow,
}

_TRANSFORMATIONS = standard_transformations + (
    implicit_multiplication_application,
    convert_xor,
)

MAX_EQUATION_LENGTH = 200
MAX_CONSTANT_EXPONENT = 300.0
MAX_EXPR_NODES = 120
_INVALID_VALUES = (sp.zoo, sp.oo, -sp.oo, sp.nan)


def _read_braced(text: str, pos: int) -> tuple[str, int] | None:
    if pos >= len(text) or text[pos] != "{":
        return None
    depth = 0
    start = pos + 1
    for i in range(pos, len(text)):
        ch = text[i]
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start:i], i + 1
    return None


def _replace_frac(text: str) -> str:
    idx = 0
    while True:
        pos = text.find(r"\frac", idx)
        if pos < 0:
            break
        cur = pos + 5
        while cur < len(text) and text[cur].isspace():
            cur += 1
        num = _read_braced(text, cur)
        if num is None:
            idx = pos + 5
            continue
        cur = num[1]
        while cur < len(text) and text[cur].isspace():
            cur += 1
        den = _read_braced(text, cur)
        if den is None:
            idx = pos + 5
            continue
        replacement = f"(({num[0]})/({den[0]}))"
        text = text[:pos] + replacement + text[den[1]:]
        idx = pos + len(replacement)
    return text


def _replace_sqrt(text: str) -> str:
    idx = 0
    while True:
        pos = text.find(r"\sqrt", idx)
        if pos < 0:
            break
        cur = pos + 5
        while cur < len(text) and text[cur].isspace():
            cur += 1
        root_n = None
        if cur < len(text) and text[cur] == "[":
            end_b = text.find("]", cur + 1)
            if end_b > cur:
                root_n = text[cur + 1 : end_b].strip()
                cur = end_b + 1
                while cur < len(text) and text[cur].isspace():
                    cur += 1
        arg = _read_braced(text, cur)
        if arg is None:
            idx = pos + 5
            continue
        if root_n:
            replacement = f"(({arg[0]})**(1/({root_n})))"
        else:
            replacement = f"sqrt({arg[0]})"
        text = text[:pos] + replacement + text[arg[1]:]
        idx = pos + len(replacement)
    return text


def _replace_abs_bars(text: str) -> str:
    return re.sub(r"\|([^|]+)\|", r"Abs(\1)", text)


def _normalize_equation(raw: str) -> str:
    text = raw.strip()
    if not text:
        raise EquationParseError("Lütfen bir denklem girin.")
    if len(text) > MAX_EQUATION_LENGTH:
        raise EquationParseError(f"Denklem çok uzun (en fazla {MAX_EQUATION_LENGTH} karakter).")

    lowered = text.lower()
    for token in _FORBIDDEN_PATTERNS:
        if token in lowered:
            raise EquationParseError("Güvenlik nedeniyle bu ifade desteklenmiyor.")

    # Strip LaTeX delimiters & spacing commands
    text = text.replace("$", "")
    text = re.sub(r"\\(left|right|displaystyle|mathrm|text)\b", "", text)
    text = (
        text.replace("−", "-")
        .replace("–", "-")
        .replace("×", "*")
        .replace("·", "*")
        .replace("÷", "/")
        .replace("π", " pi ")
        .replace("²", "^2")
        .replace("³", "^3")
        .replace("⁴", "^4")
        .replace("⁵", "^5")
        .replace("⁶", "^6")
        .replace("⁷", "^7")
        .replace("⁸", "^8")
        .replace("⁹", "^9")
    )
    # Support GeoGebra-style √(x) and √x
    text = re.sub(r"√\s*\(", "sqrt(", text)
    text = re.sub(r"√\s*([A-Za-z0-9_.]+)", r"sqrt(\1)", text)

    if "=" in text:
        parts = text.split("=")
        if len(parts) != 2:
            raise EquationParseError("Denklemde yalnızca bir '=' olabilir.")
        lhs = re.sub(r"\s+", "", parts[0]).lower()
        if lhs != "y" and not re.fullmatch(r"[a-z]\(x\)", lhs):
            raise EquationParseError("Sol taraf 'y =' veya 'f(x) =' biçiminde olmalıdır.")
        text = parts[1].strip()
        if not text:
            raise EquationParseError("Eşittir işaretinin sağ tarafı boş olamaz.")

    text = _replace_frac(text)
    text = _replace_sqrt(text)
    for fn in ("sin", "cos", "tan", "cot", "sec", "csc", "asin", "acos", "atan", "sinh", "cosh", "tanh", "ln", "log", "exp", "abs"):
        text = text.replace(f"\\{fn}", fn)
    text = text.replace(r"\pi", " pi ")
    text = text.replace(r"\cdot", "*").replace(r"\times", "*").replace(r"\div", "/")
    text = _replace_abs_bars(text)
    text = text.replace("{", "(").replace("}", ")")
    # Support implicit parameter*x and parameter*fn notation (e.g. "ax^2 + b", "mx + c", "a sin(bx)")
    # without touching known function/constant names (sin, cos, exp, abs, sqrt, pi, ...).
    text = re.sub(r"(?<![A-Za-z_])([abckm])\s*x(?![A-Za-z0-9_])", r"\1*x", text)
    text = re.sub(
        r"(?<![A-Za-z_])([abckm])\s+(?=(?:sin|cos|tan|cot|sec|csc|asin|acos|atan|sinh|cosh|tanh|log10|log|ln|exp|abs|Abs|sqrt|pi)\b)",
        r"\1*",
        text,
    )
    text = re.sub(r"\s+", " ", text).strip()
    return text


def _validate_unevaluated_expr(expr: object) -> sp.Expr:
    if not isinstance(expr, sp.Expr):
        raise EquationParseError("Geçersiz matematiksel ifade.")
    node_count = 0
    for node in sp.postorder_traversal(expr):
        node_count += 1
        if node_count > MAX_EXPR_NODES:
            raise EquationParseError("İfade çok karmaşık.")
        if isinstance(node, sp.Pow):
            base, exp = node.args
            if not exp.free_symbols:
                try:
                    exp_c = complex(exp.evalf(15))
                except (OverflowError, ValueError, TypeError) as error:
                    raise EquationParseError("Üs değeri çok büyük veya geçersiz.") from error
                if not (math.isfinite(exp_c.real) and math.isfinite(exp_c.imag)) or abs(exp_c) > MAX_CONSTANT_EXPONENT:
                    raise EquationParseError("Üs değeri çok büyük; hesaplama sınırını aşıyor.")
                if not base.free_symbols:
                    try:
                        base_c = complex(base.evalf(15))
                    except (OverflowError, ValueError, TypeError) as error:
                        raise EquationParseError("Taban değeri çok büyük veya geçersiz.") from error
                    if not (math.isfinite(base_c.real) and math.isfinite(base_c.imag)):
                        raise EquationParseError("Üs işlemi sayısal sınırı aşıyor.")
                    mag = abs(base_c)
                    if mag > 1.0 and abs(exp_c) * math.log10(mag) > 308.0:
                        raise EquationParseError("Üs işlemi sayısal sınırı aşıyor.")
    return expr


def _validate_evaluated_expr(expr: object) -> sp.Expr:
    if not isinstance(expr, sp.Expr):
        raise EquationParseError("Geçersiz matematiksel ifade.")
    if expr.has(*_INVALID_VALUES):
        raise EquationParseError("İfade tanımsız veya sonsuz değer üretiyor.")
    return expr


def _parse_safe(normalized: str, local_dict: dict[str, object], *, evaluate: bool = True) -> sp.Expr:
    uneval = parse_expr(
        normalized,
        local_dict=local_dict,
        global_dict=_SAFE_GLOBALS,
        transformations=_TRANSFORMATIONS,
        evaluate=False,
    )
    _validate_unevaluated_expr(uneval)
    if not evaluate:
        return uneval
    expr = parse_expr(
        normalized,
        local_dict=local_dict,
        global_dict=_SAFE_GLOBALS,
        transformations=_TRANSFORMATIONS,
        evaluate=True,
    )
    return _validate_evaluated_expr(expr)


def parse_equation(raw: str) -> ParsedEquation:
    """Safely parse mathematical expressions / LaTeX strings into a SymPy expression over x."""
    normalized = _normalize_equation(raw)
    try:
        expr = _parse_safe(normalized, _SAFE_LOCALS, evaluate=True)
    except EquationParseError:
        raise
    except Exception as error:
        raise EquationParseError(f"Denklem ayrıştırılamadı: {error}") from error

    extra = expr.free_symbols - {_X}
    if extra:
        names = ", ".join(sorted(sym.name for sym in extra))
        raise EquationParseError(f"Yalnızca 'x' değişkeni destekleniyor (bilinmeyen: {names}).")

    return ParsedEquation(raw=raw.strip(), normalized=normalized, expr=expr, variable=_X)


_SUP_MAP = str.maketrans("0123456789-", "⁰¹²³⁴⁵⁶⁷⁸⁹⁻")


def format_pretty_math(raw: str) -> str:
    """Format a math expression string in clean GeoGebra-style Unicode notation."""
    txt = raw.strip()
    if not txt:
        return ""
    txt = txt.replace("**", "^")
    txt = re.sub(r"\^(-?[0-9]+)", lambda m: m.group(1).translate(_SUP_MAP), txt)
    txt = re.sub(r"\\?sqrt\s*\(", "√(", txt)
    txt = re.sub(r"\\?\bpi\b", "π", txt)
    txt = re.sub(r"\blog10\s*\(", "log₁₀(", txt)
    txt = txt.replace("*", "·")
    # Binary minus gets spaces; unary minus (start or after =, (, ^, +, -, ·, /) stays tight
    txt = re.sub(r"(?<=[0-9A-Za-z⁾⁰¹²³⁴⁵⁶⁷⁸⁹\)\|π])\s*-\s*", " − ", txt)
    txt = re.sub(r"-\s*", "−", txt)
    txt = re.sub(r"\s*\+\s*", " + ", txt)
    txt = re.sub(r"\s+", " ", txt).strip()
    return txt


PARAM_NAMES: tuple[str, ...] = ("a", "b", "c", "k", "m")
_PARAM_SYMBOLS: dict[str, sp.Symbol] = {name: sp.Symbol(name, real=True) for name in PARAM_NAMES}
_PARAM_LOCALS: dict[str, object] = {**_SAFE_LOCALS, **_PARAM_SYMBOLS}


def detect_parameters(raw: str) -> tuple[str, ...]:
    """Return sorted parameter names (subset of a, b, c, k, m) used in raw expression."""
    try:
        normalized = _normalize_equation(raw)
        expr = _parse_safe(normalized, _PARAM_LOCALS, evaluate=False)
    except Exception:
        return ()
    used = {sym.name for sym in expr.free_symbols if sym.name in _PARAM_SYMBOLS}
    return tuple(p for p in PARAM_NAMES if p in used)


def parse_parametric_equation(
    raw: str,
    param_values: dict[str, float] | None = None,
) -> tuple[ParsedEquation, tuple[str, ...]]:
    """Parse an equation optionally containing live slider parameters (a, b, c, k, m)."""
    normalized = _normalize_equation(raw)
    try:
        expr = _parse_safe(normalized, _PARAM_LOCALS, evaluate=True)
    except EquationParseError:
        raise
    except Exception as error:
        raise EquationParseError(f"Denklem ayrıştırılamadı: {error}") from error

    allowed = {_X, *_PARAM_SYMBOLS.values()}
    extra = expr.free_symbols - allowed
    if extra:
        names = ", ".join(sorted(sym.name for sym in extra))
        raise EquationParseError(f"Yalnızca 'x' ve parametreler (a, b, c, k, m) destekleniyor (bilinmeyen: {names}).")

    used_params = tuple(p for p in PARAM_NAMES if _PARAM_SYMBOLS[p] in expr.free_symbols)
    if used_params:
        vals = param_values or {}
        subs_map = {
            _PARAM_SYMBOLS[p]: sp.Float(vals.get(p, 1.0 if p in ("a", "k", "m") else 0.0))
            for p in used_params
        }
        try:
            expr = _validate_evaluated_expr(expr.subs(subs_map))
        except EquationParseError:
            raise
        except Exception as error:
            raise EquationParseError(f"Parametre değeri geçersiz: {error}") from error

    return ParsedEquation(raw=raw.strip(), normalized=normalized, expr=expr, variable=_X), used_params
