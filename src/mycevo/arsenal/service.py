"""Shared, bounded Arsenal operations. Only run and record_unknown write state."""

from __future__ import annotations

import base64
import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import NAMESPACE_URL, uuid4, uuid5

from mycevo import __version__

J = dict[str, Any]
MAX_INPUT = 64 * 1024
MAX_RESPONSE = 4096
MAX_ROW = 1024
DIRECT_UNKNOWNS = 4
REQUEST_ERRORS = {"invalid_input", "not_found", "blocked", "revision_conflict"}
ERRORS = REQUEST_ERRORS | {
    "failed", "failed_timeout", "integrity_error", "replay_mismatch", "control_failed"
}

# Required names and optional defaults. No action accepts a workspace argument.
_PAGE = {"offset": 0, "limit": 10}
_PARAMETERS = {
    "list": ((), _PAGE),
    "search": (("query",), {**_PAGE, "domain": None}),
    "describe": (("tool_id",), {"offset": 0}),
    "doctor": ((), {**_PAGE, "probe": False, "environment_id": None}),
    "plan": (("tool_id", "inputs"), {}),
    "run": (("tool_id", "inputs"), {"plan_digest": None}),
    "inspect_evidence": (("ref",), {"offset": 0, "limit": 1536}),
    "record_unknown": (
        ("unknown_id", "expected_revision", "claim_id", "question", "scope", "closure_criterion"),
        {"status": "open", "evidence_refs": None},
    ),
    "verify": (("run_id",), {}),
    "replay": (("run_id",), {}),
    "setup": (("client", "dry_run"), {}),
}


def compact(value: J) -> str:
    return json.dumps(value, allow_nan=False, ensure_ascii=False, separators=(",", ":"))


def _size(value: J) -> int:
    return len(compact(value).encode("utf-8"))


def _envelope(summary: str, data: J, code: str = "ok") -> J:
    return {"summary": summary, "ok": code == "ok", "code": code, "data": data}


def error(code: str) -> J:
    return _envelope(code.replace("_", " "), {"reason": code}, code)


def _code(exc: Exception) -> str:
    if isinstance(exc, KeyError):
        return "not_found"
    if isinstance(exc, TimeoutError):
        return "failed_timeout"
    if isinstance(exc, ValueError) and str(exc) in ERRORS:
        return str(exc)
    return "failed"


def _require(condition: bool, code: str = "invalid_input") -> None:
    if not condition:
        raise ValueError(code)


def _check_json(value: Any, depth: int = 0) -> None:
    _require(depth <= 64)
    if isinstance(value, dict):
        for key, child in value.items():
            _require(isinstance(key, str))
            _check_json(child, depth + 1)
    elif isinstance(value, list):
        _require(len(value) <= 1024)
        for child in value:
            if isinstance(child, list):
                _require(len(value) <= 64 and len(child) <= 64)
            _check_json(child, depth + 1)
    else:
        _require(value is None or type(value) in (bool, str, int, float))


def _parameters(action: str, params: J) -> J:
    _require(action in _PARAMETERS and isinstance(params, dict))
    required, defaults = _PARAMETERS[action]
    _require(set(required) <= params.keys() <= set(required).union(defaults))
    values = {**defaults, **params}
    _require(_size(values) <= MAX_INPUT)
    _check_json(values)
    for key, value in values.items():
        if value is None and key in defaults and defaults[key] is None:
            continue
        if key in ("offset", "limit", "expected_revision"):
            _require(type(value) is int and value >= (1 if key == "limit" else 0))
        elif key in ("probe", "dry_run"):
            _require(type(value) is bool)
        elif key == "inputs":
            _require(isinstance(value, dict))
        elif key == "evidence_refs":
            _require(isinstance(value, list) and all(_is_ref(ref) for ref in value))
        elif key == "ref":
            _require(_is_ref(value) and values["limit"] <= 2048)
        else:
            _require(isinstance(value, str) and bool(value.strip()))
            if key in ("run_id", "unknown_id"):
                _require(bool(re.fullmatch("[0-9a-f]{32}", value)))
    return values


def _is_ref(value: Any) -> bool:
    return isinstance(value, str) and bool(re.fullmatch("sha256:[0-9a-f]{64}", value))


def _preview(text: str, budget: int) -> str:
    """Bound the escaped JSON payload, cutting only between Unicode characters."""
    lo, hi = 0, min(len(text), budget)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        if len(compact(text[:mid]).encode("utf-8")) - 2 <= budget:
            lo = mid
        else:
            hi = mid - 1
    return text[:lo]


def _project(action: str, source: J) -> J:
    keys = (("environment_id", "profile", "engine", "status", "version", "reason", "capabilities")
            if action == "doctor" else ("tool_id", "title", "domain", "environment_id", "implementation"))
    row = {key: source[key] for key in keys}
    if action == "doctor":
        for key in ("engine_version", "python_version", "adapter_version", "executable_digest", "config_source"):
            if key in source:
                row[key] = source[key]
    if _size(row) <= MAX_ROW:
        return row

    # Keep identifiers readable while shrinking free text and capability lists.
    # At 64 encoded bytes per field even all seven truncation flags fit.
    for cap in (512, 256, 128, 64):
        preview = {}
        for key, value in row.items():
            if isinstance(value, list):
                entries = []
                for item in value:
                    short = _preview(item, cap)
                    if len(compact([*entries, short]).encode("utf-8")) > cap:
                        break
                    entries.append(short)
                preview[key] = entries
            elif isinstance(value, str):
                budget = cap if key in ("reason", "title") else min(cap, 128)
                preview[key] = _preview(value, budget)
            else:
                preview[key] = value  # Optional version may be null.
            if preview[key] != value:
                preview[key + "_truncated"] = True
        if _size(preview) <= MAX_ROW:
            return preview
    raise ValueError("invalid_input")


def _page(action: str, rows: list[J], offset: int, limit: int) -> J:
    items: list[J] = []
    data = {"items": items, "total": len(rows), "next_offset": None}
    response = _envelope(action, data)
    for index in range(offset, min(offset + limit, len(rows))):
        row = _project(action, rows[index])
        items.append(row)
        data["next_offset"] = index + 1 if index + 1 < len(rows) else None
        if _size(response) > MAX_RESPONSE:
            items.pop()
            _require(bool(items), "failed")  # A single row must fit to allow progress.
            data["next_offset"] = index
            break
    return response


def _describe(tool_id: str, offset: int) -> J:
    from . import catalog, ledger

    tool = catalog.describe(tool_id)
    response = _envelope("describe", tool)
    if _size(response) <= MAX_RESPONSE:
        _require(offset == 0)
        return response
    raw = ledger.canonical_bytes(tool)
    _require(offset < len(raw))
    end = min(offset + 2048, len(raw))
    return _envelope("describe", {
        "tool_id": tool_id, "offset": offset, "total_bytes": len(raw),
        "next_offset": end if end < len(raw) else None, "encoding": "base64",
        "data": base64.b64encode(raw[offset:end]).decode("ascii"),
    })


@dataclass(frozen=True)
class _Plan:
    tool: J
    inputs: J
    bindings: J
    public: J
    claim_id: str


def _plan(tool_id: str, inputs: J, workspace: Path, *, recorded: J | None = None) -> _Plan:
    from . import catalog, contracts, environment, ledger

    tool = catalog.describe(tool_id)
    contracts.validate("tool", tool)
    _require(tool["tool_id"] == tool_id, "integrity_error")
    catalog.validate_inputs(tool_id, inputs)
    env_id = tool["environment_id"]
    env = environment.describe_environment(env_id)
    contracts.validate("environment", env)
    _require(env["environment_id"] == env_id, "integrity_error")
    allowed = tool["implementation"] == "builtin" and env_id == env["profile"] == "core"
    checks = environment.doctor(environment_id=env_id) if allowed else []
    ready = (
        len(checks) == 1 and checks[0]["environment_id"] == env_id
        and checks[0]["profile"] == "core" and checks[0]["status"] == "ready"
    )
    reason = "ready" if ready else ("unavailable" if allowed else "plan_only")
    byo = tool["implementation"] == "byo_adapter"
    if byo:
        from .adapters import protocol, runner

        _require(env["profile"] == "byo" and runner.TOOLS.get(env_id) == tool_id, "blocked")
        if recorded is None:
            reason, runtime = protocol.probe(env, workspace)
        else:
            # Offline integrity verification validates the original binding. It
            # must never launch the current engine or trust a recorded command.
            runtime, = recorded["runtime"]
            protocol.validate_runtime(env, runtime, recorded=True)
            reason = "ready"
        checks = [runtime] if runtime else []
        ready = reason == "ready"
    bindings = {
        "tool_id": tool_id, "tool_version": tool["version"], "scope": tool["scope"],
        "tool_digest": ledger.digest(tool), "input_digest": ledger.digest(inputs),
        "environment": env, "environment_digest": ledger.digest(env),
        "runtime": checks, "implementation": tool["implementation"],
        "implementation_version": __version__, "policy": "byo-v1" if byo else "builtin-core-v1", "bindings": {},
    }
    public = {
        "tool_id": tool_id, "tool_version": tool["version"], "plan_digest": ledger.digest(bindings),
        "environment_id": env_id, "executable": ready, "side_effects": tool["side_effects"],
        "reason": reason,
    }
    if byo:
        public["runtime"] = runtime
    claim_id = ledger.digest({key: bindings[key] for key in (
        "tool_id", "tool_version", "scope", "input_digest"
    )})
    return _Plan(tool, inputs, bindings, public, claim_id)


def _provenance(plan: _Plan, run_id: str, result: J, created_at: str) -> J:
    from . import ledger

    return {
        **plan.bindings, "kind": "provenance", "plan_digest": plan.public["plan_digest"],
        "claim_id": plan.claim_id, "run_id": run_id, "created_at": created_at,
        "output_digest": ledger.digest(result), "controls": result.get("controls", {}),
        "replay": {"action": "replay", "run_id": run_id},
    }


def _witness(plan: _Plan, result: J, evaluation_ref: str) -> J:
    return {
        "kind": "falsification", "claim_id": plan.claim_id,
        "tool_id": plan.tool["tool_id"], "tool_version": plan.tool["version"],
        "scope": plan.tool["scope"], "evaluation_ref": evaluation_ref,
        "criterion": result["criterion"], "controls": result["controls"], "witness": result["witness"],
    }


def _check_result(plan: _Plan, result: J) -> None:
    from . import builtins

    if plan.tool["implementation"] == "byo_adapter":
        from .adapters.criteria import reconstruct
        from .contracts import canonical

        expected = reconstruct(plan.tool, plan.inputs, result["measurements"])
        _require(canonical(result) == canonical(expected), "integrity_error")
        return
    check = builtins.recompute(plan.tool["tool_id"], plan.inputs, result)
    _require(check["controls_ok"] is True, "control_failed")
    for name, expected in (("positive", "consistent_on_tests"), ("negative", "contradicted")):
        control = result["controls"][name]
        _require(control["observed_finding"] == control["expected_finding"] == expected, "control_failed")
    _require(check["ok"] is True and check["finding"] == result["finding"], "integrity_error")
    _require((result["finding"] == "contradicted") == (result["witness"] is not None), "integrity_error")


def _receipt(plan: _Plan, run_id: str, result: J, evidence: list[str], witnesses: list[str],
             unknowns: list[str], provenance_ref: str, failure: str | None = None) -> J:
    summary = result.get("summary", failure)
    if _size({"summary": summary}) > 768:
        summary = f"{result['finding']} (full summary in evaluation)"
    if len(unknowns) > DIRECT_UNKNOWNS:
        summary += " (unknowns paged via evidence manifest)"
        next_step = {"action": "inspect_evidence", "ref": evidence[1]}
    else:
        next_step = {"action": "verify", "ref": run_id}
    execution = "executed_unverified"
    if failure:
        execution = "failed_timeout" if failure == "failed_timeout" else "failed"
    return {
        "schema": "arsenal.receipt.v1", "run_id": run_id, "tool_id": plan.tool["tool_id"],
        "tool_version": plan.tool["version"], "claim_id": plan.claim_id,
        "execution": execution,
        "finding": result.get("finding", "not_evaluated"), "review": "pending_review",
        "summary": summary, "evidence_refs": evidence, "unknown_refs": unknowns[:DIRECT_UNKNOWNS],
        "falsification_refs": witnesses, "provenance_ref": provenance_ref, "next": next_step,
    }


def _unknown_ref(workspace: Path, plan: _Plan, index: int, question: J, *, create: bool) -> str:
    """Pin the first revision of the same plan's question across runs and hosts."""
    from . import ledger

    key = ledger.digest({"plan_digest": plan.public["plan_digest"], "index": index, "question": question})
    uid = uuid5(NAMESPACE_URL, "https://mycevo.dev/arsenal/unknown/" + key).hex
    ref = f"unknown:{uid}@1"
    try:
        record = ledger.get_unknown(workspace, uid, revision=1)
    except KeyError:
        if not create:
            raise
        record = ledger.record_unknown(
            workspace, unknown_id=uid, expected_revision=0, claim_id=plan.claim_id,
            question=question["question"], scope=question["scope"],
            closure_criterion=question["closure_criterion"],
        )
    expected = {**question, "claim_id": plan.claim_id, "status": "open", "ref": ref,
                "revision": 1, "unknown_id": uid}
    _require(all(record[key] == value for key, value in expected.items()), "integrity_error")
    _require(not record.get("evidence_refs"), "integrity_error")
    return ref


def _evaluate(workspace: Path, plan: _Plan) -> J:
    if plan.tool["implementation"] == "byo_adapter":
        from .adapters import protocol

        return protocol.evaluate(workspace, plan.tool, plan.inputs, plan.bindings["environment"],
                                 plan.public["runtime"])
    from . import builtins

    return builtins.evaluate(plan.tool["tool_id"], plan.inputs)


def _run(workspace: Path, plan: _Plan, plan_digest: str | None) -> J:
    from . import contracts, ledger

    if plan.public["reason"] in ("failed", "failed_timeout"):
        return _envelope("probe failed", {"finding": "not_evaluated"}, plan.public["reason"])
    _require(plan_digest is None or plan_digest == plan.public["plan_digest"], "blocked")
    _require(plan.public["executable"], "blocked")
    run_id = uuid4().hex
    failure = None
    try:
        result = _evaluate(workspace, plan)
        _check_result(plan, result)
    except Exception as exc:
        # Do not publish a scientific finding when computation or its controls fail.
        failure = _code(exc)
        result = {"reason": failure}

    evidence = [ledger.put_evidence(workspace, {
        "kind": "diagnostic" if failure else "evaluation", "inputs": plan.inputs, "result": result,
    })]
    witnesses = []
    if result.get("finding") == "contradicted":
        witnesses.append(ledger.put_evidence(workspace, _witness(plan, result, evidence[0])))
    unknowns = [_unknown_ref(workspace, plan, index, question, create=True)
                for index, question in enumerate(result.get("unknowns", []))]
    if len(unknowns) > DIRECT_UNKNOWNS:
        evidence.append(ledger.put_evidence(workspace, {"kind": "manifest", "unknown_refs": unknowns}))

    provenance = _provenance(plan, run_id, result, datetime.now(timezone.utc).isoformat())
    receipt = _receipt(plan, run_id, result, evidence, witnesses, unknowns,
                       ledger.put_evidence(workspace, provenance), failure)
    contracts.validate("receipt", receipt)
    response = _envelope(failure or receipt["finding"], receipt, failure or "ok")
    _require(_size(response) <= MAX_RESPONSE, "failed")
    ledger.save_receipt(workspace, receipt)
    return response


def _verify_unknowns(workspace: Path, plan: _Plan, receipt: J, questions: list[J]) -> list[str]:
    from . import ledger

    refs = receipt["unknown_refs"]
    evidence = receipt["evidence_refs"]
    if len(questions) > DIRECT_UNKNOWNS:
        manifest = ledger.get_evidence(workspace, evidence[1])
        _require(manifest["kind"] == "manifest", "integrity_error")
        refs = manifest["unknown_refs"]
    _require(len(evidence) == 1 + (len(questions) > DIRECT_UNKNOWNS), "integrity_error")
    _require(len(set(refs)) == len(refs) == len(questions), "integrity_error")
    for index, question in enumerate(questions):
        expected = _unknown_ref(workspace, plan, index, question, create=False)
        _require(refs[index] == expected, "integrity_error")
    return refs


def _verify(workspace: Path, run_id: str) -> tuple[_Plan, J]:
    from . import contracts, ledger

    receipt = ledger.load_receipt(workspace, run_id)
    # After resolving the requested ID, a missing dependency is a broken chain.
    try:
        contracts.validate("receipt", receipt)
        _require(receipt["execution"] == "executed_unverified", "integrity_error")
        evidence = receipt["evidence_refs"]
        evaluation = ledger.get_evidence(workspace, evidence[0])
        _require(evaluation["kind"] == "evaluation", "integrity_error")
        result = evaluation["result"]
        provenance = ledger.get_evidence(workspace, receipt["provenance_ref"])
        plan = _plan(receipt["tool_id"], evaluation["inputs"], workspace, recorded=provenance)
        _require(plan.public["executable"], "integrity_error")
        if plan.tool["implementation"] == "byo_adapter":
            _require(set(evaluation) == {"kind", "inputs", "result"}, "integrity_error")
        created_at = provenance["created_at"]
        _require(datetime.fromisoformat(created_at).tzinfo == timezone.utc, "integrity_error")
        expected = _provenance(plan, run_id, result, created_at)
        _require(ledger.digest(expected) == receipt["provenance_ref"], "integrity_error")
        _check_result(plan, result)
        witnesses = []
        if result["finding"] == "contradicted":
            ref = receipt["falsification_refs"][0]
            ledger.get_evidence(workspace, ref)
            _require(ledger.digest(_witness(plan, result, evidence[0])) == ref, "integrity_error")
            witnesses.append(ref)
        unknowns = _verify_unknowns(workspace, plan, receipt, result["unknowns"])
        expected = _receipt(plan, run_id, result, evidence, witnesses, unknowns, receipt["provenance_ref"])
        _require(receipt == expected, "integrity_error")
        return plan, result
    except (KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
        if _code(exc) == "control_failed":
            raise
        raise ValueError("integrity_error") from exc


def _review(workspace: Path, action: str, run_id: str) -> J:
    from . import ledger

    plan, result = _verify(workspace, run_id)
    data = {"run_id": run_id, "finding": result["finding"]}
    if action == "verify":
        return _envelope("verified", {**data, "integrity_ok": True, "controls_ok": True})
    byo = plan.tool["implementation"] == "byo_adapter"
    if byo:
        from .adapters import protocol

        recorded = protocol.binding(plan.public["runtime"])

        def mismatch(current: J) -> J:
            return _envelope("replay environment changed", {
                "run_id": run_id, "finding": "not_evaluated", "match": False,
                "original_runtime": recorded, "current_runtime": protocol.binding(current),
            }, "replay_mismatch")

        plan = _plan(plan.tool["tool_id"], plan.inputs, workspace)
        runtime = plan.public["runtime"]
        if runtime and protocol.binding(runtime) != recorded:
            return mismatch(runtime)
        if not plan.public["executable"]:
            reason = plan.public["reason"]
            code = reason if reason in ("failed", "failed_timeout") else "blocked"
            return _envelope("replay unavailable", {"run_id": run_id, "finding": "not_evaluated"}, code)
    try:
        replayed = _evaluate(workspace, plan)
    except Exception as exc:
        if not byo:
            raise
        if isinstance(exc, protocol.RuntimeDrift):
            return mismatch(exc.current)
        return _envelope("replay failed", {"run_id": run_id, "finding": "not_evaluated"}, _code(exc))
    original = ledger.digest(result)
    current = ledger.digest(replayed)
    match = original == current
    if byo:
        from .adapters.criteria import matches

        match = matches(result, replayed, recorded, protocol.binding(runtime))
        data.update(original_metrics=result["metrics"], replayed_metrics=replayed["metrics"],
                    replayed_finding=replayed["finding"], runtime=plan.public["runtime"])
    return _envelope("replayed" if match else "replay mismatch", {
        **data, "match": match, "original_digest": original, "replayed_digest": current,
    }, "ok" if match else "replay_mismatch")


def _dispatch(action: str, p: J, workspace: Path) -> J:
    if action == "setup":
        _require(p["dry_run"] and p["client"] in ("codex", "claude", "cursor", "antigravity"))
        return _envelope("preview only", {
            **p, "command": "mycevo-arsenal-mcp", "args": [], "env": {}, "applied": False,
        })
    if action in ("list", "search"):
        from . import catalog

        rows = catalog.search("") if action == "list" else catalog.search(p["query"], domain=p["domain"])
        return _page(action, rows, p["offset"], p["limit"])
    if action == "doctor":
        from . import environment

        rows = environment.doctor(probe=p["probe"], environment_id=p["environment_id"], workspace=workspace)
        return _page(action, rows, p["offset"], p["limit"])
    if action == "describe":
        return _describe(**p)
    if action in ("plan", "run"):
        plan = _plan(p["tool_id"], p["inputs"], workspace)
        if action == "plan":
            return _envelope("plan", plan.public)
        return _run(workspace, plan, p["plan_digest"])
    if action in ("verify", "replay"):
        return _review(workspace, action, p["run_id"])

    from . import ledger

    if action == "inspect_evidence":
        return _envelope(action, ledger.inspect_evidence(workspace, **p))
    _require(action == "record_unknown")
    record = ledger.record_unknown(workspace, **p)
    response = _envelope(action, record)
    if _size(response) > MAX_RESPONSE:
        return _envelope("recorded", {key: record[key] for key in ("ref", "revision", "status")})
    return response


def invoke(action: str, params: dict[str, Any], *, workspace: Path) -> dict[str, Any]:
    """Execute one closed operation with a workspace supplied only by the host."""
    try:
        values = _parameters(action, params)
    except (TypeError, ValueError, RecursionError, OverflowError):
        return error("invalid_input")
    try:
        response = _dispatch(action, values, workspace)
        _require(_size(response) <= MAX_RESPONSE, "failed")
        return response
    except Exception as exc:
        return error(_code(exc))
