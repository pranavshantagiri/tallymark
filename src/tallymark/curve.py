"""Noticing when the usual way of working out an uncertainty can't be trusted.

Uncertainty is normally carried along slopes. Where a formula is level or sharply curved, the slope
says little about how far the answer can move: the square of 0 ± 1 has slope 0 but is anything but
certain. So the calculation is repeated at points spread over the uncertainty of its inputs, and the
spread of the answers is compared with the spread that the slopes predict.

Repeating a calculation many times has to be quick, so it is first turned into plain arithmetic.
"""

from __future__ import annotations

import math
import random
import statistics
from collections.abc import Callable
from functools import lru_cache
from typing import Any

from tallymark import units
from tallymark.errors import TallymarkError
from tallymark.value import Value, _central, _spread, apply, walk

POINTS = 32
# How much wider the answers may spread than the slopes predict.
TOO_WIDE = 1.1
# Dividing by something this many standard uncertainties from zero has no meaningful spread: a few
# answers are enormous. Sampling can miss them, so this is looked for directly.
NEAR_ZERO = 4.0
# Small enough to follow the slope, large enough not to drown in rounding.
_TINY = 0.01
_EPS = 2.3e-16
_NOTHING = math.nan

Step = Callable[[list[float]], float]


# -- plain arithmetic -------------------------------------------------------------------


class Plan:
    """A calculation as plain arithmetic, for doing again with other inputs."""

    def __init__(self, history: list[Value]) -> None:
        self.history = history
        self.position = {id(v): i for i, v in enumerate(history)}
        self.leaves = [i for i, v in enumerate(history) if v.is_leaf and _spread(v._mag) > 0]
        self.start = [v.magnitude for v in history]
        self.steps = [
            (i, plain(v, [self.position[id(x)] if isinstance(x, Value) else -1 for x in v.inputs]))
            for i, v in enumerate(history)
            if not v.is_leaf and v.inputs
        ]

    def run(self, moved: dict[int, float]) -> list[float]:
        """Every step's answer, given new numbers for some inputs. NaN where there is none."""
        now = list(self.start)
        for i, x in moved.items():
            now[i] = x
        for i, step in self.steps:
            try:
                x = step(now)
                now[i] = x if type(x) is float and math.isfinite(x) else _NOTHING
            except (ArithmeticError, ValueError):
                now[i] = _NOTHING
        return now


def plain(step: Value, at: list[int]) -> Step:
    """One step as plain arithmetic. ``at`` says where each input is kept, or -1 for a constant."""
    inputs = step.inputs
    fixed = [0.0 if isinstance(x, Value) else x for x in inputs]

    def get(k: int) -> Step:
        return (lambda now: now[at[k]]) if at[k] >= 0 else (lambda now: fixed[k])

    def probe(*numbers: float) -> float:
        """The real operation, units and all, with simple numbers in place of the inputs."""
        stand_ins = tuple(
            Value(n, x._unit, "leaf") if isinstance(x, Value) else x
            for n, x in zip(numbers, inputs, strict=True)
        )
        return apply(step.op, stand_ins, step._unit).magnitude

    op, a = step.op, get(0)
    if op == "formula":
        return a
    if op in ("to", "neg"):
        base = probe(0.0)
        slope = probe(1.0) - base
        return lambda now: base + slope * a(now)
    if op == "abs":
        return lambda now: abs(a(now))
    if op == "sqrt":
        factor = probe(1.0)
        return lambda now: factor * math.sqrt(a(now))
    if op in ("exp", "log", "log10", "sin", "cos", "tan", "asin", "acos", "atan"):
        function = getattr(math, op)
        factor = (
            _central(Value(1.0, inputs[0]._unit, "leaf")._mag_in(units.PLAIN))
            if (isinstance(inputs[0], Value))
            else 1.0
        )
        return lambda now: function(factor * a(now))

    b = get(1)
    if op in ("+", "-"):
        base = probe(0.0, 0.0)
        left = probe(1.0, 0.0) - base if at[0] >= 0 else 0.0
        right = probe(0.0, 1.0) - base if at[1] >= 0 else 0.0
        return lambda now: base + left * a(now) + right * b(now)
    if op == "*":
        factor = probe(1.0, 1.0)
        if at[0] < 0:
            return lambda now: factor * b(now)
        if at[1] < 0:
            return lambda now: factor * a(now)
        return lambda now: factor * a(now) * b(now)
    if op == "/":
        factor = probe(1.0, 1.0)
        if at[0] < 0:
            return lambda now: factor / b(now)
        if at[1] < 0:
            return lambda now: factor * a(now)
        return lambda now: factor * a(now) / b(now)
    assert op == "**"
    power = inputs[1]
    if isinstance(power, Value) and isinstance(power._mag, float):
        at[1], fixed[1] = -1, _central(power._mag_in(units.PLAIN))
    if at[1] < 0:
        exponent = fixed[1]
        factor = (
            apply("**", (Value(1.0, inputs[0]._unit, "leaf"), exponent), step._unit).magnitude
            if isinstance(inputs[0], Value)
            else 1.0
        )
        return lambda now: factor * _real_power(a(now), exponent)
    scale = _plain_size(inputs[0])
    power_scale = _plain_size(inputs[1])
    return lambda now: _real_power(scale * a(now), power_scale * b(now))


def _plain_size(x: Value | float) -> float:
    if not isinstance(x, Value):
        return 1.0
    return _central(Value(1.0, x._unit, "leaf")._mag_in(units.PLAIN))


def _real_power(base: float, exponent: float) -> float:
    if base < 0 and not exponent.is_integer():
        raise ValueError("not a real number")
    return float(base**exponent)


# -- curvature --------------------------------------------------------------------------


def measure(roots: tuple[Value, ...], everything: bool = False) -> None:
    """Work out ``_curvature`` and ``_gross`` for the roots, or for every step behind them."""
    history = walk(*roots)
    wanted = range(len(history)) if everything else [_last(history, r) for r in roots]
    gross: dict[int, float] = {}
    for step in history:
        gross[id(step)] = step_gross(step, gross)
    for i in wanted:
        history[i]._gross = gross[id(history[i])]
        history[i]._curvature = 0.0
    plan = Plan(history)
    if not plan.leaves:
        return

    places = [statistics.NormalDist().inv_cdf((i + 0.5) / POINTS) for i in range(POINTS)]
    rng = random.Random(20)
    # Every input visits the same places in a different order, so none is left out by bad luck.
    tracks = {i: rng.sample(places, POINTS) for i in plan.leaves}
    size = {i: _spread(history[i]._mag) for i in plan.leaves}

    def shift(point: int, scale: float) -> list[float]:
        return plan.run(
            {i: plan.start[i] + scale * tracks[i][point] * size[i] for i in plan.leaves}
        )

    moved = [shift(p, 1.0) for p in range(POINTS)]
    ahead = [shift(p, _TINY) for p in range(POINTS)]
    behind = [shift(p, -_TINY) for p in range(POINTS)]
    dust: dict[int, float] = {}
    for step in history:
        dust[id(step)] = step_rounding(step, dust)
    near_zero = _near_zero(history)
    for i in wanted:
        step = history[i]
        noise = 4 * dust[id(step)] / _TINY + 1e-12 * gross[id(step)]
        answers = [row[i] for row in moved if not math.isnan(row[i])]
        slopes = [
            (a[i] - b[i]) / (2 * _TINY)
            for a, b in zip(ahead, behind, strict=True)
            if not (math.isnan(a[i]) or math.isnan(b[i]))
        ]
        actual = _spread_of(answers) if answers else 0.0
        along = _spread_of(slopes) if slopes else 0.0
        no_answer = len(answers) < POINTS or len(slopes) < POINTS
        if no_answer:
            step._curvature = max(actual, along, abs(step.magnitude), 1e-300)
        elif actual > TOO_WIDE * along + noise:
            step._curvature = actual
        elif id(step) in near_zero and any(
            abs(answer - step.magnitude - slope) > 1e-6 * along + noise
            for answer, slope in zip(answers, slopes, strict=True)
        ):  # unless it is a straight line after all, as x / x is
            step._curvature = max(actual, along)


def _near_zero(history: list[Value]) -> set[int]:
    """Steps that depend on dividing by something that could well be zero."""
    found: set[int] = set()
    for step in history:
        if step.is_leaf:
            continue
        depends = any(id(x) in found for x in step.inputs)
        below = step.inputs[1] if step.op == "/" else None
        if step.op == "**" and not isinstance(step.inputs[1], Value) and step.inputs[1] < 0:
            below = step.inputs[0]
        if isinstance(below, Value):
            depends |= abs(below.magnitude) < NEAR_ZERO * _spread(below._mag)
        elif step.op == "tan" and isinstance(step.inputs[0], Value):
            angle = step.inputs[0]._mag_in(units.PLAIN)
            to_pole = abs(math.remainder(_central(angle) - math.pi / 2, math.pi))
            depends |= to_pole < NEAR_ZERO * _spread(angle)
        if depends:
            found.add(id(step))
    return found


def _spread_of(numbers: list[float]) -> float:
    """Population standard deviation in plain floats. statistics.pstdev is exact, and slow."""
    size = max(map(abs, numbers))
    if not size:
        return 0.0
    scaled = [x / size for x in numbers]  # so that squaring huge numbers can't overflow
    mean = math.fsum(scaled) / len(scaled)
    return size * math.sqrt(math.fsum((x - mean) ** 2 for x in scaled) / len(scaled))


def _last(history: list[Value], value: Value) -> int:
    return next(i for i in range(len(history) - 1, -1, -1) if history[i] is value)


# -- rounding ---------------------------------------------------------------------------


def _in_result(step: Value, x: Value | float, size: float) -> float:
    """A size belonging to one side of a sum, in the unit of the sum."""
    if not isinstance(x, Value) or x._unit == step._unit:
        return size
    return size * abs(_slope(x._unit, step._unit))


@lru_cache(maxsize=1024)
def _slope(a: Any, b: Any) -> float:
    """How many of unit b one step of unit a is. Works for temperature differences too."""
    quantity = units.ureg.Quantity
    up: Any = (quantity(1.0, a).to_base_units() - quantity(0.0, a).to_base_units()).magnitude
    down: Any = (quantity(1.0, b).to_base_units() - quantity(0.0, b).to_base_units()).magnitude
    return float(up / down)


def _through(step: Value, sizes: list[float]) -> float:
    """How far a step's answer could move if each input moved by ``sizes``, with nothing
    cancelling."""
    if step.op in ("+", "-"):
        return sum(_in_result(step, x, s) for x, s in zip(step.inputs, sizes, strict=True))
    if step.op == "formula":
        return sizes[0] if sizes else 0.0
    centre = plain(step, [i if isinstance(x, Value) else -1 for i, x in enumerate(step.inputs)])
    numbers = [x.magnitude if isinstance(x, Value) else x for x in step.inputs]
    total = 0.0
    for i, size in enumerate(sizes):
        if not size:
            continue
        here = 1e-6 * max(abs(numbers[i]), 1e-300) if numbers[i] else 1e-6 * size
        up, down = list(numbers), list(numbers)
        up[i], down[i] = numbers[i] + here, numbers[i] - here
        try:
            total += abs(centre(up) - centre(down)) / (2 * here) * size
        except (ArithmeticError, ValueError):
            continue
    return total


def step_gross(step: Value, found: dict[int, float]) -> float:
    """The uncertainty a step would have if no effects cancelled.

    An actual uncertainty that is a tiny fraction of this is only rounding.
    """
    if step.is_leaf:
        return _spread(step._mag)
    sizes = [found[id(x)] if isinstance(x, Value) else 0.0 for x in step.inputs]
    return _through(step, sizes) if any(sizes) else 0.0


def step_rounding(step: Value, found: dict[int, float]) -> float:
    """Roughly how far rounding alone could have moved a step's answer."""
    if step.is_leaf:
        return 0.0
    sizes = [found[id(x)] if isinstance(x, Value) else 0.0 for x in step.inputs]
    total = _through(step, sizes) if any(sizes) else 0.0
    if step.op in ("+", "-"):
        for x in step.inputs:
            whole = abs(x.magnitude) if isinstance(x, Value) else abs(x)
            if isinstance(x, Value) and units.is_offset(x._unit):
                whole += 500.0  # converting Celsius or Fahrenheit adds a few hundred degrees
            total += 2 * _EPS * _in_result(step, x, whole)
    elif step.op in ("sin", "cos", "tan"):
        angle = step.inputs[0]
        size = abs(angle.magnitude) if isinstance(angle, Value) else abs(angle)
        total += 4 * _EPS * (1 + size)
    return total + 4 * _EPS * abs(step.magnitude)


__all__ = ["Plan", "TallymarkError", "measure", "step_gross", "step_rounding"]
