"""Tests for SPEC.md M1 to M11, written rule by rule."""

import copy
import math
import pickle

import numpy as np
import pytest

import tallymark as tm

MAKERS = [tm.measured, tm.assumed, tm.estimated]


def close(
    value: tm.Value, number: float, u: float | None = None, unit: str | None = None
) -> bool:
    ok = value.magnitude == pytest.approx(number, rel=1e-9, abs=1e-12)
    if u is not None:
        ok = ok and value.u == pytest.approx(u, rel=1e-6, abs=1e-12)
    return ok and (unit is None or value.unit == unit)


# M1


def test_plain_numbers_and_constants_do_not_weaken_the_basis():
    x = tm.measured(3, "m", 0.1)
    assert (2 * x).bases == {"measured", "exact"} or (2 * x).bases == {"measured"}
    assert (2 * x).basis == "measured"
    assert (tm.pi * x).basis == "measured"
    assert close(2 * x, 6, 0.2, "m")


def test_exact_values_have_zero_uncertainty():
    assert tm.exact(60, "s").u == 0
    assert tm.pi.u == 0 and tm.pi.basis == "exact"


# M2


def test_the_weakest_basis_wins_and_all_are_kept():
    result = tm.measured(1, "m", 0.1) * tm.assumed(2, "", 0.1)
    assert result.basis == "assumed"
    assert {"measured", "assumed"} <= result.bases
    assert (result * tm.estimated(1)).basis == "estimated"


def test_a_basis_never_gets_stronger():
    guess = tm.estimated(5, "m", 1)
    for step in (
        guess * 2,
        guess + guess,
        guess / guess,
        guess - guess,
        tm.sqrt(guess * guess),
    ):
        assert step.basis == "estimated"


# M4


def test_unknown_uncertainty_is_not_zero():
    unknown, zero = tm.measured(5, "m"), tm.measured(5, "m", 0)
    assert unknown.u is None and not unknown.u_complete
    assert zero.u == 0 and zero.u_complete
    assert "?" in str(unknown) and "?" not in str(zero)


def test_partly_known_uncertainty_is_shown_as_at_least():
    known = tm.measured(10, "m", 1)
    result = known + tm.measured(5, "m")
    assert result.u == pytest.approx(1)
    assert not result.u_complete
    assert len(result.missing_uncertainty) == 1
    assert "at least" in str(result)


# M6


def test_the_same_measurement_is_correlated_with_itself():
    x = tm.measured(5, "m", 0.1)
    assert close(x - x, 0, 0)
    assert close(x / x, 1, 0)
    assert close(x + x, 10, 0.2)
    assert (x.to("cm") - x).u == pytest.approx(0, abs=1e-12)


def test_two_equal_measurements_are_independent():
    a, b = tm.measured(5, "m", 0.1), tm.measured(5, "m", 0.1)
    assert close(a - b, 0, 0.1 * math.sqrt(2))


def test_copies_are_the_same_measurement():
    x = tm.measured(5, "m", 0.1)
    assert (copy.deepcopy(x) - copy.copy(x)).u == 0


# M7


@pytest.mark.parametrize("leave", [float, math.sqrt, int])
def test_leaving_by_accident_is_an_error(leave):
    with pytest.raises(TypeError):
        leave(tm.measured(4, "", 0.1))


def test_leaving_on_purpose_works():
    assert tm.measured(4, "m", 0.1).magnitude == 4.0


def test_pickling_explains_the_alternative():
    with pytest.raises(TypeError, match="report"):
        pickle.dumps(tm.measured(4, "m", 0.1))


# M8


def test_ordering_converts_units():
    assert tm.measured(1, "m") > tm.measured(50, "cm")
    assert tm.measured(1, "m") == tm.measured(100, "cm")
    assert tm.measured(1, "m") >= tm.measured(100, "cm")
    assert tm.measured(1, "m") > 0
    assert tm.measured(50, "percent") == 0.5


def test_different_kinds_of_thing():
    length, time = tm.measured(1, "m"), tm.measured(1, "s")
    assert length != time
    assert length != 1
    assert length != "1 m"
    with pytest.raises(tm.UnitError):
        assert length < time
    with pytest.raises(tm.UnitError):
        assert length < 5


def test_values_are_not_hashable():
    with pytest.raises(TypeError):
        hash(tm.measured(1, "m"))


def test_agree():
    a = tm.measured(10.0, "m", 0.1)
    assert tm.agree(a, tm.measured(10.2, "m", 0.1)).agrees is True
    assert tm.agree(a, tm.measured(10.5, "m", 0.1)).agrees is False
    assert tm.agree(a, tm.measured(1020, "cm", 10)).agrees is True
    assert tm.agree(a, tm.measured(10.0, "m")).agrees is None
    with pytest.raises(tm.TallymarkError, match="can't tell"):
        bool(tm.agree(a, tm.measured(10.0, "m")))


def test_agree_keeps_correlation():
    # Both readings come from the same ruler offset, so their difference is certain.
    offset = tm.measured(0, "m", 1)
    assert tm.agree(offset + tm.exact(1, "m"), offset + tm.exact(2, "m")).agrees is False


def test_agree_without_uncertainty_allows_for_rounding():
    assert tm.agree(tm.exact(0.1) + tm.exact(0.2), 0.3).agrees is True


# M9


def test_temperatures():
    a, b = tm.measured(25, "degC", 0.3), tm.measured(20, "degC", 0.4)
    assert close(a - b, 5, 0.5)
    assert close((a - b).to("kelvin"), 5, 0.5)
    assert close(a.to("kelvin"), 298.15, 0.3)
    assert close(a.to("degF"), 77, 0.54)
    for bad in (lambda: a + b, lambda: a * 2, lambda: 2 * a, lambda: a / b, lambda: a**2):
        with pytest.raises(tm.UnitError, match="kelvin"):
            bad()
    with pytest.raises(tm.UnitError):
        -a
    with pytest.raises(tm.UnitError):
        a + 5


# M10


def test_functions_check_their_input():
    length = tm.measured(2, "m", 0.1)
    for f in (tm.exp, tm.log, tm.log10, tm.sin, tm.asin):
        with pytest.raises(tm.UnitError):
            f(length)
    assert close(tm.exp(tm.exact(5, "percent")), math.exp(0.05))
    assert close(tm.sin(tm.exact(30, "degree")), 0.5)
    assert close(tm.cos(tm.exact(math.pi)), -1)
    assert close(tm.asin(1).to("degree"), 90)
    assert close(tm.sqrt(tm.measured(9, "m^2", 0.6)), 3, 0.1, "m")
    assert close(tm.sqrt(16), 4)


# M11


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_numbers_must_be_finite(bad):
    with pytest.raises(tm.TallymarkError):
        tm.measured(bad, "m")
    with pytest.raises(tm.TallymarkError):
        tm.measured(1, "m", bad)
    with pytest.raises(tm.TallymarkError):
        tm.measured(1, "m", 0.1) * bad


@pytest.mark.parametrize("bad", [[1, 2], np.array([1.0]), "5", True, None, 1j])
def test_only_single_real_numbers(bad):
    with pytest.raises(TypeError):
        tm.measured(bad, "m")
    with pytest.raises(TypeError):
        tm.measured(1, "", 0.1) * bad


def test_numpy_numbers_work_on_both_sides():
    x = tm.measured(2, "m", 0.1)
    assert close(np.float64(3) * x, 6, 0.3, "m")
    assert close(x * np.int64(3), 6, 0.3, "m")
    assert close(np.float32(1) / x, 0.5, 0.025)


def test_results_that_do_not_exist():
    x = tm.measured(2, "", 0.1)
    for bad in (
        lambda: x / 0,
        lambda: 1 / (x - x),
        lambda: (-x) ** 0.5,
        lambda: tm.log(x - x),
        lambda: tm.exp(x * 1e6),
        lambda: tm.exact(1e200) * 1e200,
        lambda: tm.sqrt(tm.measured(0, "", 1)),
        lambda: tm.asin(tm.measured(1, "", 0.1)),
    ):
        with pytest.raises(tm.TallymarkError):
            bad()


# M13


def test_level_points_are_not_reported_as_certain():
    zero = tm.measured(0, "m", 1)
    for level in (
        zero**2,
        zero * zero,
        zero * tm.measured(0, "s", 1),
        tm.cos(tm.measured(0, "degree", 5)),
    ):
        assert not level.u_complete, level
        assert "?" in str(level)
    assert "monte_carlo" in str(tm.explain(zero**2))


def test_real_certainty_is_still_allowed():
    zero, two = tm.measured(0, "m", 1), tm.measured(2, "m", 1)
    assert (zero * 0).u_complete
    assert (two - two).u_complete
    assert (tm.measured(2, "", 1) ** 0).u_complete
    assert (zero * two).u == pytest.approx(2)


def test_monte_carlo_sees_what_the_usual_method_misses():
    result = tm.monte_carlo(tm.measured(0, "m", 1) ** 2, draws=20_000)
    assert result.mean == pytest.approx(1, rel=0.05)
    assert result.u == pytest.approx(math.sqrt(2), rel=0.05)
    assert result.unit == "m²"


def test_monte_carlo_is_repeatable():
    x = tm.measured(2, "m", 0.1) ** 2
    assert tm.monte_carlo(x, seed=1) == tm.monte_carlo(x, seed=1)


# Units in ordinary use


def test_percent_behaves_like_a_number():
    rate, money = tm.assumed(5, "percent", 0), tm.measured(200, "USD", 0)
    assert close(rate * money, 10, 0, "USD")
    assert close((1 + rate) ** 2, 1.1025, 0, "")
    assert close(1 - rate, 0.95)
    assert close(rate - 1, -0.95)
    assert close(2 * rate, 10, 0, "%")
    assert close(money / rate, 4000, 0, "USD")
    assert close(rate / rate, 1, 0, "")
    assert close(rate**2, 0.0025)


def test_money():
    assert close(
        tm.exact(3, "million USD") + tm.exact(500, "thousand USD"), 3.5, 0, "million USD"
    )
    with pytest.raises(tm.UnitError):
        tm.exact(1, "USD") + tm.exact(1, "EUR")


def test_mixed_units_of_one_kind_collapse():
    assert close(tm.exact(5, "m") / tm.exact(2, "mm"), 2500, 0, "")
    assert close(tm.exact(60, "km/hour") * tm.exact(30, "min").to("hour"), 30, 0, "km")


def test_adding_zero_and_sum():
    x = tm.measured(1, "m", 0.1)
    assert close(sum([x, x]), 2, 0.2, "m")
    assert close(0 - x, -1, 0.1, "m")
    assert close(x - 0, 1, 0.1, "m")


def test_signs():
    x = tm.measured(-2, "m", 0.1)
    assert close(-x, 2, 0.1) and close(+x, -2, 0.1) and close(abs(x), 2, 0.1)
    assert close(abs(-x), 2, 0.1)


@pytest.mark.parametrize("text", ["metrs", "10 m", "m/", "__import__('os')", "m" * 500, "§"])
def test_bad_units_are_explained(text):
    with pytest.raises(tm.UnitError):
        tm.measured(1, text)


def test_the_usual_mix_up_of_arguments_is_explained():
    with pytest.raises(TypeError, match="value, unit, uncertainty"):
        tm.measured(1.2, 0.002)
    with pytest.raises(tm.TallymarkError, match="negative"):
        tm.measured(1, "m", -0.1)


def test_a_long_chain_does_not_overflow_the_stack():
    x = tm.measured(1, "m", 0.01)
    total = x
    for _ in range(5000):
        total = total + x
    assert close(total, 5001, 50.01)
    assert total.basis == "measured"
    assert len(total.leaves) == 1
    assert str(tm.explain(total))
