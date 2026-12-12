"""Tests for "source matched" in SPEC.md M12."""

import pytest

import tallymark as tm
from tallymark.sources import find_numbers

TEXT = """Annual report 2025

Revenue was $1.2 million in 2025, up from $0.9 million
in 2024. Operating costs were (340) thousand dollars.
Margin reached 12.5% for the year.
Table in thousands: Payroll 1,234.5
The pipe is 5 km long and 40 mm wide.
Net cash: -250 EUR. Loss of ($75) recorded.
India office spent ₹12,34,567 on rent.
The gap was 5–10 mm. Version 3.4.2 shipped.
"""


@pytest.fixture
def document(tmp_path):
    path = tmp_path / "report.txt"
    path.write_text(TEXT, encoding="utf-8")
    return path


def cite(document, value, unit, quote):
    return tm.cited(value, unit, source="report", quote=quote, document=document)


@pytest.mark.parametrize(
    ("value", "unit", "quote"),
    [
        (1.2, "million USD", "Revenue was $1.2 million in 2025"),
        (1200, "thousand USD", "Revenue was $1.2 million in 2025"),
        (1_200_000, "USD", "Revenue was $1.2 million in 2025"),
        (0.9, "million USD", "up from $0.9 million in 2024"),
        (12.5, "percent", "Margin reached 12.5%"),
        (0.125, "", "Margin reached 12.5%"),
        (5, "km", "The pipe is 5 km long"),
        (40, "mm", "40 mm wide"),
        (-250, "EUR", "Net cash: -250 EUR"),
        (-75, "USD", "Loss of ($75) recorded"),
        (1234567, "INR", "India office spent ₹12,34,567"),
    ],
)
def test_supported(document, value, unit, quote):
    found = cite(document, value, unit, quote).evidence
    assert found["notes"] == []


def test_line_numbers(document):
    assert cite(document, 12.5, "percent", "Margin reached 12.5%").evidence["line"] == 5
    assert cite(document, 0.9, "million USD", "from $0.9 million in 2024").evidence["line"] == 3


@pytest.mark.parametrize(
    ("value", "unit", "quote", "why"),
    [
        (1.3, "million USD", "Revenue was $1.2 million in 2025", "does not contain"),
        (1.2, "USD", "Revenue was $1.2 million in 2025", "multiples"),
        (1.2, "billion USD", "Revenue was $1.2 million in 2025", "multiples"),
        (1.2, "million EUR", "Revenue was $1.2 million in 2025", "USD"),
        (12.5, "", "Margin reached 12.5%", "percentage"),
        (5, "m", "The pipe is 5 km long", "km"),
        (1.2, "million USD", "Revenue was $1.2 million in 2024", "not in"),
        (1.2, "million USD", "Sales were $1.2 million", "not in"),
        (250, "EUR", "Net cash: -250 EUR", "does not contain"),
        (0.2, "million USD", "Revenue was $1.2 million", "does not contain"),
        (1.2, "", "Revenue was $1.2 million", ""),
        (3.4, "", "Version 3.4.2 shipped", "does not contain"),
    ],
)
def test_refused(document, value, unit, quote, why):
    with pytest.raises(tm.SourceError, match=why):
        cite(document, value, unit, quote)


@pytest.mark.parametrize("quote", ["1.2", "$1.2", "", "in 5", "x" * 2000])
def test_quotes_must_say_something(document, quote):
    with pytest.raises(tm.SourceError):
        cite(document, 1.2, "million USD", quote)


def test_a_quote_may_not_cut_a_number_short(document):
    # "5 k" of "5 km", "12" of "12.5%" and "234.5" of "1,234.5" would all change the meaning.
    for value, quote in [
        (12, "Margin reached 12"),
        (234.5, "234.5 The pipe"),
        (5, "The pipe is 5 k"),
    ]:
        with pytest.raises(tm.SourceError):
            cite(document, value, "", quote)


def test_what_can_not_be_confirmed_is_noted(document):
    notes = cite(document, 1234.5, "thousand USD", "Payroll 1,234.5").evidence["notes"]
    assert any("thousand" in note for note in notes)
    assert cite(document, 2025, "", "Annual report 2025").evidence["notes"] == []


def test_spacing_and_dashes_do_not_matter(document):
    quote = "Revenue   was $1.2 million\nin 2025,  up from"
    assert cite(document, 1.2, "million USD", quote)
    assert cite(document, 5, "mm", "The gap was 5-10 mm").evidence["notes"]


def test_html_is_read_as_people_see_it(tmp_path):
    path = tmp_path / "filing.html"
    path.write_text(
        "<html><style>p{width:99px}</style><script>var x='Debt was $7 million'</script>"
        "<p>Revenue&nbsp;was <b>$1.2</b> million</p></html>",
        encoding="utf-8",
    )
    assert cite(path, 1.2, "million USD", "Revenue was $1.2 million")
    with pytest.raises(tm.SourceError):
        cite(path, 7, "million USD", "Debt was $7 million")


def test_files_that_can_not_be_read(tmp_path):
    (tmp_path / "a.pdf").write_bytes(b"%PDF")
    (tmp_path / "b.txt").write_bytes(b"\xff\xfe\x00bad")
    for name in ("a.pdf", "b.txt", "missing.txt"):
        with pytest.raises(tm.SourceError):
            cite(tmp_path / name, 1, "", "some words 1")


def test_quote_and_document_come_together(document):
    with pytest.raises(tm.TallymarkError, match="both"):
        tm.cited(1, "m", source="x", quote="some words 1")
    with pytest.raises(tm.TallymarkError, match="source"):
        tm.cited(1, "m", source=" ")


def test_numbers_in_text():
    found = [n.value for n in find_numbers("a 1,234.5 b -3 c .5 d 1e3 e 2025-12-13 v1.2 x7")]
    assert found[:4] == [1234.5, -3, 0.5, 1000]
    assert 7 not in found and 1.2 not in found
