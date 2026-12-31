import asyncio
import json
from uuid import uuid4

import pytest
from fastmcp import Client

from mycevo.arsenal import service
from tests.fixtures.arsenal_c import doubles as d
from tests.fixtures.arsenal_c.support import ENERGY, INTEGRATED, check, cli, inject, stdio


def _snapshot(root):
    return {path: path.read_bytes() for path in root.rglob("*") if path.is_file()}


def test_reopen_offline_from_another_process(tmp_path):
    workspace = tmp_path / "离线 复算"
    workspace.mkdir()
    receipts = []
    if INTEGRATED:
        from mycevo.arsenal import catalog
        tools = [catalog.describe(tool_id) for tool_id in (
            ENERGY, "mechanics.force_balance", "inverse.check_adjoint_dot_test"
        )]
    else:
        tools = [d.TOOL]
    for tool in tools:
        for control in tool["controls"].values():
            response = cli(workspace, tmp_path, "run", tool["tool_id"], "--inputs", json.dumps(control["inputs"]))
            assert response["ok"] and response["data"]["finding"] == control["expected_finding"]
            receipts.append(response["data"])
    before = _snapshot(workspace)
    assert before

    async def reopen():
        async with Client(stdio(workspace, tmp_path)) as client:
            for receipt in receipts:
                params = {"run_id": receipt["run_id"]}
                verified = check((await client.call_tool("arsenal_verify", params)).structured_content)
                assert verified["data"] == {**params, "finding": receipt["finding"],
                                            "integrity_ok": True, "controls_ok": True}
                replay = check((await client.call_tool("arsenal_replay_bundle", params)).structured_content)
                data = replay["data"]
                assert replay["ok"] and data["match"] and data["finding"] == receipt["finding"]
                assert data["original_digest"] == data["replayed_digest"]
                assert data["original_digest"].startswith("sha256:")

    asyncio.run(reopen())
    assert before == _snapshot(workspace)


@pytest.mark.parametrize("attack", ["evaluation", "provenance", "witness", "version", "environment",
                                    "criterion", "controls", "receipt"])
def test_broken_chain_never_replayed(tmp_path, monkeypatch, attack):
    inject(monkeypatch)
    receipt = service.invoke("run", {"tool_id": ENERGY, "inputs": d.NEGATIVE}, workspace=tmp_path)["data"]
    run_id = receipt["run_id"]
    if attack == "evaluation":
        path = d.path(tmp_path, receipt["evidence_refs"][0])
        path.write_bytes(path.read_bytes().replace(b'"out_w":80', b'"out_w":81', 1))
    elif attack == "provenance":
        d.path(tmp_path, receipt["provenance_ref"]).unlink()
    elif attack == "witness":
        original = d.get_evidence(tmp_path, receipt["falsification_refs"][0])
        original["witness"]["metric_value"] = 99
        receipt["falsification_refs"] = [d.put_evidence(tmp_path, original)]
        d.path(tmp_path, run_id).write_bytes(d.canonical_bytes(receipt))
    elif attack == "receipt":
        receipt["review"] = "approved"
        d.path(tmp_path, run_id).write_bytes(d.canonical_bytes(receipt))
    elif attack == "version":
        monkeypatch.setitem(d.TOOL, "version", "1.0.1")
    elif attack == "environment":
        before = d.describe_environment("core")
        monkeypatch.setattr(d, "describe_environment", lambda name: {**before, "target": "changed"})
    else:
        monkeypatch.setattr(d, "recompute", lambda *_: {
            "ok": False, "controls_ok": attack != "controls", "finding": "contradicted", "metric_value": 0,
        })
    monkeypatch.setattr(d, "evaluate", lambda *_: pytest.fail("evaluation before verification"))
    for action in ("verify", "replay"):
        response = service.invoke(action, {"run_id": run_id}, workspace=tmp_path)
        assert response["code"] == ("control_failed" if attack == "controls" else "integrity_error")


def test_replay_digest_mismatch_is_an_error(tmp_path, monkeypatch):
    inject(monkeypatch)
    receipt = service.invoke("run", {"tool_id": ENERGY, "inputs": d.POSITIVE}, workspace=tmp_path)["data"]
    result = {**d.evaluate(ENERGY, d.POSITIVE), "summary": "changed"}
    monkeypatch.setattr(d, "evaluate", lambda *_: result)
    before = _snapshot(tmp_path)
    replay = service.invoke("replay", {"run_id": receipt["run_id"]}, workspace=tmp_path)
    assert replay["code"] == "replay_mismatch" and replay["data"]["match"] is False
    assert replay["data"]["original_digest"] != replay["data"]["replayed_digest"]
    assert before == _snapshot(tmp_path)


def test_forged_witness_with_a_valid_content_digest(tmp_path, monkeypatch):
    if INTEGRATED:
        from mycevo.arsenal import ledger
    else:
        inject(monkeypatch)
        ledger = d
    response = service.invoke("run", {"tool_id": ENERGY, "inputs": d.NEGATIVE}, workspace=tmp_path)
    assert response["ok"]
    receipt = response["data"]
    original_id = receipt["run_id"]
    witness = ledger.get_evidence(tmp_path, receipt["falsification_refs"][0])
    witness["witness"]["metric_value"] += 1
    receipt["falsification_refs"] = [ledger.put_evidence(tmp_path, witness)]
    provenance = ledger.get_evidence(tmp_path, receipt["provenance_ref"])
    receipt["run_id"] = provenance["run_id"] = uuid4().hex
    receipt["next"]["ref"] = provenance["replay"]["run_id"] = receipt["run_id"]
    receipt["provenance_ref"] = ledger.put_evidence(tmp_path, provenance)
    ledger.save_receipt(tmp_path, receipt)
    for action in ("verify", "replay"):
        assert service.invoke(action, {"run_id": original_id}, workspace=tmp_path)["ok"]
        rejected = service.invoke(action, {"run_id": receipt["run_id"]}, workspace=tmp_path)
        assert rejected["code"] == "integrity_error"
