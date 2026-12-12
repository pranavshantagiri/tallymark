"""Numbers that keep their receipts.

>>> import tallymark as tm
>>> length = tm.measured(1.200, "m", 0.002, source="ruler")
>>> period = tm.measured(2.20, "s", 0.05, source="stopwatch")
>>> 4 * tm.pi**2 * length / period**2
9.79 ± 0.45 m/s²  [measured]
"""

from tallymark.compare import agree, monte_carlo
from tallymark.errors import (
    OutOfRangeError,
    RecordError,
    SourceError,
    TallymarkError,
    UnitError,
)
from tallymark.formula import model
from tallymark.report import report
from tallymark.show import budget, explain
from tallymark.value import (
    Value,
    acos,
    asin,
    assumed,
    atan,
    cited,
    cos,
    e,
    estimated,
    exact,
    exp,
    log,
    log10,
    measured,
    pi,
    sin,
    sqrt,
    tan,
)
from tallymark.verify import verify

__version__ = "0.3.0"

__all__ = [
    "OutOfRangeError",
    "RecordError",
    "SourceError",
    "TallymarkError",
    "UnitError",
    "Value",
    "acos",
    "agree",
    "asin",
    "assumed",
    "atan",
    "budget",
    "cited",
    "cos",
    "e",
    "estimated",
    "exact",
    "exp",
    "explain",
    "log",
    "log10",
    "measured",
    "model",
    "monte_carlo",
    "pi",
    "report",
    "sin",
    "sqrt",
    "tan",
    "verify",
]
