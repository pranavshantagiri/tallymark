"""Finding a quoted number in a document.

A number is always read where it stands in the document, not only inside the quote. Cutting a quote
short can't turn "$1.2 million" into "$1.2".
"""

from __future__ import annotations

import csv
import hashlib
import io
import math
import re
from bisect import bisect_right
from collections import Counter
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
# These mean a multiple anywhere: "5.2bn people".
_CLEAR = {"bn": 1e9, "mn": 1e6, "tn": 1e12}
# These do only next to an amount of money: "£5m", but "5 m" is a length.
_SHORT = {"k": 1e3, "m": 1e6, "mm": 1e6, "b": 1e9, "t": 1e12}
# And these when written straight after a count of something: "1.2M users", "10k users".
_ATTACHED = {"k": 1e3, "K": 1e3, "M": 1e6, "B": 1e9}
_DOLLARS = ("USD", "CAD", "AUD", "SGD")
_OTHER = ("another currency",)
_MONEY = {
    "$": _DOLLARS,
    "US$": ("USD",),
    "A$": ("AUD",),
    "AU$": ("AUD",),
    "C$": ("CAD",),
    "CA$": ("CAD",),
    "S$": ("SGD",),
    "SG$": ("SGD",),
    "€": ("EUR",),
    "£": ("GBP",),
    "₹": ("INR",),
    "¥": ("JPY", "CNY"),
    "dollar": _DOLLARS,
    "euro": ("EUR",),
    "rupee": ("INR",),
    "yen": ("JPY",),
    "yuan": ("CNY",),
} | {code: (code,) for code in units.CURRENCIES}
# Ordinary words that are also units: "5 in total", "2 a day", "at 3 am".
_WORDS = re.compile(r"(?:a|am|an|are|as|at|by|has|he|in|me|to|us|h|pt|points?|hands?|turns?)", re.I)
_LONG_PREFIX = re.compile(r"kilo|mega|giga|tera|centi|milli|micro|nano|deci|hecto")

_NUMBER = re.compile(
    r"(?<![\w.,^$€£₹¥])(?P<open>\()?(?P<sign>-(?=[A-Z$€£₹¥.\d]))?"
    r"(?:(?P<money>[A-Z]{0,2}\$|[€£₹¥]) ?)?(?P<sign2>-)?"
    r"(?P<digits>[1-9]\d{0,2}(?:,\d{2,3})*,\d{3}(?:\.\d+)?|\d+(?:\.\d+)?|\.\d+)"
    r"(?P<exp>[eE][+-]?\d+| ?[×xX*] ?10 ?(?:\^|\*\*) ?[+-]?\d+)?"
    r"(?![\d^]|[.,]\d)"
)
_CODE_BEFORE = re.compile(r"\b([A-Z]{3}) ?$")
_MINUS_BEFORE = re.compile(r"\b(?:minus|negative) $", re.I)
_PERCENT = re.compile(r" ?%| ?per ?cent\b| ?percent\b", re.I)
_WORD = re.compile(r"[ -]?([A-Za-z]+|[€£₹¥])")
_SPREAD = re.compile(r" ?(?:±|\+/-|\+-) ?(\d+(?:\.\d+)?)( ?%)?")
_RANGE = re.compile(r" ?(?:-|to|and|or) ?(?:[A-Z]{0,2}\$|[€£₹¥])? ?[\d.,]+[ -]?(%|[A-Za-z]+)")
_POWER_WORD = re.compile(r"[ -]?(square|cubic|sq\.?|cu\.?) ?([A-Za-z]+)", re.I)
_DEGREES = re.compile(r"[ -]?(?:degrees?|deg\.?) ?(celsius|fahrenheit|c|f)\b", re.I)
_UNIT = re.compile(r"[ -]?([A-Za-zµμΩ°][A-Za-zµμΩ°²³/·*^0-9-]*)(?: (?:per|/) ?([A-Za-z]+))?")
_SCALE_NAME = r"(thousand|lakh|million|crore|billion|trillion)s?"
_IN_SCALE = re.compile(
    rf"(?<!\w)(?:in|usd|(?:us)?\$|€|£|₹)"
    rf"(?: (?:us )?(?:dollars?|euros?|pounds?|rupees?) in)? ?{_SCALE_NAME}\b"
    rf"|\((?:[^()]{{0,20}} )?{_SCALE_NAME}(?: [^()]{{0,40}})?\)"
    r"|(?<!\w)(?:in |(?:us)?\$ ?|€ ?|£ ?|₹ ?|usd ?)(?:in )?'?(000)s?\b"
    r"|(?<!\w)(?:us)?[$€£₹] ?(k|mn|mm|m|bn|b)\b(?= ?[).:;]|$)",
    re.I,
)
_HEADING_MONEY = re.compile(
    r"[$€£₹¥]|\b(?:dollar|euro|rupee|yen|yuan)s?\b|\b(?:" + "|".join(units.CURRENCIES) + r")\b",
    re.I,
)
_PER_SOMETHING = re.compile(r"\bper\b|\bEPS\b", re.I)


@dataclass(frozen=True)
class Document:
    name: str
    sha256: str
    text: str
    table: str = ""  # the separator, if this is a table file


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
    table = ""
    if path.suffix.lower() in (".csv", ".tsv"):
        first = text.split("\n", 1)[0]
        table = (
            "\t"
            if path.suffix.lower() == ".tsv"
            else ";"
            if first.count(";") > first.count(",")
            else ","
        )
        text = _cells(text, table)
    return Document(path.name, hashlib.sha256(raw).hexdigest(), text, table)


def _cells(text: str, separator: str) -> str:
    """A table file with gaps between its cells, so that commas only appear inside numbers."""
    try:
        rows = list(csv.reader(io.StringIO(text), delimiter=separator))
    except csv.Error:
        raise SourceError("the table file can't be read") from None
    return "\n".join("  ".join(cell.strip() for cell in row) for row in rows)


def match(
    quote: str, value: float, unit: pint.Unit, document: Document, u: float | None = None
) -> Match:
    """Check that a quote is in the document and contains this number.

    Raises ``SourceError`` if the quote is absent, or the document gives another number, unit,
    multiple or uncertainty there. Whatever merely could not be confirmed becomes a note.
    """
    wanted = _Squashed(_cells(quote, document.table) if document.table else quote).text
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
    maybe_pounds: bool = False  # "5 pounds" is money or weight
    attached: float | None = None  # what "k" or "M" would make it, as in "10k users"
    from_range: bool = False  # multiple taken from the end of a range: "$5 to $10 million"
    per_something: bool = False  # on a line such as "Net income per share"
    exceptions: bool = False  # under "in millions, except per share data"
    far_scale: str | None = None  # a multiple announced further up, which may not apply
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

        if not math.isfinite(self.value):
            return None
        if self.per_something and scale and self.scale is None:
            refuse("that line gives a figure per share or per something, not in multiples")
            return None
        counted = self.scale
        if counted is None and unit.dimensionless and self.attached:
            counted = self.attached
        if self.percent:
            claimed = value * (units.plain_factor(unit) or 1.0) if unit.dimensionless else None
            if claimed is None or not self._same(claimed, self.value / 100):
                if self._same(value, self.value):
                    refuse("the document gives a percentage")
                return None
        elif counted is not None:
            if not self._same(value * factor, self.value * counted):
                if self._same(value, self.value):
                    refuse("the document gives the number in different multiples")
                return None
            if self.from_range:
                notes.append("the multiple was taken from the other end of a range")
        else:
            raw, full = self._same(value, self.value), self._same(value * factor, self.value)
            if self.table_scale and (money or self.currencies):
                size = _SCALES[self.table_scale]
                if raw and not scale and self.exceptions and self.decimals > 0:
                    notes.append("the table makes an exception for some figures, maybe this one")
                elif not self._same(value * factor, self.value * size):
                    if raw or full:
                        refuse(f"figures there are in {self.table_scale}s")
                    return None
            elif raw and scale:
                notes.append(f"the document does not say the number is in {scale}s")
            elif not full:
                return None
            if self.table_scale and not money:
                notes.append(f"some figures there are in {self.table_scale}s")
            elif self.far_scale and (money or self.currencies):
                notes.append(f"figures earlier in the document are in {self.far_scale}s")

        currencies = self.currencies
        if money == "GBP" and self.maybe_pounds:
            currencies = ("GBP",)
        if money and currencies and money not in currencies:
            refuse(f"the document gives {' or '.join(currencies)}, not {money}")
            return None
        if self.currencies and not money:
            refuse("the document gives an amount of money")
            return None
        if money and not currencies and self.table_currencies:
            if money not in self.table_currencies:
                refuse(f"figures there are in {' or '.join(self.table_currencies)}, not {money}")
                return None
        elif money and not currencies and not self.percent:
            notes.append(f"the document does not say there that this is in {money}")

        if unit == units.parse("percent") and not self.percent:
            notes.append("the document does not say the number is a percentage")
        elif not self.percent and not money and (self.scale is not None or counted is None):
            # Otherwise the letter after the number was its multiple, not a unit.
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
        doubtful = word is not None and _WORDS.fullmatch(word[1]) is not None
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
        if not (math.isfinite(a) and math.isfinite(b)):
            return False
        if self.bracketed:
            a, b = abs(a), abs(b)
        return abs(a - b) <= 1e-9 * max(abs(a), abs(b))


def find_numbers(text: str) -> Iterator[FoundNumber]:
    for m in _NUMBER.finditer(text):
        exponent = int(re.split(r"[eE^]|\*\*", m["exp"])[-1]) if m["exp"] else 0
        if abs(exponent) > 300:
            continue
        if len(m["digits"]) > 40:
            continue
        value = float(m["digits"].replace(",", "") + f"e{exponent}")
        before, after = text[max(0, m.start() - 12) : m.start()], text[m.end() : m.end() + 80]
        if m["sign"] or m["sign2"] or _MINUS_BEFORE.search(before):
            value = -value

        currencies = _MONEY.get(m["money"] or "", _OTHER) if m["money"] else ()
        code = _CODE_BEFORE.search(before)
        if code and code[1] in _MONEY:
            currencies = _MONEY[code[1]]
        spread, after = _stated_spread(value, after)
        percent = _PERCENT.match(after) is not None
        scale, from_range, attached = None, False, None
        word = _WORD.match(after)
        if word and not percent:
            scale = _multiple(word[1], bool(currencies))
            if scale is not None:
                after = after[word.end() :]
                word = _WORD.match(after)
            elif after[:1] == word[1][:1]:
                attached = _ATTACHED.get(word[1])
        if scale is None and not percent:
            other_end = _RANGE.match(after)
            if other_end:
                percent = other_end[1] == "%"
                scale = None if percent else _multiple(other_end[1], bool(currencies))
                from_range = scale is not None
        pounds = False
        if word and not currencies:
            name = word[1] if word[1] in _MONEY else word[1].lower().removesuffix("s")
            currencies = _MONEY.get(name, ())
            pounds = name == "pound"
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
            spread=spread,
            maybe_pounds=pounds,
            attached=attached,
            from_range=from_range,
        )


def _multiple(word: str, money: bool) -> float | None:
    name = word.lower()
    found = _SCALES.get(name) or _SCALES.get(name.removesuffix("s")) or _CLEAR.get(name)
    return found or (_SHORT.get(name) if money else None)


def _stated_spread(value: float, after: str) -> tuple[float | None, str]:
    """The uncertainty written after a number, and the text with it removed."""
    unit = _UNIT.match(after)
    for start in (0, unit.end() if unit else 0):
        found = _SPREAD.match(after, start)
        if not found:
            continue
        rest = after[found.end() :]
        if not found[2]:
            return float(found[1]), after[:start] + rest
        if leading_unit(rest) is not None:
            return abs(value) * float(found[1]) / 100, after[:start] + rest  # 5.0 ± 4% kg
        return float(found[1]), after[:start] + "%" + rest  # 12.5 ± 0.3%
    return None, after


def leading_unit(text: str) -> pint.Unit | None:
    """The unit written straight after a number, if there is one."""
    degrees = _DEGREES.match(text)
    if degrees:
        return units.parse("degC" if degrees[1][0].lower() == "c" else "degF")
    power = _POWER_WORD.match(text)
    if power:
        base = _named_unit(power[2])
        return None if base is None else units.ureg.Unit(base ** (2 if power[1][0] in "sS" else 3))
    words = _UNIT.match(text)
    if not words:
        return None
    first = _named_unit(words[1].rstrip("-*/"))
    second = _named_unit(words[2]) if words[2] else None
    return first / second if first is not None and second is not None else first


def _named_unit(word: str) -> pint.Unit | None:
    """A unit, unless it is more likely an ordinary word. pint reads "units" as micro-nits."""
    if word.isalpha() and word.islower() and len(word) > 3 and word.isascii():
        try:
            readings = units.ureg.parse_unit_name(word)
        except Exception:  # pint raises many unrelated types for bad text
            return None
        if not _LONG_PREFIX.match(word) and all(prefix for prefix, _, _ in readings):
            return None
    try:
        return units.parse(word)
    except UnitError:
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
            row = self._ends_a_row(b)
            scale, money, far, exceptions = self._heading(a) if row else (None, (), None, False)
            label = self.text[self._line_start(a) : a]
            per = row and _PER_SOMETHING.search(label) is not None
            number = replace(
                number,
                table_scale=None if per else scale,
                table_currencies=money,
                far_scale=None if per else far,
                exceptions=exceptions,
                per_something=per and scale is not None,
                piece=self._piece(a, b),
            )
            yield number
            longer = self._longer(a, b)
            if longer is not None:
                yield replace(number, value=longer, piece=False)

    def _ends_a_row(self, place: int) -> bool:
        """True if only figures follow on the line, as in a table and unlike in a sentence."""
        following = bisect_right(self._breaks, place)
        stop = self._breaks[following] if following < len(self._breaks) else len(self.text)
        rest = self.text[place:stop].strip()
        words = [w for w in re.findall(r"[A-Za-z]{3,}", rest) if w not in _MONEY]
        return len(words) <= 1 and not (words and rest.endswith("."))

    def _line_start(self, place: int) -> int:
        before = bisect_right(self._breaks, place)
        return self._breaks[before - 1] if before else 0

    def _heading(self, place: int) -> tuple[str | None, tuple[str, ...], str | None, bool]:
        """Multiple and currency announced for a table, as in "In thousands of US dollars".

        Then a multiple announced too far up to be sure that it applies, and whether some figures
        are said to be an exception.
        """
        paragraph = bisect_right(self._blank, place)
        near = self._blank[paragraph - 3] if paragraph >= 3 else 0
        last = None
        for last in _IN_SCALE.finditer(self.text, max(0, place - 20_000), place):  # noqa: B007
            pass
        if last is None:
            return None, (), None, False
        short = (last[4] or "").lower()
        name = last[1] or last[2] or ("thousand" if last[3] or short == "k" else "")
        scale = name.lower() or ("billion" if short in ("bn", "b") else "million")
        if last.start() < near:
            return None, (), scale, False
        stated = _HEADING_MONEY.search(self.text[last.start() : min(last.end() + 40, place)])
        word = stated[0].lower().removesuffix("s") if stated else ""
        excepted = re.search(
            r"\b(?:except|unless|excluding)\b", self.text[last.start() : place][:80]
        )
        currencies = _MONEY.get(word) or _MONEY.get(word.upper()) or ()
        return scale, currencies, None, excepted is not None

    def _piece(self, start: int, end: int) -> bool:
        return self._longer(start, end) is not None

    def _longer(self, start: int, end: int) -> float | None:
        """The value if this is one group of a number written like "1 234 567"."""
        while start >= 2 and (start - 1) in self._single and self.text[start - 2].isdigit():
            start = self.text.rfind(" ", 0, start - 1) + 1
        while end in self._single and re.match(r" \d{3}(?!\d)", self.text[end : end + 5]):
            end += 4
        whole = self.text[start:end]
        if whole.count(" ") > 4:
            return None  # a row of separate readings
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
    _IN_HEAD = {"title", "meta", "link", "style", "script", "base", "noscript", "template"}
    _VOID = {"br", "hr", "img", "input", "meta", "link", "col", "wbr", "area", "base", "source"}
    _CELL = {"td", "th"}
    _LINE = {"br", "tr", "li", "div"}
    _PARAGRAPH = {"p", "table", "h1", "h2", "h3", "h4", "h5", "h6", "ul", "ol", "section"}
    # Their closing tags are optional, so a new one ends the one before.
    _REPLACES = {"li": {"li"}, "p": {"p"}, "td": _CELL, "th": _CELL, "tr": {"td", "th", "tr"}}

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.open: list[tuple[str, bool]] = []
        self.count: Counter[str] = Counter()

    @property
    def hidden(self) -> bool:
        return bool(self.open) and self.open[-1][1]

    def _close(self, tag: str) -> None:
        while self.count[tag]:
            name, _ = self.open.pop()
            self.count[name] -= 1
            if name == tag:
                return

    def _space(self, tag: str) -> None:
        inside_cell = self.count["td"] + self.count["th"] > 0
        if tag in self._CELL:
            self.parts.append("  ")
        elif tag in self._LINE or (tag in self._PARAGRAPH and inside_cell):
            self.parts.append("  " if inside_cell and tag != "tr" else "\n")
        elif tag in self._PARAGRAPH:
            self.parts.append("\n\n")

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        if self.count["head"] and tag not in self._IN_HEAD:
            self._close("head")
        while self.open and self.open[-1][0] in self._REPLACES.get(tag, ()):
            self._close(self.open[-1][0])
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
        self.count[tag] += 1
        if tag in ("sup", "sub") and not self.hidden:
            # Keeps 5<sup>2</sup> from turning into 52.
            self.parts.append("^" if tag == "sup" else "_")

    def handle_startendtag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self._space(tag)

    def handle_endtag(self, tag: str) -> None:
        self._close(tag)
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
