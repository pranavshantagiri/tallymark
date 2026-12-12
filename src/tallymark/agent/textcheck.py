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


@dataclass(frozen=True)
class TextCheck:
    """Every number in a text, sorted by whether a receipt supports it."""

    supported: tuple[str, ...]
    wrong: tuple[str, ...]
    without_receipt: tuple[str, ...]

    @property
    def ok(self) -> bool:
        return not self.wrong and not self.without_receipt

    def __str__(self) -> str:
        lines = [f"{len(self.supported)} numbers match their receipts."]
        if self.wrong:
            lines.append("These do not match:")
            lines += [f"  {item}" for item in self.wrong]
        if self.without_receipt:
            lines.append("These have no receipt (dates and headings may be fine):")
            lines += [f"  {item}" for item in self.without_receipt]
        lines.append("A match does not show that the number answers the question.")
        return "\n".join(lines)

    __repr__ = __str__


def check_text(text: str, receipts: Mapping[str, Value]) -> TextCheck:
    """Compare each number followed by a tag such as ``[R3]`` with that receipt."""
    if len(text) > MAX_TEXT:
        raise ValueError(f"the text is longer than {MAX_TEXT} characters")
    # "3." at the start of a line numbers the line, it doesn't claim anything.
    markers = {m.end(1) for m in LIST_MARKER.finditer(text)}
    numbers = [n for n in find_numbers(text) if n.end not in markers]
    supported: list[str] = []
    wrong: list[str] = []
    bare: list[str] = []
    used: set[int] = set()
    for i, number in enumerate(numbers):
        stop = numbers[i + 1].start if i + 1 < len(numbers) else len(text)
        tag = TAG.search(text, number.end, min(stop, number.end + _REACH))
        around = _around(text, number)
        if tag is None or re.search(r"[.!?]\s|\n", text[number.end : tag.start()]):
            bare.append(around)
            continue
        used.add(tag.start())
        value = receipts.get(tag[1])
        if value is None:
            wrong.append(f"{around}: there is no receipt {tag[1]}")
        elif _agrees(number, value):
            supported.append(around)
        else:
            wrong.append(f"{around}: {tag[1]} is {number_text(value)}")
    for tag in TAG.finditer(text):
        if tag.start() not in used:
            wrong.append(f"{tag[0]} does not follow a number")
    return TextCheck(tuple(supported), tuple(wrong), tuple(bare))


def _agrees(number: FoundNumber, value: Value) -> bool:
    """True if the written number is the receipt, correctly rounded."""
    unit = value._unit
    parts = {str(name): power for name, power in dict(unit._units).items()}
    money = next((c for c in units.CURRENCIES if c in parts), None)
    if number.currencies and money not in number.currencies:
        return False
    actual = value.magnitude
    step = 0.5 * 10.0**-number.decimals
    written = number.value
    if number.percent:
        if not unit.dimensionless:
            return False
        actual *= 100 * (units.plain_factor(unit) or 1.0)
    else:
        actual *= next((size for s, size in units.SCALES.items() if parts.get(s) == 1), 1.0)
        written, step = written * (number.scale or 1.0), step * (number.scale or 1.0)
        stated = leading_unit(number.following)
        if stated is not None and stated != unit and stated.dimensionality == unit.dimensionality:
            actual = _central(value._mag_in(stated))
    if number.either_sign:
        actual, written = abs(actual), abs(written)
    return abs(actual - written) <= step * (1 + 1e-9) + 1e-9 * abs(actual)


def _around(text: str, number: FoundNumber) -> str:
    start, end = max(0, number.start - 25), min(len(text), number.end + 25)
    return "…" * (start > 0) + " ".join(text[start:end].split()) + "…" * (end < len(text))
