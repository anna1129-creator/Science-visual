import ast
import math

import numpy as np

from app.datasets.issues import DataError

FUNCTIONS = {
    "sqrt": np.sqrt,
    "abs": np.abs,
    "exp": np.exp,
    "log": np.log,
    "log10": np.log10,
    "sin": np.sin,
    "cos": np.cos,
    "tan": np.tan,
    "min": np.minimum,
    "max": np.maximum,
}
CONSTANTS = {"pi": math.pi, "e": math.e}
COORDINATES = ("x", "y", "z")
BINARY = {ast.Add: np.add, ast.Sub: np.subtract, ast.Mult: np.multiply, ast.Div: np.divide, ast.Pow: np.power}
UNARY = {ast.USub: np.negative, ast.UAdd: np.positive}
MAX_NODES = 200


def _parse(expression: str) -> ast.Expression:
    """식 → 구문 나무(문법 오류는 알아듣게)."""
    try:
        tree = ast.parse(expression, mode="eval")
    except SyntaxError:
        raise DataError("calculator_syntax", expression=expression[:100]) from None
    if sum(1 for _ in ast.walk(tree)) > MAX_NODES:
        raise DataError("calculator_too_long")
    return tree


def check(expression: str, scalars: set[str], vectors: set[str], coordinates: bool) -> set[str]:
    """식을 계산하지 않고 검사. 쓴 변수 이름을 돌려준다.

    허용: 숫자 · + - * / ** · 단항 - · 함수(sqrt abs exp log log10 sin cos tan min max mag)
    · 스칼라 변수 · 벡터[0..2] · mag(벡터) · pi · e · (점 값일 때) x y z.
    """
    used: set[str] = set()

    def visit(node: ast.AST, vector_ok: bool = False) -> None:
        if isinstance(node, ast.Expression):
            visit(node.body)
        elif isinstance(node, ast.Constant):
            if not isinstance(node.value, (int, float)) or isinstance(node.value, bool):
                raise DataError("calculator_not_allowed", element=repr(node.value)[:40])
        elif isinstance(node, ast.BinOp) and type(node.op) in BINARY:
            visit(node.left)
            visit(node.right)
        elif isinstance(node, ast.UnaryOp) and type(node.op) in UNARY:
            visit(node.operand)
        elif isinstance(node, ast.Name):
            name = node.id
            if name in CONSTANTS:
                return
            if name in COORDINATES and coordinates and name not in scalars | vectors:
                used.add(name)
                return
            if name in vectors:
                if not vector_ok:
                    raise DataError("calculator_vector", name=name)
                used.add(name)
                return
            if name in scalars:
                used.add(name)
                return
            raise DataError("calculator_unknown_name", name=name)
        elif isinstance(node, ast.Subscript):
            if not (isinstance(node.value, ast.Name) and node.value.id in vectors):
                raise DataError("calculator_not_allowed", element="subscript")
            if not (isinstance(node.slice, ast.Constant) and node.slice.value in (0, 1, 2)):
                raise DataError("calculator_not_allowed", element="index")
            used.add(node.value.id)
        elif isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
            if node.keywords:
                raise DataError("calculator_not_allowed", element="keyword")
            name = node.func.id
            if name == "mag":
                if len(node.args) != 1:
                    raise DataError("calculator_not_allowed", element="mag")
                visit(node.args[0], vector_ok=True)
                return
            if name not in FUNCTIONS:
                raise DataError("calculator_unknown_name", name=name)
            expected = 2 if name in ("min", "max") else 1
            if len(node.args) != expected:
                raise DataError("calculator_not_allowed", element=name)
            for arg in node.args:
                visit(arg)
        else:
            raise DataError("calculator_not_allowed", element=type(node).__name__)

    visit(_parse(expression))
    return used


def evaluate(expression: str, arrays: dict[str, np.ndarray], count: int) -> np.ndarray:
    """검사한 식을 numpy 로 계산(0 나누기 등은 inf · NaN 그대로)."""
    tree = _parse(expression)

    def run(node: ast.AST):
        if isinstance(node, ast.Expression):
            return run(node.body)
        if isinstance(node, ast.Constant):
            return float(node.value)
        if isinstance(node, ast.BinOp):
            return BINARY[type(node.op)](run(node.left), run(node.right))
        if isinstance(node, ast.UnaryOp):
            return UNARY[type(node.op)](run(node.operand))
        if isinstance(node, ast.Name):
            return CONSTANTS[node.id] if node.id in CONSTANTS else arrays[node.id]
        if isinstance(node, ast.Subscript):
            return arrays[node.value.id][:, node.slice.value]
        if isinstance(node, ast.Call):
            if node.func.id == "mag":
                return np.sqrt(np.sum(run(node.args[0]) ** 2, axis=1))
            return FUNCTIONS[node.func.id](*[run(a) for a in node.args])
        raise DataError("calculator_not_allowed", element=type(node).__name__)

    with np.errstate(all="ignore"):
        result = np.asarray(run(tree), dtype=np.float64)
    if result.ndim == 0:
        result = np.full(count, float(result))
    if result.shape != (count,):
        raise DataError("calculator_vector", name="result")
    return result
