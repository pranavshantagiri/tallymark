"""Noticing when the usual way of working out an uncertainty can't be trusted.

Uncertainty is normally carried along slopes. Where a formula is level or sharply curved, the slope
says little about how far the answer can move: the square of 0 ± 1 has slope 0 but is anything but
certain. So the calculation is repeated with its inputs nudged both ways. On a straight line the two
nudges cancel exactly. What is left over is the curvature, and it is compared with the uncertainty.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable

from tallymark import units
from tallymark.errors import TallymarkError
from tallymark.value import Value, _central, _spread, apply, walk

NUDGES = 8
# Above this, the usual ± is more than about a fifth too small.
TOO_CURVED = 0.5


def repeat(history: list[Value], move: Callable[[Value], float]) -> list[float | None]:
    """Do a calculation again with other inputs. None marks steps that have no answer."""
    now: dict[int, Value | None] = {}
    for step in history:
        now[id(step)] = _step(step, now, move)
    return [None if v is None else v.magnitude for v in (now[id(s)] for s in history)]


def _step(
    step: Value, now: dict[int, Value | None], move: Callable[[Value], float]
) -> Value | None:
    if step.is_leaf:
        return Value(move(step), step._unit, "leaf")
    inputs = tuple(now[id(x)] if isinstance(x, Value) else x for x in step.inputs)
    if any(x is None for x in inputs):
        return None
    if step.op == "formula":
        # Without recorded steps the result can't be repeated, so it stays where it was.
        return inputs[0] if inputs else Value(step.magnitude, step._unit, "leaf")  # type: ignore
    try:
        return apply(step.op, inputs, step._unit)
    except TallymarkError:
        return None


def measure(roots: tuple[Value, ...]) -> None:
    """Work out the curvature of every step and store it on the values."""
    history = walk(*roots)
    uncertain = [v for v in history if v.is_leaf and _spread(v._mag) > 0]
    if not uncertain:
        for value in history:
            value._curvature = 0.0
        return
    rng = random.Random(20)
    squares = [0.0] * len(history)
    centre = [v.magnitude for v in history]
    for _ in range(NUDGES):
        nudge = {id(v): max(-2.0, min(2.0, rng.gauss(0, 1))) * _spread(v._mag) for v in uncertain}
        up = repeat(history, lambda v, n=nudge: v.magnitude + n.get(id(v), 0.0))  # type: ignore
        down = repeat(history, lambda v, n=nudge: v.magnitude - n.get(id(v), 0.0))  # type: ignore
        for i, (a, b) in enumerate(zip(up, down, strict=True)):
            left_over = math.inf if a is None or b is None else (a + b) / 2 - centre[i]
            squares[i] += left_over * left_over if math.isfinite(left_over) else math.inf
    dust = rounding(history)
    for i, value in enumerate(history):
        size = math.sqrt(squares[i] / NUDGES)
        real = size > TOO_CURVED * _spread(value._mag) and size > 10 * dust[i]
        value._curvature = size if real else 0.0


def rounding(history: list[Value]) -> list[float]:
    """Roughly how far rounding alone could move each step."""
    found: dict[int, float] = {}
    for step in history:
        result = abs(step.magnitude)
        total = 1e-14 * result
        if step.op in ("sin", "cos", "tan"):
            total += 1e-14
        for x in step.inputs:
            size = abs(x.magnitude) if isinstance(x, Value) else abs(x)
            before = found[id(x)] if isinstance(x, Value) else 0.0
            if step.op in ("+", "-"):
                here = size
                if isinstance(x, Value) and x._unit != step._unit and not units.is_offset(x._unit):
                    here = abs(_central(x._mag_in(step._unit))) if _same_kind(x, step) else size
                total += 1e-14 * here + (before * here / size if size else before)
            elif size:
                total += result * before / size
        found[id(step)] = total
    return [found[id(s)] for s in history]


def _same_kind(a: Value, b: Value) -> bool:
    return bool(a._unit.dimensionality == b._unit.dimensionality) and not units.is_offset(b._unit)
