"""Checking a saved report, without ever running anything stored in it."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from tallymark.errors import RecordError, SourceError, TallymarkError
from tallymark.record import Json, Rebuilt, fingerprint, parse
from tallymark.report import DATA_CLOSE, DATA_OPEN, page_again
from tallymark.sources import Document, match, read_document
from tallymark.value import Value, walk

MAX_BYTES = 20_000_000
OK, PROBLEM, NOT_CHECKED = "ok", "problem", "not checked"


@dataclass(frozen=True)
class Finding:
    name: str
    status: str
    detail: str


@dataclass(frozen=True)
class Verification:
    findings: tuple[Finding, ...]

    @property
    def problems(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.status == PROBLEM)

    @property
    def not_checked(self) -> tuple[Finding, ...]:
        return tuple(f for f in self.findings if f.status == NOT_CHECKED)

    def __str__(self) -> str:
        lines = [f"{f.status.upper():<12} {f.name}: {f.detail}" for f in self.findings]
        lines.append("")
        lines.append(
            "This does not show who made the report, whether the formulas are the right ones, or "
            "whether the sources are correct."
        )
        return "\n".join(lines)

    __repr__ = __str__


def verify(path: str | Path, documents: Iterable[str | Path] = ()) -> Verification:
    """Check a saved report.

    Looks at whether the file matches its own hash, whether the visible page matches the data,
    whether the arithmetic gives the same answers again, and, for any ``documents`` you supply,
    whether the quotes are really in them.
    """
    page = _read(Path(path))
    try:
        return _verify(page, documents)
    except TallymarkError:
        raise
    except Exception as error:  # a hostile file must never look like a finished check
        raise RecordError(f"the report is damaged ({type(error).__name__})") from None


def _verify(page: str, documents: Iterable[str | Path]) -> Verification:
    record = parse(_data(page))
    findings = [_intact(record)]
    rebuilt = Rebuilt(record)
    findings.append(_page(page, record, rebuilt))
    findings.append(_arithmetic(rebuilt))
    findings += _sources(rebuilt, documents)
    return Verification(tuple(findings))


def load(path: str | Path) -> Json:
    """The data inside a saved report, refused if it does not match its hash."""
    record = parse(_data(_read(Path(path))))
    if _intact(record).status != OK:
        raise RecordError(f"{Path(path).name} was changed after it was saved")
    return record


def _read(path: Path) -> str:
    try:
        if path.stat().st_size > MAX_BYTES:
            raise RecordError(f"{path.name} is larger than {MAX_BYTES // 1_000_000} MB")
        return path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except OSError as error:
        raise RecordError(f"can't open {path.name}: {error.strerror}") from None
    except UnicodeDecodeError:
        raise RecordError(f"{path.name} is not a tallymark report") from None


def _data(page: str) -> str:
    if page.count(DATA_OPEN) != 1:
        raise RecordError("this is not a tallymark report")
    return page.split(DATA_OPEN)[1].split(DATA_CLOSE)[0]


def _intact(record: Json) -> Finding:
    stated = record.get("hash")
    if stated == fingerprint(record):
        return Finding("Data", OK, "matches its hash, so it was not changed by accident")
    return Finding("Data", PROBLEM, "does not match its hash. It was changed after it was saved")


def _page(page: str, record: Json, rebuilt: Rebuilt) -> Finding:
    from tallymark import __version__

    made_with = record.get("made_with")
    if made_with != __version__:
        return Finding(
            "Page",
            NOT_CHECKED,
            f"it was made with tallymark {made_with!s:.20}, and this is {__version__}",
        )
    again = page_again(rebuilt, record)
    if again == page:
        return Finding("Page", OK, "what you see matches the data")
    return Finding("Page", PROBLEM, "what you see does not match the data")


def _arithmetic(rebuilt: Rebuilt) -> Finding:
    if rebuilt.problems:
        more = len(rebuilt.problems) - 5
        detail = "; ".join(rebuilt.problems[:5]) + (f"; and {more} more" if more > 0 else "")
        return Finding("Arithmetic", PROBLEM, detail)
    if rebuilt.not_recomputed:
        formulas = ", ".join(dict.fromkeys(rebuilt.not_recomputed))
        return Finding(
            "Arithmetic",
            NOT_CHECKED,
            f"{_steps(rebuilt.recomputed)} repeated, but the result of {formulas} was taken as "
            "given because its steps were not recorded",
        )
    return Finding("Arithmetic", OK, f"{_steps(rebuilt.recomputed)} repeated, same answers")


def _steps(count: int) -> str:
    return f"{count} step" if count == 1 else f"{count} steps"


def _sources(rebuilt: Rebuilt, paths: Iterable[str | Path]) -> list[Finding]:
    cited = [v for v in walk(*rebuilt.results) if v.is_leaf and v.own_basis == "cited"]
    supplied = {d.sha256: d for d in (read_document(p) for p in paths)}
    if not cited:
        return [Finding("Sources", OK, "no cited numbers to look up")]
    return [_source(value, supplied) for value in cited]


def _source(value: Value, supplied: dict[str, Document]) -> Finding:
    label = f"Source of {value.name or value.text}"
    found = value.evidence
    if not found:
        return Finding(label, NOT_CHECKED, f"no quote was recorded. It says: {value.source}")
    document = supplied.get(found["sha256"])
    if document is None:
        if any(d.name == found["document"] for d in supplied.values()):
            return Finding(
                label, PROBLEM, f"{found['document']} is not the same file that was quoted"
            )
        return Finding(label, NOT_CHECKED, f"supply {found['document']} to check it")
    try:
        u = value.u if value.u_stated else None
        again = match(found["quote"], value.magnitude, value._unit, document, u).as_data()
    except SourceError as error:
        return Finding(label, PROBLEM, str(error))
    if again != found:
        return Finding(label, PROBLEM, "the recorded evidence does not match the document")
    notes = f" ({'; '.join(found['notes'])})" if found["notes"] else ""
    return Finding(label, OK, f"quote and number found in {document.name}{notes}")


__all__ = ["Finding", "TallymarkError", "Verification", "verify"]
