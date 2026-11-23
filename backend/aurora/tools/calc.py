"""Safe calculator: AST whitelist, no names/attributes/calls beyond a fixed math table, bounded work."""

from __future__ import annotations

import ast
import math
import operator
from collections.abc import Callable
from typing import Any

MAX_EXPR_LEN = 500
MAX_NODES = 200
MAX_POW_BITS = 4096
MAX_INT_BITS = 8192

_BIN: dict[type, Callable[[Any, Any], Any]] = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
    ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}
_UN: dict[type, Callable[[Any], Any]] = {ast.UAdd: operator.pos, ast.USub: operator.neg}
_FUNCS: dict[str, Callable[..., Any]] = {
    "sqrt": math.sqrt, "sin": math.sin, "cos": math.cos, "tan": math.tan, "log": math.log, "log10": math.log10,
    "exp": math.exp, "abs": abs, "round": round, "floor": math.floor, "ceil": math.ceil, "min": min, "max": max,
}
_CONSTS = {"pi": math.pi, "e": math.e}


class CalcError(ValueError):
    pass


def _num(v: Any) -> int | float:
    if isinstance(v, bool) or not isinstance(v, int | float):
        raise CalcError("only numbers are allowed")
    return v


def _pow(a: int | float, b: int | float) -> int | float:
    if isinstance(a, int) and isinstance(b, int) and b >= 0:
        if abs(a) > 1 and b * abs(a).bit_length() > MAX_POW_BITS:
            raise CalcError("exponent too large")
    elif abs(b) > 10_000:
        raise CalcError("exponent too large")
    r = a**b
    if isinstance(r, complex):
        raise CalcError("complex results are not supported")
    return r


def _eval(n: ast.AST) -> int | float:
    if isinstance(n, ast.Expression):
        return _eval(n.body)
    if isinstance(n, ast.Constant):
        return _num(n.value)
    if isinstance(n, ast.Name):
        if n.id in _CONSTS:
            return _CONSTS[n.id]
        raise CalcError(f"unknown name '{n.id}'")
    if isinstance(n, ast.UnaryOp) and type(n.op) in _UN:
        return _UN[type(n.op)](_eval(n.operand))
    if isinstance(n, ast.BinOp):
        a, b = _eval(n.left), _eval(n.right)
        if isinstance(n.op, ast.Pow):
            return _pow(a, b)
        if type(n.op) in _BIN:
            r = _BIN[type(n.op)](a, b)
            if isinstance(r, int) and r.bit_length() > MAX_INT_BITS:
                raise CalcError("result too large")
            return r
    if isinstance(n, ast.Call) and isinstance(n.func, ast.Name) and n.func.id in _FUNCS and not n.keywords:
        if len(n.args) > 8:
            raise CalcError("too many arguments")
        return _num(_FUNCS[n.func.id](*[_eval(a) for a in n.args]))
    raise CalcError(f"unsupported syntax: {type(n).__name__}")


def calculate(expression: str) -> int | float:
    if len(expression) > MAX_EXPR_LEN:
        raise CalcError("expression too long")
    try:
        tree = ast.parse(expression.strip(), mode="eval")
    except SyntaxError as exc:
        raise CalcError("invalid expression") from exc
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise CalcError("expression too complex")
    try:
        r = _eval(tree)
    except (ZeroDivisionError, OverflowError, ValueError, TypeError) as exc:
        if isinstance(exc, CalcError):
            raise
        raise CalcError(f"math error: {exc}") from exc
    if isinstance(r, float) and not math.isfinite(r):
        raise CalcError("result is not finite")
    return r
