"""Compare uncertainties with GTC, an independent implementation of the same standard."""

import math

import pytest
from GTC import cos, exp, log, log10, sin, sqrt, uncertainty, ureal, value

import tallymark as tm

CASES = {
    "sum": lambda m, a, b: a + b,
    "difference": lambda m, a, b: a - b,
    "product": lambda m, a, b: a * b,
    "ratio": lambda m, a, b: a / b,
    "square": lambda m, a, b: a**2,
    "cube over b": lambda m, a, b: a**3 / b,
    "inverse square": lambda m, a, b: a / b**2,
    "fractional power": lambda m, a, b: a**0.3,
    "power of uncertain": lambda m, a, b: a**b,
    "two to a": lambda m, a, b: 2**a,
    "pendulum": lambda m, a, b: 4 * math.pi**2 * a / b**2,
    "reused input": lambda m, a, b: (a + b) * a,
    "cancels": lambda m, a, b: (a + b) - a,
    "parallel": lambda m, a, b: a * b / (a + b),
    "sqrt": lambda m, a, b: m["sqrt"](a * b),
    "exp": lambda m, a, b: m["exp"](-a / b),
    "log": lambda m, a, b: m["log"](a / b),
    "log10": lambda m, a, b: 10 * m["log10"](a / b),
    "trig": lambda m, a, b: m["sin"](a) * m["cos"](b),
    "polynomial": lambda m, a, b: 3 * a**2 - 2 * a + 1,
}
OURS = {
    "sqrt": tm.sqrt,
    "exp": tm.exp,
    "log": tm.log,
    "log10": tm.log10,
    "sin": tm.sin,
    "cos": tm.cos,
}
THEIRS = {"sqrt": sqrt, "exp": exp, "log": log, "log10": log10, "sin": sin, "cos": cos}


@pytest.mark.parametrize("name", CASES)
def test_matches_gtc(name):
    formula = CASES[name]
    ours = formula(OURS, tm.measured(1.2, "", 0.03), tm.measured(2.2, "", 0.05))
    theirs = formula(THEIRS, ureal(1.2, 0.03), ureal(2.2, 0.05))
    assert ours.magnitude == pytest.approx(value(theirs), rel=1e-12)
    assert ours.u == pytest.approx(uncertainty(theirs), rel=1e-9)


@pytest.mark.parametrize("name", ["pendulum", "parallel", "exp", "trig", "reused input"])
def test_matches_monte_carlo_when_uncertainty_is_small(name):
    ours = CASES[name](OURS, tm.measured(1.2, "", 0.003), tm.measured(2.2, "", 0.005))
    drawn = tm.monte_carlo(ours, draws=20_000)
    assert drawn.mean == pytest.approx(ours.magnitude, rel=1e-3)
    assert drawn.u == pytest.approx(ours.u, rel=0.03)
