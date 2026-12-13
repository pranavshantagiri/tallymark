"""Faults found in the second review. Each one is kept here so it can't come back."""

import math
import random
import time
from pathlib import Path

import pytest

import tallymark as tm
from tallymark.agent import Session, check_text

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


# -- sources ----------------------------------------------------------------------------


def cite(tmp_path, text, value, unit, quote, u=None, name="d.txt"):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    given = {} if u is None else {"u": u}
    return tm.cited(value, unit, source="s", quote=quote, document=path, **given)


FILING = """(In millions, except per share data)

Net sales  $ 391,035
Net income  93,736
Earnings per share  6.13
Diluted  $ 6.08
"""
FAR = "(in thousands)\n\n\n\n\n\n\nRevenue  1,234\n"

REFUSED = [
    (FILING, 6.13, "million USD", "Earnings per share  6.13"),
    (FILING, 391035, "USD", "Net sales  $ 391,035"),
    (FILING.replace(", except per share data", ""), 6.08, "USD", "Diluted  $ 6.08"),
    (FAR, 1234, "USD", "Revenue  1,234"),
    ("(in thousands)\n\nCash  $ 1,234 Note 5\n", 1234, "USD", "Cash  $ 1,234 Note 5"),
    ("Results ($m)\n\nSales  120\n", 120, "USD", "Sales  120"),
    ("Results, $ million\n\nSales  120\n", 120, "USD", "Sales  120"),
    ("Results in 000s of USD\n\nSales  120\n", 120, "USD", "Sales  120"),
    ("It costs between $5 and $10 million", 5, "USD", "costs between $5 and $10 million"),
    ("It costs $5-10 million", 5, "USD", "It costs $5-10 million"),
    ("There are 5.2bn people", 5.2, "", "There are 5.2bn people"),
    ("It has 10k users", 10, "", "It has 10k users"),
    ("Paid US$5 million", 5, "million EUR", "Paid US$5 million"),
    ("Paid HK$5 million", 5, "million USD", "Paid HK$5 million"),
    ("It holds 5 cubic metres", 5, "m", "It holds 5 cubic metres"),
    ("It holds 5 cubic metres", 5, "", "It holds 5 cubic metres"),
    ("It was 12 degrees Celsius", 12, "degF", "It was 12 degrees Celsius"),
    ("readings " + "123 " * 200, 1e9, "", "readings " + "123 " * 99 + "123"),
    ("The number is " + "9" * 400, 5, "", "The number is " + "9" * 400),
]

ACCEPTED = [
    (FILING, 6.13, "USD", "Earnings per share  6.13"),
    (FILING, 6.08, "USD", "Diluted  $ 6.08"),
    (FILING, 391035, "million USD", "Net sales  $ 391,035"),
    ("Results ($m)\n\nSales  120\n", 120, "million USD", "Sales  120"),
    ("It costs between $5 and $10 million", 5, "million USD", "between $5 and $10 million"),
    ("There are 5.2bn people", 5.2e9, "", "There are 5.2bn people"),
    ("It has 1.2M users", 1.2e6, "", "It has 1.2M users"),
    ("Paid US$5 million", 5, "million USD", "Paid US$5 million"),
    ("It holds 5 cubic metres", 5, "m^3", "It holds 5 cubic metres"),
    ("It weighs 5 pounds", 5, "lb", "It weighs 5 pounds"),
    ("It costs 5 pounds", 5, "GBP", "It costs 5 pounds"),
    ("We sold 40 units", 40, "", "We sold 40 units"),
    ("She has 40 cats", 40, "", "She has 40 cats"),
    ("It is 5 in total", 5, "", "It is 5 in total"),
    ("The pipe is 5 in wide", 5, "inch", "The pipe is 5 in wide"),
    ("It was 12 degrees Celsius", 12, "degC", "It was 12 degrees Celsius"),
]


@pytest.mark.parametrize(("text", "value", "unit", "quote"), REFUSED)
def test_quotes_that_do_not_support_the_number(tmp_path, text, value, unit, quote):
    with pytest.raises(tm.TallymarkError, match="does not support"):
        cite(tmp_path, text, value, unit, quote)


@pytest.mark.parametrize(("text", "value", "unit", "quote"), ACCEPTED)
def test_quotes_that_do_support_the_number(tmp_path, text, value, unit, quote):
    assert cite(tmp_path, text, value, unit, quote).evidence


def test_a_guess_about_the_table_heading_is_noted(tmp_path):
    notes = cite(tmp_path, FILING, 6.08, "USD", "Diluted  $ 6.08").evidence["notes"]
    assert any("exception" in note for note in notes)


@pytest.mark.parametrize(
    ("text", "unit", "right", "wrong"),
    [("mass 5.0 ± 4% kg", "kg", 0.2, 4), ("length 5.0 m ± 0.2 m", "m", 0.2, 0.1)],
)
def test_ways_to_write_an_uncertainty(tmp_path, text, unit, right, wrong):
    assert cite(tmp_path, text, 5, unit, text, u=right).evidence["notes"] == []
    with pytest.raises(tm.TallymarkError, match="uncertainty"):
        cite(tmp_path, text, 5, unit, text, u=wrong)


def test_cells_of_a_table_file_are_not_run_together(tmp_path):
    table = "place,count,wind\nsouth,12345,north\nNorth,1234,x\neast,12,345\n"
    assert cite(tmp_path, table, 12345, "", "south,12345,north", name="t.csv").evidence
    assert cite(tmp_path, table, 1234, "", "North,1234", name="t.csv").evidence
    with pytest.raises(tm.TallymarkError):
        cite(tmp_path, table, 12345, "", "east,12,345", name="t.csv")


def test_web_pages_with_tags_left_open(tmp_path):
    page = "<html><head><title>x</title><body><ul>" + "<li>a" * 20_000 + "<p>It has 48 people"
    start = time.perf_counter()
    assert cite(tmp_path, page, 48, "", "It has 48 people", name="p.html").evidence
    assert time.perf_counter() - start < 5


# -- tools for ai assistants ------------------------------------------------------------


@pytest.fixture
def session(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.txt").write_text("Revenue was $100 million.", encoding="utf-8")
    session = Session(tmp_path / "docs", tmp_path / "out")
    session.cite(100, "million USD", "Revenue was $100 million", "a.txt", "revenue")
    return session


@pytest.mark.parametrize(
    "calculation",
    [
        "R1*(4*10+2)/100",
        "R1/5*(4*10+2)",
        "R1*42/100",
        "R1*(1+2/100)",
        "R1*2**5",
        "R1*365",
        "R1*2*3*7",
        "R1*6*7/10/10",
        "6*(R1*7)/100",
    ],
)
def test_numbers_built_from_small_ones_count_as_guesses(session, calculation):
    assert "(estimated)" in session.compute(calculation)


@pytest.mark.parametrize(
    "calculation",
    ["R1/2", "(R1+R1+R1)/3", "(R1/R1+R1/R1)/4*100", "R1*100", "R1/1000", "(R1/R1)**(1/3)-1", "-R1"],
)
def test_ordinary_arithmetic_is_not_a_guess(session, calculation):
    assert "(cited)" in session.compute(calculation)


def test_typed_numbers_are_listed(session):
    assert "Typed into the calculation: 2" in session.compute("R1/2")
    with pytest.raises(tm.TallymarkError, match="at least one receipt"):
        session.compute("4*10+2")


def test_the_model_cannot_quote_its_own_reports(tmp_path):
    with pytest.raises(tm.TallymarkError, match="inside"):
        Session(tmp_path, tmp_path / "out")
    with pytest.raises(tm.TallymarkError, match="inside"):
        Session(tmp_path, tmp_path)


@pytest.mark.parametrize(
    "name",
    ["//host/share/x.txt", r"\\host\share\x.txt", "C:/Windows/win.ini", "C:x", "/etc/hosts"]
    + ["../a.txt", "a.txt:stream", "a\0.txt"],
)
def test_paths_are_refused_before_they_are_looked_up(session, monkeypatch, name):
    def touched(*_, **__):
        raise AssertionError("the path was looked up")

    monkeypatch.setattr(Path, "resolve", touched)
    with pytest.raises(tm.TallymarkError, match="not one of the documents"):
        session.read(name)


RECEIPTS = {
    "R1": tm.exact(5, "million USD"),
    "R2": tm.exact(5, "m"),
    "R3": tm.exact(-12.5, "percent"),
    "R4": tm.estimated(5, "m", 1),
}


@pytest.mark.parametrize(
    ("text", "supported"),
    [
        ("It costs $5 million [R1]", True),
        ("$5 million in 2025 [R1]", True),
        ("5 metres [R2]", True),
        ("500 cm [R2]", True),
        ("5 kg [R2]", False),
        ("It fell 12.5% [R3]", True),
        ("It rose 12.5% [R3]", False),
    ],
)
def test_numbers_are_compared_with_their_receipts(text, supported):
    check = check_text(text, RECEIPTS)
    assert (len(check.supported), len(check.wrong)) == ((1, 0) if supported else (0, 1))


def test_a_guess_does_not_count_as_supported():
    check = check_text("It is 5 m long [R4]", RECEIPTS)
    assert check.guessed and not check.supported and not check.ok
    assert "only an estimate" in str(check)


@pytest.mark.parametrize(
    "text",
    ["about five million people", "a third of them", "½ of it", "€12,5 million", "_37%_", "10^6"]
    + ["850. ", "sales doubled"],
)
def test_numbers_in_any_form_are_listed(text):
    assert check_text(text, RECEIPTS).without_receipt
