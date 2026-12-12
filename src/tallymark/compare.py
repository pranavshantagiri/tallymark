"""Comparing values, and checking the uncertainty a second way."""

from __future__ import annotations

import random
import statistics
from dataclasses import dataclass

from tallymark.curve import repeat, rounding
from tallymark.errors import TallymarkError
from tallymark.names import from_caller, resolve
from tallymark.value import Value, _spread, apply, walk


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
        detail = f"{size} standard uncertainties" if u else "with no uncertainty in it"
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
    close = abs(difference.magnitude) <= k * u + 10 * rounding(walk(difference))[-1]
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
    missing: tuple[str, ...]
    labels: tuple[str, ...]

    def __str__(self) -> str:
        at_least = " at least" if self.missing else ""
        lines = [
            f"{self.mean:.4g} ±{at_least} {self.u:.2g} {self.unit}".rstrip()
            + (f"  [{', '.join(self.labels)}]" if self.labels else ""),
            f"95% of {self.draws} draws fell between {self.low:.4g} and {self.high:.4g}",
        ]
        if self.missing:
            lines.append("Not varied, uncertainty not known: " + ", ".join(self.missing))
        return "\n".join(lines)

    __repr__ = __str__


def monte_carlo(value: Value, draws: int = 5000, seed: int = 0) -> MonteCarlo:
    """Check an uncertainty by drawing every input from a normal distribution.

    Useful when a formula is strongly curved, where the usual method can be badly wrong.
    """
    from tallymark.show import called, labels

    if not isinstance(value, Value):
        raise TypeError("monte_carlo needs a tallymark value")
    if draws < 100:
        raise TallymarkError("use at least 100 draws")
    history = walk(value)
    for step in history:
        if step.call and not step.call.recorded:
            raise TallymarkError(
                f"can't repeat {step.call.formula}: its steps were not recorded because it "
                "returned a plain number"
            )
    if not any(_spread(v._mag) for v in history if v.is_leaf):
        raise TallymarkError("there is nothing to vary: no input has a known uncertainty above 0")
    rng = random.Random(seed)
    results: list[float] = []
    for _ in range(draws):
        result = repeat(history, lambda v: rng.gauss(v.magnitude, _spread(v._mag)))[-1]
        if result is None:
            raise TallymarkError(
                "some randomly varied inputs gave no answer, such as the square root of a "
                "negative number. The uncertainty is too big for this formula"
            )
        results.append(result)
    results.sort()
    names = resolve(history, from_caller(2))
    return MonteCarlo(
        statistics.fmean(results),
        statistics.stdev(results),
        results[int(0.025 * draws)],
        results[int(0.975 * draws)],
        value.unit,
        draws,
        tuple(called(v, names) for v in value.missing_uncertainty),
        tuple(labels(value)),
    )
