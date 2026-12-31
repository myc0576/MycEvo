"""Argument adapter for mycevo arsenal."""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from . import service


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> None:
        # argparse's default diagnostics may echo user-provided paths or data.
        raise ValueError("invalid_input")


def _unique(pairs: list[tuple]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError("invalid_input")
    return obj


def _inputs(raw: str) -> dict:
    if len(raw.encode("utf-8")) > service.MAX_INPUT:
        raise ValueError("invalid_input")
    return json.loads(raw, object_pairs_hook=_unique)


def _parser() -> argparse.ArgumentParser:
    parser = _Parser(prog="mycevo arsenal")
    commands = parser.add_subparsers(dest="action", required=True)

    def command(name: str) -> argparse.ArgumentParser:
        child = commands.add_parser(name, allow_abbrev=False)
        child.add_argument("--json", action="store_true", help="Emit a compact JSON envelope.")
        return child

    for name in ("list", "search", "doctor", "inspect-evidence"):
        child = command(name)
        child.add_argument("--offset", type=int, default=0)
        child.add_argument("--limit", type=int, default=1536 if name == "inspect-evidence" else 10)
        if name == "search":
            child.add_argument("query")
            child.add_argument("--domain")
        elif name == "doctor":
            child.add_argument("--probe", action="store_true")
            child.add_argument("--environment-id")
        elif name == "inspect-evidence":
            child.add_argument("ref")

    describe = command("describe")
    describe.add_argument("tool_id")
    describe.add_argument("--offset", type=int, default=0)
    for name in ("plan", "run"):
        child = command(name)
        child.add_argument("tool_id")
        child.add_argument("--inputs", required=True, type=_inputs)
        if name == "run":
            child.add_argument("--plan-digest")

    unknown = command("record-unknown")
    for flag in ("unknown-id", "claim-id", "question", "scope", "closure-criterion"):
        unknown.add_argument("--" + flag, required=True)
    unknown.add_argument("--expected-revision", type=int, required=True)
    unknown.add_argument("--status", default="open")
    unknown.add_argument("--evidence-ref", action="append", dest="evidence_refs")

    for name in ("verify", "replay"):
        command(name).add_argument("run_id")
    setup = command("setup")
    setup.add_argument("--client", required=True)
    setup.add_argument("--dry-run", action="store_true")
    return parser


def main(argv: list[str], *, workspace: Path) -> int:
    try:
        params = vars(_parser().parse_args(argv))
        action = params.pop("action").replace("-", "_")
        params.pop("json")
        response = service.invoke(action, params, workspace=workspace)
    except (ValueError, RecursionError):
        response = service.error("invalid_input")
    print(service.compact(response))
    if response["ok"]:
        return 0
    return 2 if response["code"] in service.REQUEST_ERRORS else 1
