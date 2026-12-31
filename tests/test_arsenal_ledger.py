"""Synthetic, service-independent ledger tests with separate SQLite connections."""

import base64
import hashlib
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from threading import Barrier

import pytest

from mycevo.arsenal import ledger


RUN_ID = "1" * 32
UNKNOWN_ID = "2" * 32
MISSING = "sha256:" + "0" * 64
QUESTION = {
    "unknown_id": UNKNOWN_ID, "claim_id": "claim", "scope": "control volume",
    "question": "Any accumulation?", "closure_criterion": "Bound dE/dt",
}


def _connect(workspace):
    return closing(sqlite3.connect(workspace / ".mycevo/arsenal/ledger.sqlite3"))


def _receipt(workspace):
    evaluation = ledger.put_evidence(workspace, {
        "kind": "evaluation", "inputs": {"a": 3.5}, "result": {"finding": "contradicted"},
    })
    binding = {"claim_id": "claim", "tool_id": "test.balance", "tool_version": "1.0.0"}
    witness = ledger.put_evidence(workspace, {
        **binding, "kind": "falsification", "evaluation_ref": evaluation,
        "scope": "control volume", "criterion": {}, "controls": {}, "witness": {"metric_value": 5},
    })
    provenance = ledger.put_evidence(workspace, {**binding, "run_id": RUN_ID})
    unknown = ledger.record_unknown(workspace, **QUESTION, expected_revision=0)
    return {
        **binding, "schema": "arsenal.receipt.v1", "run_id": RUN_ID, "execution": "executed_unverified",
        "finding": "contradicted", "review": "pending_review", "summary": "synthetic",
        "evidence_refs": [evaluation], "falsification_refs": [witness], "provenance_ref": provenance,
        "unknown_refs": [unknown["ref"]], "next": {"action": "verify", "ref": RUN_ID},
    }


def test_missing_reads_do_not_create_workspace(tmp_path):
    ws = tmp_path / "not yet created"
    for fn, key in [
        (ledger.get_evidence, MISSING), (ledger.inspect_evidence, MISSING),
        (ledger.load_receipt, RUN_ID), (ledger.get_unknown, UNKNOWN_ID),
    ]:
        with pytest.raises(KeyError):
            fn(ws, key)
        assert not ws.exists()


@pytest.mark.parametrize("key", ["../file", "file:///tmp/test", "/abs", "a" * 64, "sha256:123", "A" * 32, None])
def test_only_full_references_and_ids(tmp_path, key):
    for fn in (ledger.get_evidence, ledger.inspect_evidence, ledger.load_receipt, ledger.get_unknown):
        with pytest.raises(ValueError, match="^invalid_input$"):
            fn(tmp_path, key)
    assert not (tmp_path / ".mycevo").exists()


def test_ledger_does_not_follow_symlinks(tmp_path):
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / ".mycevo").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError, match="invalid_input"):
        ledger.put_evidence(ws, {"a": 5})
    assert not (tmp_path / "arsenal").exists()


@pytest.mark.parametrize("item", [float("nan"), float("inf"), -float("inf"), {4: []}, (1, 2), b"bad", object()])
def test_non_json_nested_values(tmp_path, item):
    with pytest.raises(ValueError, match="^invalid_input$"):
        ledger.put_evidence(tmp_path, {"nested": [item]})


def test_canonical_bytes_digest_dedup_and_small_pages(tmp_path):
    value = {"z": [True, None, -0.1], "a": "界🙂"}
    expected = '{"a":"界🙂","z":[true,null,-0.1]}'.encode()
    assert ledger.canonical_bytes(value) == expected
    ref = ledger.put_evidence(tmp_path, value)
    assert ledger.digest(value) == ref == "sha256:" + hashlib.sha256(expected).hexdigest()
    assert ledger.put_evidence(tmp_path, dict(reversed(value.items()))) == ref
    with _connect(tmp_path) as db:
        assert db.execute("SELECT COUNT(*) FROM evidence").fetchone() == (1,)
    assert ledger.get_evidence(tmp_path, ref) == value
    offset, payload = 0, b""
    while offset is not None:
        page = ledger.inspect_evidence(tmp_path, ref, offset=offset, limit=1)
        assert page["offset"] == offset and page["ref"] == ref
        assert page["encoding"] == "base64" and page["total_bytes"] == len(expected)
        payload += base64.b64decode(page["data"], validate=True)
        offset = page["next_offset"]
    assert payload == expected
    assert ledger.inspect_evidence(tmp_path, ref, offset=len(expected), limit=2048)["data"] == ""


@pytest.mark.parametrize("offset,limit", [(-1, 1), (True, 10), (1.0, 2), (0, False), (0, 0), (0, 2049)])
def test_invalid_pagination(tmp_path, offset, limit):
    with pytest.raises(ValueError, match="^invalid_input$"):
        ledger.inspect_evidence(tmp_path, MISSING, offset=offset, limit=limit)


def test_duplicate_keys_with_matching_hash_are_invalid(tmp_path):
    ledger.put_evidence(tmp_path, {})
    data = b'{"nested":{"x":0,"x":1}}'
    ref = "sha256:" + hashlib.sha256(data).hexdigest()
    with _connect(tmp_path) as db, db:
        db.execute("INSERT INTO evidence VALUES (?, ?)", (ref, data))
    with pytest.raises(ValueError, match="^integrity_error$"):
        ledger.get_evidence(tmp_path, ref)


def test_one_byte_mutation_blocks_reads_closure_and_receipt_commit(tmp_path):
    receipt = _receipt(tmp_path)
    ref = receipt["evidence_refs"][0]
    with _connect(tmp_path) as db, db:
        data, = db.execute("SELECT payload FROM evidence WHERE ref=?", (ref,)).fetchone()
        mutated = data.replace(b"3.5", b"3.6")
        assert sum(x != y for x, y in zip(data, mutated)) == 1
        db.execute("UPDATE evidence SET payload=? WHERE ref=?", (mutated, ref))
    for fn in (ledger.get_evidence, ledger.inspect_evidence):
        with pytest.raises(ValueError, match="^integrity_error$"):
            fn(tmp_path, ref)
    with pytest.raises(ValueError, match="^integrity_error$"):
        ledger.record_unknown(tmp_path, **QUESTION, expected_revision=1, status="resolved", evidence_refs=[ref])
    with pytest.raises(ValueError, match="^integrity_error$"):
        ledger.save_receipt(tmp_path, receipt)
    assert ledger.get_unknown(tmp_path, UNKNOWN_ID)["revision"] == 1


@pytest.mark.parametrize("field,value", [
    ("evidence_refs", [MISSING]), ("provenance_ref", MISSING), ("falsification_refs", [MISSING]),
    ("unknown_refs", [f"unknown:{UNKNOWN_ID}@2"]),
])
def test_receipt_commit_is_atomic_for_all_reference_classes(tmp_path, field, value):
    receipt = _receipt(tmp_path)
    with pytest.raises(KeyError):
        ledger.save_receipt(tmp_path, {**receipt, field: value})
    with _connect(tmp_path) as db:
        assert db.execute("SELECT COUNT(*) FROM events").fetchone() == (0,)
    with pytest.raises(KeyError):
        ledger.load_receipt(tmp_path, RUN_ID)
    ledger.save_receipt(tmp_path, receipt)
    assert ledger.load_receipt(tmp_path, RUN_ID) == receipt


def test_immutable_receipt_and_fixed_revision_after_closure(tmp_path):
    receipt = _receipt(tmp_path)
    ledger.save_receipt(tmp_path, receipt)
    with pytest.raises(ValueError, match="^revision_conflict$"):
        ledger.save_receipt(tmp_path, {**receipt, "review": "approved"})
    new = ledger.record_unknown(
        tmp_path, **QUESTION, expected_revision=1, status="resolved", evidence_refs=receipt["evidence_refs"]
    )
    assert new["ref"] == f"unknown:{UNKNOWN_ID}@2"
    assert ledger.get_unknown(tmp_path, UNKNOWN_ID) == new
    assert ledger.get_unknown(tmp_path, UNKNOWN_ID, revision=1)["status"] == "open"
    assert ledger.load_receipt(tmp_path, RUN_ID) == receipt
    with _connect(tmp_path) as db:
        assert db.execute("SELECT run_id, receipt_digest FROM events").fetchall() == [(RUN_ID, ledger.digest(receipt))]


@pytest.mark.parametrize("sql", [
    "DELETE FROM evidence WHERE ref=:provenance",
    "UPDATE receipts SET payload=x'7b7d'",
    "DELETE FROM events",
    "UPDATE unknowns SET payload=x'7b7d'",
])
def test_committed_graph_rechecked_on_read(tmp_path, sql):
    receipt = _receipt(tmp_path)
    ledger.save_receipt(tmp_path, receipt)
    with _connect(tmp_path) as db, db:
        db.execute(sql, {"provenance": receipt["provenance_ref"]})
    with pytest.raises(ValueError, match="^integrity_error$"):
        ledger.load_receipt(tmp_path, RUN_ID)


def test_unrelated_witness_and_malformed_unknown_ref(tmp_path):
    receipt = _receipt(tmp_path)
    witness = ledger.get_evidence(tmp_path, receipt["falsification_refs"][0])
    for change in ({"evaluation_ref": MISSING}, {"claim_id": "different"}, {"kind": "evaluation"}):
        fake = ledger.put_evidence(tmp_path, {**witness, **change})
        with pytest.raises(ValueError, match="invalid_input"):
            ledger.save_receipt(tmp_path, {**receipt, "falsification_refs": [fake]})
    with pytest.raises(ValueError, match="invalid_input"):
        ledger.save_receipt(tmp_path, {**receipt, "unknown_refs": [f"unknown:{UNKNOWN_ID}@01"]})


def test_unknown_optimistic_lock_is_atomic_across_connections(tmp_path):
    ledger.record_unknown(tmp_path, **QUESTION, expected_revision=0)
    barrier = Barrier(2)

    def compete(scope):
        barrier.wait(timeout=5)
        try:
            return ledger.record_unknown(tmp_path, **{**QUESTION, "scope": scope}, expected_revision=1)
        except ValueError as exc:
            return str(exc)

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(compete, ["A", "B"]))
    assert results.count("revision_conflict") == 1
    latest = ledger.get_unknown(tmp_path, UNKNOWN_ID)
    assert latest in results and latest["revision"] == 2
    assert ledger.get_unknown(tmp_path, UNKNOWN_ID, revision=1)["scope"] == QUESTION["scope"]


def test_unknown_validation_and_claim_binding(tmp_path):
    opened = ledger.record_unknown(tmp_path, **QUESTION, expected_revision=0)
    for fields in ({"claim_id": "different"}, {"status": "resolved"}, {"status": "other"},
                   {"question": "  "}, {"evidence_refs": ["/tmp/invalid"]}, {"expected_revision": True}):
        with pytest.raises(ValueError, match="^invalid_input$"):
            ledger.record_unknown(tmp_path, **{**QUESTION, "expected_revision": 1, **fields})
    with pytest.raises(KeyError):
        ledger.record_unknown(tmp_path, **QUESTION, expected_revision=1, status="resolved", evidence_refs=[MISSING])
    assert ledger.get_unknown(tmp_path, UNKNOWN_ID) == opened


IDENTITY = {"owner_id": "owner", "method_revision": "m1", "scope": "synthetic"}
READY = {
    "method_revision": "m1", "target_family": "tests", "scope": "synthetic",
    "policy_digest": ledger.digest({"policy": 1}), "evidence_complete": True,
    "review": "approved", "blocking_unknowns": [], "active_witnesses": [], "verified_receipt_refs": [RUN_ID],
}


@pytest.mark.parametrize("change,state", [
    ({"active_witnesses": ["w"], "blocking_unknowns": ["u"]}, "blocked_claim"),
    ({"blocking_unknowns": ["u"], "review": "pending_review"}, "needs_probe"),
    ({"review": "pending_review", "mastery_level": "L4"}, "candidate_chain"),
    ({"evidence_complete": 1}, "candidate_chain"),
    ({"verified_receipt_refs": [" "]}, "candidate_chain"),
    ({"scope": ""}, "candidate_chain"),
    ({}, "reusable_in_scope"),
])
def test_readiness_priority(change, state):
    result = ledger.method_readiness({**READY, **change})
    assert result["state"] == state
    assert result["reusable"] is (state == "reusable_in_scope")
    assert bool(result["reasons"]) != result["reusable"]


@pytest.mark.parametrize("level", ["L1", "L2", "L3", "L4"])
def test_owner_assessment_is_independent_of_execution_and_method_readiness(tmp_path, level):
    ref = ledger.put_evidence(tmp_path, {"personal_assessment": level})
    assessed = {**IDENTITY, "kind": "personal", "human_confirmed": True, "mastery_level": level, "evidence_refs": [ref]}
    ignored = [
        {**assessed, **fields}
        for fields in (
            {"kind": "agent_run", "mastery_level": "L4"}, {"run_id": RUN_ID}, {"kind": "search"},
            {"owner_id": "other"}, {"method_revision": "other"}, {"scope": "other"},
            {"evidence_refs": []}, {"evidence_refs": ["unverified"]}, {"human_confirmed": False},
            {"mastery_level": "L0"}, ledger.method_readiness(READY),
        )
    ]
    assert ledger.owner_mastery(ignored, **IDENTITY) == {**IDENTITY, "mastery_level": None, "evidence_refs": []}
    events = ignored + [assessed, assessed, {**assessed, "mastery_level": "L1"}]
    assert ledger.owner_mastery(events, **IDENTITY) == {**IDENTITY, "mastery_level": level, "evidence_refs": [ref]}


def test_initial_conflict_leaves_no_revision(tmp_path):
    with pytest.raises(ValueError, match="^revision_conflict$"):
        ledger.record_unknown(tmp_path, **QUESTION, expected_revision=1)
    with pytest.raises(KeyError):
        ledger.get_unknown(tmp_path, UNKNOWN_ID)
    first = ledger.record_unknown(tmp_path, **QUESTION, expected_revision=0)
    assert first["revision"] == 1


def test_concurrent_first_receipt_only_one_commit(tmp_path):
    receipt = _receipt(tmp_path)
    barrier = Barrier(2)

    def publish(summary):
        barrier.wait(timeout=5)
        try:
            ledger.save_receipt(tmp_path, {**receipt, "summary": summary})
        except ValueError as exc:
            return str(exc)
        return summary

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(publish, ["A", "B"]))
    assert results.count("revision_conflict") == 1
    assert ledger.load_receipt(tmp_path, RUN_ID)["summary"] in results
    with _connect(tmp_path) as db:
        assert db.execute("SELECT COUNT(*) FROM events").fetchone() == (1,)
