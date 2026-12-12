"""Tests for SPEC.md M3, M5 and M14."""

import inspect
import math

import pytest

import tallymark as tm


@tm.model(valid={"reynolds": (4e3, 1e5)}, source="Blasius")
def friction_factor(reynolds):
    """Friction in a smooth pipe."""
    return 0.316 * reynolds**-0.25


@tm.model(valid={"speed": (1, 10, "m/s")}, source="made up")
def drag(speed, area=tm.exact(2, "m^2")):
    return speed**2 * area


def verdicts(value):
    return [w.verdict for w in value.warnings]


# M5


@pytest.mark.parametrize(
    ("x", "u", "expected"),
    [
        (50_000, 10, []),
        (4_000, 0, []),
        (100_000, 0, []),
        (3_999, 0, ["outside"]),
        (100_001, 0, ["outside"]),
        (4_100, 49, []),
        (4_100, 51, ["borderline"]),
        (99_900, 51, ["borderline"]),
        (3_990, 500, ["outside"]),
    ],
)
def test_verdicts(x, u, expected):
    assert verdicts(friction_factor(tm.measured(x, "", u))) == expected
    if u == 0:
        assert verdicts(friction_factor(x)) == expected


def test_limits_convert_units():
    assert not drag(tm.measured(360, "cm/s", 1)).warnings
    assert verdicts(drag(tm.measured(50, "km/hour", 1))) == ["outside"]
    assert not drag(tm.measured(1000, "cm/s", 0)).warnings
    assert not drag(tm.exact(0.1, "m/s") * 10).warnings


def test_limits_on_temperature():
    @tm.model(valid={"t": (0, 100, "degC")})
    def f(t):
        return t.to("kelvin")

    assert not f(tm.measured(300, "kelvin", 1)).warnings
    assert verdicts(f(tm.measured(400, "kelvin", 1))) == ["outside"]


def test_one_sided_limits():
    @tm.model(valid={"a": (0, None), "b": (None, 5)})
    def f(a, b):
        return a + b

    assert not f(1e9, -1e9).warnings
    assert [w.input for w in f(-1, 6).warnings] == ["a", "b"]


def test_choices():
    @tm.model(valid={"gas": ["air", "nitrogen"]})
    def f(gas, x):
        return x * 2

    assert not f("air", 1).warnings
    assert verdicts(f("helium", 1)) == ["outside"]
    with pytest.raises(TypeError):
        f(5, 1)


def test_an_input_that_was_not_given_is_unknown():
    @tm.model(valid={"x": (0, 1)})
    def f(y, x=None):
        return y

    result = f(tm.measured(1, "m", 0.1))
    assert verdicts(result) == ["unknown"]
    assert not result.extrapolated
    assert "limits not checked" in str(result)


# M3


def test_the_flag_sticks():
    f = friction_factor(tm.measured(2000, "", 30))
    assert f.extrapolated and f.basis == "cited"
    later = (((f * 2) + 1) ** 2 - 3).to("percent") / tm.measured(5, "m", 1)
    assert later.extrapolated
    assert "extrapolated" in str(later)
    assert len(later.warnings) == 1


def test_the_flag_sticks_even_when_the_formula_returns_plain_numbers():
    @tm.model(valid={"x": (0, 1)})
    def inner(x):
        return x * 1.0

    @tm.model()
    def outer(x):
        return 3.0

    result = outer(inner(tm.estimated(5, "", 1)))
    assert result.extrapolated
    assert result.basis == "estimated"


def test_strict_stops_the_calculation():
    calls = []

    @tm.model(valid={"x": (0, 1)}, strict=True)
    def f(x):
        calls.append(x)
        return x

    with pytest.raises(tm.OutOfRangeError, match="valid range"):
        f(2)
    assert calls == []
    assert verdicts(f(tm.measured(0.99, "", 0.1))) == ["borderline"]


# M14


@pytest.mark.parametrize(
    "valid",
    [
        {},
        {"nope": (0, 1)},
        {"x": (1, 0)},
        {"x": (None, None)},
        {"x": (0,)},
        {"x": 5},
        {"x": []},
        {"x": [1, 2]},
        {"x": (0, 1, "metrs")},
        {"x": (0, math.nan)},
    ],
)
def test_bad_limits_fail_when_the_formula_is_defined(valid):
    with pytest.raises(tm.TallymarkError):

        @tm.model(valid=valid)
        def f(x):
            return x


def test_forgetting_the_brackets_is_explained():
    with pytest.raises(TypeError, match="brackets"):

        @tm.model
        def f(x):
            return x


def test_a_plain_number_needs_a_unit_when_the_limit_has_one():
    with pytest.raises(tm.UnitError, match="tm.assumed"):
        drag(5)
    with pytest.raises(tm.UnitError):
        drag(tm.measured(5, "kg"))


def test_basis_depends_on_having_a_source():
    @tm.model()
    def unsourced(x):
        return x * 2

    assert friction_factor(tm.measured(5000, "", 1)).basis == "cited"
    assert unsourced(tm.measured(5000, "", 1)).basis == "assumed"
    assert friction_factor(tm.estimated(5000, "", 1)).basis == "estimated"


def test_plain_results_lose_their_uncertainty_and_say_so():
    @tm.model()
    def f(x):
        return x.magnitude * 2

    result = f(tm.measured(5, "m", 1))
    assert not result.u_complete and result.u is None
    assert "not recorded" in str(tm.explain(result))
    assert f(tm.exact(5, "m")).u == 0


def test_every_way_of_calling():
    x = tm.measured(5, "m/s", 0.1)
    expected = drag(x).magnitude
    area = tm.exact(2, "m^2")
    for result in (drag(speed=x), drag(x, area), drag(area=area, speed=x)):
        assert result.magnitude == expected
    assert drag(x).call.unchecked == ("area",)


def test_star_arguments():
    @tm.model()
    def total(*parts, **more):
        return sum(parts) + more["last"]

    result = total(tm.estimated(1), tm.measured(2), last=tm.measured(3))
    assert result.magnitude == 6
    assert list(result.call.arguments) == ["parts[0]", "parts[1]", "last"]


def test_the_function_still_looks_like_itself():
    assert friction_factor.__doc__ == "Friction in a smooth pipe."
    assert list(inspect.signature(friction_factor).parameters) == ["reynolds"]


@pytest.mark.parametrize("bad", [None, (1, 2), "5", True])
def test_must_return_one_number(bad):
    @tm.model()
    def f(x):
        return bad

    with pytest.raises(TypeError, match="one number"):
        f(1)


def test_formulas_inside_formulas():
    @tm.model(source="Darcy-Weisbach")
    def loss(reynolds):
        return friction_factor(reynolds) * 10

    result = loss(tm.measured(2000, "", 30))
    assert result.extrapolated
    assert result.u == pytest.approx(10 * friction_factor(tm.measured(2000, "", 30)).u)
