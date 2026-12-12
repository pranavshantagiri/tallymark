"""Faults found by an independent review. Each one must stay fixed."""

import math
import time

import pytest
import test_report
from test_report import leaf, save, status, tamper

import tallymark as tm
from tallymark import cli

m = tm.measured


# Numbers that looked certain or equal, and were not


def test_agree_does_not_depend_on_the_size_of_the_units():
    joule, ev = m(1.0, "J", 0.01), m(1.2e19, "eV", 1e17)
    assert tm.agree(joule, ev).agrees is False
    assert tm.agree(ev, joule).agrees is False
    assert tm.agree(m(4.2, "light_year", 0.01), m(3e16, "m", 1e14)).agrees is False
    assert tm.agree(m(1.0, "J", 0.01), m(6.242e18, "eV", 1e16)).agrees is True


def sharply_curved():
    x = m(1, "", 0.1)
    angle = m(45, "degree", 2)
    r = m(50, "ohm", 5)
    yield tm.sin(m(90, "degree", 5))
    yield tm.cos(m(180, "degree", 5))
    yield x + 1 / x
    yield tm.exact(20, "m/s") ** 2 * tm.sin(2 * angle) / tm.exact(9.81, "m/s^2")
    yield tm.exact(10, "V") ** 2 * r / (r + tm.exact(50, "ohm")) ** 2
    yield m(0.001, "", 1) ** 2
    yield m(0, "m", 1) * m(0, "m", 1)
    yield m(0, "m", 1) ** 2 - m(0, "m", 1) ** 2


@pytest.mark.parametrize("i", range(8))
def test_sharp_curves_never_look_certain(i):
    value = list(sharply_curved())[i]
    assert not value.u_complete
    assert value.u is None or value.u > 0
    assert "?" in str(value) or "at least" in str(value)
    assert "monte_carlo" in str(tm.explain(value))
    assert "monte_carlo" in str(tm.budget(value))
    other = tm.measured(value.magnitude + 1, value.unit, 1e-9)
    assert tm.agree(value, other).agrees is None


def test_ordinary_formulas_are_not_called_curved():
    length, period = m(1.2, "m", 0.002), m(2.2, "s", 0.05)
    x = m(5, "m", 0.1)
    for value in (
        4 * tm.pi**2 * length / period**2,
        x - x,
        x / x,
        x - x.to("inch").to("m"),
        m(1e9, "m", 1) - m(1e9, "m", 1).to("cm"),
        m(25, "degC", 0.5) - m(20, "degC", 0.5),
        x * 0,
        tm.exp(m(1, "", 0.1)),
        1 / m(1, "", 0.1),  # at 0.2 the real spread is 23% wider
        tm.sin(m(30, "degree", 3)),
    ):
        assert value.u_complete, value


def test_cancelling_is_described_correctly():
    x = m(5, "m", 0.1)
    assert "cancel out" in str(tm.budget(x - x))
    assert "exact" in str(tm.budget(tm.exact(1) * 2))


def test_monte_carlo_keeps_the_doubts():
    with pytest.raises(tm.TallymarkError, match="nothing to vary"):
        tm.monte_carlo(m(5, "m"))
    known, unknown = m(5, "m", 0.1), m(2, "m")
    result = tm.monte_carlo(known * unknown)
    assert "at least" in str(result) and "unknown" in str(result)

    @tm.model(valid={"x": (0, 1)}, source="s")
    def f(x):
        return x * 2

    assert "extrapolated" in str(tm.monte_carlo(f(m(5, "", 0.1))))


def test_formatting_keeps_the_doubts():
    assert f"{m(5, 'm'):.2f}" == "5.00 ± ? m"
    assert f"{m(5, 'm') + m(1, 'm', 0.1):.2f}" == "6.00 ± at least 0.10 m"
    assert f"{m(0, 'm', 1) ** 2:.2f}" == "0.00 ± ? m²"


def test_tiny_uncertainties_are_shown():
    caesium = m(9192631770, "1/s", 1e-6)
    assert "±" in str(caesium) and "±" in str(caesium * 2)


def test_a_check_mentions_that_the_uncertainty_is_not_known():
    @tm.model(valid={"x": (4000, 1e5)})
    def f(x):
        return x * 1

    assert "its uncertainty is not known" in str(tm.explain(f(m(4000))))


def test_turns_and_hertz_are_not_mixed_silently():
    with pytest.raises(tm.UnitError, match="ambiguous"):
        m(60, "rpm").to("Hz")
    with pytest.raises(tm.UnitError):
        m(1, "Hz").to("rad/s")
    assert m(60, "rpm").to("turn/s").magnitude == pytest.approx(1)
    assert m(60, "rpm").to("rad/s").magnitude == pytest.approx(2 * math.pi)


# Receipts lost inside lists


def test_values_inside_lists_keep_their_receipts():
    @tm.model(source="lab")
    def average(xs):
        return sum(x.magnitude for x in xs) / len(xs)

    for xs in (
        [tm.estimated(5, "", 2), tm.estimated(7)],
        (tm.estimated(5), tm.measured(7)),
        {"a": tm.estimated(5), "b": tm.measured(7)}.values(),
    ):
        result = average(list(xs))
        assert result.basis == "estimated"
        assert not result.u_complete and result.u is None
        assert "xs[0]" in str(tm.explain(result))

    @tm.model()
    def nested(data):
        return 1.0

    assert nested({"a": [[tm.estimated(1)]]}).basis == "estimated"


# Ordinary work that never finished


def within(seconds, action):
    start = time.perf_counter()
    result = action()
    assert time.perf_counter() - start < seconds
    return result


def test_loops_finish():
    def interest():
        y, r = m(1000, "USD", 10), tm.assumed(5, "percent", 0.5)
        for _ in range(60):
            y = y + y * r
        return y, str(tm.explain(y)), str(tm.budget(y))

    total, explanation, _ = within(5, interest)
    assert total.magnitude == pytest.approx(1000 * 1.05**60)
    assert len(explanation) < 5000

    def newton():
        a = m(2, "", 0.01)
        x = a / 2
        for _ in range(40):
            x = (x + a / x) / 2
        return x

    root = within(5, newton)
    assert root.magnitude == pytest.approx(2**0.5)
    assert root.u == pytest.approx(0.01 / (2 * 2**0.5), rel=1e-6)

    def doubling():
        y = tm.exact(1, "m")
        for _ in range(60):
            y = y + y
        return str(tm.explain(y))

    assert len(within(5, doubling)) < 5000


# Reports


def divide(record, value):
    next(n for n in record["nodes"] if n["op"] == "/")["value"] = value


def test_large_inputs_do_not_excuse_wrong_arithmetic(tmp_path):
    per_molecule = m(12, "g/mol", 0.1) / tm.exact(6.02214076e23, "1/mol")
    path = save(tmp_path, per_molecule)
    assert status(path)["Arithmetic"] == "ok"
    tamper(path, lambda r: divide(r, 1e9), rehash=True)
    assert status(path)["Arithmetic"] == "problem"
    path = save(tmp_path, per_molecule)
    tamper(path, lambda r: divide(r, 1.99e-23), rehash=True)
    assert status(path)["Arithmetic"] == "problem"


@pytest.mark.parametrize(
    "value",
    [
        lambda: m(8, "m", 0.1) ** (1 / 3),
        lambda: m(8, "m", 0.1) ** (1 / 7) / m(2, "s", 0.1) ** 1.23456789,
        lambda: m(8, "m", 0.1, source="line one\r\nline two", name="a\rb") * 2,
    ],
)
def test_honest_reports_pass(tmp_path, value):
    path = save(tmp_path, value(), title="One\r\nTwo", notes="a\r\nb\rc")
    assert set(status(path).values()) == {"ok"}


def test_a_report_that_could_not_be_checked_is_never_saved():
    with pytest.raises(tm.TallymarkError, match="characters"):
        tm.report(m(1, "m", 0.1), notes="x" * 20_000)
    with pytest.raises(tm.TallymarkError):
        tm.report((m(1.001, "m", 0.001) ** 80) ** 2)


def test_another_version_is_not_reported_as_fine(tmp_path):
    path = save(tmp_path, m(2, "m", 0.1) * 1)
    tamper(path, lambda r: r.update(made_with="0.0.9"), rehash=True)
    page = path.read_text(encoding="utf-8").replace("2.00 ± 0.10 m", "9.00 ± 0.01 m")
    path.write_text(page, encoding="utf-8", newline="\n")
    assert status(path)["Page"] == "not checked"
    assert cli.main(["verify", str(path)]) == cli.NOT_ALL_CHECKED


def chain(record, op, count, unit="meter", value=1.0):
    """Replace the calculation with a chain in which each step uses the one before twice."""
    first = {
        "op": "leaf", "value": 1.0, "u": 0.1, "u_stated": True, "unit": "meter", "name": None,
        "inputs": [], "basis": "measured", "source": None, "evidence": None,
    }  # fmt: skip
    step = {"op": op, "value": value, "u": 0.1, "u_stated": True, "unit": unit, "name": None}
    record["nodes"] = [first] + [
        {**step, "inputs": [{"node": i}, {"node": i}]} for i in range(count)
    ]
    record["results"] = [count]


HOSTILE = {
    "underscores in a unit": lambda r: leaf(r, "speed").update(unit="1_0**1_0**1_0**1_0"),
    "doubling in the wrong unit": lambda r: chain(r, "+", 60, unit="second"),
    "unnamed doubling": lambda r: chain(r, "+", 60),
    "the same result many times": lambda r: r.update(results=r["results"] * 20_000),
    "two plain numbers": lambda r: r["nodes"][-2].update(
        op="+", inputs=[{"number": 1}, {"number": 2}]
    ),
    "a list as a name": lambda r: [
        c.update(input=["re"]) for n in r["nodes"] for c in n.get("call", {}).get("checks", [])
    ],
    "a broken character in the hash": lambda r: r.update(hash="\ud800"),
    "a huge unit": lambda r: leaf(r, "speed").update(unit="yottameter ** 100"),
    "a logarithmic unit": lambda r: leaf(r, "speed").update(unit="decibelmilliwatt"),
}


@pytest.mark.parametrize("name", HOSTILE)
def test_hostile_reports_neither_hang_nor_crash(tmp_path, name):
    path = save(tmp_path, *test_report.sample())
    tamper(path, HOSTILE[name], rehash=name != "a broken character in the hash")

    def check():
        return cli.main(["verify", str(path)])

    assert within(10, check) in (cli.PROBLEM_FOUND, cli.UNREADABLE)


def test_logarithmic_units_are_refused():
    with pytest.raises(tm.UnitError, match="logarithmic"):
        m(30, "dBm", 1)


# Quotes


def cite(tmp_path, text, value, unit, quote=None, name="d.txt", u=None):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    return tm.cited(value, unit, u, source="d", quote=quote or text, document=path)


@pytest.mark.parametrize(
    ("text", "value", "unit", "quote"),
    [
        ("The budget is $1.2 trillion", 1.2, "USD", None),
        ("The grant was £5m", 5, "GBP", None),
        ("A $3-million grant", 3, "USD", None),
        ("Revenue (in millions) $1,234", 1234, "USD", None),
        ("Revenue was $1.2 million", 1.2, "USD", "Revenue was $1.2"),
        ("It grew by 5 percent", 5, "", "It grew by 5"),
        ("est 0,25 mm", 25, "mm", None),
        ("widths of 10 – 20 mm", -20, "mm", None),
        ("- 12 people attended", -12, "", None),
        ("minus 5 °C outside", 5, "degC", None),
        ("6.02 × 10^23 per mole", 6.02, "", None),
        ("A mass of 5 kg", 5, "", None),
        ("A mass of 5 kg", 5, "m", None),
        ("It cost 5 €", 5, "USD", None),
        ("It cost 5 euros", 5, "USD", None),
        ("It was 5^2 units", 5, "", None),
    ],
)
def test_quotes_that_say_something_else_are_refused(tmp_path, text, value, unit, quote):
    with pytest.raises(tm.SourceError):
        cite(tmp_path, text, value, unit, quote)


@pytest.mark.parametrize(
    ("text", "value", "unit"),
    [
        ("The budget is $1.2 trillion", 1_200_000, "million USD"),
        ("The grant was £5m", 5, "million GBP"),
        ("A $3-million grant", 3, "million USD"),
        ("Revenue (in millions) $1,234", 1234, "million USD"),
        ("widths of 10 – 20 mm", 20, "mm"),
        ("- 12 people attended", 12, ""),
        ("minus 5 °C outside", -5, "degC"),
        ("6.02 × 10^23 per mole", 6.02e23, "1/mol"),
        ("6.02 × 10²³ per mole", 6.02e23, "1/mol"),
        ("A mass of 5 kg", 5, "kg"),
        ("It cost 5 €", 5, "EUR"),
        ("a rate of ₹2 crore", 20, "million INR"),
        ("The speed was 12 km per hour", 12, "km/hour"),
        ("It took 5 in total", 5, ""),
    ],
)
def test_quotes_that_support_the_number(tmp_path, text, value, unit):
    assert cite(tmp_path, text, value, unit).evidence


def test_brackets_and_split_numbers(tmp_path):
    assert cite(tmp_path, "Net income was (1,234)", -1234, "").evidence["notes"] == []
    assert "negative" in cite(tmp_path, "Net income was (1,234)", 1234, "").evidence["notes"][0]
    population = "The population is 1 234 567 now"
    assert cite(tmp_path, population, 1234567, "").evidence["notes"] == []
    assert "longer" in str(cite(tmp_path, population, 567, "").evidence["notes"])
    assert cite(tmp_path, "The population is 1\u202f234\u202f567 now", 1234567, "")


def test_a_stated_uncertainty_must_match(tmp_path):
    text = "Length was 5.0 ± 0.2 m"
    assert cite(tmp_path, text, 5, "m", u=0.2).evidence["notes"] == []
    with pytest.raises(tm.SourceError, match="uncertainty"):
        cite(tmp_path, text, 5, "m", u=0.001)
    assert "uncertainty" in str(cite(tmp_path, "Length was 5 m", 5, "m", u=0.1).evidence["notes"])


def test_html_footnotes_hidden_text_and_tables(tmp_path):
    page = (
        "<html><head><title>Debt 9 USD</title></head><body><p>The load is 5<sup>2</sup> kg</p>"
        "<div style='display: none'>Debt was 7 USD</div><ix:hidden>Cash was 8 USD</ix:hidden>"
        "<p>(in thousands)</p><table><tr><td>Sales</td><td>1,200</td><td>1,100</td></tr>"
        "<tr><td>Area</td><td>3 m<sup>2</sup></td></tr></table></body></html>"
    )
    for value, unit, quote in (
        (52, "kg", "The load is 52 kg"),
        (5, "kg", "The load is 5"),
        (7, "USD", "Debt was 7 USD"),
        (8, "USD", "Cash was 8 USD"),
        (9, "USD", "Debt 9 USD"),
        (1200, "USD", "Sales 1,200"),
    ):
        with pytest.raises(tm.SourceError):
            cite(tmp_path, page, value, unit, quote, "d.html")
    assert cite(tmp_path, page, 1200, "thousand USD", "Sales 1,200", "d.html")
    assert cite(tmp_path, page, 3, "m^2", "Area 3 m^2", "d.html")


def test_a_table_heading_does_not_affect_sentences(tmp_path):
    text = "Figures in thousands\nSales 1,200\nThe firm paid $75 for the sign.\n"
    assert cite(tmp_path, text, 75, "USD", "The firm paid $75 for the sign")
    with pytest.raises(tm.SourceError, match="thousands"):
        cite(tmp_path, text, 1200, "USD", "Sales 1,200")


def test_the_heading_can_state_the_currency(tmp_path):
    text = "In thousands of US dollars.\n\nSales 1,200 1,100\n"
    assert cite(tmp_path, text, 1200, "thousand USD", "Sales 1,200").evidence["notes"] == []
    with pytest.raises(tm.SourceError, match="not EUR"):
        cite(tmp_path, text, 1200, "thousand EUR", "Sales 1,200")
    euros = "(€ in millions)\nSales 1,200\n"
    assert cite(tmp_path, euros, 1200, "million EUR", "Sales 1,200").evidence["notes"] == []
