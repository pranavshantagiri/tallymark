"""Finding a quoted number in a document.

A number is always read where it stands in the document, not only inside the quote. Cutting a quote
short can't turn "$1.2 million" into "$1.2".
"""

from __future__ import annotations

import hashlib
import re
from bisect import bisect_right
from collections.abc import Iterator
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

import pint

from tallymark import units
from tallymark.errors import SourceError, UnitError

MAX_BYTES = 20_000_000
MAX_QUOTE = 1000
MAX_PLACES = 50
TEXT_TYPES = (".txt", ".md", ".csv", ".tsv", ".html", ".htm")

_SCALES = {
    "hundred": 1e2,
    "thousand": 1e3,
    "lakh": 1e5,
    "million": 1e6,
    "crore": 1e7,
    "billion": 1e9,
    "trillion": 1e12,
}
# Short forms mean a multiple only next to an amount of money: "£5m", but "5 m" is a length.
_SHORT = {"k": 1e3, "m": 1e6, "mn": 1e6, "mm": 1e6, "b": 1e9, "bn": 1e9, "t": 1e12, "tn": 1e12}
_DOLLARS = ("USD", "CAD", "AUD", "SGD")
_MONEY = {
    "$": _DOLLARS,
    "€": ("EUR",),
    "£": ("GBP",),
    "₹": ("INR",),
    "¥": ("JPY", "CNY"),
    "dollar": _DOLLARS,
    "euro": ("EUR",),
    "pound": ("GBP",),
    "rupee": ("INR",),
    "yen": ("JPY",),
    "yuan": ("CNY",),
} | {code: (code,) for code in units.CURRENCIES}
# Ordinary words that are also units: "5 in total", "2 a day", "at 3 am".
_WORDS = {"a", "in", "at", "as", "are", "am", "h", "an", "by", "to", "pt", "point", "points"}

_NUMBER = re.compile(
    r"(?<![\w.,^])(?P<open>\()?(?P<sign>-(?=[$€£₹¥.\d]))?(?:(?P<money>[$€£₹¥]) ?)?(?P<sign2>-)?"
    r"(?P<digits>[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"(?P<exp>[eE][+-]?\d+| ?[×xX*] ?10 ?(?:\^|\*\*) ?[+-]?\d+)?"
    r"(?![\d^]|[.,]\d)"
)
_CODE_BEFORE = re.compile(r"\b([A-Z]{3}) ?$")
_MINUS_BEFORE = re.compile(r"\b(?:minus|negative) $", re.I)
_PERCENT = re.compile(r" ?%| ?per ?cent\b| ?percent\b", re.I)
_WORD = re.compile(r"[ -]?([A-Za-z]+|[€£₹¥])")
_SPREAD = re.compile(r" ?(?:±|\+/-|\+-) ?(\d+(?:\.\d+)?)")
_UNIT = re.compile(r"[ -]?([A-Za-zµμΩ°][A-Za-zµμΩ°²³/·*^0-9-]*)(?: (?:per|/) ?([A-Za-z]+))?")
_HEADING_MONEY = re.compile(
    r"[$€£₹¥]|\b(?:dollar|euro|pound|rupee|yen|yuan)s?\b|\b(?:"
    + "|".join(units.CURRENCIES)
    + r")\b",
    re.I,
)
_IN_SCALE = re.compile(
    r"\b(?:in|usd|us\$|\$|€|£|₹) ?(thousand|lakh|million|crore|billion|trillion)s?\b"
    r"|\((?:[^()]{0,20} )?(thousand|lakh|million|crore|billion)s(?: [^()]{0,40})?\)"
    r"|(?:\$|€|£|₹|usd) ?'?(000)s?\b",
    re.I,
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


def match(
    quote: str, value: float, unit: pint.Unit, document: Document, u: float | None = None
) -> Match:
    """Check that a quote is in the document and contains this number.

    Raises ``SourceError`` if the quote is absent, or the document gives another number, unit,
    multiple or uncertainty there. Whatever merely could not be confirmed becomes a note.
    """
    wanted = _Squashed(quote).text
    if len(wanted) > MAX_QUOTE:
        raise SourceError(f"the quote is longer than {MAX_QUOTE} characters. Quote less")
    if sum(c.isalpha() for c in wanted) < 3:
        raise SourceError("quote some of the words around the number, not just the number")
    page = _Squashed(document.text)
    places = [m.start() for m in re.finditer(re.escape(wanted), page.text) if _whole(m)]
    if not places:
        raise SourceError(f"this quote is not in {document.name}: {quote!r}")

    reasons: list[str] = []
    for place in places[:MAX_PLACES]:
        for number in page.numbers(place, place + len(wanted)):
            notes = number.fits(value, unit, u, reasons)
            if notes is not None:
                if len(places) > 1:
                    notes.append(f"the quote appears {len(places)} times")
                return Match(wanted, document.name, document.sha256, page.line(place), tuple(notes))
    shown = f"{value:.12g} {units.text(unit)}".strip()
    detail = reasons[0] if reasons else "the quote does not contain that number"
    raise SourceError(f"the quote does not support {shown}: {detail}")


# -- numbers in text --------------------------------------------------------------------


@dataclass(frozen=True)
class FoundNumber:
    value: float
    bracketed: bool  # (340) usually means -340 in accounts
    scale: float | None
    percent: bool
    currencies: tuple[str, ...]
    following: str
    start: int
    end: int
    decimals: int
    spread: float | None = None
    table_scale: str | None = None  # the word in "figures in thousands", if it applies here
    table_currencies: tuple[str, ...] = ()
    piece: bool = False  # possibly part of a longer number such as "1 234 567"

    def fits(
        self, value: float, unit: pint.Unit, u: float | None, reasons: list[str]
    ) -> list[str] | None:
        """Notes if this could be the claimed number, None if it is not."""
        parts = {str(name): power for name, power in dict(unit._units).items()}
        scale = next((s for s in units.SCALES if parts.get(s) == 1), None)
        factor = units.SCALES[scale] if scale else 1.0
        money = next((c for c in units.CURRENCIES if c in parts), None)
        notes: list[str] = []

        def refuse(reason: str) -> None:
            reasons.append(reason)

        if self.percent:
            claimed = value * (units.plain_factor(unit) or 1.0) if unit.dimensionless else None
            if claimed is None or not self._same(claimed, self.value / 100):
                if self._same(value, self.value):
                    refuse("the document gives a percentage")
                return None
        elif self.scale is not None:
            if not self._same(value * factor, self.value * self.scale):
                if self._same(value, self.value):
                    refuse("the document gives the number in different multiples")
                return None
        else:
            raw, full = self._same(value, self.value), self._same(value * factor, self.value)
            if self.table_scale and (money or self.currencies):
                size = _SCALES[self.table_scale]
                if not self._same(value * factor, self.value * size):
                    if raw or full:
                        refuse(f"figures there are in {self.table_scale}s")
                    return None
            elif raw and scale:
                notes.append(f"the document does not say the number is in {scale}s")
            elif not full:
                return None
            elif self.table_scale:
                notes.append(f"some figures there are in {self.table_scale}s")

        if money and self.currencies and money not in self.currencies:
            refuse(f"the document gives {' or '.join(self.currencies)}, not {money}")
            return None
        if self.currencies and not money:
            refuse("the document gives an amount of money")
            return None
        if money and not self.currencies and self.table_currencies:
            if money not in self.table_currencies:
                refuse(f"figures there are in {' or '.join(self.table_currencies)}, not {money}")
                return None
        elif money and not self.currencies and self.scale is None and not self.percent:
            notes.append(f"the document does not say there that this is in {money}")

        if unit == units.parse("percent") and not self.percent:
            notes.append("the document does not say the number is a percentage")
        elif not self.percent and not money:
            rest = unit / units.ureg.Unit(scale) if scale else unit
            if not self._unit_fits(rest, notes, reasons):
                return None
        if self.bracketed and value > 0:
            notes.append("the number is in brackets, which often means it is negative")
        if self.piece:
            notes.append("the number may be part of a longer one")
        if u is not None and self.spread is None:
            notes.append("the document does not state the uncertainty there")
        elif u is not None and self.spread is not None and not self._same(u, self.spread):
            refuse(f"the document gives the uncertainty as {self.spread:g}")
            return None
        return notes

    def _unit_fits(self, unit: pint.Unit, notes: list[str], reasons: list[str]) -> bool:
        stated = leading_unit(self.following)
        if stated is not None and stated == unit:
            return True
        word = _UNIT.match(self.following)
        doubtful = word is not None and word[1].lower() in _WORDS
        if stated is not None and not doubtful and stated != units.PLAIN:
            if unit == units.PLAIN:
                reasons.append(f"the document gives a unit there, {units.text(stated)}")
            else:
                reasons.append(f"the document says {units.text(stated)}, not {units.text(unit)}")
            return False
        if unit != units.PLAIN:
            notes.append(f"the document does not confirm the unit {units.text(unit)} there")
        return True

    def _same(self, a: float, b: float) -> bool:
        if self.bracketed:
            a, b = abs(a), abs(b)
        return abs(a - b) <= 1e-9 * max(abs(a), abs(b))


def find_numbers(text: str) -> Iterator[FoundNumber]:
    for m in _NUMBER.finditer(text):
        exponent = int(re.split(r"[eE^]|\*\*", m["exp"])[-1]) if m["exp"] else 0
        if abs(exponent) > 300:
            continue
        value = float(m["digits"].replace(",", "") + f"e{exponent}")
        before, after = text[max(0, m.start() - 12) : m.start()], text[m.end() : m.end() + 80]
        if m["sign"] or m["sign2"] or _MINUS_BEFORE.search(before):
            value = -value

        currencies = _MONEY.get(m["money"] or "", ())
        code = _CODE_BEFORE.search(before)
        if code and code[1] in _MONEY:
            currencies = _MONEY[code[1]]
        spread = _SPREAD.match(after)
        if spread:
            after = after[spread.end() :]
        percent = _PERCENT.match(after) is not None
        word = _WORD.match(after)
        scale = None
        if word and not percent:
            name = word[1].lower()
            scale = _SCALES.get(name) or _SCALES.get(name.removesuffix("s"))
            if scale is None and currencies:
                scale = _SHORT.get(name)
            if scale is not None:
                after = after[word.end() :]
                word = _WORD.match(after)
        if word and not currencies:
            name = word[1] if word[1] in _MONEY else word[1].lower().removesuffix("s")
            currencies = _MONEY.get(name, ())
        yield FoundNumber(
            value=value,
            bracketed=bool(m["open"]) and after.lstrip(" %")[:1] == ")",
            scale=scale,
            percent=percent,
            currencies=currencies,
            following=after,
            start=m.start(),
            end=m.end(),
            decimals=len(m["digits"].partition(".")[2]) - exponent,
            spread=float(spread[1]) if spread else None,
        )


def leading_unit(text: str) -> pint.Unit | None:
    """The unit written straight after a number, if there is one."""
    words = _UNIT.match(text)
    if not words:
        return None
    first = words[1].rstrip("-*/")
    second = words[2]
    for candidate in (f"{first}/{second}" if second else first, first):
        try:
            return units.parse(candidate)
        except UnitError:
            continue
    return None


# -- text -------------------------------------------------------------------------------

_SAME = str.maketrans(
    {"−": "-", "–": "-", "—": "-", "‘": "'", "’": "'", "“": '"', "”": '"'}
    | dict(zip("⁻⁺", "-+", strict=True))
)
_RAISED = str.maketrans("⁰¹²³⁴⁵⁶⁷⁸⁹", "0123456789")
# These spaces are used inside long numbers, never between columns.
_INNER_SPACE = re.compile(r"(?<=\d)[\u00a0\u202f\u2009\u2007](?=\d{3}(?!\d))")
_TEN_TO = re.compile(r"(?<=10)([⁻⁺]?[⁰¹²³⁴⁵⁶⁷⁸⁹]+)")


class _Squashed:
    """Text without differences in spacing, dashes or quotation marks."""

    def __init__(self, text: str) -> None:
        text = _INNER_SPACE.sub("", text)
        text = _TEN_TO.sub(lambda m: "^" + m[1].translate(_RAISED), text).translate(_SAME)
        out: list[str] = []
        self._breaks: list[int] = []  # where each new line starts in the squashed text
        self._blank: list[int] = []  # where each paragraph starts
        self._single: set[int] = set()  # gaps that were exactly one ordinary space
        gap = ""
        for char in text:
            if char.isspace():
                gap += char
                if char == "\n":
                    self._breaks.append(len(out) + 1)
                continue
            if gap and out:
                if gap == " ":
                    self._single.add(len(out))
                if gap.count("\n") > 1:
                    self._blank.append(len(out) + 1)
                out.append(" ")
            gap = ""
            out.append(char)
        self.text = "".join(out)

    def line(self, place: int) -> int:
        return bisect_right(self._breaks, place) + 1

    def numbers(self, start: int, end: int) -> Iterator[FoundNumber]:
        """Numbers inside a span, read with the text around them."""
        first, last = max(0, start - 60), min(len(self.text), end + 100)
        window = self.text[first:last]
        for number in find_numbers(window):
            a, b = first + number.start, first + number.end
            if a < start or b > end:
                continue
            scale, money = self._heading(a) if self._ends_a_row(b) else (None, ())
            number = replace(
                number, table_scale=scale, table_currencies=money, piece=self._piece(a, b)
            )
            yield number
            longer = self._longer(a, b)
            if longer is not None:
                yield replace(number, value=longer, piece=False)

    def _ends_a_row(self, place: int) -> bool:
        """True if only figures follow on the line, as in a table and unlike in a sentence."""
        following = bisect_right(self._breaks, place)
        stop = self._breaks[following] if following < len(self._breaks) else len(self.text)
        words = re.findall(r"[A-Za-z]{3,}", self.text[place:stop])
        return all(word in _MONEY for word in words)

    def _heading(self, place: int) -> tuple[str | None, tuple[str, ...]]:
        """Multiple and currency announced for a table, as in "In thousands of US dollars"."""
        paragraph = bisect_right(self._blank, place)
        start = self._blank[paragraph - 3] if paragraph >= 3 else 0
        scale: str | None = None
        money: tuple[str, ...] = ()
        for m in _IN_SCALE.finditer(self.text, max(start, place - 4000), place):
            scale = (m[1] or m[2] or "thousand").lower()
            stated = _HEADING_MONEY.search(self.text[m.start() : min(m.end() + 40, place)])
            word = stated[0].lower().removesuffix("s") if stated else ""
            money = _MONEY.get(word) or _MONEY.get(word.upper()) or ()
        return scale, money

    def _piece(self, start: int, end: int) -> bool:
        return self._longer(start, end) is not None

    def _longer(self, start: int, end: int) -> float | None:
        """The value if this is one group of a number written like "1 234 567"."""
        while start >= 2 and (start - 1) in self._single and self.text[start - 2].isdigit():
            start = self.text.rfind(" ", 0, start - 1) + 1
        while end in self._single and re.match(r" \d{3}(?!\d)", self.text[end : end + 5]):
            end += 4
        whole = self.text[start:end]
        if re.fullmatch(r"[1-9]\d{0,2}(?: \d{3})+", whole):
            return float(whole.replace(" ", ""))
        return None


def _whole(m: re.Match[str]) -> bool:
    """Refuse a quote that starts or ends in the middle of a word or number."""
    text, (start, end) = m.string, m.span()
    before, after = text[start - 1 : start], text[end : end + 1]
    if before.isalnum() and text[start].isalnum():
        return False
    if before and before in ".,$€£₹¥-(" and text[start].isdigit():
        return False
    if after.isalnum() and text[end - 1].isalnum():
        return False
    return not (text[end - 1].isdigit() and re.match(r"[.,]\d|\^", text[end:]))


class _Text(HTMLParser):
    """The text a person would see, as far as that can be told without a browser."""

    _HIDDEN = {"script", "style", "template", "noscript", "head", "title", "ix:hidden"}
    _VOID = {"br", "hr", "img", "input", "meta", "link", "col", "wbr", "area", "base", "source"}
    _CELL = {"td", "th"}
    _LINE = {"br", "tr", "li", "div"}
    _PARAGRAPH = {"p", "table", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "section"}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.open: list[tuple[str, bool]] = []
        self.raised: list[str] = []

    @property
    def hidden(self) -> bool:
        return bool(self.open) and self.open[-1][1]

    def _space(self, tag: str) -> None:
        inside_cell = any(name in self._CELL for name, _ in self.open)
        if tag in self._CELL:
            self.parts.append("  ")
        elif tag in self._LINE or (tag in self._PARAGRAPH and inside_cell):
            self.parts.append("  " if inside_cell and tag != "tr" else "\n")
        elif tag in self._PARAGRAPH:
            self.parts.append("\n\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._space(tag)
        if tag in self._VOID:
            return
        given = {name: (value or "") for name, value in attrs}
        style = given.get("style", "").replace(" ", "").lower()
        hides = (
            tag in self._HIDDEN
            or "hidden" in given
            or "display:none" in style
            or "visibility:hidden" in style
        )
        self.open.append((tag, self.hidden or hides))
        if tag in ("sup", "sub") and not self.hidden:
            # Keeps 5<sup>2</sup> from turning into 52.
            self.parts.append("^" if tag == "sup" else "_")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._space(tag)

    def handle_endtag(self, tag: str) -> None:
        if tag in (name for name, _ in self.open):
            while self.open.pop()[0] != tag:
                pass
        self._space(tag)

    def handle_data(self, data: str) -> None:
        if not self.hidden:
            # A line break in the source is only a space on the page.
            self.parts.append(re.sub(r"[ \t\r\n]+", " ", data))


def _visible_text(html: str) -> str:
    parser = _Text()
    parser.feed(html)
    parser.close()
    text = re.sub(r"[ \t]*\n[ \t]*", "\n", "".join(parser.parts))
    return re.sub(r"\n{3,}", "\n\n", text).strip()
