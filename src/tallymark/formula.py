"""Formulas that know where they are valid."""

from __future__ import annotations

import functools
import inspect
from collections.abc import Callable, Collection, Iterator, Mapping
from dataclasses import dataclass
from numbers import Real
from typing import Any, TypeVar

import pint

from tallymark import units
from tallymark.errors import OutOfRangeError, TallymarkError, UnitError
from tallymark.value import Value, _central, _number, _spread

F = TypeVar("F", bound=Callable[..., Any])
VERDICTS = ("inside", "borderline", "outside", "unknown")
# Lets 100 cm meet a limit of 1 m despite rounding in the last digit.
_SLACK = 1e-12
MAX_INSIDE = 1000


@dataclass(frozen=True)
class Range:
    low: float | None
    high: float | None
    unit: pint.Unit | None = None

    def __str__(self) -> str:
        unit = f" {units.text(self.unit)}" if self.unit else ""
        if self.low is None:
            return f"up to {self.high:g}{unit}"
        if self.high is None:
            return f"{self.low:g}{unit} or more"
        return f"{self.low:g} to {self.high:g}{unit}"


@dataclass(frozen=True)
class Choices:
    allowed: tuple[str, ...]

    def __str__(self) -> str:
        return "one of " + ", ".join(self.allowed)


Limit = Range | Choices
Argument = Value | float | str | bool | None


@dataclass(frozen=True)
class Check:
    input: str
    limit: Limit
    verdict: str
    message: str


@dataclass(frozen=True)
class Warning_:
    formula: str
    input: str
    verdict: str
    message: str

    def __str__(self) -> str:
        return f"{self.formula}: {self.message}"


@dataclass(frozen=True)
class Call:
    """One use of a formula: what went in and how it compared with the limits."""

    formula: str
    source: str | None
    arguments: Mapping[str, Argument]
    limits_stated: bool
    checks: tuple[Check, ...]
    recorded: bool

    @property
    def warnings(self) -> tuple[Warning_, ...]:
        return tuple(
            Warning_(self.formula, c.input, c.verdict, c.message)
            for c in self.checks
            if c.verdict != "inside"
        )

    @property
    def unchecked(self) -> tuple[str, ...]:
        checked = {c.input for c in self.checks}
        return tuple(name for name in self.arguments if name not in checked)


def model(
    valid: Mapping[str, Any] | None = None,
    *,
    source: str | None = None,
    strict: bool = False,
) -> Callable[[F], F]:
    """Mark a function as a formula, optionally with the limits it is valid in.

    ``valid`` maps argument names to ``(low, high)``, ``(low, high, "unit")`` or a list of
    allowed choices. With ``strict=True`` an input outside the limits raises an error.
    """
    if callable(valid):
        raise TypeError("write @tm.model() with brackets")
    limits = None if valid is None else parse_limits(valid)

    def decorate(function: F) -> F:
        signature = inspect.signature(function)
        for name in limits or ():
            if name not in signature.parameters:
                raise TallymarkError(
                    f"{function.__name__} has no argument called {name!r}. It has: "
                    + ", ".join(signature.parameters)
                )

        @functools.wraps(function)
        def wrapper(*args: Any, **kwargs: Any) -> Value:
            bound = signature.bind(*args, **kwargs)
            bound.apply_defaults()
            checks = tuple(
                judge(name, limit, bound.arguments[name]) for name, limit in (limits or {}).items()
            )
            if strict:
                for check in checks:
                    if check.verdict == "outside":
                        raise OutOfRangeError(f"{function.__name__}: {check.message}")
            result = function(*args, **kwargs)
            return _wrap(function.__name__, source, limits, checks, bound, signature, result)

        wrapper.limits = limits  # type: ignore[attr-defined]
        wrapper.source = source  # type: ignore[attr-defined]
        return wrapper  # type: ignore[return-value]

    return decorate


def _wrap(
    name: str,
    source: str | None,
    limits: Mapping[str, Limit] | None,
    checks: tuple[Check, ...],
    bound: inspect.BoundArguments,
    signature: inspect.Signature,
    result: Any,
) -> Value:
    arguments = _arguments(bound, signature)
    recorded = isinstance(result, Value)
    call = Call(name, source, arguments, limits is not None, checks, recorded)
    basis = "cited" if source else "assumed"
    if isinstance(result, Value):
        return Value(
            result._mag,
            result._unit,
            "formula",
            (result,),
            own_basis=basis,
            call=call,
            name=None,
        )
    if not isinstance(result, Real) or isinstance(result, bool):
        raise TypeError(
            f"{name} must return one number, not {type(result).__name__}. Return each result "
            "from its own formula"
        )
    uncertain = any(isinstance(a, Value) and a.u != 0 for a in arguments.values())
    return Value(
        _number(result),
        units.PLAIN,
        "formula",
        own_basis=basis,
        u_stated=not uncertain,
        call=call,
    )


def _arguments(bound: inspect.BoundArguments, signature: inspect.Signature) -> dict[str, Argument]:
    flat: dict[str, Any] = {}
    for name, value in bound.arguments.items():
        kind = signature.parameters[name].kind
        if kind is inspect.Parameter.VAR_POSITIONAL:
            flat.update({f"{name}[{i}]": item for i, item in enumerate(value)})
        elif kind is inspect.Parameter.VAR_KEYWORD:
            flat.update(value)
        else:
            flat[name] = value
    found: dict[str, Argument] = {}
    for name, value in flat.items():
        inside = list(_inside(name, value))
        if inside:
            found.update(inside)
        else:
            found[name] = _plain(value)
    return found


def _inside(name: str, value: Any, depth: int = 0) -> Iterator[tuple[str, Value]]:
    """Values kept in lists, tuples, sets, dictionaries or object arrays."""
    if isinstance(value, Value):
        if depth:
            yield name, value
        return
    if depth > 4 or isinstance(value, str | bytes):
        return
    if isinstance(value, Mapping):
        items = [(str(key), item) for key, item in value.items()]
    elif isinstance(value, Collection) or type(value).__name__ == "ndarray":
        items = [(str(i), item) for i, item in enumerate(value)]
    else:
        return
    for key, item in items[:MAX_INSIDE]:
        yield from _inside(f"{name}[{key}]", item, depth + 1)


def _plain(value: Any) -> Argument:
    if value is None or isinstance(value, Value | str | bool):
        return value
    if isinstance(value, Real):
        return float(value)
    return f"<{type(value).__name__}>"


# -- limits -----------------------------------------------------------------------------


def parse_limits(valid: Mapping[str, Any]) -> dict[str, Limit]:
    if not valid:
        raise TallymarkError("valid={} says nothing. Leave valid out if no limits are known")
    return {name: _parse_limit(name, spec) for name, spec in valid.items()}


def _parse_limit(name: str, spec: Any) -> Limit:
    if isinstance(spec, list | set | frozenset):
        if not spec or not all(isinstance(s, str) and s for s in spec):
            raise TallymarkError(f"the choices for {name!r} must be one or more pieces of text")
        return Choices(tuple(sorted(spec)))
    if not isinstance(spec, tuple) or len(spec) not in (2, 3):
        raise TallymarkError(
            f"the limits for {name!r} must look like (low, high), (low, high, 'unit') or a "
            "list of choices"
        )
    low, high = (None if x is None else _number(x) for x in spec[:2])
    if low is None and high is None:
        raise TallymarkError(f"the limits for {name!r} are empty. Give a low or a high value")
    if low is not None and high is not None and low > high:
        raise TallymarkError(f"the limits for {name!r} are the wrong way round")
    return Range(low, high, units.parse(spec[2]) if len(spec) == 3 else None)


def judge(name: str, limit: Limit, argument: Any) -> Check:
    """Compare one argument with its limit."""
    if argument is None:
        return Check(name, limit, "unknown", f"{name} was not given, so it was not checked")
    if isinstance(limit, Choices):
        if not isinstance(argument, str):
            raise TypeError(f"{name} must be {limit}, got {type(argument).__name__}")
        if argument in limit.allowed:
            return Check(name, limit, "inside", f"{name} is {argument}")
        return Check(name, limit, "outside", f"{name} is {argument!r}, not {limit}")

    centre, spread = _position(name, limit, argument)
    shown = argument.text if isinstance(argument, Value) else f"{centre:g}"
    verdict = "inside"
    if not _within(limit, centre):
        verdict = "outside"
    elif not (_within(limit, centre - 2 * spread) and _within(limit, centre + 2 * spread)):
        verdict = "borderline"
    message = {
        "inside": f"{name} = {shown} is within the valid range, {limit}"
        + (", but its uncertainty is not known" if _vague(argument) else ""),
        "borderline": f"{name} = {shown} may be outside the valid range, {limit}",
        "outside": f"{name} = {shown} is outside the valid range, {limit}",
    }[verdict]
    return Check(name, limit, verdict, message)


def _vague(argument: Any) -> bool:
    return isinstance(argument, Value) and bool(argument.missing_uncertainty)


def _position(name: str, limit: Range, argument: Any) -> tuple[float, float]:
    if not isinstance(argument, Value):
        number = _number(argument)
        if limit.unit is not None and limit.unit != units.PLAIN:
            unit = units.exact_text(limit.unit)
            raise UnitError(
                f"{name} has limits in {units.text(limit.unit)} but was given the plain number "
                f"{number:g}. Use a value with a unit, for example "
                f"tm.assumed({number:g}, {unit!r})"
            )
        return number, 0.0
    try:
        mag = argument._mag_in(limit.unit or units.PLAIN)
    except UnitError:
        wanted = units.text(limit.unit) if limit.unit else "no unit"
        raise UnitError(
            f"{name} is in {argument.unit or 'no unit'}, but its limits have {wanted}"
        ) from None
    return _central(mag), _spread(mag)


def _within(limit: Range, x: float) -> bool:
    low, high = limit.low, limit.high
    slack = _SLACK * max(abs(low or 0.0), abs(high or 0.0))
    return (low is None or x >= low - slack) and (high is None or x <= high + slack)
