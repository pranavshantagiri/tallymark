"""The shared unit registry and cached facts about units."""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Any

import pint

from tallymark.errors import UnitError

ureg: pint.UnitRegistry[Any] = pint.UnitRegistry()
SCALES = {"thousand": 1e3, "million": 1e6, "billion": 1e9}
for _name, _size in SCALES.items():
    ureg.define(f"{_name} = {_size:g}")
# Each currency is its own dimension, so adding dollars to euros is an error.
CURRENCIES = ("USD", "EUR", "GBP", "INR", "JPY", "CNY", "CAD", "AUD", "CHF", "SGD")
for _name in CURRENCIES:
    ureg.define(f"{_name} = [currency_{_name}]")

PLAIN = ureg.Unit("")
MAX_UNIT_LENGTH = 100
MAX_POWER = 100
_NUMBER = re.compile(r"(?<![\w.])\d+(?:\.\d+)?(?:[eE][+-]?\d+)?")


@lru_cache(maxsize=1024)
def parse(text: str) -> pint.Unit:
    """Turn unit text into a unit, with a readable error."""
    if len(text) > MAX_UNIT_LENGTH:
        raise UnitError(f"unit text is longer than {MAX_UNIT_LENGTH} characters")
    if not _numbers_are_powers(text):
        raise UnitError(
            f"can't read the unit {text!r}. Numbers may only be powers, as in 'm^2' or 'm^0.5'"
        )
    try:
        unit = ureg.parse_units(text.strip())
        str(unit.dimensionality)
        return unit
    except Exception as error:  # pint raises many unrelated types for bad text
        raise UnitError(
            f"can't read the unit {text!r}. Examples that work: 'm', 'm/s^2', 'kW*h', "
            "'degC', 'percent', 'million USD'"
        ) from error


def _numbers_are_powers(text: str) -> bool:
    """Refuse things like 9**9**9**9, which would keep the parser busy forever."""
    for found in _NUMBER.finditer(text):
        before = text[: found.start()].rstrip(" (+-")
        after = text[found.end() :].lstrip(" )")
        if before.endswith(("**", "^")):
            if float(found[0]) > MAX_POWER or after.startswith(("**", "^")):
                return False
        elif float(found[0]) != 1:
            return False
    return True


@lru_cache(maxsize=1024)
def is_offset(unit: pint.Unit) -> bool:
    """True for scales whose zero is not a true zero, such as Celsius."""
    return bool(ureg.Quantity(0.0, unit).to_base_units().magnitude != 0)


@lru_cache(maxsize=1024)
def plain_factor(unit: pint.Unit) -> float | None:
    """The number to multiply by to make a percent-like unit a plain number."""
    if unit == PLAIN or not unit.dimensionless or is_offset(unit):
        return None
    return float(ureg.Quantity(1.0, unit).to(PLAIN).magnitude)


@lru_cache(maxsize=1024)
def multiply(a: pint.Unit, b: pint.Unit) -> tuple[pint.Unit, float]:
    return _tidy(a * b)


@lru_cache(maxsize=1024)
def divide(a: pint.Unit, b: pint.Unit) -> tuple[pint.Unit, float]:
    return _tidy(a / b)


def _tidy(unit: Any) -> tuple[pint.Unit, float]:
    """Collapse leftovers such as m/mm into a plain factor."""
    factor = plain_factor(unit)
    if factor is not None and len(dict(unit._units)) > 1:
        return PLAIN, factor
    return unit, 1.0


def text(unit: pint.Unit) -> str:
    """Short text for display, for example 'm/s²'."""
    if unit == PLAIN:
        return ""
    parts = dict(unit._units)
    scale = next((s for s in SCALES if parts.get(s) == 1 and len(parts) > 1), None)
    if scale:
        return f"{scale} {text(unit / ureg.Unit(scale))}"
    return f"{unit:~P}"


def exact_text(unit: pint.Unit) -> str:
    """Long text that parses back to the same unit."""
    return "" if unit == PLAIN else f"{unit:D}"
