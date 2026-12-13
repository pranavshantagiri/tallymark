"""Turning values into text and notebook output."""

from __future__ import annotations

from dataclasses import dataclass
from html import escape
from typing import TypeVar

from uncertainties import ufloat

from tallymark.names import from_caller, from_notebook, resolve
from tallymark.value import Value, walk

_SUPERSCRIPT = str.maketrans("-0123456789", "⁻⁰¹²³⁴⁵⁶⁷⁸⁹")
_MAX_DEPTH = 30
_MAX_PARTS = 150
_MAX_ROWS = 60
T = TypeVar("T")
CURVED = (
    "The usual ± can't be trusted here. Within the uncertainty, the formula curves too sharply or "
    "has no answer. Try tm.monte_carlo."
)


# -- numbers ----------------------------------------------------------------------------


def plain_number(x: float, typed: bool = False) -> str:
    """Readable digits. ``typed`` keeps everything the user entered."""
    if x == int(x) and abs(x) < 1e15:
        return str(int(x))
    if typed:
        return f"{x:.12g}"
    if 1e5 <= abs(x) < 1e15:
        return f"{x:.2f}"
    return f"{x:.6g}"


def number_text(value: Value) -> str:
    unit = f" {value.unit}" if value.unit else ""
    u = value.u
    if not u:
        number = plain_number(value.magnitude, typed=value.is_leaf)
        return f"{number} ± ?{unit}" if not value.u_complete else f"{number}{unit}"
    spread = " ± " if value.u_complete else " ± at least "
    return f"{ufloat(value.magnitude, u):.2uP}".replace("±", spread) + unit


def labels(value: Value) -> list[str]:
    found = [] if value.basis == "exact" else [value.basis]
    verdicts = {w.verdict for w in value.warnings}
    for verdict, label in (
        ("outside", "extrapolated"),
        ("borderline", "borderline"),
        ("unknown", "limits not checked"),
    ):
        if verdict in verdicts:
            found.append(label)
    return found


def labelled_text(value: Value) -> str:
    found = labels(value)
    return f"{number_text(value)}  [{', '.join(found)}]" if found else number_text(value)


# -- expressions ------------------------------------------------------------------------

_STRENGTH = {"+": 1, "-": 1, "*": 2, "/": 2, "neg": 3, "**": 4}
_SIGN = {"+": " + ", "-": " - ", "*": " × ", "/": " / "}


def expression(value: Value, names: dict[int, str]) -> str:
    """How a value was calculated, stopping at values that have a name."""
    return _expression(value, names, 0, [_MAX_PARTS])


def _expression(value: Value, names: dict[int, str], depth: int, quota: list[int]) -> str:
    # A short loop can describe a calculation with billions of parts, so stop counting early.
    quota[0] -= 1
    if depth > _MAX_DEPTH or quota[0] < 0:
        return "…"
    if value.op == "leaf":
        return number_text(value)

    def part(x: Value | float, needs: int) -> str:
        if not isinstance(x, Value):
            text = plain_number(x, typed=True)
            return f"({text})" if x < 0 and needs > 1 else text
        if id(x) in names:
            return names[id(x)]
        text = _expression(x, names, depth + 1, quota)
        strength = _STRENGTH.get(x.op, 5)
        wrap = needs > 0 and (strength < needs or (x.is_leaf and " " in text))
        return f"({text})" if wrap else text

    if value.op == "formula":
        assert value.call is not None
        shown = {
            k: part(v, 0) if isinstance(v, Value | float) else repr(v)
            for k, v in value.call.arguments.items()
        }
        given = ", ".join(k if k == text else f"{k}={text}" for k, text in shown.items())
        return f"{value.call.formula}({given})"
    if value.op == "to":
        return f"{part(value.inputs[0], 5)} in {value.unit or 'plain numbers'}"
    if value.op == "neg":
        return f"-{part(value.inputs[0], 3)}"
    if value.op == "**":
        base, power = value.inputs
        if isinstance(power, float) and power.is_integer() and abs(power) < 1000:
            return part(base, 5) + str(int(power)).translate(_SUPERSCRIPT)
        return f"{part(base, 5)}^{part(power, 5)}"
    if value.op in _SIGN:
        own = _STRENGTH[value.op]
        left, right = value.inputs
        stricter = own + 1 if value.op in "-/" else own
        return part(left, own) + _SIGN[value.op] + part(right, stricter)
    return f"{value.op}({part(value.inputs[0], 0)})"


# -- explain ----------------------------------------------------------------------------


@dataclass(frozen=True)
class Explanation:
    """What ``explain`` returns. Print it, or leave it last in a notebook cell."""

    text: str

    def __str__(self) -> str:
        return self.text

    __repr__ = __str__

    def _repr_html_(self) -> str:
        return f'<pre style="white-space:pre-wrap">{escape(self.text)}</pre>'


def explain(value: Value) -> Explanation:
    """Say how a value was worked out and what it depends on."""
    _require_value(value, "explain")
    return Explanation(explain_text(value, from_caller(2)))


def explain_text(value: Value, found: dict[int, str]) -> str:
    history = walk(value)
    names = resolve(history, found)
    title = names.get(id(value), "result")
    lines = [f"{title} = {number_text(value)}"]

    steps = [v for v in history if not v.is_leaf and (id(v) in names or v is value)]
    if steps:
        lines += ["", "How"]
        for step in _trim(steps, lines):
            shown = {k: n for k, n in names.items() if k != id(step)}
            line = f"  {names.get(id(step), title)} = {expression(step, shown)}"
            lines.append(line if step is value else f"{line} = {number_text(step)}")

    leaves = [v for v in history if v.is_leaf]
    if leaves:
        lines += ["", "Inputs"]
        for leaf in _trim(leaves, lines):
            name = names.get(id(leaf), "(no name)")
            source = leaf.source or ("" if leaf.own_basis == "exact" else "no source given")
            lines.append(f"  {name} = {number_text(leaf)}  {leaf.own_basis}  {source}".rstrip())

    formulas = [v.call for v in history if v.call]
    if formulas:
        lines += ["", "Formulas"]
        for call in _trim(formulas, lines):
            lines.append(f"  {call.formula}: {call.source or 'no source given'}")
            if not call.limits_stated:
                lines.append("    limits not stated")
            lines += [f"    {check.verdict}: {check.message}" for check in call.checks]
            if call.limits_stated and call.unchecked:
                lines.append(f"    not checked: {', '.join(call.unchecked)}")
            if not call.recorded:
                lines.append("    its steps were not recorded")
            lines.append("    its own accuracy is not included in the uncertainty")

    lines += ["", f"Basis: {value.basis}"]
    missing = value.missing_uncertainty
    if missing:
        listed = ", ".join(called(v, names) for v in missing[:_MAX_ROWS])
        lines.append(f"Uncertainty not known for: {listed}")
    if value.curvature:
        lines.append(CURVED)
    if value.warnings:
        lines.append(f"Warnings: {len(value.warnings)} (see Formulas)")
    return "\n".join(lines)


def _trim(items: list[T], lines: list[str]) -> list[T]:
    if len(items) > _MAX_ROWS:
        lines.append(f"  (first {_MAX_ROWS} of {len(items)})")
    return items[:_MAX_ROWS]


def called(value: Value, names: dict[int, str]) -> str:
    if id(value) in names:
        return names[id(value)]
    if value.call:
        return value.call.formula
    return expression(value, names)


def _require_value(value: object, function: str) -> None:
    if not isinstance(value, Value):
        raise TypeError(
            f"{function} needs a tallymark value, got {type(value).__name__}. Make one with "
            "tm.measured, tm.cited, tm.assumed or tm.estimated"
        )


# -- budget -----------------------------------------------------------------------------


@dataclass(frozen=True)
class Share:
    name: str
    contribution: float
    percent: float

    @property
    def percent_text(self) -> str:
        return _percent(self.percent)


@dataclass(frozen=True)
class Budget:
    """Which inputs the uncertainty comes from, largest first."""

    shares: tuple[Share, ...]
    unit: str
    missing: tuple[str, ...]
    curved: bool = False
    cancels: bool = False

    def __str__(self) -> str:
        if not self.shares and not self.missing and not self.curved:
            if self.cancels:
                return "The uncertainties of the inputs cancel out completely."
            return "Every input is exact, so there is no uncertainty to divide up."
        width = max((len(s.name) for s in self.shares), default=0)
        lines = ["Where the uncertainty comes from"] if self.shares else []
        for s in self.shares:
            amount = f"± {s.contribution:.2g} {self.unit}".rstrip()
            lines.append(f"  {s.name:<{width}}  {s.percent_text:>6}  {amount}")
        if self.missing:
            lines.append("Can't be ranked, uncertainty not known: " + ", ".join(self.missing))
        if self.curved:
            lines.append(CURVED)
        return "\n".join(lines)

    __repr__ = __str__

    def _repr_html_(self) -> str:
        return f'<pre style="white-space:pre-wrap">{escape(str(self))}</pre>'


def budget(value: Value) -> Budget:
    """Show which inputs matter most for the uncertainty.

    The percentages are shares of the variance, so they add up to 100.
    """
    _require_value(value, "budget")
    return budget_of(value, from_caller(2))


def budget_of(value: Value, found: dict[int, str]) -> Budget:
    history = walk(value)
    names = resolve(history, found)
    shares: list[Share] = []
    u = value.u
    if u:
        parts = value._mag.error_components()
        noise = max(1e-9 * u, 1e-13 * value._gross)  # shares this small are only rounding
        for leaf in history:
            size = 0.0 if isinstance(leaf._mag, float) or not leaf.is_leaf else parts.get(leaf._mag)
            if size and size > noise:
                shares.append(Share(called(leaf, names), size, 100 * (size / u) ** 2))
        shares.sort(key=lambda s: -round(s.percent, 6))
    missing = tuple(called(v, names) for v in value.missing_uncertainty)
    uncertain = any(v.u for v in history if v.is_leaf)
    return Budget(tuple(shares), value.unit, missing, bool(value.curvature), uncertain)


def _percent(x: float) -> str:
    if 99.95 <= x < 100 - 1e-6:
        return ">99.9%"
    return "<0.1%" if x < 0.05 else f"{x:.1f}%"


# -- notebook ---------------------------------------------------------------------------


def value_html(value: Value) -> str:
    """One line with the details folded away. Uses the notebook's own colours."""
    tags = "".join(
        ' <span style="border:1px solid currentColor;border-radius:3px;padding:0 .35em;'
        f'font-size:.8em;opacity:.8">{escape(label)}</span>'
        for label in labels(value)
    )
    details = escape(explain_text(value, from_notebook()))
    return (
        f'<details><summary style="cursor:pointer"><b>{escape(number_text(value))}</b>{tags}'
        f'</summary><pre style="white-space:pre-wrap">{details}</pre></details>'
    )
