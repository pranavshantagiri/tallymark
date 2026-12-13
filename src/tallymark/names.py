"""Finding out what the user called their values."""

from __future__ import annotations

import sys
from collections.abc import Iterable

from tallymark.value import Value


def from_caller(depth: int) -> dict[int, str]:
    """Names of the values visible where the user called us.

    ``depth`` counts frames up from this function. An explicit ``name=`` always wins, so this
    only fills gaps.
    """
    try:
        frame = sys._getframe(depth)
    except ValueError:
        return {}
    found: dict[int, str] = {}
    for scope in (frame.f_globals, frame.f_locals):
        for name, thing in list(scope.items()):
            if isinstance(thing, Value) and name.isidentifier() and name[0] != "_":
                found[id(thing)] = name
    return found


def from_notebook() -> dict[int, str]:
    """Names of the values in a running notebook.

    A notebook shows a value from inside its own code, so the caller's frame is not the user's.
    """
    shell = sys.modules.get("IPython")
    get = getattr(shell, "get_ipython", None)
    session = get() if get else None
    scope = getattr(session, "user_ns", None)
    if not isinstance(scope, dict):
        return {}
    return {
        id(thing): name
        for name, thing in list(scope.items())
        if isinstance(thing, Value) and name.isidentifier() and name[0] != "_"
    }


def resolve(values: Iterable[Value], found: dict[int, str]) -> dict[int, str]:
    """One name per value where there is one, without using a name twice."""
    values = list(values)
    # An unnamed number passed to a formula is known by the formula's own word for it.
    given = {
        id(argument): name
        for value in values
        if value.call
        for name, argument in value.call.arguments.items()
        if isinstance(argument, Value) and argument.is_leaf
    }
    names: dict[int, str] = {}
    used: set[str] = set()
    for value in values:
        wanted = value.name or found.get(id(value)) or given.get(id(value))
        if not wanted:
            continue
        name, count = wanted, 2
        while name in used:
            name, count = f"{wanted} ({count})", count + 1
        used.add(name)
        names[id(value)] = name
    return names
