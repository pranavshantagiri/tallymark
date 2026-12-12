"""Comparing values, and checking the uncertainty a second way."""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass

from tallymark import units
from tallymark.errors import TallymarkError
from tallymark.value import Value, apply, walk


@dataclass(frozen=True)
class Agreement:
    """``agrees`` is None when an uncertainty is missing, so nobody can tell."""

    agrees: bool | None
    difference: Value
    k: float

    def __bool__(self) -> bool:
        if self.agrees is None:
            raise TallymarkError("can't tell whether they agree: an uncertainty is not known")
        return self.agrees

    def __str__(self) -> str:
        if self.agrees is None:
            return f"Can't tell: the difference is {self.difference.text}"
        u = self.difference.u or 0.0
        size = f"{abs(self.difference.magnitude) / u:.1f}" if u else "no"
        verdict = "They agree" if self.agrees else "They disagree"
        detail = f"{size} standard uncertainties" if u else "and neither has an uncertainty"
        return f"{verdict}: the difference is {self.difference.text}, {detail}"

    __repr__ = __str__


def agree(a: Value | float, b: Value | float, k: float = 2) -> Agreement:
    """Whether two numbers agree within ``k`` standard uncertainties."""
    if k <= 0:
        raise TallymarkError("k must be more than 0")
    difference = apply("-", (a, b))
    if not difference.u_complete:
        return Agreement(None, difference, k)
    u = difference.u or 0.0
    # The last term forgives rounding when both numbers are exact.
    size = max(abs(x.magnitude if isinstance(x, Value) else float(x)) for x in (a, b))
    close = abs(difference.magnitude) <= k * u + 1e-12 * size
    return Agreement(close, difference, k)


@dataclass(frozen=True)
class MonteCarlo:
    """The spread found by repeating a calculation with randomly varied inputs."""

    mean: float
    u: float
    low: float
    high: float
    unit: str
    draws: int

    def __str__(self) -> str:
        return (
            f"{self.mean:.4g} ± {self.u:.2g} {self.unit}".rstrip()
            + f"  (95% of {self.draws} draws fell between {self.low:.4g} and {self.high:.4g})"
        )

    __repr__ = __str__


def monte_carlo(value: Value, draws: int = 5000, seed: int = 0) -> MonteCarlo:
    """Check an uncertainty by drawing every input from a normal distribution.

    Useful when a formula is strongly curved, where the usual method can be badly wrong.
    """
    if draws < 100:
        raise TallymarkError("use at least 100 draws")
    history = walk(value)
    for step in history:
        if step.call and not step.call.recorded:
            raise TallymarkError(
                f"can't repeat {step.call.formula}: its steps were not recorded because it "
                "returned a plain number"
            )
    rng = random.Random(seed)
    results: list[float] = []
    for _ in range(draws):
        now: dict[int, Value] = {}
        for step in history:
            now[id(step)] = _redo(step, now, rng)
        results.append(now[id(value)].magnitude)
    results.sort()
    return MonteCarlo(
        statistics.fmean(results),
        statistics.stdev(results),
        results[int(0.025 * draws)],
        results[int(0.975 * draws)],
        value.unit,
        draws,
    )


def _redo(step: Value, now: dict[int, Value], rng: random.Random) -> Value:
    if step.is_leaf:
        x = step.magnitude
        if not isinstance(step._mag, float):
            x = rng.gauss(x, step._mag.std_dev)
        return Value(x, step._unit, "leaf")
    inputs = tuple(now[id(x)] if isinstance(x, Value) else x for x in step.inputs)
    if step.op == "formula":
        assert isinstance(inputs[0], Value)
        return inputs[0]
    try:
        # Units can't change between draws, so the result unit is known in advance.
        result = apply(step.op, inputs, step._unit)
    except TallymarkError as error:
        raise TallymarkError(
            f"some randomly varied inputs gave no answer ({error}). The uncertainty is too big "
            "for this formula"
        ) from None
    assert result._unit == step._unit or units.is_offset(step._unit)
    return result
