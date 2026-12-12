"""Rules that must hold for any input."""

import pytest
from hypothesis import given
from hypothesis import strategies as st

import tallymark as tm
from tallymark.value import BASES

# Up to 10% uncertain. Beyond that many formulas really are too curved, which test_review covers.
numbers = st.floats(10, 1000)
spreads = st.floats(0.001, 1)
makers = st.sampled_from([tm.measured, tm.assumed, tm.estimated])


@st.composite
def values(draw, unit="m"):
    u = draw(st.one_of(st.none(), spreads))
    return draw(makers)(draw(numbers), unit, u)


@given(values(), values(), st.sampled_from(["+", "-", "*", "/"]))
def test_receipts_survive_every_operation(a, b, op):
    result = {"+": a + b, "-": a - b, "*": a * b, "/": a / b}[op]
    weakest = max(a.basis, b.basis, key=BASES.index)
    assert result.basis == weakest
    assert {id(x) for x in result.leaves} == {id(a), id(b)}
    assert result.u_complete == (a.u_complete and b.u_complete)


@given(values(), values())
def test_order_does_not_matter(a, b):
    assert (a + b).magnitude == pytest.approx((b + a).magnitude)
    assert (a * b).magnitude == pytest.approx((b * a).magnitude)


@given(numbers, spreads)
def test_converting_there_and_back_changes_nothing(x, u):
    a = tm.measured(x, "m", u)
    b = a.to("ft").to("m")
    assert b.magnitude == pytest.approx(x)
    assert b.u == pytest.approx(u)
    assert (a - b).u == pytest.approx(0, abs=1e-9 * u)


@given(numbers, spreads, numbers, spreads)
def test_units_do_not_affect_the_physics(x, ux, t, ut):
    d, t_ = tm.measured(x, "km", ux), tm.measured(t, "hour", ut)
    a = d / t_
    b = d.to("m") / t_.to("s")
    assert a.to("m/s").magnitude == pytest.approx(b.magnitude)
    assert a.to("m/s").u == pytest.approx(b.u)


@given(numbers, spreads, numbers, spreads)
def test_budget_adds_up_to_100(x, ux, y, uy):
    a, b = tm.measured(x, "m", ux), tm.measured(y, "s", uy)
    assert sum(s.percent for s in tm.budget(a / b**2).shares) == pytest.approx(100)
