"""Comparing the numbers in a finished text with their receipts."""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass

from tallymark import units
from tallymark.show import number_text
from tallymark.sources import FoundNumber, find_numbers, leading_unit
from tallymark.value import Value, _central

TAG = re.compile(r"\[(R\d{1,6})\]")
LIST_MARKER = re.compile(r"^[ \t]*(\d{1,3})[.)](?=\s)", re.M)
_REACH = 40
MAX_TEXT = 200_000
_DIGITS = re.compile(r"\d[\d.,^/]*")
_SMALL = (
    "one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen "
    "sixteen seventeen eighteen nineteen twenty thirty forty fifty sixty seventy eighty ninety"
)
_IN_WORDS = re.compile(
    rf"\b(?:(?:{_SMALL.replace(' ', '|')}|a|several|hundred|thousand)[ -])+"
    r"(?:hundred|thousand|million|billion|trillion|percent|per cent)\b"
    r"|\b(?:a|one|two|three)[ -](?:half|third|quarter|fifth|tenth)s?\b|\bhalf of\b"
    r"|\b(?:doubled|tripled|quadrupled|halved)\b|[½⅓⅔¼¾⅕⅛]",
    re.I,
)
_DOWN = re.compile(
    r"\b(?:fell|fall|falls|falling|down|declin\w*|decreas\w*|drop\w*|lost|loss|lower|less|reduc\w*"
    r"|shrank|shrink\w*|minus|negative)\b",
    re.I,
)


@dataclass(frozen=True)
class TextCheck:
    """Every number in a text, sorted by whether a receipt supports it."""

    supported: tuple[str, ...]
    guessed: tuple[str, ...]
    wrong: tuple[str, ...]
    without_receipt: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not (self.guessed or self.wrong or self.without_receipt)

    def __str__(self) -> str:
        count = len(self.supported)
        match = "number matches its receipt" if count == 1 else "numbers match their receipts"
        lines = [f"{count} {match}."]
        for title, items in (
            (
                "These match, but the receipt is only an estimate or outside a formula's limits:",
                self.guessed,
            ),
            ("These do not match:", self.wrong),
            ("These have no receipt (dates and headings may be fine):", self.without_receipt),
        ):
            if items:
                lines.append(title)
                lines += [f"  {item}" for item in items]
        lines.append("A match does not show that the number answers the question.")
        return "\n".join(lines)

    __repr__ = __str__


def check_text(text: str, receipts: Mapping[str, Value]) -> TextCheck:
    """Compare each number followed by a tag such as ``[R3]`` with that receipt."""
    if len(text) > MAX_TEXT:
        raise ValueError(f"the text is longer than {MAX_TEXT} characters")
    markers = _list_markers(text)
    tags = list(TAG.finditer(text))
    inside_tags = {i for tag in tags for i in range(tag.start(), tag.end())}
    numbers = [n for n in find_numbers(text) if n.end not in markers and n.start not in inside_tags]
    supported: list[str] = []
    guessed: list[str] = []
    wrong: list[str] = []
    bare: list[tuple[int, str]] = []
    tagged: set[int] = set()
    for tag in tags:
        since = max((t.end() for t in tags if t.end() <= tag.start()), default=0)
        near = [
            n
            for n in numbers
            if since <= n.start
            and tag.start() - _REACH <= n.end <= tag.start()
            and not re.search(r"[.!?]\s|\n", text[n.end : tag.start()])
        ]
        if not near:
            wrong.append(f"{tag[0]} does not follow a number")
            continue
        value = receipts.get(tag[1])
        chosen = near[-1]
        if len(near) > 1 and _is_year(text, chosen):
            chosen = near[-2]  # "$5 million in 2025 [R1]"
        tagged.add(chosen.start)
        around = _around(text, chosen.start, chosen.end)
        if value is None:
            wrong.append(f"{around}: there is no receipt {tag[1]}")
            continue
        problem = _difference(text, chosen, value)
        if problem:
            wrong.append(f"{around}: {problem}")
        elif value.basis == "estimated" or value.extrapolated:
            guessed.append(around)
        else:
            supported.append(around)

    read = inside_tags | markers
    for number in numbers:
        read |= set(range(number.start, number.end + 1))
        if number.start not in tagged:
            bare.append((number.start, _around(text, number.start, number.end)))
    # Anything else that looks like a number, in digits we could not read or in words.
    for m in (*_DIGITS.finditer(text), *_IN_WORDS.finditer(text)):
        if not any(i in read for i in range(m.start(), m.end())) and not (
            {m.end() - 1, m.end()} & markers
        ):
            bare.append((m.start(), _around(text, m.start(), m.end())))
    listed = tuple(item for _, item in sorted(bare))
    return TextCheck(tuple(supported), tuple(guessed), tuple(wrong), listed)


def _list_markers(text: str) -> set[int]:
    """Ends of "1." "2." at the starts of lines. They count lines, they don't claim anything."""
    found: set[int] = set()
    expected = 1
    for m in LIST_MARKER.finditer(text):
        if int(m[1]) in (1, expected):
            found.add(m.end(1))
            expected = int(m[1]) + 1
    return found


def _is_year(text: str, number: FoundNumber) -> bool:
    written = text[number.start : number.end].strip()
    return re.fullmatch(r"(?:19|20)\d\d", written) is not None


def _difference(text: str, number: FoundNumber, value: Value) -> str | None:
    """What is wrong with a written number, or None if it is the receipt, correctly rounded."""
    unit = value._unit
    parts = {str(name): power for name, power in dict(unit._units).items()}
    money = next((c for c in units.CURRENCIES if c in parts), None)
    differs = f"the receipt says {number_text(value)}"
    currencies = ("GBP",) if number.maybe_pounds and money == "GBP" else number.currencies
    if currencies and money not in currencies:
        return differs
    if money and not currencies:
        return f"the currency is missing. {differs.capitalize()}"

    actual = value.magnitude
    step = 0.5 * 10.0**-number.decimals
    written = number.value
    if number.percent:
        if not unit.dimensionless:
            return differs
        actual *= 100 * (units.plain_factor(unit) or 1.0)
    else:
        actual *= next((size for s, size in units.SCALES.items() if parts.get(s) == 1), 1.0)
        scale = number.scale or (number.attached if unit.dimensionless else None) or 1.0
        written, step = written * scale, step * scale
        if not unit.dimensionless and not money:
            stated = leading_unit(number.following)
            if stated is not None and stated.dimensionality != unit.dimensionality:
                return differs
            if stated is not None:  # without a unit, as in a table, only the number is compared
                actual = _central(value._mag_in(stated))
    before = text[max(0, number.start - _REACH) : number.start]
    falling = written > 0 > actual and _DOWN.search(re.split(r"[.!?;]\s", before)[-1])
    if number.bracketed or falling:
        actual, written = abs(actual), abs(written)
    close = abs(actual - written) <= step * (1 + 1e-9) + 1e-9 * abs(actual)
    return None if close else differs


def _around(text: str, first: int, last: int) -> str:
    start, end = max(0, first - 25), min(len(text), last + 25)
    return "…" * (start > 0) + " ".join(text[start:end].split()) + "…" * (end < len(text))
