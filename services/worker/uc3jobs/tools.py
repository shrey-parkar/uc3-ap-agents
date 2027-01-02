"""Calculation and date tools offered to the model (function calling) and used by validator code.

The model never does arithmetic in its head: it calls these. They are exact (Decimal) and safe (no eval:
the expression is parsed and only numbers, + - * / and brackets are allowed).
"""
from __future__ import annotations

import ast
import calendar
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from .ai import Tool

CENT = Decimal("0.01")


def money(value) -> Decimal:
    """Round to 2 decimals, half up (the UAE VAT rounding rule we use everywhere)."""
    return Decimal(str(value)).quantize(CENT, rounding=ROUND_HALF_UP)


def _eval(node) -> Decimal:
    if isinstance(node, ast.Expression):
        return _eval(node.body)
    if isinstance(node, ast.Constant) and isinstance(node.value, (int, float, str)):
        try:
            return Decimal(str(node.value))
        except InvalidOperation as exc:
            raise ValueError(f"not a number: {node.value!r}") from exc
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
        v = _eval(node.operand)
        return v if isinstance(node.op, ast.UAdd) else -v
    if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
        a, b = _eval(node.left), _eval(node.right)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if b == 0:
            raise ValueError("division by zero")
        return a / b
    raise ValueError("only numbers, + - * / and brackets are allowed")


def calc(expression: str) -> str:
    """Exact arithmetic, e.g. '1247.50 * 0.05' → '62.3750'."""
    expr = str(expression).replace(",", "").strip()
    if len(expr) > 400:
        raise ValueError("expression too long")
    tree = ast.parse(expr, mode="eval")
    result = _eval(tree)
    return format(result.normalize() if result == result.to_integral() else result, "f")


def calc_many(expressions: list) -> list:
    """Several exact calculations in one call (one model round trip instead of one per sum)."""
    if not isinstance(expressions, list) or not expressions:
        raise ValueError("give a list of expressions")
    if len(expressions) > 60:
        raise ValueError("at most 60 expressions per call")
    return [{"expression": str(e), "result": calc(e)} for e in expressions]


def round_money(amount: str) -> str:
    return format(money(amount), "f")


def _d(value: str) -> date:
    return date.fromisoformat(str(value)[:10])


def end_of_month(d: str) -> str:
    x = _d(d)
    return x.replace(day=calendar.monthrange(x.year, x.month)[1]).isoformat()


def add_days(d: str, days: int) -> str:
    return (_d(d) + timedelta(days=int(days))).isoformat()


def days_between(start: str, end: str) -> int:
    return (_d(end) - _d(start)).days


CALC_TOOLS = [
    Tool("calc", "Exact arithmetic on numbers with + - * / and brackets. Use it for EVERY calculation.",
         {"type": "object", "properties": {"expression": {"type": "string"}}, "required": ["expression"],
          "additionalProperties": False}, calc),
    Tool("calc_many", "Several exact calculations in ONE call, e.g. every line amount and the subtotal at once. "
                      "Returns each expression with its result. Prefer it to many single calc calls.",
         {"type": "object", "properties": {"expressions": {"type": "array", "items": {"type": "string"},
                                                           "minItems": 1, "maxItems": 60}},
          "required": ["expressions"], "additionalProperties": False}, calc_many),
    Tool("round_money", "Round an amount to 2 decimals, half up.",
         {"type": "object", "properties": {"amount": {"type": "string"}}, "required": ["amount"],
          "additionalProperties": False}, round_money),
]
DATE_TOOLS = [
    Tool("add_days", "Add a number of days to a date (YYYY-MM-DD).",
         {"type": "object", "properties": {"date": {"type": "string"}, "days": {"type": "integer"}},
          "required": ["date", "days"], "additionalProperties": False},
         lambda date, days: add_days(date, days)),
    Tool("end_of_month", "The last day of the month of a date (YYYY-MM-DD).",
         {"type": "object", "properties": {"date": {"type": "string"}}, "required": ["date"],
          "additionalProperties": False}, lambda date: end_of_month(date)),
    Tool("days_between", "Days from start to end (negative if end is earlier).",
         {"type": "object", "properties": {"start": {"type": "string"}, "end": {"type": "string"}},
          "required": ["start", "end"], "additionalProperties": False}, days_between),
]
