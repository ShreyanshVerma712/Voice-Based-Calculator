"""Safe, eval-free mathematical validator using Python AST, Decimal, and SymPy.

Supports:
- Standard arithmetic (+, -, *, /, //, %, **) with Decimal precision for exactness
- SymPy symbolic fallback for roots, logs, trig, fractions, factorials, constants (pi, e)
- Safe natural-language parsing for common English & Hinglish queries (offline fallback)
- Independent cross-checking of Gemini's numerical results
"""

from __future__ import annotations

import ast
import math
import operator
import re
from dataclasses import dataclass
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, getcontext
from fractions import Fraction
from typing import Dict, Optional, Tuple

from utils.logger import get_logger

log = get_logger("calculator")

# High internal Decimal precision to avoid float artifacts like 0.1 + 0.2 = 0.30000000000000004
getcontext().prec = 28

_MAX_EXPONENT = Decimal("10000")
_MAX_EXPR_LENGTH = 200


@dataclass
class ValidationResult:
    valid: bool
    computed_value: Optional[Decimal] = None
    formatted_value: str = ""
    normalized_expression: str = ""
    matches_gemini: Optional[bool] = None
    note: str = ""


# Safe binary/unary operators for AST-based Decimal evaluation
_DEC_BINOPS = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
}
_DEC_UNARYOPS = {
    ast.UAdd: lambda x: +x,
    ast.USub: lambda x: -x,
}


def _safe_pow(base: Decimal, exp: Decimal) -> Decimal:
    if abs(exp) > _MAX_EXPONENT:
        raise ValueError("Exponent too large for safe local evaluation")
    # Guard against huge integer expansion like 9**9999
    if abs(base) > 1 and exp > 0 and float(exp) * math.log10(float(abs(base))) > 1000:
        raise ValueError("Power result exceeds safe magnitude")
    if exp == int(exp):
        return base ** int(exp)
    # Use float -> Decimal for fractional exponents when base is non-negative
    if base < 0:
        raise ValueError("Negative base with fractional exponent")
    return Decimal(str(float(base) ** float(exp)))


def _eval_ast_decimal(node: ast.AST) -> Decimal:
    if isinstance(node, ast.Expression):
        return _eval_ast_decimal(node.body)

    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
        return Decimal(str(node.value))

    if isinstance(node, ast.UnaryOp) and type(node.op) in _DEC_UNARYOPS:
        return _DEC_UNARYOPS[type(node.op)](_eval_ast_decimal(node.operand))

    if isinstance(node, ast.BinOp):
        left = _eval_ast_decimal(node.left)
        right = _eval_ast_decimal(node.right)
        if isinstance(node.op, ast.Pow):
            return _safe_pow(left, right)
        op_fn = _DEC_BINOPS.get(type(node.op))
        if op_fn is None:
            raise ValueError(f"Unsupported operator: {type(node.op).__name__}")
        if isinstance(node.op, (ast.Div, ast.FloorDiv, ast.Mod)) and right == 0:
            raise ZeroDivisionError("Division by zero")
        return op_fn(left, right)

    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        fn_name = node.func.id.lower()
        args = [_eval_ast_decimal(a) for a in node.args]
        if fn_name == "sqrt" and len(args) == 1:
            if args[0] < 0:
                raise ValueError("Square root of negative number")
            return args[0].sqrt()
        if fn_name == "abs" and len(args) == 1:
            return abs(args[0])
        if fn_name == "round" and len(args) in (1, 2):
            places = int(args[1]) if len(args) == 2 else 0
            quant = Decimal("1").scaleb(-places)
            return args[0].quantize(quant, rounding=ROUND_HALF_UP)
        if fn_name == "cbrt" and len(args) == 1:
            v = float(args[0])
            res = math.copysign(abs(v) ** (1.0 / 3.0), v)
            return Decimal(str(res))
        if fn_name == "factorial" and len(args) == 1:
            n = int(args[0])
            if args[0] != n or n < 0 or n > 500:
                raise ValueError("Factorial argument out of safe bounds")
            return Decimal(math.factorial(n))
        raise ValueError(f"Unsupported function: {fn_name}")

    if isinstance(node, ast.Name):
        name = node.id.lower()
        if name == "pi":
            return Decimal(str(math.pi))
        if name == "e":
            return Decimal(str(math.e))
        raise ValueError(f"Unsupported symbol: {name}")

    raise ValueError(f"Unsupported AST node: {type(node).__name__}")


def normalize_expression(expr: str) -> str:
    """Clean a math expression string into safe Python-style AST syntax."""
    s = (expr or "").strip()
    if not s:
        return ""
    # Handle square root shorthand like "√144" -> "sqrt(144)"
    s = re.sub(r"√\s*(\d+(?:\.\d+)?)", r"sqrt(\1)", s)

    # Replace unicode math operators
    replacements = {
        "×": "*",
        "✕": "*",
        "÷": "/",
        "−": "-",
        "–": "-",
        "—": "-",
        "^": "**",
        "√": "sqrt",
        "π": "pi",
        ",": "",
    }
    for old, new in replacements.items():
        s = s.replace(old, new)

    # Convert inline percentages like "25% of 800" or "25%"
    s = re.sub(
        r"(\d+(?:\.\d+)?)\s*%\s*(?:of|ka|ke|ki)\s*",
        r"(\1/100)*",
        s,
        flags=re.IGNORECASE,
    )
    s = re.sub(r"(\d+(?:\.\d+)?)\s*%", r"(\1/100)", s)

    # Implicit multiplication: 2(3) -> 2*(3), (2)(3) -> (2)*(3), 2sqrt(9) -> 2*sqrt(9)
    s = re.sub(r"(\d)\s*\(", r"\1*(", s)
    s = re.sub(r"\)\s*\(", r")*(", s)
    s = re.sub(r"(\d)\s*(sqrt|cbrt|sin|cos|tan|log|ln|pi)\b", r"\1*\2", s, flags=re.IGNORECASE)

    # Strip trailing equals/question mark
    s = s.rstrip("=? ").strip()
    return s


def _eval_with_sympy(expr: str) -> Optional[Decimal]:
    """Use SymPy with a strict whitelist of safe symbols/functions (never arbitrary code)."""
    try:
        import sympy as sp  # type: ignore
        from sympy.parsing.sympy_parser import parse_expr, standard_transformations, implicit_multiplication_application

        safe_locals = {
            "sqrt": sp.sqrt,
            "cbrt": sp.cbrt,
            "abs": sp.Abs,
            "sin": sp.sin,
            "cos": sp.cos,
            "tan": sp.tan,
            "asin": sp.asin,
            "acos": sp.acos,
            "atan": sp.atan,
            "log": sp.log,
            "ln": sp.log,
            "log10": lambda x: sp.log(x, 10),
            "exp": sp.exp,
            "pi": sp.pi,
            "e": sp.E,
            "factorial": sp.factorial,
            "Rational": sp.Rational,
        }
        safe_globals = {
            "__builtins__": {},
            "Integer": sp.Integer,
            "Float": sp.Float,
            "Rational": sp.Rational,
            "Symbol": sp.Symbol,
        }
        # Only allow safe characters
        if not re.fullmatch(r"[0-9a-zA-Z_+\-*/().\s]+", expr):
            return None
        parsed = parse_expr(
            expr,
            local_dict=safe_locals,
            global_dict=safe_globals,
            transformations=standard_transformations + (implicit_multiplication_application,),
            evaluate=True,
        )
        # Disallow free symbolic variables or complex results
        if parsed.free_symbols:
            return None
        num = sp.N(parsed, 28)
        if not num.is_real or not num.is_finite:
            return None
        return Decimal(str(num))
    except Exception as exc:
        log.debug("SymPy evaluation skipped for '%s': %s", expr, exc)
        return None


def safe_evaluate(expression: str) -> Optional[Decimal]:
    """Safely evaluate a math expression using AST Decimal or whitelisted SymPy."""
    norm = normalize_expression(expression)
    if not norm or len(norm) > _MAX_EXPR_LENGTH:
        return None

    # Disallow unsafe characters / dunder tricks outright
    if "__" in norm or not re.fullmatch(r"[0-9a-zA-Z_+\-*/().\s]+", norm):
        return None

    # 1. Try strict AST + Decimal first (fastest, exact base-10 arithmetic)
    try:
        tree = ast.parse(norm, mode="eval")
        val = _eval_ast_decimal(tree)
        if val.is_finite():
            return val
    except ZeroDivisionError:
        raise
    except Exception:
        pass

    # 2. Fallback to whitelisted SymPy for trig/log/symbolic fractions
    return _eval_with_sympy(norm)


def parse_decimal_string(text: str) -> Optional[Decimal]:
    """Parse a numeric string (possibly with commas, spaces, or simple fraction a/b)."""
    if text is None:
        return None
    s = str(text).strip().replace(",", "").replace(" ", "")
    if not s:
        return None
    # Match simple fraction like "3/4"
    frac_match = re.fullmatch(r"(-?\d+)/(\d+)", s)
    if frac_match:
        try:
            f = Fraction(int(frac_match.group(1)), int(frac_match.group(2)))
            return Decimal(f.numerator) / Decimal(f.denominator)
        except Exception:
            return None
    # Extract leading number if trailing unit text is absent
    clean = re.sub(r"[^0-9.\-eE+]", "", s)
    if not clean or clean in ("-", ".", "+"):
        return None
    try:
        d = Decimal(clean)
        return d if d.is_finite() else None
    except InvalidOperation:
        return None


def format_decimal(value: Decimal, max_decimals: int = 6) -> str:
    """Format a Decimal nicely with commas and no unnecessary trailing zeros."""
    if not value.is_finite():
        return str(value)
    if value == 0:
        return "0"

    abs_val = abs(value)
    # Very large or very tiny numbers use clean scientific notation
    if abs_val >= Decimal("1e15") or abs_val < Decimal("1e-6"):
        return f"{value:.6g}"

    # Check if essentially an integer
    if abs(value - value.to_integral_value(rounding=ROUND_HALF_UP)) < Decimal("1e-12"):
        return f"{int(value.to_integral_value(rounding=ROUND_HALF_UP)):,}"

    quant = Decimal("1").scaleb(-max_decimals)
    rounded = value.quantize(quant, rounding=ROUND_HALF_UP).normalize()
    sign = "-" if rounded < 0 else ""
    text = format(abs(rounded), "f")
    if "." in text:
        int_part, dec_part = text.split(".", 1)
        dec_part = dec_part.rstrip("0")
        int_fmt = f"{int(int_part):,}"
        return f"{sign}{int_fmt}.{dec_part}" if dec_part else f"{sign}{int_fmt}"
    return f"{sign}{int(text):,}"


def values_match(a: Decimal, b: Decimal) -> bool:
    """Check numeric agreement allowing small rounding differences."""
    diff = abs(a - b)
    scale = max(Decimal("1"), abs(a), abs(b))
    # Relative tolerance 1e-5 or absolute 1e-4 covers Gemini rounding to 2-4 decimal places
    return diff <= Decimal("1e-4") or (diff / scale) <= Decimal("1e-5")


def validate_gemini_calculation(expression: str, gemini_answer: str) -> ValidationResult:
    """Independently verify Gemini's answer using Decimal / SymPy without eval()."""
    norm = normalize_expression(expression)
    if not norm:
        return ValidationResult(valid=False, note="No verifiable expression provided.")

    try:
        computed = safe_evaluate(norm)
    except ZeroDivisionError:
        return ValidationResult(
            valid=False,
            normalized_expression=norm,
            matches_gemini=None,
            note="Division by zero detected.",
        )

    if computed is None:
        return ValidationResult(
            valid=False,
            normalized_expression=norm,
            note="Expression could not be validated locally.",
        )

    formatted = format_decimal(computed)
    gemini_dec = parse_decimal_string(gemini_answer)
    if gemini_dec is None:
        return ValidationResult(
            valid=True,
            computed_value=computed,
            formatted_value=formatted,
            normalized_expression=norm,
            matches_gemini=None,
            note="Verified locally (Gemini answer was non-numeric).",
        )

    matched = values_match(computed, gemini_dec)
    return ValidationResult(
        valid=True,
        computed_value=computed,
        formatted_value=formatted,
        normalized_expression=norm,
        matches_gemini=matched,
        note="Verified by Decimal/SymPy." if matched else f"Adjusted from {gemini_answer} to exact {formatted}.",
    )


# --- Natural-language English & Hinglish offline fallback parser ---

_NL_WORD_OPS: Tuple[Tuple[str, str], ...] = [
    (r"\bmultiplied\s+by\b", "*"),
    (r"\bmultiply\s+by\b", "*"),
    (r"\btimes\b", "*"),
    (r"\binto\b", "*"),
    (r"\bguna\b", "*"),
    (r"\bdivided\s+by\b", "/"),
    (r"\bdivide\s+by\b", "/"),
    (r"\bover\b", "/"),
    (r"\bbhag\b", "/"),
    (r"\bbata\b", "/"),
    (r"\bplus\b", "+"),
    (r"\bjod\b", "+"),
    (r"\bminus\b", "-"),
    (r"\bghata\b", "-"),
    (r"\braised\s+to\s+the\s+power\s+(?:of\s+)?", "**"),
    (r"\braised\s+to\s+", "**"),
    (r"\bto\s+the\s+power\s+(?:of\s+)?", "**"),
    (r"\bpower\s+(?:of\s+)?", "**"),
    (r"\bpratishat\b", "%"),
    (r"\bpercent(?:age)?\b", "%"),
    (r"\bx\b", "*"),
]

_FILLER_PATTERNS = [
    r"\bwhat\s+is\s+(?:the\s+)?",
    r"\bcalculate\s+(?:the\s+)?",
    r"\bcompute\s+(?:the\s+)?",
    r"\bfind\s+(?:the\s+)?",
    r"\btell\s+me\s+(?:the\s+)?",
    r"\bplease\b",
    r"\bkitna\s+hota\s+hai\b",
    r"\bkitna\s+hua\b",
    r"\bkitna\s+hai\b",
    r"\bbatao\b",
    r"\bnikaalo\b",
    r"\bnikalo\b",
    r"\bkaro\b",
    r"\bhota\s+hai\b",
    r"\bequals?\b",
]


def try_local_nl_calculate(query: str) -> Optional[Tuple[str, Decimal, str]]:
    """Best-effort safe offline parser for simple English & Hinglish math phrases.

    Returns (expression, Decimal result, formatted_result) or None.
    """
    text = (query or "").strip().lower()
    if not text:
        return None
    text = text.replace(",", "")

    # Strip question/filler phrases
    for pat in _FILLER_PATTERNS:
        text = re.sub(pat, " ", text, flags=re.IGNORECASE)
    text = re.sub(r"[?!]", " ", text).strip()

    # Pattern: "800 ka 25 percent" (Hinglish reversed percentage)
    m_hinglish_pct = re.fullmatch(
        r"(\d+(?:\.\d+)?)\s+(?:ka|ke|ki)\s+(\d+(?:\.\d+)?)\s*(?:%|percent|pratishat)",
        text,
    )
    if m_hinglish_pct:
        base, pct = m_hinglish_pct.group(1), m_hinglish_pct.group(2)
        expr = f"({pct}/100)*{base}"
        val = safe_evaluate(expr)
        if val is not None:
            return expr, val, format_decimal(val)

    # Pattern: "add 450, 250 and 300" (already stripped commas, spaces between nums)
    m_add_list = re.fullmatch(r"add\s+([\d.\s]+(?:and\s+[\d.]+))", text)
    if m_add_list:
        nums = re.findall(r"\d+(?:\.\d+)?", m_add_list.group(1))
        if len(nums) >= 2:
            expr = " + ".join(nums)
            val = safe_evaluate(expr)
            if val is not None:
                return expr, val, format_decimal(val)

    # Pattern: "square root of 144" / "144 ka vargmul"
    m_sqrt = re.search(r"(?:square\s+root\s+of|vargmul\s+of|root\s+of|sqrt\s+of?)\s+(\d+(?:\.\d+)?)", text)
    if m_sqrt:
        expr = f"sqrt({m_sqrt.group(1)})"
        val = safe_evaluate(expr)
        if val is not None:
            return expr, val, format_decimal(val)
    m_sqrt_hi = re.fullmatch(r"(\d+(?:\.\d+)?)\s+(?:ka|ki)\s+(?:vargmul|square\s+root)", text)
    if m_sqrt_hi:
        expr = f"sqrt({m_sqrt_hi.group(1)})"
        val = safe_evaluate(expr)
        if val is not None:
            return expr, val, format_decimal(val)

    # Pattern: "cube root of 27"
    m_cbrt = re.fullmatch(r"cube\s+root\s+of\s+(\d+(?:\.\d+)?)", text)
    if m_cbrt:
        expr = f"cbrt({m_cbrt.group(1)})"
        val = safe_evaluate(expr)
        if val is not None:
            return expr, val, format_decimal(val)

    # Pattern: "square of 12" / "cube of 5"
    m_sq = re.fullmatch(r"square\s+of\s+(\d+(?:\.\d+)?)", text)
    if m_sq:
        expr = f"({m_sq.group(1)})**2"
        val = safe_evaluate(expr)
        if val is not None:
            return expr, val, format_decimal(val)
    m_cu = re.fullmatch(r"cube\s+of\s+(\d+(?:\.\d+)?)", text)
    if m_cu:
        expr = f"({m_cu.group(1)})**3"
        val = safe_evaluate(expr)
        if val is not None:
            return expr, val, format_decimal(val)

    # Generic keyword substitution
    candidate = text
    for pat, repl in _NL_WORD_OPS:
        candidate = re.sub(pat, f" {repl} ", candidate, flags=re.IGNORECASE)
    candidate = re.sub(r"\s+", " ", candidate).strip()
    norm = normalize_expression(candidate)
    if not norm or not re.fullmatch(r"[0-9+\-*/().\s]+", norm):
        return None
    try:
        val = safe_evaluate(norm)
    except ZeroDivisionError:
        return None
    if val is None:
        return None
    return norm, val, format_decimal(val)
