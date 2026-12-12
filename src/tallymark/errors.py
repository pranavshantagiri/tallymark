"""Errors raised by tallymark. Each message says what to do instead."""


class TallymarkError(ValueError):
    """Base class for tallymark errors."""


class UnitError(TallymarkError):
    """A unit is unknown, or does not fit the calculation."""


class OutOfRangeError(TallymarkError):
    """A strict formula was used outside its limits."""


class RecordError(TallymarkError):
    """A saved report is damaged or not a tallymark report."""


class SourceError(TallymarkError):
    """A quote or number could not be found in its document."""
