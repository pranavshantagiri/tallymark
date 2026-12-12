"""A report somebody else can read and check, as one self-contained web page."""

from __future__ import annotations

import os
from dataclasses import dataclass
from html import escape
from pathlib import Path
from typing import Any

from tallymark.curve import measure
from tallymark.errors import TallymarkError
from tallymark.formula import Check
from tallymark.names import from_caller, resolve
from tallymark.record import MAX_RESULTS, MAX_TEXT, Rebuilt, canonical, to_record
from tallymark.show import CURVED, budget_of, called, expression, labels, number_text
from tallymark.value import Value, walk

MAX_ROWS = 300
DATA_OPEN = '<script type="application/json" id="tallymark-record">'
DATA_CLOSE = "</script>"


@dataclass(frozen=True)
class Report:
    """What ``report`` returns. Save it with ``.save("name.html")``."""

    html: str
    record: dict[str, Any]

    def save(self, path: str | Path) -> Path:
        """Write the report to an .html file, replacing any file already there."""
        path = Path(path)
        if path.suffix.lower() not in (".html", ".htm"):
            raise TallymarkError(f"reports are web pages, so use a name like {path.stem}.html")
        temporary = path.with_name(path.name + ".part")
        temporary.write_text(self.html, encoding="utf-8", newline="\n")
        os.replace(temporary, path)
        return path

    def __repr__(self) -> str:
        return f"Report({self.record['title']!r}). Save it with .save('report.html')"

    def _repr_html_(self) -> str:
        return (
            f'<iframe srcdoc="{escape(self.html)}" sandbox="" title="tallymark report" '
            'style="width:100%;height:640px;border:1px solid currentColor"></iframe>'
        )


def report(
    *values: Value,
    title: str = "Calculation report",
    author: str | None = None,
    notes: str | None = None,
) -> Report:
    """Gather one or more results and everything behind them into a report."""
    return make_report(values, from_caller(2), title, author, notes)


def make_report(
    values: tuple[Value, ...],
    found: dict[int, str],
    title: str = "Calculation report",
    author: str | None = None,
    notes: str | None = None,
) -> Report:
    if not values or not all(isinstance(v, Value) for v in values):
        raise TypeError("report needs one or more tallymark values")
    for text in (title, author, notes):
        if text is not None and not isinstance(text, str):
            raise TypeError("title, author and notes must be text")
        if text is not None and len(text) > MAX_TEXT:
            raise TallymarkError(f"title, author and notes can have up to {MAX_TEXT} characters")
    values = tuple({id(v): v for v in values}.values())
    if len(values) > MAX_RESULTS:
        raise TallymarkError(f"a report can have up to {MAX_RESULTS} results")
    record = to_record(values, found, title, author, notes)
    html = _page_of(Rebuilt(record), record)
    history = walk(*values)
    before = [(v, v._curvature, v._gross) for v in history]
    measure(values, everything=True)
    again = render(values, resolve(history, found), title, author, notes, canonical(record))
    for v, curvature, gross in before:  # leave no trace, so printing later is not affected
        v._curvature, v._gross = curvature, gross
    if html != again:
        raise TallymarkError("this calculation can't be saved in a form that can be checked")
    return Report(html, record)


def _page_of(rebuilt: Rebuilt, record: dict[str, Any]) -> str:
    """Build the page from the saved data alone, exactly as verify will."""
    if rebuilt.problems:
        raise TallymarkError(
            "this calculation can't be saved in a form that can be checked: " + rebuilt.problems[0]
        )
    return page_again(rebuilt, record)


def page_again(rebuilt: Rebuilt, record: dict[str, Any]) -> str:
    measure(rebuilt.results, everything=True)
    names = resolve(walk(*rebuilt.results), {})
    return render(
        rebuilt.results,
        names,
        rebuilt.title,
        rebuilt.author,
        rebuilt.notes,
        canonical(record),
    )


# -- the page ---------------------------------------------------------------------------

_STYLE = """
:root{color-scheme:light dark;--ink:#1b1f23;--soft:#5b6470;--line:#d5dae0;--page:#fff;
--wash:#f5f7f9;--warn:#8a3b00;--warnwash:#fff3e6;--bar:#3b6ea5}
@media (prefers-color-scheme:dark){:root{--ink:#e6e9ec;--soft:#a0a9b4;--line:#3a424c;
--page:#15181c;--wash:#1e2329;--warn:#ffb070;--warnwash:#33230f;--bar:#7fb0e6}}
*{box-sizing:border-box}
body{margin:0 auto;padding:2.5rem 1.25rem 4rem;max-width:60rem;background:var(--page);
color:var(--ink);font:16px/1.55 system-ui,-apple-system,"Segoe UI",sans-serif}
h1{font-size:1.7rem;line-height:1.25;margin:0}
h2{font-size:1.1rem;margin:2.25rem 0 .5rem}
p{margin:.4rem 0;max-width:42rem}
.soft{color:var(--soft)}
.result{margin:1.25rem 0;padding:.9rem 1.1rem;border:1px solid var(--line);border-radius:6px}
.result b{display:block;font-size:1.6rem;line-height:1.3;font-variant-numeric:tabular-nums}
.tag{display:inline-block;border:1px solid currentColor;border-radius:3px;padding:0 .4em;
font-size:.8rem;margin-right:.3rem}
.bad{color:var(--warn)}
.check{background:var(--warnwash);border-radius:6px;padding:.8rem 1.1rem;margin:1.25rem 0}
.check h2{margin:0 0 .3rem}
.check ul{margin:0;padding-left:1.2rem}
.scroll{overflow-x:auto}
table{border-collapse:collapse;width:100%;font-size:.94rem}
th,td{text-align:left;vertical-align:top;padding:.45rem .9rem .45rem 0;
border-bottom:1px solid var(--line)}
th{font-weight:600;color:var(--soft);font-size:.82rem}
td{overflow-wrap:break-word}
td a{overflow-wrap:anywhere}
td.n{white-space:nowrap;font-variant-numeric:tabular-nums}
blockquote{margin:.3rem 0 0;padding-left:.7rem;border-left:2px solid var(--line)}
.bar{display:inline-block;height:.6rem;background:var(--bar);border-radius:2px;min-width:1px}
footer{margin-top:3rem;padding-top:1rem;border-top:1px solid var(--line);font-size:.86rem}
code{font:.9em ui-monospace,Consolas,monospace;overflow-wrap:anywhere}
@media print{body{padding:0;max-width:none;font-size:11pt}.result,.check,tr{break-inside:avoid}
h2{break-after:avoid}}
""".strip()


def render(
    values: tuple[Value, ...],
    names: dict[int, str],
    title: str,
    author: str | None,
    notes: str | None,
    data: str,
) -> str:
    """Build the page. It depends only on its arguments, so verify can build it again."""
    history = walk(*values)
    out = [
        "<!doctype html>",
        '<html lang="en"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width,initial-scale=1">',
        '<meta http-equiv="Content-Security-Policy" '
        "content=\"default-src 'none'; style-src 'unsafe-inline'\">",
        f"<title>{escape(title)}</title>",
        f"<style>{_STYLE}</style></head><body>",
        f"<h1>{escape(title)}</h1>",
    ]
    if author:
        out.append(f'<p class="soft">{escape(author)}</p>')
    if notes:
        out += [f"<p>{escape(line)}</p>" for line in notes.splitlines() if line.strip()]

    for value in values:
        tags = "".join(_tag(label) for label in labels(value))
        out.append(
            f'<div class="result">{escape(names.get(id(value), "Result"))}'
            f"<b>{escape(number_text(value))}</b>{tags}</div>"
        )
    out += _things_to_check(history, names, values)

    steps = [v for v in history if not v.is_leaf and (id(v) in names or _among(v, values))]
    out += _table(
        "How it was worked out",
        ("Name", "Calculation", "Value"),
        [
            (
                _text(names.get(id(v), "Result")),
                _text(expression(v, {k: n for k, n in names.items() if k != id(v)})),
                _number(v),
            )
            for v in steps[:MAX_ROWS]
        ],
        len(steps),
    )
    leaves = [v for v in history if v.is_leaf]
    out += _table(
        "Inputs",
        ("Name", "Value", "How we know", "Source"),
        [
            (
                _text(names.get(id(v), "(no name)")),
                _number(v),
                _text(v.own_basis or ""),
                _source(v),
            )
            for v in leaves[:MAX_ROWS]
        ],
        len(leaves),
    )
    out += _formulas(history)
    for value in values:
        out += _shares(value, names, len(values) > 1)

    out += [
        "<footer>",
        "<p>The ± is one standard uncertainty. It comes from the inputs and does not include "
        "errors in the formulas themselves.</p>",
        "<p>Anyone can check this file with <code>tallymark verify</code>. That shows whether "
        "the page matches its data and whether the arithmetic repeats. It does not show who made "
        "the report or whether the sources are right.</p>",
        "</footer>",
        DATA_OPEN + _script_safe(data) + DATA_CLOSE,
        "</body></html>",
        "",
    ]
    return "\n".join(out).replace("\r\n", "\n").replace("\r", "\n")


def _script_safe(data: str) -> str:
    for char in "<>&":
        data = data.replace(char, f"\\u{ord(char):04x}")
    return data


def _things_to_check(
    history: list[Value], names: dict[int, str], results: tuple[Value, ...]
) -> list[str]:
    notes: list[str] = []
    for v in history:
        if v.call:
            notes += [str(w) for w in v.call.warnings]
    for basis, what in (("estimated", "Guessed"), ("assumed", "Assumed")):
        chosen = [v for v in history if v.is_leaf and v.own_basis == basis]
        if chosen:
            notes.append(f"{what}: {_listed([called(v, names) for v in chosen])}")
    missing = [v for v in history if not v.u_stated]
    if missing:
        notes.append(f"Uncertainty not known: {_listed([called(v, names) for v in missing])}")
    curved = [v for v in results if v.curvature]
    if curved:
        notes.append(f"{_listed([names.get(id(v), 'Result') for v in curved])}: {CURVED}")
    no_source = [v for v in history if v.is_leaf and not v.source and v.own_basis != "exact"]
    if no_source:
        notes.append(f"No source given: {_listed([called(v, names) for v in no_source])}")
    for v in history:
        for note in (v.evidence or {}).get("notes", ()):
            notes.append(f"{called(v, names)}: {note}")
    if not notes:
        return []
    items = "".join(f"<li>{escape(note)}</li>" for note in dict.fromkeys(notes))
    return [f'<div class="check"><h2>Check these first</h2><ul>{items}</ul></div>']


def _listed(items: list[str]) -> str:
    items = list(dict.fromkeys(items))
    more = f" and {len(items) - 20} more" if len(items) > 20 else ""
    return ", ".join(items[:20]) + more


def _formulas(history: list[Value]) -> list[str]:
    calls = [v.call for v in history if v.call]
    rows = []
    for call in calls[:MAX_ROWS]:
        lines = [_judged(check) for check in call.checks]
        if not call.limits_stated:
            lines.append("limits not stated")
        elif call.unchecked:
            lines.append(escape(f"not checked: {', '.join(call.unchecked)}"))
        if not call.recorded:
            lines.append("its steps were not recorded")
        rows.append(
            (_text(call.formula), "<td>" + "<br>".join(lines) + "</td>", _link(call.source))
        )
    return _table("Formulas", ("Name", "Limits", "Source"), rows, len(calls))


def _judged(check: Check) -> str:
    text = escape(check.message)
    return text if check.verdict == "inside" else f'<span class="bad">{text}</span>'


def _shares(value: Value, names: dict[int, str], several: bool) -> list[str]:
    shares = budget_of(value, names).shares
    if not shares:
        return []
    title = "Where the uncertainty comes from"
    if several:
        title += f": {names.get(id(value), 'Result')}"
    rows = [
        (
            _text(share.name),
            f'<td class="n">{escape(share.percent_text)}</td>',
            f'<td style="width:45%"><span class="bar" style="width:{share.percent:.1f}%"></span>'
            "</td>",
        )
        for share in shares[:MAX_ROWS]
    ]
    return _table(title, ("Input", "Share", ""), rows, len(shares))


def _source(value: Value) -> str:
    cell = _link(value.source)[4:-5]
    found = value.evidence
    if found:
        cell += (
            f"<blockquote>{escape(found['quote'])}</blockquote>"
            f'<span class="soft">{escape(found["document"])}, line {found["line"]}</span>'
        )
    return f"<td>{cell}</td>"


def _link(source: str | None) -> str:
    if not source:
        return "<td>none given</td>"
    text = escape(source)
    if source.startswith(("https://", "http://")) and not any(c.isspace() for c in source):
        return f'<td><a href="{text}" rel="noopener noreferrer">{text}</a></td>'
    return f"<td>{text}</td>"


def _table(title: str, heads: tuple[str, ...], rows: list[Any], total: int) -> list[str]:
    if not rows:
        return []
    head = "".join(f"<th>{escape(h)}</th>" for h in heads)
    body = "\n".join(f"<tr>{''.join(row)}</tr>" for row in rows)
    note = (
        [f'<p class="soft">Showing {len(rows)} of {total}. The rest are in the file\'s data.</p>']
        if total > len(rows)
        else []
    )
    return [
        f"<h2>{escape(title)}</h2>",
        f'<div class="scroll"><table><tr>{head}</tr>',
        body,
        "</table></div>",
        *note,
    ]


def _text(text: str) -> str:
    return f"<td>{escape(text)}</td>"


def _number(value: Value) -> str:
    return f'<td class="n">{escape(number_text(value))}</td>'


def _tag(label: str) -> str:
    bad = " bad" if label in ("extrapolated", "borderline", "limits not checked") else ""
    return f'<span class="tag{bad}">{escape(label)}</span>'


def _among(value: Value, values: tuple[Value, ...]) -> bool:
    return any(value is v for v in values)
