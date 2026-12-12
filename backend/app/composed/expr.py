"""길이 · 각도 칸에 쓰는 식: "edge / 2 - gap" 처럼 값 이름과 셈만. 파이썬을 실행하지 않고 식 나무를 직접 계산한다.

implicit(수식 모양) · path(수식 곡선)에서는 x, y, z, t 에 numpy 배열을 넣어 같은 함수로 계산한다. 삼각함수는 도(°) 단위.
"""

import ast
import math
import re
from functools import lru_cache

import numpy as np

NAME = re.compile(r"^[a-z][a-z0-9_]{0,39}$")
MAX_LENGTH = 300
CONSTANTS = {"pi": math.pi}
FUNCTIONS = {
    "sqrt": np.sqrt, "abs": np.abs, "exp": np.exp, "log": np.log, "floor": np.floor, "ceil": np.ceil, "round": np.round,
    "sin": lambda a: np.sin(np.radians(a)), "cos": lambda a: np.cos(np.radians(a)), "tan": lambda a: np.tan(np.radians(a)),
    "atan2": lambda a, b: np.degrees(np.arctan2(a, b)), "asin": lambda a: np.degrees(np.arcsin(a)), "acos": lambda a: np.degrees(np.arccos(a)),
    "min": lambda *a: _many(np.minimum, a), "max": lambda *a: _many(np.maximum, a), "hypot": np.hypot,
}


class ExprError(ValueError):
    """계산할 수 없는 식. 글(text)과 이유(reason: 코드)를 준다."""

    def __init__(self, text: str, reason: str, name: str = ""):
        super().__init__(f"{reason}: {name or text}")
        self.text, self.reason, self.name = text, reason, name


def _many(f, args):
    if not args:
        raise ValueError("no arguments")
    out = args[0]
    for a in args[1:]:
        out = f(out, a)
    return out


@lru_cache(maxsize=4096)
def _tree(text: str) -> ast.expr:
    if len(text) > MAX_LENGTH:
        raise ExprError(text[:60], "expr_too_long")
    try:
        return ast.parse(text.replace("^", "**").strip(), mode="eval").body
    except (SyntaxError, ValueError, RecursionError) as exc:
        raise ExprError(text, "expr_syntax") from exc


def names(text: str | float | int) -> set[str]:
    """식에 나오는 값 이름(함수 · 상수 빼고)."""
    if not isinstance(text, str):
        return set()
    tree = _tree(text)
    called = {id(n.func) for n in ast.walk(tree) if isinstance(n, ast.Call)}
    return {n.id for n in ast.walk(tree) if isinstance(n, ast.Name) and id(n) not in called and n.id not in CONSTANTS}


def _run(node: ast.AST, scope: dict, text: str):
    if isinstance(node, ast.Constant) and type(node.value) in (int, float):
        return node.value
    if isinstance(node, ast.Name):
        if node.id in scope:
            return scope[node.id]
        if node.id in CONSTANTS:
            return CONSTANTS[node.id]
        raise ExprError(text, "expr_unknown_name", node.id)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.USub, ast.UAdd)):
        value = _run(node.operand, scope, text)
        return -value if isinstance(node.op, ast.USub) else value
    if isinstance(node, ast.BinOp):
        a, b = _run(node.left, scope, text), _run(node.right, scope, text)
        if isinstance(node.op, ast.Add):
            return a + b
        if isinstance(node.op, ast.Sub):
            return a - b
        if isinstance(node.op, ast.Mult):
            return a * b
        if isinstance(node.op, ast.Div):
            if not isinstance(b, np.ndarray) and b == 0:
                raise ExprError(text, "expr_divide_by_zero")
            return a / b
        if isinstance(node.op, ast.Pow):
            if isinstance(b, np.ndarray) or abs(b) > 12:
                raise ExprError(text, "expr_power")
            return np.power(np.asarray(a, np.float64), b) if isinstance(a, np.ndarray) else float(a) ** b
        raise ExprError(text, "expr_syntax")
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and not node.keywords:
        f = FUNCTIONS.get(node.func.id)
        if f is None:
            raise ExprError(text, "expr_unknown_name", node.func.id)
        try:
            return f(*[_run(a, scope, text) for a in node.args])
        except (TypeError, ValueError) as exc:
            raise ExprError(text, "expr_syntax") from exc
    raise ExprError(text, "expr_syntax")


def number(text: str | float | int, scope: dict[str, float]) -> float:
    """식 → 수 하나(끝없는 값이면 오류)."""
    if isinstance(text, (int, float)):
        return float(text)
    with np.errstate(all="ignore"):
        try:
            value = complex(_run(_tree(text), scope, text))
        except (OverflowError, ZeroDivisionError) as exc:
            raise ExprError(text, "expr_not_finite") from exc
    if value.imag or not math.isfinite(value.real):
        raise ExprError(text, "expr_not_finite")
    return value.real


def array(text: str | float | int, scope: dict) -> np.ndarray:
    """식 → 배열(x, y, z, t 가 배열일 때). 셀 수 없는 곳은 바깥(큰 값)으로."""
    if isinstance(text, (int, float)):
        return np.asarray(float(text))
    with np.errstate(all="ignore"):
        try:
            value = np.asarray(_run(_tree(text), scope, text))
        except (OverflowError, ZeroDivisionError) as exc:
            raise ExprError(text, "expr_not_finite") from exc
        if np.iscomplexobj(value):
            raise ExprError(text, "expr_not_finite")
        return np.nan_to_num(value.astype(np.float64), nan=1e30, posinf=1e30, neginf=-1e30)
