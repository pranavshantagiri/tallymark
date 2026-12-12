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
    parser = argparse.ArgumentParser(
        prog="tallymark", description="Numbers that keep their receipts."
    )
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
    text = commands.add_parser(
        "check-text",
        help="compare the numbers in an AI answer with a report",
        description="Compare numbers tagged [R1], [R2] and so on with the receipts in a report. "
        "Exit code 0 means every number matched, 1 means some did not or had no receipt.",
    )
    text.add_argument("text", help="the answer, as a text file")
    text.add_argument("report", help="the .html file saved by save_report")
    serve = commands.add_parser("serve", help="run the MCP server for AI tools")
    serve.add_argument("--documents", required=True, help="the folder that may be read")
    serve.add_argument("--output", help="the folder where reports are saved")
    options = parser.parse_args(arguments)

    from tallymark.verify import load, verify

    try:
        if options.command == "serve":
            return _serve(options.documents, options.output)
        if options.command == "check-text":
            from tallymark.agent.session import receipts_in
            from tallymark.agent.textcheck import check_text
            from tallymark.sources import read_document

            answer = read_document(options.text).text
            checked = check_text(answer, receipts_in(load(options.report)))
            print(checked)
            return NO_PROBLEM if checked.ok else PROBLEM_FOUND
        result = verify(options.report, options.document)
    except TallymarkError as error:
        print(f"Can't check this: {error}", file=sys.stderr)
        return UNREADABLE
    print(result)
    if result.problems or (options.strict and result.not_checked):
        return PROBLEM_FOUND
    return NO_PROBLEM


def _serve(documents: str, output: str | None) -> int:
    from tallymark.agent.session import Session

    session = Session(documents, output)
    try:
        from tallymark.agent.server import make_server
    except ModuleNotFoundError:
        print(
            "The MCP server needs one more package: pip install 'tallymark[agent]'", file=sys.stderr
        )
        return UNREADABLE
    make_server(session).run("stdio")
    return NO_PROBLEM


if __name__ == "__main__":
    sys.exit(main())
