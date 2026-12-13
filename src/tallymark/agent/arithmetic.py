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
    if not any(isinstance(n, ast.Name) and n.id in receipts for n in ast.walk(tree)):
        raise TallymarkError(
            "a calculation needs at least one receipt. For a number of your own, use estimate"
        )
    guesses: dict[str, Value] = {}
    body = _mark_chains(tree.body, guesses)
    result = _work_out(body, {**receipts, **guesses})
    assert isinstance(result, Value)
    return result


def typed_numbers(text: str) -> list[str]:
    """The numbers written directly into a calculation, for the reader to look at."""
    found = (
        n.value
        for n in ast.walk(ast.parse(text.strip(), mode="eval"))
        if isinstance(n, ast.Constant)
    )
    return list(dict.fromkeys(f"{x:.12g}" for x in found if isinstance(x, int | float)))


def _work_out(node: ast.AST, receipts: Mapping[str, Value]) -> Value | float:
    """The value of one part. Parts made only of typed numbers are judged by what they make."""
    if _only_numbers(node):
        return _typed(_fold(node))
    return _combine(node, receipts)


def _mark_chains(node: ast.AST, guesses: dict[str, Value]) -> ast.AST:
    """Find numbers multiplied together in steps, as in R1*6*7/10/10, and treat them as a guess.

    Each looks harmless alone, but together they make 0.42. Powers of ten only move the decimal
    point, so R1/4*100 is fine.
    """
    if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Mult | ast.Div):
        numbers: list[tuple[ast.BinOp, str]] = []
        product = 1.0
        links: list[tuple[ast.BinOp, bool]] = [(node, False)]
        while links:
            link, below = links.pop()
            for side in ("left", "right"):
                part = getattr(link, side)
                under = below != (side == "right" and isinstance(link.op, ast.Div))
                if _only_numbers(part):
                    size = abs(_fold(part))
                    if size and not _power_of_ten(size):
                        numbers.append((link, side))
                        product = product / size if under else product * size
                elif isinstance(part, ast.BinOp) and isinstance(part.op, ast.Mult | ast.Div):
                    links.append((part, under))
        if len(numbers) > 1 and not any(_harmless(x) for x in (product, 1 / product)):
            for link, side in numbers:
                value = _fold(getattr(link, side))
                label = f"typed {value!r}"
                guesses[label] = _guess(value)
                setattr(link, side, ast.Name(label, ast.Load()))
    for child in ast.iter_child_nodes(node):
        _mark_chains(child, guesses)
    return node


def _only_numbers(node: ast.AST) -> bool:
    allowed = (ast.BinOp, ast.UnaryOp, ast.Constant, ast.operator, ast.unaryop)
    return all(isinstance(n, allowed) for n in ast.walk(node))


def _fold(node: ast.AST) -> float:
    """Work out typed numbers alone, so that 4*10+2 counts as 42 and not as small numbers."""
    result = _combine(node, {})
    return result.magnitude if isinstance(result, Value) else result


def _combine(node: ast.AST, receipts: Mapping[str, Value]) -> Value | float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        if isinstance(node.value, bool):
            raise TallymarkError("True and False are not numbers")
        return _usable(node.value)
    if isinstance(node, ast.Name):
        if node.id in receipts:
            return receipts[node.id]
        if node.id == "pi":
            return pi
        raise TallymarkError(f"there is no receipt called {node.id!r}")
    if isinstance(node, ast.BinOp) and type(node.op) in _OPERATORS:
        if isinstance(node.op, ast.Pow) and _only_numbers(node.right) and receipts:
            # Powers such as 2 or 1/3 belong to the formula, they don't carry a claim.
            sides: tuple[Value | float, ...] = (
                _work_out(node.left, receipts),
                _fold(node.right),
            )
        else:
            deeper = _work_out if receipts else _combine
            sides = (deeper(node.left, receipts), deeper(node.right, receipts))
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


def _usable(number: int | float) -> float:
    try:
        value = float(number)
    except OverflowError:
        value = math.inf
    if not math.isfinite(value):
        raise TallymarkError("a number in the calculation is too large")
    return value


def _typed(value: float) -> Value | float:
    """Small whole numbers and powers of ten are arithmetic. Anything else needs a receipt.

    Otherwise a made-up growth rate could hide inside a calculation and come out looking sound.
    """
    return value if _harmless(value) else _guess(value)


def _harmless(value: float) -> bool:
    size = abs(value)
    whole = round(size)
    return (whole <= 12 and math.isclose(size, whole, rel_tol=1e-12)) or _power_of_ten(size)


def _power_of_ten(size: float) -> bool:
    return size > 0 and math.isclose(10.0 ** round(math.log10(size)), size, rel_tol=1e-12)


def _guess(value: float) -> Value:
    return estimated(value, source="typed into a calculation, not looked up", name=f"{value:.12g}")
