"""The ``tallymark`` command."""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence

from tallymark.errors import TallymarkError

NO_PROBLEM, PROBLEM_FOUND, UNREADABLE = 0, 1, 2


def main(arguments: Sequence[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        # Windows may default to an encoding that has no ± or ².
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(prog="tallymark", description="Check a tallymark report.")
    commands = parser.add_subparsers(dest="command", required=True)
    check = commands.add_parser(
        "verify",
        help="check a saved report",
        description="Check a saved report. Exit code 0 means no problem was found, 1 means a "
        "problem was found, and 2 means the file could not be read.",
    )
    check.add_argument("report", help="the .html file")
    check.add_argument(
        "--document",
        action="append",
        default=[],
        metavar="FILE",
        help="a source document to look quotes up in (repeatable)",
    )
    check.add_argument(
        "--strict", action="store_true", help="also exit with 1 if anything was not checked"
    )
    options = parser.parse_args(arguments)

    from tallymark.verify import verify

    try:
        result = verify(options.report, options.document)
    except TallymarkError as error:
        print(f"Can't check this: {error}", file=sys.stderr)
        return UNREADABLE
    print(result)
    if result.problems or (options.strict and result.not_checked):
        return PROBLEM_FOUND
    return NO_PROBLEM


if __name__ == "__main__":
    sys.exit(main())
