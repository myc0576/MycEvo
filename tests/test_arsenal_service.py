import base64
import json

import pytest

from mycevo.arsenal import service
from tests.fixtures.arsenal_c import doubles as d
from tests.fixtures.arsenal_c.support import ENERGY, UNKNOWN, check, inject


@pytest.fixture
def call(monkeypatch, tmp_path):
    inject(monkeypatch)

    def invoke(action, **params):
        return check(service.invoke(action, params, workspace=tmp_path))

    return invoke


@pytest.mark.parametrize("action", ["list", "search", "doctor"])
def test_pages_preserve_chinese_rows_in_order(call, action, monkeypatch, tmp_path):
    if action == "doctor":
        rows = [{**d.doctor()[0], "environment_id": str(i), "reason": "离线检查" * 62} for i in range(73)]
        monkeypatch.setattr(d, "doctor", lambda **kwargs: rows)
    else:
        rows = [{**d.TOOL, "tool_id": f"demo.{i}", "title": "中文条目" * 58} for i in range(73)]
        monkeypatch.setattr(d, "list_tools", lambda: rows)
    params = {"query": "demo"} if action == "search" else {}
    seen = []
    offset = 0
    while offset is not None:
        data = call(action, offset=offset, limit=100, **params)["data"]
        assert data["total"] == len(rows) and 0 < len(data["items"]) < len(rows)
        seen.extend(data["items"])
        offset = data["next_offset"]
        assert offset is None or offset == len(seen)
    assert seen == [{key: row[key] for key in seen[0]} for row in rows]
    assert not list(tmp_path.iterdir())


def test_describe_round_trips_exact_bytes_and_small_object(call, monkeypatch, tmp_path):
    assert call("describe", tool_id=ENERGY)["data"] == d.TOOL
    monkeypatch.setitem(d.TOOL, "limitations", ["详述📐" * 1400])
    data = bytearray()
    while True:
        page = call("describe", tool_id=ENERGY, offset=len(data))["data"]
        assert page["offset"] == len(data) and page["encoding"] == "base64"
        data.extend(base64.b64decode(page["data"], validate=True))
        if page["next_offset"] is None:
            break
        assert page["next_offset"] == len(data)
    assert data == d.canonical_bytes(d.TOOL)
    assert page["total_bytes"] == len(data)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize(("action", "params"), [
    ("unknown", {}), ("list", {"workspace": "/tmp"}), ("list", {"limit": 0}),
    ("doctor", {"probe": 1}), ("list", {"offset": False}), ("search", {"query": "中" * 23000}),
    ("run", {"tool_id": ENERGY, "inputs": {1: "bad"}}),
    ("plan", {"tool_id": ENERGY, "inputs": {"a": [[0] * 65]}}),
    ("plan", {"tool_id": ENERGY, "inputs": {"a": [[0]] * 65}}),
    ("run", {"tool_id": ENERGY, "inputs": {"v": [0] * 1025}}),
    ("plan", {"tool_id": ENERGY, "inputs": {**d.POSITIVE, "loss_w": float("nan")}}),
    ("run", {"tool_id": ENERGY, "inputs": {**d.POSITIVE, "loss_w": True}}),
    ("setup", {"client": "codex"}), ("setup", {"client": "cursor", "dry_run": False}),
    ("setup", {"client": "unknown", "dry_run": True}),
    ("inspect_evidence", {"ref": "../../escape"}), ("inspect_evidence", {"ref": d.digest({}), "limit": 2049}),
    ("record_unknown", {**UNKNOWN, "evidence_refs": ["file:///tmp"]}),
    ("verify", {"run_id": "../different"}), ("replay", {"run_id": ""}),
])
def test_closed_input_boundary(call, action, params, tmp_path):
    assert call(action, **params)["code"] == "invalid_input"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("client", ["codex", "claude", "cursor", "antigravity"])
def test_setup_preview_only(call, client, tmp_path):
    assert call("setup", client=client, dry_run=True)["data"] == {
        "client": client, "command": "mycevo-arsenal-mcp", "args": [], "env": {},
        "dry_run": True, "applied": False,
    }
    assert not list(tmp_path.iterdir())


def test_plan_freezes_inputs_version_environment_and_policy(call, monkeypatch, tmp_path):
    params = {"inputs": d.POSITIVE, "tool_id": ENERGY}
    plan = call("plan", **params)["data"]
    assert plan["executable"]
    assert plan == call("plan", tool_id=ENERGY, inputs=dict(reversed(d.POSITIVE.items())))["data"]
    assert call("run", tool_id=ENERGY, inputs=d.NEGATIVE, plan_digest=plan["plan_digest"])["code"] == "blocked"
    for override in ({"implementation": "bridge_plan"}, {"environment_id": "jacobian"}):
        with monkeypatch.context() as patch:
            patch.setattr(d, "TOOL", {**d.TOOL, **override})
            assert not call("plan", **params)["data"]["executable"]
            assert call("run", **params)["code"] == "blocked"
    monkeypatch.setitem(d.TOOL, "version", "1.2.0")
    assert call("run", **params, plan_digest=plan["plan_digest"])["code"] == "blocked"
    assert not list(tmp_path.iterdir())


def test_large_summary_and_unknown_manifest_are_reachable(call, monkeypatch, tmp_path):
    result = d.evaluate(ENERGY, d.NEGATIVE)
    result["summary"] = "超长结论" * 600
    result["unknowns"] = [{"scope": "steady", "question": str(i), "closure_criterion": "repeat"}
                          for i in range(90)]
    monkeypatch.setattr(d, "evaluate", lambda *args: result)
    receipt = call("run", tool_id=ENERGY, inputs=d.NEGATIVE)["data"]
    assert len(receipt["unknown_refs"]) == 4
    assert receipt["next"] == {"action": "inspect_evidence", "ref": receipt["evidence_refs"][1]}
    assert d.get_evidence(tmp_path, receipt["evidence_refs"][0])["result"] == result
    raw = bytearray()
    while True:
        page = call("inspect_evidence", ref=receipt["next"]["ref"], offset=len(raw), limit=2048)["data"]
        raw.extend(base64.b64decode(page["data"]))
        if page["next_offset"] is None:
            break
    unknowns = json.loads(raw)["unknown_refs"]
    assert len(unknowns) == 90 and unknowns[:4] == receipt["unknown_refs"]
    assert call("verify", run_id=receipt["run_id"])["ok"]
    d.path(tmp_path, unknowns[-1]).unlink()
    assert call("verify", run_id=receipt["run_id"])["code"] == "integrity_error"


@pytest.mark.parametrize(("exc", "code"), [
    (TimeoutError("private"), "failed_timeout"), (RuntimeError("/private/secret"), "failed"),
    (ValueError("control_failed"), "control_failed"),
])
def test_failed_computation_commits_only_diagnostics(call, monkeypatch, tmp_path, exc, code):
    def fail(*args):
        raise exc

    monkeypatch.setattr(d, "evaluate", fail)
    response = call("run", tool_id=ENERGY, inputs=d.NEGATIVE)
    assert response["code"] == code and "private" not in str(response)
    receipt = response["data"]
    assert receipt == d.load_receipt(tmp_path, receipt["run_id"])
    assert receipt["finding"] == "not_evaluated" and receipt["falsification_refs"] == []
    assert d.get_evidence(tmp_path, receipt["evidence_refs"][0])["kind"] == "diagnostic"
    assert not call("replay", run_id=receipt["run_id"])["ok"]


def test_bad_controls_cannot_publish_witness(call, monkeypatch):
    result = d.evaluate(ENERGY, d.NEGATIVE)
    result["controls"]["negative"]["observed_finding"] = "consistent_on_tests"
    monkeypatch.setattr(d, "evaluate", lambda *_: result)
    response = call("run", tool_id=ENERGY, inputs=d.NEGATIVE)
    assert response["code"] == "control_failed" and not response["data"]["falsification_refs"]


def test_unknown_revisions_and_ref_validation(call):
    assert call("record_unknown", **UNKNOWN)["data"]["revision"] == 1
    assert call("record_unknown", **UNKNOWN)["code"] == "revision_conflict"
    close = {**UNKNOWN, "expected_revision": 1, "status": "resolved"}
    assert call("record_unknown", **close)["code"] == "invalid_input"
    receipt = call("run", tool_id=ENERGY, inputs=d.POSITIVE)["data"]
    assert call("record_unknown", **close, evidence_refs=receipt["evidence_refs"])["data"]["revision"] == 2


def test_repeated_execution_pins_the_original_question_after_resolution(call):
    first = call("run", tool_id=ENERGY, inputs=d.POSITIVE)["data"]
    ref, = first["unknown_refs"]
    question, = d.evaluate(ENERGY, d.POSITIVE)["unknowns"]
    closed = call("record_unknown", unknown_id=ref.split(":")[1].split("@")[0],
                  expected_revision=1, claim_id=first["claim_id"], status="resolved",
                  evidence_refs=first["evidence_refs"], **question)
    assert closed["data"]["revision"] == 2
    second = call("run", tool_id=ENERGY, inputs=d.POSITIVE)["data"]
    assert second["run_id"] != first["run_id"]
    assert first["unknown_refs"] == second["unknown_refs"]
    assert call("verify", run_id=first["run_id"])["ok"]
    assert call("verify", run_id=second["run_id"])["ok"]


def test_commit_order_and_uncommitted_runs_are_not_visible(call, monkeypatch, tmp_path):
    events = []
    put, record = d.put_evidence, d.record_unknown

    def write(workspace, value):
        events.append(value["kind"])
        return put(workspace, value)

    def append(workspace, **params):
        events.append("unknown")
        return record(workspace, **params)

    def conflict(workspace, receipt):
        events.append(receipt["run_id"])
        raise ValueError("revision_conflict")

    monkeypatch.setattr(d, "put_evidence", write)
    monkeypatch.setattr(d, "record_unknown", append)
    monkeypatch.setattr(d, "save_receipt", conflict)
    assert call("run", tool_id=ENERGY, inputs=d.NEGATIVE)["code"] == "revision_conflict"
    assert events[:-1] == ["evaluation", "falsification", "unknown", "provenance"]
    assert call("verify", run_id=events[-1])["code"] == "not_found"


@pytest.mark.parametrize("action", ["list", "search"])
def test_title_contract_and_oversized_projection_preserve_detail(monkeypatch, tmp_path, action):
    from mycevo.arsenal import catalog, contracts

    rows = catalog.list_tools()
    contracts.validate("tool", {**rows[0], "title": "🌡" * 128})
    for title in ("a" * 513, "🌡" * 129, "热" * 1500):
        with pytest.raises(ValueError, match="invalid_input"):
            contracts.validate("tool", {**rows[0], "title": title})
    rows[0]["title"] = "热" * 1500
    monkeypatch.setattr(catalog, action if action == "search" else "list_tools", lambda *a, **kw: rows)
    monkeypatch.setattr(catalog, "describe", lambda tool_id: rows[0])
    params = {"query": "热"} if action == "search" else {}
    seen = []
    while True:
        page = check(service.invoke(action, dict(params, offset=len(seen), limit=3), workspace=tmp_path))
        assert page["ok"] and page["data"]["items"]
        seen.extend(page["data"]["items"])
        if page["data"]["next_offset"] is None:
            break
        assert page["data"]["next_offset"] == len(seen)
    assert [r["tool_id"] for r in seen] == [r["tool_id"] for r in rows]
    assert seen[0]["title_truncated"] and rows[0]["title"].startswith(seen[0]["title"])
    assert 0 < len(seen[0]["title"].encode()) <= 512
    raw = bytearray()
    while True:
        args = dict(tool_id=rows[0]["tool_id"], offset=len(raw))
        page = check(service.invoke("describe", args, workspace=tmp_path))["data"]
        raw.extend(base64.b64decode(page["data"], validate=True))
        if page["next_offset"] is None:
            break
    assert json.loads(raw)["title"] == "热" * 1500


@pytest.mark.parametrize("field", ["tool_id", "environment_id", "domain"])
def test_index_contract_rejects_long_identifiers_and_domains(field):
    from mycevo.arsenal import catalog, contracts

    spec = catalog.list_tools()[0]
    contracts.validate("tool", {**spec, field: "a"*128})
    for value in ["a"*129, "测"*43, "domaincheck"+"测"*1500]:
        with pytest.raises(ValueError, match="invalid_input"):
            contracts.validate("tool", {**spec, field: value})


@pytest.mark.parametrize("action", ["list", "search", "doctor"])
def test_all_projection_fields_have_bounded_escaped_bytes(call, action, monkeypatch):
    wide = ('测🔥"\\\n' + chr(1)) * 1500
    base = d.doctor()[0] if action == "doctor" else d.TOOL
    row = {key: wide for key in base}
    if action == "doctor":
        row["capabilities"] = [wide] * 100
    name = "environment_id" if action == "doctor" else "tool_id"
    rows = [{**row, name: str(i) + wide} for i in range(12)]
    monkeypatch.setattr(d, "list_tools" if action == "list" else action, lambda *a, **kw: rows)
    seen = []
    while True:
        params = {"query": "测"} if action == "search" else {}
        result = call(action, offset=len(seen), limit=100, **params)
        assert result["ok"] and result["data"]["items"]
        for item in result["data"]["items"]:
            assert len(service.compact(item).encode()) <= 1024
            assert item[name].startswith(str(len(seen))) and item[name+"_truncated"]
            for field, value in item.items():
                if isinstance(value, str):
                    assert rows[len(seen)][field].startswith(value)
            seen.append(item)
        if result["data"]["next_offset"] is None:
            break
        assert result["data"]["next_offset"] == len(seen)
    assert len(seen) == len(rows)
