"""Use actual Arsenal modules whenever the merged stack is present."""

import json
import os
import subprocess
import sys
from importlib.util import find_spec
from pathlib import Path

import mycevo.arsenal
from mycevo.arsenal import service

from . import doubles

ROOT = Path(__file__).resolve().parents[3]
INTEGRATED = all(find_spec(f"mycevo.arsenal.{name}") is not None for name in ("catalog", "ledger"))
ENERGY = "energy.balance"
UNKNOWN = {"unknown_id": "a" * 32, "expected_revision": 0, "claim_id": "demo",
           "question": "稳态？", "scope": "demo", "closure_criterion": "repeat"}
NAMES = {"arsenal_" + name for name in (
    "list", "search", "describe", "doctor", "plan", "run_builtin", "inspect_evidence",
    "record_unknown", "verify", "replay_bundle", "setup",
)}


def inject(monkeypatch):
    for name in doubles.MODULES:
        monkeypatch.setattr(mycevo.arsenal, name, doubles, raising=False)


def module_args(name):
    if INTEGRATED:
        return ["-m", name]
    return ["-m", "tests.fixtures.arsenal_c.detached", name]


def environment():
    return {"PYTHONPATH": os.pathsep.join((str(ROOT / "src"), str(ROOT))),
            "PYTHONDONTWRITEBYTECODE": "1",
            "MYCEVO_USER_ROOT": os.environ.get("MYCEVO_USER_ROOT", str(Path.cwd() / ".mycevo"))}


def stdio(workspace, cwd):
    from fastmcp.client.transports import StdioTransport

    return StdioTransport(command=sys.executable, args=[
        *module_args("mycevo.arsenal.mcp_server"), "--workspace-root", str(workspace)
    ], cwd=str(cwd), env=environment())


def check(response):
    assert set(response) == {"summary", "ok", "code", "data"}
    assert response["ok"] is (response["code"] == "ok")
    assert isinstance(response["data"], dict) and isinstance(response["summary"], str)
    assert len(service.compact(response).encode()) <= 4096
    return response


def cli(workspace, cwd, *args):
    proc = subprocess.run(
        [sys.executable, *module_args("mycevo.cli"), "--workspace-root", str(workspace),
         "arsenal", *args, "--json"],
        cwd=cwd, env={**os.environ, **environment()}, capture_output=True, timeout=30,
    )
    assert proc.stdout.startswith(b'{"summary":') and proc.stdout.count(b"\n") == 1, proc.stderr
    response = check(json.loads(proc.stdout))
    assert proc.stdout == (service.compact(response) + "\n").encode()
    expected = 0 if response["ok"] else (2 if response["code"] in service.REQUEST_ERRORS else 1)
    assert proc.returncode == expected, proc.stderr
    return response
