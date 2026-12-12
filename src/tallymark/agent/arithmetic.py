"""Reading arithmetic without running it as code."""

from __future__ import annotations

import ast
import math
from collections.abc import Mapping

from tallymark.errors import TallymarkError
from tallymark.value import Value, apply, estimated, pi

MAX_LENGTH = 500
MAX_PARTS = 200
FUNCTIONS = ("sqrt", "exp", "log", "log10", "abs")
_OPERATORS: dict[type[ast.AST], str] = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.Div: "/",
    ast.Pow: "**",
}


def calculate(text: str, receipts: Mapping[str, Value]) -> Value:
    """Work out text such as ``(R2 - R1) / R1``.

    Only numbers, receipts, ``+ - * / **``, brackets and a few functions are understood.
    """
    if len(text) > MAX_LENGTH:
        raise TallymarkError(f"the calculation is longer than {MAX_LENGTH} characters")
    try:
        tree = ast.parse(text.strip(), mode="eval")
    except (SyntaxError, ValueError, RecursionError, MemoryError):
        raise TallymarkError(f"can't read the calculation {text!r}") from None
    if sum(1 for _ in ast.walk(tree)) > MAX_PARTS:
        raise TallymarkError("the calculation has too many parts. Split it into steps")
    result = _work_out(tree.body, receipts)
    return result if isinstance(result, Value) else apply("+", (result, 0.0))


def _work_out(node: ast.AST, receipts: Mapping[str, Value]) -> Value | float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        if isinstance(node.value, bool):
            raise TallymarkError("True and False are not numbers")
        return _typed(node.value)
    if isinstance(node, ast.Name):
        if node.id in receipts:
            return receipts[node.id]
        if node.id == "pi":
            return pi
        raise TallymarkError(f"there is no receipt called {node.id!r}")
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        sides = (_work_out(node.left, receipts), _work_out(node.right, receipts))
        return apply(_OPERATORS[type(node.op)], sides)
    if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.USub | ast.UAdd):
        inside = _work_out(node.operand, receipts)
        return -inside if isinstance(node.op, ast.USub) else inside
    if (
        isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id in FUNCTIONS
        and len(node.args) == 1
        and not node.keywords
    ):
        inside = _work_out(node.args[0], receipts)
        if not isinstance(inside, Value):
            inside = apply("+", (inside, 0.0))
        return apply(node.func.id, (inside,))
    raise TallymarkError(
        "only numbers, receipts such as R1, + - * / **, brackets and "
        f"{', '.join(FUNCTIONS)} can be used in a calculation"
    )


def _typed(number: int | float) -> Value | float:
    """Small whole numbers and powers of ten are arithmetic. Anything else needs a receipt.

    Otherwise a made-up growth rate could hide inside a calculation and come out looking sound.
    """
    try:
        value = float(number)
    except OverflowError:
        raise TallymarkError("a number in the calculation is too large") from None
    if not math.isfinite(value):
        raise TallymarkError("a number in the calculation is too large")
    if value.is_integer() and value <= 12:
        return value
    if value > 0 and 10.0 ** round(math.log10(value)) == value:
        return value
    return estimated(value, source="typed into a calculation, not looked up", name=f"{value:.12g}")
