"""Faults found in the second review. Each one is kept here so it can't come back."""

import math
import random

import pytest

import tallymark as tm

m = tm.measured


# -- uncertainty ------------------------------------------------------------------------


def test_a_reading_near_zero_keeps_its_uncertainty():
    tare = m(0.3 - 0.1 - 0.2, "g", 0.02)  # about 1e-17, not exactly 0
    mass = m(12.5, "g", 0.02) - tare
    assert mass.u == pytest.approx(0.02 * math.sqrt(2))


@pytest.mark.parametrize(
    "formula",
    [
        lambda z: z**3,
        lambda z: z + z**3,
        lambda z: z * m(0, "", 1) * m(0, "", 1),
        lambda z: z + 2 * z**2,
    ],
)
def test_curves_that_cancel_up_and_down_are_noticed(formula):
    assert not formula(m(0, "", 1)).u_complete


def test_unrelated_inputs_do_not_hide_a_curve():
    q = m(0, "m", 1)
    total = q + 2 * q**2 / tm.exact(1, "m")
    for _ in range(28):
        total = total + m(1, "m", 1e-3)
    assert not total.u_complete


def test_printing_something_else_first_changes_nothing():
    def build():
        q = m(0, "", 1)
        part = q + 0.248 * q**2
        return part, part * m(3, "", 0.1) + m(1, "", 0.1)

    part, whole = build()
    alone = str(part)
    part, whole = build()
    str(whole)
    assert str(part) == alone
    tm.report(whole, part)
    assert str(part) == alone


@pytest.mark.parametrize("below", [(0.24, 0.6), (0.178, 0.3), (-0.15, 0.6), (1, 0.26)])
def test_dividing_by_something_that_may_be_zero_is_noticed(below):
    x = m(*below[:1], "", below[1])
    assert not (m(1, "", 0.1) / x).u_complete
    assert not (x**-1).u_complete
    assert not (m(2, "", 0.1) * (3 / x) + 1).u_complete
    assert (x / x).u_complete


def test_tan_close_to_ninety_degrees_is_noticed():
    assert not tm.tan(m(80, "degree", 4)).u_complete
    assert tm.tan(m(45, "degree", 1)).u_complete


def test_an_uncertainty_without_a_warning_is_close_to_the_simulated_one():
    rng = random.Random(3)
    steps = [
        lambda a, b: a + b,
        lambda a, b: a - b,
        lambda a, b: a * b,
        lambda a, b: a / b,
        lambda a, b: a**2 + b,
        lambda a, b: tm.sin(a) * b,
        lambda a, b: tm.exp(a / 10) - b,
    ]
    ratios = []
    for _ in range(250):
        x = [m(rng.uniform(-3, 3), "", rng.choice([0.01, 0.05, 0.1, 0.3, 0.6])) for _ in range(3)]
        value = rng.choice(steps)(x[0], x[1])
        for _ in range(rng.randint(0, 2)):
            value = rng.choice(steps)(value, rng.choice(x))
        if value.u_complete and value.u:
            ratios.append(tm.monte_carlo(value, draws=3000).u / value.u)
    ratios.sort()
    assert len(ratios) > 150
    assert ratios[int(0.98 * len(ratios))] < 1.2
    assert ratios[-1] < 2


def test_simulation_says_when_its_spread_means_little():
    result = tm.monte_carlo(1 / m(1, "", 0.3))
    assert result.lopsided
    assert "use this range" in str(result)
    assert not tm.monte_carlo(m(1, "", 0.1) * 2).lopsided


def test_simulation_leaves_out_a_few_draws_without_an_answer():
    result = tm.monte_carlo(tm.sqrt(m(1, "", 0.51)))
    assert 0 < result.no_answer < 0.05 * result.draws
    assert f"Left out: {result.no_answer}" in str(result)
    with pytest.raises(tm.TallymarkError, match="too many"):
        tm.monte_carlo(tm.sqrt(m(1, "", 1)))


# -- reports ----------------------------------------------------------------------------


def saved(tmp_path, *values):
    path = tmp_path / "report.html"
    tm.report(*values).save(path)
    return {finding.status for finding in tm.verify(path).findings}


def test_to_the_power_zero_has_no_unit_and_can_be_saved(tmp_path):
    one = m(5, "kg", 0.1) ** 0
    assert (one.magnitude, one.unit, one.u) == (1, "", 0)
    assert saved(tmp_path, one) <= {"ok", "none"}


def test_reports_with_cancelling_terms_can_be_saved(tmp_path):
    rng = random.Random(8)
    for _ in range(150):
        a, b = m(rng.uniform(1, 1e4), "m", rng.uniform(0.01, 1)), m(rng.uniform(1, 9), "", 0.1)
        k = rng.uniform(0.1, 10)
        for value in (
            (a * k + a) - a * (k + 1),
            (a * b) / b - a,
            a.to("inch") * b - (a * b).to("inch"),
            (a + a * b) - a * b,
        ):
            assert saved(tmp_path, value) <= {"ok", "none"}
