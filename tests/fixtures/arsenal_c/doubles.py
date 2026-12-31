"""Minimal contract doubles for detached transport development only."""

import base64
import hashlib
import json
from copy import deepcopy
from pathlib import Path

POSITIVE = {"in_w": 100, "out_w": 90, "loss_w": 10, "atol_w": 0.5}
NEGATIVE = {**POSITIVE, "out_w": 80}
TOOL = {
    "schema": "arsenal.tool.v1", "tool_id": "energy.balance", "version": "1.0.0",
    "title": "Energy balance", "domain": "energy", "problem": "balance", "scope": "steady",
    "limitations": ["steady only"], "input_schema": {"type": "object"},
    "output_schema": {"type": "object"}, "controls": {
        "positive": {"inputs": POSITIVE, "expected_finding": "consistent_on_tests"},
        "negative": {"inputs": NEGATIVE, "expected_finding": "contradicted"},
    },
    "environment_id": "core", "implementation": "builtin",
    "side_effects": ["read_workspace", "write_workspace"],
}
EXTERNAL = {**TOOL, "tool_id": "external.demo", "implementation": "bridge_plan",
            "environment_id": "jacobian"}
MODULES = ("ledger", "contracts", "builtins", "catalog", "environment")


def validate(kind, value):
    assert value["schema"] == f"arsenal.{kind}.v1"


def list_tools():
    return deepcopy([TOOL, EXTERNAL])


def describe(tool_id):
    return {t["tool_id"]: t for t in list_tools()}[tool_id]


def search(query, *, domain=None):
    return [t for t in list_tools() if query in t["tool_id"] and domain in (None, t["domain"])]


def validate_inputs(tool_id, inputs):
    if inputs.keys() != POSITIVE.keys() or any(type(x) not in (int, float) for x in inputs.values()):
        raise ValueError("invalid_input")


def describe_environment(environment_id):
    if environment_id not in ("core", "jacobian"):
        raise KeyError(environment_id)
    return {"schema": "arsenal.environment.v1", "environment_id": environment_id,
            "profile": "core" if environment_id == "core" else "byo", "engine": environment_id,
            "target": environment_id, "probe_kind": "builtin", "version_spec": "",
            "capabilities": [], "limitations": []}


def doctor(*, probe=False, environment_id=None):
    rows = []
    for name in [environment_id] if environment_id else ["core", "jacobian"]:
        env = describe_environment(name)
        rows.append({"environment_id": name, "profile": env["profile"], "engine": name,
                     "version": None, "reason": "fixture", "capabilities": [],
                     "status": "ready" if name == "core" else "unprobed"})
    return rows


def _residual(inputs):
    return abs(inputs["in_w"] - inputs["out_w"] - inputs["loss_w"])


def evaluate(tool_id, inputs):
    assert tool_id == "energy.balance"
    metric = _residual(inputs)
    finding = "consistent_on_tests" if metric <= inputs["atol_w"] else "contradicted"
    controls = {name: {"expected_finding": c["expected_finding"],
                       "observed_finding": c["expected_finding"], "metric_value": _residual(c["inputs"])}
                for name, c in TOOL["controls"].items()}
    return {"finding": finding, "summary": finding, "metrics": {"residual": metric},
            "criterion": {"metric": "residual", "operator": "le", "threshold": inputs["atol_w"], "unit": "W"},
            "controls": controls, "unknowns": [{"question": "Steady?", "scope": "demo",
                                               "closure_criterion": "repeat"}],
            "witness": {"inputs": inputs, "metric_value": metric} if finding == "contradicted" else None}


def recompute(tool_id, inputs, result):
    metric = _residual(inputs)
    finding = "consistent_on_tests" if metric <= inputs["atol_w"] else "contradicted"
    return {"ok": result["metrics"]["residual"] == metric and result["finding"] == finding,
            "controls_ok": True, "finding": finding, "metric_value": metric}


def canonical_bytes(value):
    return json.dumps(value, allow_nan=False, sort_keys=True, ensure_ascii=False,
                      separators=(",", ":")).encode()


def digest(value):
    return "sha256:" + hashlib.sha256(canonical_bytes(value)).hexdigest()


def path(workspace, key):
    return Path(workspace) / ".mycevo" / "arsenal" / key.replace(":", "_")


def _write(workspace, key, value):
    target = path(workspace, key)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(canonical_bytes(value))


def _read(workspace, key):
    try:
        return json.loads(path(workspace, key).read_bytes())
    except FileNotFoundError:
        raise KeyError(key) from None


def put_evidence(workspace, value):
    ref = digest(value)
    _write(workspace, ref, value)
    return ref


def get_evidence(workspace, ref):
    value = _read(workspace, ref)
    if digest(value) != ref:
        raise ValueError("integrity_error")
    return value


def inspect_evidence(workspace, ref, *, offset=0, limit=1536):
    raw = canonical_bytes(get_evidence(workspace, ref))
    end = offset + limit
    return {"ref": ref, "total_bytes": len(raw), "offset": offset,
            "next_offset": end if end < len(raw) else None, "encoding": "base64",
            "data": base64.b64encode(raw[offset:end]).decode()}


def save_receipt(workspace, receipt):
    if path(workspace, receipt["run_id"]).exists():
        raise ValueError("revision_conflict")
    _write(workspace, receipt["run_id"], receipt)


def load_receipt(workspace, run_id):
    return _read(workspace, run_id)


def record_unknown(workspace, *, unknown_id, expected_revision, status="open", evidence_refs=None, **fields):
    revision = expected_revision + 1
    ref = f"unknown:{unknown_id}@{revision}"
    if path(workspace, ref).exists() or (expected_revision and not path(
            workspace, f"unknown:{unknown_id}@{expected_revision}").exists()):
        raise ValueError("revision_conflict")
    if status not in ("open", "resolved") or (status == "resolved" and not evidence_refs):
        raise ValueError("invalid_input")
    for proof in evidence_refs or []:
        get_evidence(workspace, proof)
    record = dict(fields, ref=ref, unknown_id=unknown_id, revision=revision,
                  status=status, evidence_refs=evidence_refs or [])
    _write(workspace, ref, record)
    return record


def get_unknown(workspace, unknown_id, *, revision=None):
    return _read(workspace, f"unknown:{unknown_id}@{revision}")
