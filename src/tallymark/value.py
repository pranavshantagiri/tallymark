"""Values that remember where they came from."""

from __future__ import annotations

import math
from collections.abc import Callable, Iterator
from numbers import Real
from pathlib import Path
from typing import TYPE_CHECKING, Any, NoReturn

import pint
from uncertainties import Variable, ufloat, umath

from tallymark import units
from tallymark.errors import TallymarkError, UnitError

if TYPE_CHECKING:
    from tallymark.formula import Call, Warning_

BASES = ("exact", "measured", "cited", "assumed", "estimated")
Number = float | int


class Value:
    """One number with its unit, uncertainty, basis, source and history.

    Make one with ``measured``, ``cited``, ``assumed``, ``estimated`` or ``exact``.
    """

    __slots__ = (
        "_mag",
        "_unit",
        "op",
        "inputs",
        "own_basis",
        "u_stated",
        "source",
        "name",
        "evidence",
        "call",
        "_curvature",
        "_gross",
    )

    # Makes numpy numbers hand the calculation over to us instead of taking us apart.
    __array_ufunc__ = None

    def __init__(
        self,
        mag: Any,
        unit: pint.Unit,
        op: str,
        inputs: tuple[Value | float, ...] = (),
        *,
        own_basis: str | None = None,
        u_stated: bool = True,
        source: str | None = None,
        name: str | None = None,
        evidence: dict[str, Any] | None = None,
        call: Call | None = None,
    ) -> None:
        self._mag = mag
        self._unit = unit
        self.op = op
        self.inputs = inputs
        self.own_basis = own_basis
        self.u_stated = u_stated
        self.source = source
        self.name = name
        self.evidence = evidence
        self.call = call
        self._curvature: float | None = None
        self._gross = 0.0

    # -- reading ------------------------------------------------------------------------

    @property
    def magnitude(self) -> float:
        """The central number on its own, without its receipts."""
        return _central(self._mag)

    @property
    def unit(self) -> str:
        return units.text(self._unit)

    @property
    def u(self) -> float | None:
        """Standard uncertainty in this value's unit, or None if nothing is known."""
        spread = _spread(self._mag)
        if spread < 0.02 * self.curvature:
            return None
        if spread < 1e-13 * self._gross:
            spread = 0.0  # what rounding leaves when equal and opposite effects cancel
        if not spread and self.missing_uncertainty:
            return None
        return spread

    @property
    def curvature(self) -> float:
        """How far the formula bends within the uncertainty, if that is too much to ignore.

        Zero in ordinary cases. Otherwise ``u`` is too small, and ``tm.monte_carlo`` does better.
        """
        if self._curvature is None:
            from tallymark.curve import measure

            measure((self,))
        assert self._curvature is not None
        return self._curvature

    @property
    def is_leaf(self) -> bool:
        return self.op == "leaf"

    @property
    def leaves(self) -> tuple[Value, ...]:
        """The values somebody entered that this one depends on."""
        return tuple(v for v in walk(self) if v.is_leaf)

    @property
    def bases(self) -> frozenset[str]:
        return frozenset(v.own_basis for v in walk(self) if v.own_basis) or frozenset(["exact"])

    @property
    def basis(self) -> str:
        """The weakest basis this value depends on."""
        return max(self.bases, key=BASES.index)

    @property
    def missing_uncertainty(self) -> tuple[Value, ...]:
        """Inputs and formulas whose uncertainty is not known."""
        return tuple(v for v in walk(self) if not v.u_stated)

    @property
    def u_complete(self) -> bool:
        """Whether ``u`` covers every input and can be relied on."""
        return not self.missing_uncertainty and not self.curvature

    @property
    def warnings(self) -> tuple[Warning_, ...]:
        """Everything that went wrong with a formula's limits on the way here."""
        return tuple(w for v in walk(self) if v.call for w in v.call.warnings)

    @property
    def extrapolated(self) -> bool:
        return any(w.verdict == "outside" for w in self.warnings)

    # -- converting ---------------------------------------------------------------------

    def to(self, unit: str) -> Value:
        """This value in another unit. It stays the same measurement."""
        return self._to(units.parse(unit))

    def _to(self, target: pint.Unit) -> Value:
        if target == self._unit:
            return self
        return Value(self._mag_in(target), target, "to", (self,))

    def _mag_in(self, target: pint.Unit) -> Any:
        if target == self._unit:
            return self._mag
        if units.turns_meet_hertz(self._unit, target):
            raise UnitError(
                f"converting {_unit_name(self._unit)} to {_unit_name(target)} is ambiguous: one "
                "turn per second could mean 1 Hz or 2π radians per second. Use 'turn/s' or 'rad/s' "
                "to say which you mean"
            )
        try:
            converted = units.ureg.Quantity(self._mag, self._unit).to(target).magnitude
        except pint.DimensionalityError:
            raise UnitError(
                f"can't convert {_unit_name(self._unit)} to {_unit_name(target)}: "
                "they measure different things"
            ) from None
        except OverflowError:
            raise TallymarkError(
                f"the value is too large to represent in {_unit_name(target)}"
            ) from None
        return _finite(converted, "to")

    # -- arithmetic ---------------------------------------------------------------------

    def __add__(self, other: Any) -> Value:
        return apply("+", (self, other))

    def __radd__(self, other: Any) -> Value:
        return apply("+", (other, self))

    def __sub__(self, other: Any) -> Value:
        return apply("-", (self, other))

    def __rsub__(self, other: Any) -> Value:
        return apply("-", (other, self))

    def __mul__(self, other: Any) -> Value:
        return apply("*", (self, other))

    def __rmul__(self, other: Any) -> Value:
        return apply("*", (other, self))

    def __truediv__(self, other: Any) -> Value:
        return apply("/", (self, other))

    def __rtruediv__(self, other: Any) -> Value:
        return apply("/", (other, self))

    def __pow__(self, other: Any) -> Value:
        return apply("**", (self, other))

    def __rpow__(self, other: Any) -> Value:
        return apply("**", (other, self))

    def __neg__(self) -> Value:
        return apply("neg", (self,))

    def __pos__(self) -> Value:
        return self

    def __abs__(self) -> Value:
        return apply("abs", (self,))

    # -- comparing ----------------------------------------------------------------------

    def _compare(self, other: Any) -> tuple[float, float]:
        if isinstance(other, Value):
            return self.magnitude, _central(other._mag_in(self._unit))
        number = _number(other)
        if number == 0 and not units.is_offset(self._unit):
            return self.magnitude, 0.0
        if not self._unit.dimensionless:
            raise UnitError(
                f"can't compare a value in {_unit_name(self._unit)} with the plain number "
                f"{other}. Give the number a unit first"
            )
        return _central(self._mag_in(units.PLAIN)), number

    def __lt__(self, other: Any) -> bool:
        a, b = self._compare(other)
        return a < b

    def __le__(self, other: Any) -> bool:
        a, b = self._compare(other)
        return a <= b

    def __gt__(self, other: Any) -> bool:
        a, b = self._compare(other)
        return a > b

    def __ge__(self, other: Any) -> bool:
        a, b = self._compare(other)
        return a >= b

    def __eq__(self, other: object) -> bool:
        try:
            a, b = self._compare(other)
        except (UnitError, TypeError):
            return False
        return a == b

    __hash__ = None  # type: ignore[assignment]

    def __bool__(self) -> bool:
        return self.magnitude != 0

    def __float__(self) -> NoReturn:
        raise TypeError(
            "turning this into a plain float would drop its unit and uncertainty. Use "
            "value.magnitude if you want that, or tm.sqrt, tm.exp, tm.log and friends "
            "instead of the math module"
        )

    def __reduce__(self) -> NoReturn:
        raise TypeError("values can't be pickled. Save a report with tm.report(...) instead")

    def __copy__(self) -> Value:
        return self

    def __deepcopy__(self, memo: object) -> Value:
        return self

    # -- showing ------------------------------------------------------------------------

    @property
    def text(self) -> str:
        """Number, uncertainty and unit, without the labels."""
        from tallymark.show import number_text

        return number_text(self)

    def __str__(self) -> str:
        from tallymark.show import labelled_text

        return labelled_text(self)

    __repr__ = __str__

    def __format__(self, spec: str) -> str:
        if not spec:
            return str(self)
        u = self.u
        number = format(self.magnitude, spec)
        if u:
            number += f" ±{'' if self.u_complete else ' at least'} {format(u, spec)}"
        elif not self.u_complete:
            number += " ± ?"
        return f"{number} {self.unit}".rstrip()

    def _repr_html_(self) -> str:
        from tallymark.show import value_html

        return value_html(self)


# -- walking the history ----------------------------------------------------------------


def parents(value: Value) -> Iterator[Value]:
    for item in value.inputs:
        if isinstance(item, Value):
            yield item
    if value.call:
        yield from (a for a in value.call.arguments.values() if isinstance(a, Value))


def walk(*roots: Value) -> list[Value]:
    """Every value the roots depend on, inputs before results, each one once."""
    done: set[int] = set()
    order: list[Value] = []
    stack = [(root, False) for root in reversed(roots)]
    while stack:
        value, ready = stack.pop()
        if id(value) in done:
            continue
        if ready:
            done.add(id(value))
            order.append(value)
            continue
        stack.append((value, True))
        stack.extend((p, False) for p in reversed(list(parents(value))) if id(p) not in done)
    return order


# -- calculating ------------------------------------------------------------------------


def apply(op: str, inputs: tuple[Any, ...], unit: pint.Unit | None = None) -> Value:
    """Do one step of arithmetic and remember it."""
    args = tuple(x if isinstance(x, Value) else _number(x) for x in inputs)
    if op == "to":
        assert unit is not None and isinstance(args[0], Value)
        return Value(args[0]._mag_in(unit), unit, "to", args)
    if len(args) == 2 and all(isinstance(x, Value) and not x.is_leaf for x in args):
        for x in args:
            _settle(x)
    try:
        mag, result_unit = _RULES[op](*args)
    except ZeroDivisionError:
        raise TallymarkError(f"can't work out {_describe(op, args)}: division by zero") from None
    except OverflowError:
        raise TallymarkError(f"{_describe(op, args)} is too large to represent") from None
    except pint.OffsetUnitCalculusError:
        raise UnitError(
            f"can't work out {_describe(op, args)}: temperatures in Celsius or Fahrenheit "
            "can't be added together or multiplied. Convert first with .to('kelvin')"
        ) from None
    mag = _finite(mag, op, args)
    return Value(mag, result_unit, op, args)


def _settle(x: Any) -> None:
    """Add up what this value's uncertainty depends on so far.

    Otherwise a loop such as ``y = y + y * r`` doubles the work for every round, and printing the
    result takes hours.
    """
    if not isinstance(x._mag, float):
        x._mag.derivatives  # noqa: B018


Arg = Value | float
Outcome = tuple[Any, pint.Unit]


def _add(a: Arg, b: Arg, sign: int = 1) -> Outcome:
    if isinstance(a, Value) and isinstance(b, Value):
        if a._unit == b._unit and not units.is_offset(a._unit):
            return (a._mag + b._mag if sign > 0 else a._mag - b._mag), a._unit
        if units.is_offset(a._unit) or units.is_offset(b._unit):
            qa = units.ureg.Quantity(a._mag, a._unit)
            qb = units.ureg.Quantity(b._mag, b._unit)
            total: Any
            try:
                total = qa + qb if sign > 0 else qa - qb
            except pint.DimensionalityError:
                raise _mismatch(a, b, sign) from None
            return total.magnitude, total.units
        try:
            other = b._mag_in(a._unit)
        except UnitError:
            raise _mismatch(a, b, sign) from None
        return (a._mag + other if sign > 0 else a._mag - other), a._unit
    if not isinstance(a, Value) and not isinstance(b, Value):
        return a + sign * b, units.PLAIN
    value, number = (a, b) if isinstance(a, Value) else (b, a)
    assert isinstance(value, Value) and isinstance(number, float)
    if number == 0 and not units.is_offset(value._unit):
        return (value._mag if sign > 0 or value is a else -value._mag), value._unit
    if not value._unit.dimensionless:
        raise UnitError(
            f"can't {'add' if sign > 0 else 'subtract'} the plain number {number:g} and a "
            f"value in {_unit_name(value._unit)}. Give the number a unit, for example "
            f"tm.exact({number:g}, {units.exact_text(value._unit)!r})"
        )
    mag = value._mag_in(units.PLAIN)
    if sign > 0:
        return mag + number, units.PLAIN
    return (mag - number if value is a else number - mag), units.PLAIN


def _mismatch(a: Value, b: Value, sign: int) -> UnitError:
    return UnitError(
        f"can't {'add' if sign > 0 else 'subtract'} {_unit_name(a._unit)} and "
        f"{_unit_name(b._unit)}: they measure different things"
    )


def _factor(x: Arg, alone: bool) -> Outcome:
    """Magnitude and unit ready to multiply. Percentages become plain numbers."""
    if not isinstance(x, Value):
        return x, units.PLAIN
    if units.is_offset(x._unit):
        raise pint.OffsetUnitCalculusError(x._unit)
    factor = None if alone else units.plain_factor(x._unit)
    return (x._mag, x._unit) if factor is None else (x._mag * factor, units.PLAIN)


def _multiply(a: Arg, b: Arg) -> Outcome:
    alone = not (isinstance(a, Value) and isinstance(b, Value))
    (ma, ua), (mb, ub) = _factor(a, alone), _factor(b, alone)
    unit, factor = units.multiply(ua, ub)
    mag = ma * mb
    return (mag if factor == 1.0 else mag * factor), unit


def _divide(a: Arg, b: Arg) -> Outcome:
    # "5 / 20%" means 25, so only dividing *by* a plain number keeps the percent sign.
    alone = not isinstance(b, Value)
    (ma, ua), (mb, ub) = _factor(a, alone), _factor(b, alone)
    unit, factor = units.divide(ua, ub)
    mag = ma / mb
    return (mag if factor == 1.0 else mag * factor), unit


def _power(a: Arg, b: Arg) -> Outcome:
    if not isinstance(b, Value) and b == 0:
        return _check_power(_mag(a), 0.0), units.PLAIN  # x**0 is 1, with no unit
    if isinstance(b, Value):
        if b._mag == 0 and b._unit.dimensionless:
            return _check_power(_mag(a), 0.0), units.PLAIN
        if not b._unit.dimensionless:
            raise UnitError(f"a power must be a plain number, not {_unit_name(b._unit)}")
        exponent = b._mag_in(units.PLAIN)
    else:
        exponent = b
    base, unit = _factor(a, alone=False)
    if unit != units.PLAIN:
        if not isinstance(exponent, float):
            raise UnitError(
                f"can't raise a value in {_unit_name(unit)} to an uncertain power: the result "
                "would have no definite unit"
            )
        unit, factor = units.power(unit, exponent)
        return _check_power(base, exponent) * factor, unit
    return _check_power(base, exponent), unit


def _check_power(base: Any, exponent: Any) -> Any:
    b, e = _central(base), _central(exponent)
    if b < 0 and not e.is_integer():
        raise TallymarkError(f"{b:g} to the power {e:g} is not a real number")
    return base**exponent


def _negate(a: Arg) -> Outcome:
    assert isinstance(a, Value)
    if units.is_offset(a._unit):
        raise pint.OffsetUnitCalculusError(a._unit)
    return -a._mag, a._unit


def _absolute(a: Arg) -> Outcome:
    assert isinstance(a, Value)
    return (a._mag if _central(a._mag) >= 0 else -a._mag), a._unit


def _square_root(a: Arg) -> Outcome:
    return _power(a, 0.5)


def _plain_function(name: str, result: pint.Unit = units.PLAIN) -> Callable[[Arg], Outcome]:
    function = getattr(umath, name)

    def run(a: Arg) -> Outcome:
        if isinstance(a, Value):
            if not a._unit.dimensionless:
                raise UnitError(
                    f"{name} needs a plain number but got {_unit_name(a._unit)}. Divide by a "
                    "reference value first"
                )
            a = a._mag_in(units.PLAIN)
        try:
            return function(a), result
        except ValueError:
            raise TallymarkError(f"{name} of {_central(a):g} is not a real number") from None

    return run


_RADIAN = units.parse("radian")
_RULES: dict[str, Callable[..., Outcome]] = {
    "+": _add,
    "-": lambda a, b: _add(a, b, -1),
    "*": _multiply,
    "/": _divide,
    "**": _power,
    "neg": _negate,
    "abs": _absolute,
    "sqrt": _square_root,
    **{name: _plain_function(name) for name in ("exp", "log", "log10", "sin", "cos", "tan")},
    **{name: _plain_function(name, _RADIAN) for name in ("asin", "acos", "atan")},
}
OPERATIONS = frozenset(_RULES) | {"to"}


# -- small helpers ----------------------------------------------------------------------


def _central(mag: Any) -> float:
    return mag if isinstance(mag, float) else float(mag.nominal_value)


def _mag(arg: Arg) -> Any:
    return arg._mag if isinstance(arg, Value) else arg


def _spread(mag: Any) -> float:
    """Standard uncertainty. Written out because squaring very small numbers gives zero."""
    if isinstance(mag, float):
        return 0.0
    if isinstance(mag, Variable):
        return float(mag.std_dev)
    return math.hypot(*mag.error_components().values())


def _number(x: Any) -> float:
    if isinstance(x, Real) and not isinstance(x, bool):
        number = float(x)
        if not math.isfinite(number):
            raise TallymarkError(f"{number} is not a usable number")
        return number
    if isinstance(x, bool | str | complex) or x is None:
        raise TypeError(f"expected a number, got {type(x).__name__} ({x!r})")
    if hasattr(x, "__len__") or hasattr(x, "shape"):
        raise TypeError(
            f"tallymark works on one number at a time, not {type(x).__name__}. Use a loop or a "
            "list comprehension"
        )
    raise TypeError(f"expected a number, got {type(x).__name__}")


def _finite(mag: Any, op: str, args: tuple[Arg, ...] = ()) -> Any:
    if isinstance(mag, int):
        mag = float(mag)
    if not math.isfinite(_central(mag)):
        raise TallymarkError(f"{_describe(op, args)} is too large to represent")
    # Only these can have an infinite slope, and checking costs time.
    if op in _STEEP and not isinstance(mag, float) and not math.isfinite(_spread(mag)):
        raise TallymarkError(
            f"the uncertainty of {_describe(op, args)} can't be worked out: the curve is "
            "vertical there"
        )
    return mag


_STEEP = frozenset({"**", "sqrt", "asin", "acos", "log", "log10"})


def _describe(op: str, args: tuple[Arg, ...]) -> str:
    shown = [a.text if isinstance(a, Value) else f"{a:g}" for a in args]
    if len(shown) == 2:
        return f"({shown[0]}) {op} ({shown[1]})"
    return f"{op}({', '.join(shown)})"


def _unit_name(unit: pint.Unit) -> str:
    return units.text(unit) or "a plain number"


# -- making values ----------------------------------------------------------------------


def make(
    basis: str,
    value: Number,
    unit: str = "",
    u: Number | None = None,
    *,
    source: str | None = None,
    name: str | None = None,
    evidence: dict[str, Any] | None = None,
) -> Value:
    if isinstance(value, Value):
        raise TypeError("this is already a tallymark value")
    if not isinstance(unit, str):
        raise TypeError(
            f"the unit must be text such as 'm', got {type(unit).__name__}. The order is "
            "value, unit, uncertainty"
        )
    for label, text in (("source", source), ("name", name)):
        if text is not None and not isinstance(text, str):
            raise TypeError(f"{label} must be text, got {type(text).__name__}")
    number = _number(value)
    mag: Any = number
    if u is not None:
        spread = _number(u)
        if spread < 0:
            raise TallymarkError("an uncertainty can't be negative")
        if spread > 0:
            mag = ufloat(number, spread)
    return Value(
        mag,
        units.parse(unit),
        "leaf",
        own_basis=basis,
        u_stated=u is not None,
        source=_tidy_text(source),
        name=_tidy_text(name),
        evidence=evidence,
    )


def _tidy_text(text: str | None) -> str | None:
    return (text or "").replace("\r\n", "\n").strip() or None


def measured(
    value: Number,
    unit: str = "",
    u: Number | None = None,
    *,
    source: str | None = None,
    name: str | None = None,
) -> Value:
    """A number you read from an instrument.

    ``u`` is the standard uncertainty in the same unit. Leave it out if you don't know it.
    """
    return make("measured", value, unit, u, source=source, name=name)


def cited(
    value: Number,
    unit: str = "",
    u: Number | None = None,
    *,
    source: str,
    quote: str | None = None,
    document: str | Path | None = None,
    name: str | None = None,
) -> Value:
    """A number taken from a document, a label or another person. The source is required.

    Give ``quote`` and ``document`` (a text or HTML file) to have the number looked up. It is an
    error if the quote is not there or says something else.
    """
    if not isinstance(source, str) or not source.strip():
        raise TallymarkError("a cited value needs a source: where did you read it?")
    if (quote is None) != (document is None):
        raise TallymarkError("give both quote and document, or neither")
    found = make("cited", value, unit, u, source=source, name=name)
    if quote is not None and document is not None:
        from tallymark.sources import match, read_document

        text = read_document(document)
        evidence = match(
            quote, found.magnitude, found._unit, text, found.u if u is not None else None
        )
        found.evidence = evidence.as_data()
    return found


def assumed(
    value: Number,
    unit: str = "",
    u: Number | None = None,
    *,
    source: str | None = None,
    name: str | None = None,
) -> Value:
    """A number you chose. Use ``source`` to say why."""
    return make("assumed", value, unit, u, source=source, name=name)


def estimated(
    value: Number,
    unit: str = "",
    u: Number | None = None,
    *,
    source: str | None = None,
    name: str | None = None,
) -> Value:
    """A guess, by a person or by an AI model."""
    return make("estimated", value, unit, u, source=source, name=name)


def exact(
    value: Number, unit: str = "", *, source: str | None = None, name: str | None = None
) -> Value:
    """A number that is exact by definition, such as 60 seconds in a minute."""
    return make("exact", value, unit, 0, source=source, name=name)


pi = exact(math.pi, name="π", source="mathematical constant")
e = exact(math.e, name="e", source="mathematical constant")


def _function(name: str, doc: str) -> Callable[[Any], Value]:
    def run(x: Any) -> Value:
        return apply(name, (x,))

    run.__name__ = run.__qualname__ = name
    run.__doc__ = doc
    return run


sqrt = _function("sqrt", "Square root. Units are halved too: m² becomes m.")
exp = _function("exp", "e to the power x. Needs a plain number.")
log = _function("log", "Natural logarithm. Needs a plain number.")
log10 = _function("log10", "Base-10 logarithm. Needs a plain number.")
sin = _function("sin", "Sine of an angle. Plain numbers are read as radians.")
cos = _function("cos", "Cosine of an angle. Plain numbers are read as radians.")
tan = _function("tan", "Tangent of an angle. Plain numbers are read as radians.")
asin = _function("asin", "Inverse sine, in radians.")
acos = _function("acos", "Inverse cosine, in radians.")
atan = _function("atan", "Inverse tangent, in radians.")
