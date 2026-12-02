from dataclasses import dataclass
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
}

_TRANSFORMATIONS = standard_transformations + (
    implicit_multiplication_application,
    convert_xor,
)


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
    )

    if "=" in text:
        parts = text.split("=")
        if len(parts) != 2:
            raise EquationParseError("Denklemde yalnızca bir '=' olabilir.")
        lhs = re.sub(r"\s+", "", parts[0]).lower()
        if lhs not in ("y", "f(x)", "g(x)", "h(x)"):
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
    text = re.sub(r"\s+", " ", text).strip()
    return text


def parse_equation(raw: str) -> ParsedEquation:
    """Safely parse mathematical expressions / LaTeX strings into a SymPy expression over x."""
    normalized = _normalize_equation(raw)
    try:
        expr = parse_expr(
            normalized,
            local_dict=_SAFE_LOCALS,
            global_dict=_SAFE_GLOBALS,
            transformations=_TRANSFORMATIONS,
            evaluate=True,
        )
    except Exception as error:
        raise EquationParseError(f"Denklem ayrıştırılamadı: {error}") from error

    if not isinstance(expr, sp.Basic):
        raise EquationParseError("Geçersiz matematiksel ifade.")

    extra = expr.free_symbols - {_X}
    if extra:
        names = ", ".join(sorted(sym.name for sym in extra))
        raise EquationParseError(f"Yalnızca 'x' değişkeni destekleniyor (bilinmeyen: {names}).")

    return ParsedEquation(raw=raw.strip(), normalized=normalized, expr=expr, variable=_X)
