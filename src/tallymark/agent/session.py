"""One conversation's receipts. Everything here works without MCP."""

from __future__ import annotations

import re
from pathlib import Path, PureWindowsPath

from tallymark import units
from tallymark.agent.arithmetic import calculate, typed_numbers
from tallymark.agent.textcheck import TextCheck, check_text
from tallymark.errors import SourceError, TallymarkError
from tallymark.record import Json, Rebuilt
from tallymark.report import make_report
from tallymark.show import explain_text, labels, number_text
from tallymark.sources import TEXT_TYPES, Document, match, read_document
from tallymark.value import Value, estimated, make, walk

MAX_RECEIPTS = 1000
MAX_LINES = 200
MAX_READ = 20_000
_NAME = re.compile(r"\[(R\d{1,6})\]$")


class Session:
    """Receipts for one conversation, limited to the documents in one folder."""

    def __init__(self, documents: str | Path, output: str | Path | None = None) -> None:
        self.folder = Path(documents).resolve()
        if not self.folder.is_dir():
            raise SourceError(f"there is no folder {self.folder}")
        self.output = None if output is None else Path(output).resolve()
        if self.output is not None and self.output.is_relative_to(self.folder):
            raise SourceError(
                "the output folder can't be inside the documents folder, or the model could quote "
                "its own reports"
            )
        self.receipts: dict[str, Value] = {}
        self._documents: dict[Path, Document] = {}
        self._saved: set[Path] = set()

    # -- documents ----------------------------------------------------------------------

    def documents(self) -> list[str]:
        """Names of the documents that can be quoted."""
        return sorted(
            p.relative_to(self.folder).as_posix()
            for p in self.folder.rglob("*")
            if p.is_file() and p.suffix.lower() in TEXT_TYPES and self._inside(p)
        )

    def read(self, document: str, first_line: int = 1, lines: int = MAX_LINES) -> str:
        """Part of a document, with line numbers."""
        text = self._open(document).text.splitlines()
        first = max(1, first_line)
        chosen = text[first - 1 : first - 1 + max(1, min(lines, MAX_LINES))]
        body = "\n".join(f"{first + i}: {line}" for i, line in enumerate(chosen))
        if len(body) > MAX_READ:
            body = body[:MAX_READ] + "\n(cut off here, ask for fewer lines)"
        return f"{document}, {len(text)} lines in total\n{body}"

    def _inside(self, path: Path) -> bool:
        return path.resolve().is_relative_to(self.folder)

    def _open(self, name: str) -> Document:
        # Look at the text first. On Windows even looking up //server/file contacts that server.
        windows = PureWindowsPath(name)
        if windows.drive or windows.root or ".." in windows.parts or ":" in name or "\0" in name:
            raise SourceError(f"{name!r} is not one of the documents")
        path = (self.folder / name).resolve()
        if not path.is_relative_to(self.folder) or path.suffix.lower() not in TEXT_TYPES:
            raise SourceError(f"{name!r} is not one of the documents")
        if path not in self._documents:
            if not path.is_file():
                raise SourceError(f"{name!r} is not one of the documents")
            self._documents[path] = read_document(path)
        return self._documents[path]

    # -- receipts -----------------------------------------------------------------------

    def cite(self, value: float, unit: str, quote: str, document: str, name: str = "") -> str:
        """Give a receipt for a number that a document states."""
        text = self._open(document)
        found = match(quote, float(value), units.parse(unit), text)
        cited = make("cited", value, unit, source=document, evidence=found.as_data())
        reply = self._issue(cited, name)
        return reply + "".join(f"\nNote: {note}" for note in found.notes)

    def estimate(self, value: float, unit: str, reason: str, name: str = "") -> str:
        """Give a receipt for a guess. It is labelled as one everywhere."""
        if not reason.strip():
            raise TallymarkError("say why you chose this number")
        return self._issue(estimated(value, unit, source=reason), name)

    def compute(self, calculation: str, unit: str = "", name: str = "") -> str:
        """Work something out from receipts, and give a receipt for the result."""
        result = calculate(calculation, self.receipts)
        if unit:
            result = result.to(unit)
        if any(result is value for value in self.receipts.values()) or result.is_leaf:
            raise TallymarkError("that is not a calculation. Use the receipt you already have")
        guessed = [v for v in walk(result) if v.source and v.source.startswith("typed into")]
        reply = self._issue(result, name)
        if guessed:
            listed = ", ".join(sorted({number_text(v).split(" ")[0] for v in guessed}))
            reply += f"\nNote: {listed} had no receipt, so the result counts as estimated"
        elif typed := typed_numbers(calculation):
            reply += f"\nTyped into the calculation: {', '.join(typed)}"
        return reply

    def explain(self, receipt: str) -> str:
        """How a receipt's number was worked out."""
        return explain_text(self._get(receipt), {})

    def check_text(self, text: str) -> TextCheck:
        """Find numbers in a text that have no receipt or do not match it."""
        return check_text(text, self.receipts)

    def report(self, filename: str, title: str, receipts: list[str] | None = None) -> Path:
        """Save a page showing the receipts and everything behind them."""
        if self.output is None:
            raise TallymarkError("no output folder was set, so reports can't be saved")
        if Path(filename).name != filename or not re.fullmatch(r"[\w][\w .-]*\.html", filename):
            raise TallymarkError("use a plain file name such as answer.html")
        path = self.output / filename
        if path.exists() and path not in self._saved:
            raise TallymarkError(f"{filename} already exists. Choose another name")
        chosen = [self._get(r) for r in receipts] if receipts else self._final()
        if not chosen:
            raise TallymarkError("there are no receipts yet")
        self.output.mkdir(parents=True, exist_ok=True)
        make_report(tuple(chosen), {}, title).save(path)
        self._saved.add(path)
        return path

    def _final(self) -> list[Value]:
        """Receipts that no other receipt was built from."""
        values = list(self.receipts.values())
        used = {id(x) for value in values for x in walk(value) if x is not value}
        return [value for value in values if id(value) not in used]

    def _get(self, receipt: str) -> Value:
        key = receipt.strip().strip("[]")
        if key not in self.receipts:
            raise TallymarkError(f"there is no receipt called {receipt!r}")
        return self.receipts[key]

    def _issue(self, value: Value, name: str) -> str:
        if len(self.receipts) >= MAX_RECEIPTS:
            raise TallymarkError(f"one session can hold {MAX_RECEIPTS} receipts")
        receipt = f"R{len(self.receipts) + 1}"
        # The tag is part of the name so that it shows up in the saved report.
        label = " ".join(name.replace("[", "(").replace("]", ")").split())[:80]
        value.name = f"{label} [{receipt}]".strip()
        self.receipts[receipt] = value
        return f"{receipt} = {shown(value)}  ({', '.join(labels(value)) or 'exact'})"


def shown(value: Value) -> str:
    """The number as a model should read it, with enough digits to round correctly."""
    if value.u:
        return number_text(value)
    return f"{value.magnitude:.12g} {units.text(value._unit)}".strip()


def receipts_in(record: Json) -> dict[str, Value]:
    """The receipts stored in a saved report."""
    found: dict[str, Value] = {}
    for value in Rebuilt(record).values:
        tag = _NAME.search(value.name or "")
        if tag:
            found[tag[1]] = value
    return found
