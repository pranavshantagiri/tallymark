"""Finding a quoted number in a document."""

from __future__ import annotations

import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pint

from tallymark import units
from tallymark.errors import SourceError, UnitError

MAX_BYTES = 20_000_000
MAX_QUOTE = 1000
TEXT_TYPES = (".txt", ".md", ".csv", ".tsv", ".html", ".htm")
_SCALE_WORDS = {
    "thousand": 1e3,
    "million": 1e6,
    "billion": 1e9,
    "k": 1e3,
    "mn": 1e6,
    "bn": 1e9,
}
_SYMBOLS = {
    "$": ("USD", "CAD", "AUD", "SGD"),
    "€": ("EUR",),
    "£": ("GBP",),
    "₹": ("INR",),
    "¥": ("JPY", "CNY"),
}
_NUMBER = re.compile(
    r"(?<![\w.,])(?P<open>\()?\s?(?P<sign>-)?\s?(?P<money>[$€£₹¥])?\s?(?P<sign2>-)?"
    r"(?P<digits>\d{1,3}(?:,\d{2,3})+(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)(?P<exp>[eE][+-]?\d+)?"
    r"(?![\d]|[.,]\d)"
)


@dataclass(frozen=True)
class Document:
    name: str
    sha256: str
    text: str


@dataclass(frozen=True)
class Match:
    """Where a quote was found, and what could not be confirmed."""

    quote: str
    document: str
    sha256: str
    line: int
    notes: tuple[str, ...]

    def as_data(self) -> dict[str, Any]:
        return {
            "quote": self.quote,
            "document": self.document,
            "sha256": self.sha256,
            "line": self.line,
            "notes": list(self.notes),
        }


def read_document(path: str | Path) -> Document:
    path = Path(path)
    if path.suffix.lower() not in TEXT_TYPES:
        raise SourceError(
            f"can't read {path.name}: only {', '.join(TEXT_TYPES)} files are supported. Save it as "
            "text first"
        )
    try:
        if path.stat().st_size > MAX_BYTES:
            raise SourceError(f"{path.name} is larger than {MAX_BYTES // 1_000_000} MB")
        raw = path.read_bytes()
    except OSError as error:
        raise SourceError(f"can't open {path.name}: {error.strerror}") from None
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise SourceError(f"{path.name} is not UTF-8 text") from None
    if path.suffix.lower() in (".html", ".htm"):
        text = _visible_text(text)
    return Document(path.name, hashlib.sha256(raw).hexdigest(), text)


def match(quote: str, value: float, unit: pint.Unit, document: Document) -> Match:
    """Check that a quote is in the document and contains this number.

    Raises ``SourceError`` if the quote is absent, the number is different, or the quote states a
    different unit. Anything that merely could not be confirmed becomes a note.
    """
    wanted = _squash(quote)
    if len(wanted) > MAX_QUOTE:
        raise SourceError(f"the quote is longer than {MAX_QUOTE} characters. Quote less")
    if sum(c.isalpha() for c in wanted) < 3:
        raise SourceError("quote some of the words around the number, not just the number")
    haystack, lines = _squash_with_lines(document.text)
    places = [m.start() for m in re.finditer(re.escape(wanted), haystack) if _whole(m)]
    if not places:
        raise SourceError(f"this quote is not in {document.name}: {quote!r}")

    reasons: list[str] = []
    for number in find_numbers(wanted):
        notes = number.fits(value, unit, reasons)
        if notes is not None:
            if len(places) > 1:
                notes.append(f"the quote appears {len(places)} times")
            return Match(wanted, document.name, document.sha256, lines[places[0]], tuple(notes))
    shown = f"{value:.12g} {units.text(unit)}".strip()
    detail = reasons[0] if reasons else "the quote does not contain that number"
    raise SourceError(f"the quote does not support {shown}: {detail}")


# -- numbers in text --------------------------------------------------------------------


@dataclass(frozen=True)
class FoundNumber:
    value: float
    either_sign: bool
    scale: float | None
    percent: bool
    currencies: tuple[str, ...]
    following: str
    start: int
    end: int
    decimals: int

    def fits(self, value: float, unit: pint.Unit, reasons: list[str]) -> list[str] | None:
        """Notes if this could be the claimed number, None if it is not."""
        parts = {str(name): power for name, power in dict(unit._units).items()}
        scale = next((s for s in units.SCALES if parts.get(s) == 1), None)
        factor = units.SCALES[scale] if scale else 1.0
        notes: list[str] = []

        if self.percent:
            claimed = value * (units.plain_factor(unit) or 1.0) if unit.dimensionless else None
            if claimed is None or not self._same(claimed, self.value / 100):
                if self._same(value, self.value):
                    reasons.append("the quote gives a percentage")
                return None
            return notes
        if self.scale is not None:
            if not self._same(value * factor, self.value * self.scale):
                if self._same(value, self.value):
                    reasons.append("the quote gives the number in different multiples")
                return None
        elif self._same(value, self.value):
            if scale:
                notes.append(f"the quote does not say the number is in {scale}s")
        elif not self._same(value * factor, self.value):
            return None

        money = [c for c in units.CURRENCIES if c in parts]
        if money and self.currencies and money[0] not in self.currencies:
            reasons.append(f"the quote is in {' or '.join(self.currencies)}, not {money[0]}")
            return None
        if self.currencies and not money:
            reasons.append("the quote gives an amount of money")
            return None
        rest = unit / units.ureg.Unit(scale) if scale else unit
        if unit == units.parse("percent"):
            notes.append("the quote does not say the number is a percentage")
        elif rest != units.PLAIN and not (money and self.currencies):
            return self._check_unit(rest, notes, reasons)
        return notes

    def _check_unit(
        self, unit: pint.Unit, notes: list[str], reasons: list[str]
    ) -> list[str] | None:
        stated = leading_unit(self.following)
        if stated == unit:
            return notes
        if stated is not None and stated.dimensionality == unit.dimensionality:
            reasons.append(f"the quote says {units.text(stated)}, not {units.text(unit)}")
            return None
        return [*notes, f"the quote does not confirm the unit {units.text(unit)}"]

    def _same(self, a: float, b: float) -> bool:
        if self.either_sign:
            a, b = abs(a), abs(b)
        return abs(a - b) <= 1e-9 * max(abs(a), abs(b))


def find_numbers(text: str) -> Iterator[FoundNumber]:
    for m in _NUMBER.finditer(text):
        value = float(m["digits"].replace(",", "") + (m["exp"] or ""))
        closed = bool(m["open"]) and text[m.end() :].lstrip(" %")[:1] == ")"
        if m["sign"] or m["sign2"]:
            value = -value
        after = text[m.end() :]
        percent = re.match(r"\s?%|\s?per ?cent\b", after) is not None
        word = re.match(r"\s?([A-Za-z]+)", after)
        scale = _SCALE_WORDS.get(word[1].lower()) if word else None
        # "$5M" is five million, but "5 M" could be mega-something, so ask for a currency sign.
        if scale is None and word and m["money"] and word[1] in ("M", "B"):
            scale = {"M": 1e6, "B": 1e9}[word[1]]
        if scale is not None and word:
            after = after[word.end() :]
        currencies = _SYMBOLS.get(m["money"] or "", ())
        code = re.match(r"\s?([A-Z]{3})\b", after) or re.search(
            r"\b([A-Z]{3})\s?$", text[: m.start()]
        )
        if code and code[1] in units.CURRENCIES:
            currencies = (code[1],)
        yield FoundNumber(
            value, closed, scale, percent, currencies, after, m.start(), m.end(), _decimals(m)
        )


def _decimals(m: re.Match[str]) -> int:
    places = len(m["digits"].partition(".")[2])
    return places - int((m["exp"] or "e0")[1:])


def leading_unit(text: str) -> pint.Unit | None:
    """The unit written straight after a number, if there is one."""
    words = re.match(r"\s?([A-Za-zµμΩ°²³/·*^0-9-]+)(?:\s(?:per|/)\s?([A-Za-z]+))?", text)
    if not words:
        return None
    first = words[1].rstrip("-.")
    for candidate in ((f"{first}/{words[2]}",) if words[2] else ()) + (first,):
        try:
            return units.parse(candidate)
        except UnitError:
            continue
    return None


# -- text -------------------------------------------------------------------------------

_SAME = str.maketrans({"−": "-", "–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"'})


def _squash(text: str) -> str:
    """Ignore differences in spacing, dashes and quotation marks."""
    return " ".join(text.translate(_SAME).split())


def _squash_with_lines(text: str) -> tuple[str, list[int]]:
    """Squashed text, plus the line each of its characters came from."""
    out: list[str] = []
    lines: list[int] = []
    line, gap = 1, False
    for char in text.translate(_SAME):
        if char.isspace():
            gap = bool(out)
        else:
            if gap:
                out.append(" ")
                lines.append(line)
                gap = False
            out.append(char)
            lines.append(line)
        if char == "\n":
            line += 1
    return "".join(out), lines


def _whole(m: re.Match[str]) -> bool:
    """Refuse a quote that starts or ends in the middle of a word or number."""
    text, (start, end) = m.string, m.span()
    before, after = text[start - 1 : start], text[end : end + 1]
    if before and (before.isalnum() and text[start].isalnum()):
        return False
    if before and before in ".,$-" and text[start].isdigit():
        return False
    if after and after.isalnum() and text[end - 1].isalnum():
        return False
    return not (text[end - 1].isdigit() and re.match(r"[.,]\d|\s?%", text[end:]))


class _Text(HTMLParser):
    _SKIP = ("script", "style", "template", "noscript")
    _BLOCK = (
        "p",
        "div",
        "br",
        "tr",
        "li",
        "table",
        "h1",
        "h2",
        "h3",
        "h4",
        "h5",
        "h6",
        "td",
        "th",
    )

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.skipping = 0

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if tag in self._SKIP:
            self.skipping += 1
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_endtag(self, tag: str) -> None:
        if tag in self._SKIP:
            self.skipping = max(0, self.skipping - 1)
        elif tag in self._BLOCK:
            self.parts.append("\n")

    def handle_data(self, data: str) -> None:
        if not self.skipping:
            self.parts.append(data)


def _visible_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    return "".join(parser.parts)
