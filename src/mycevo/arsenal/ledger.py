"""Local Arsenal ledger. Digests check consistency, without an external trust anchor."""

from __future__ import annotations

import base64
import hashlib
import json
import re
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path
from typing import Any, Iterator

_ID = re.compile("[0-9a-f]{32}")
_DIGEST = re.compile("sha256:[0-9a-f]{64}")
_UNKNOWN = re.compile(r"unknown:([0-9a-f]{32})@([1-9][0-9]{0,18})")


def _require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _identifier(value: Any) -> str:
    _require(isinstance(value, str) and _ID.fullmatch(value) is not None)
    return value


def _check_json(value: Any) -> None:
    if isinstance(value, dict):
        for key, item in value.items():
            _require(isinstance(key, str))
            _check_json(item)
    elif isinstance(value, list):
        for item in value:
            _check_json(item)
    else:
        _require(value is None or isinstance(value, (str, int, float, bool)))


def canonical_bytes(value: dict[str, Any]) -> bytes:
    """Encode finite JSON objects, including scientific floating point values."""
    try:
        _require(isinstance(value, dict))
        _check_json(value)
        return json.dumps(
            value, sort_keys=True, ensure_ascii=False, allow_nan=False, separators=(",", ":")
        ).encode("utf-8")
    except (ValueError, TypeError, RecursionError, OverflowError):
        raise ValueError("invalid_input") from None


def _hash(data: bytes) -> str:
    return "sha256:" + hashlib.sha256(data).hexdigest()


def digest(value: dict[str, Any]) -> str:
    return _hash(canonical_bytes(value))


def _unique_object(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    obj = dict(pairs)
    _require(len(obj) == len(pairs))
    return obj


def _verified(data: bytes, ref: str) -> dict[str, Any]:
    if not isinstance(data, bytes) or _hash(data) != ref:
        raise ValueError("integrity_error")
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique_object)
        _require(canonical_bytes(value) == data)
        return value
    except (ValueError, RecursionError):
        raise ValueError("integrity_error") from None


def _initialize(db: sqlite3.Connection) -> None:
    db.execute("CREATE TABLE IF NOT EXISTS evidence(ref TEXT PRIMARY KEY, payload BLOB NOT NULL)")
    db.execute("""CREATE TABLE IF NOT EXISTS unknowns(
        unknown_id TEXT, revision INTEGER, digest TEXT NOT NULL, payload BLOB NOT NULL,
        PRIMARY KEY(unknown_id, revision))""")
    db.execute("""CREATE TABLE IF NOT EXISTS receipts(
        run_id TEXT PRIMARY KEY, digest TEXT NOT NULL, payload BLOB NOT NULL)""")
    db.execute("""CREATE TABLE IF NOT EXISTS events(
        event_id INTEGER PRIMARY KEY, kind TEXT NOT NULL, run_id TEXT UNIQUE NOT NULL,
        receipt_digest TEXT NOT NULL, created_at TEXT DEFAULT CURRENT_TIMESTAMP)""")


@contextmanager
def _transaction(workspace: Path, *, write: bool = False) -> Iterator[sqlite3.Connection]:
    root = workspace / ".mycevo" / "arsenal"
    path = root / "ledger.sqlite3"
    for node in (workspace, root.parent, root, path):
        _require(not node.is_symlink())
    for suffix in ("-journal", "-wal", "-shm"):
        _require(not path.with_name(path.name + suffix).is_symlink())
    if write:
        root.mkdir(parents=True, exist_ok=True)
    elif not path.is_file():
        raise KeyError("ledger")
    uri = path.absolute().as_uri() + ("?mode=rwc" if write else "?mode=ro")
    try:
        with closing(sqlite3.connect(uri, uri=True, timeout=10)) as db, db:
            if write and not db.execute("PRAGMA user_version").fetchone()[0]:
                # Keep an initialized, empty ledger even if the first mutation
                # conflicts. A later lookup must still report a missing record.
                db.execute("BEGIN IMMEDIATE")
                _initialize(db)
                db.execute("PRAGMA user_version = 1")
                db.commit()
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
    except sqlite3.DatabaseError as exc:
        if "locked" in str(exc) or "busy" in str(exc):
            raise ValueError("revision_conflict") from exc
        raise ValueError("integrity_error") from exc


def _evidence(db: sqlite3.Connection, ref: str) -> dict[str, Any]:
    _require(isinstance(ref, str) and _DIGEST.fullmatch(ref) is not None)
    row = db.execute("SELECT payload FROM evidence WHERE ref=?", (ref,)).fetchone()
    if row is None:
        raise KeyError(ref)
    return _verified(row[0], ref)


def put_evidence(workspace: Path, value: dict[str, Any]) -> str:
    data = canonical_bytes(value)
    ref = _hash(data)
    with _transaction(workspace, write=True) as db:
        db.execute("INSERT OR IGNORE INTO evidence VALUES (?, ?)", (ref, data))
        _evidence(db, ref)  # A duplicate write must not mask corruption.
    return ref


def get_evidence(workspace: Path, ref: str) -> dict[str, Any]:
    _require(isinstance(ref, str) and _DIGEST.fullmatch(ref) is not None)
    with _transaction(workspace) as db:
        return _evidence(db, ref)


def inspect_evidence(
    workspace: Path, ref: str, *, offset: int = 0, limit: int = 1536
) -> dict[str, Any]:
    _require(type(offset) is int and offset >= 0 and type(limit) is int and 1 <= limit <= 2048)
    data = canonical_bytes(get_evidence(workspace, ref))
    end = offset + limit
    return {
        "ref": ref, "offset": offset, "total_bytes": len(data),
        "next_offset": end if end < len(data) else None, "encoding": "base64",
        "data": base64.b64encode(data[offset:end]).decode("ascii"),
    }


def _unknown(
    db: sqlite3.Connection, unknown_id: str, revision: int | None
) -> dict[str, Any]:
    if revision is None:
        row = db.execute(
            "SELECT revision, payload, digest FROM unknowns WHERE unknown_id=? ORDER BY revision DESC LIMIT 1",
            (unknown_id,),
        ).fetchone()
    else:
        row = db.execute(
            "SELECT revision, payload, digest FROM unknowns WHERE unknown_id=? AND revision=?",
            (unknown_id, revision),
        ).fetchone()
    if row is None:
        raise KeyError(unknown_id)
    number, data, ref = row
    value = _verified(data, ref)
    if value.get("ref") != f"unknown:{unknown_id}@{number}":
        raise ValueError("integrity_error")
    return value


def record_unknown(
    workspace: Path, *, unknown_id: str, expected_revision: int,
    claim_id: str, question: str, scope: str, closure_criterion: str,
    status: str = "open", evidence_refs: list[str] | None = None,
) -> dict[str, Any]:
    _identifier(unknown_id)
    _require(type(expected_revision) is int and 0 <= expected_revision < 2**63 - 1)
    _require(all(_text(s) for s in (claim_id, question, scope, closure_criterion)))
    _require(not any(token in claim_id for token in ("/", "\\", "..")))
    _require(evidence_refs is None or isinstance(evidence_refs, list))
    refs = list(evidence_refs or [])
    _require(status == "open" or (status == "resolved" and bool(refs)))
    revision = expected_revision + 1
    value = {
        "unknown_id": unknown_id, "revision": revision, "ref": f"unknown:{unknown_id}@{revision}",
        "claim_id": claim_id, "question": question, "scope": scope,
        "closure_criterion": closure_criterion, "status": status, "evidence_refs": refs,
    }
    data = canonical_bytes(value)
    with _transaction(workspace, write=True) as db:
        try:
            prior = _unknown(db, unknown_id, None)
        except KeyError:
            prior = None
        if expected_revision != (prior["revision"] if prior else 0):
            raise ValueError("revision_conflict")
        if prior:
            _require(prior["claim_id"] == claim_id)
        for ref in refs:
            _evidence(db, ref)
        db.execute("INSERT INTO unknowns VALUES (?,?,?,?)", (unknown_id, revision, _hash(data), data))
    return value


def get_unknown(
    workspace: Path, unknown_id: str, *, revision: int | None = None
) -> dict[str, Any]:
    _identifier(unknown_id)
    _require(revision is None or (type(revision) is int and 1 <= revision < 2**63))
    with _transaction(workspace) as db:
        value = _unknown(db, unknown_id, revision)
        for ref in value["evidence_refs"]:
            _evidence(db, ref)
        return value


def _check_references(db: sqlite3.Connection, receipt: dict[str, Any]) -> None:
    """Check the frozen reference graph. Schema and scientific checks live in the service."""
    for key in ("evidence_refs", "falsification_refs", "unknown_refs"):
        _require(isinstance(receipt.get(key), list))
    _require(bool(receipt["evidence_refs"]) and _text(receipt.get("claim_id")))
    for ref in receipt["evidence_refs"]:
        _evidence(db, ref)
    provenance = _evidence(db, receipt.get("provenance_ref"))
    for key in ("claim_id", "run_id", "tool_id", "tool_version"):
        if key in provenance:
            _require(provenance[key] == receipt.get(key))
    for ref in receipt["falsification_refs"]:
        witness = _evidence(db, ref)
        _require(witness.get("kind") == "falsification")
        _require(witness.get("evaluation_ref") in receipt["evidence_refs"])
        for key in ("claim_id", "tool_id", "tool_version"):
            _require(witness.get(key) == receipt.get(key))
    for ref in receipt["unknown_refs"]:
        match = _UNKNOWN.fullmatch(ref) if isinstance(ref, str) else None
        if match is None or int(match[2]) >= 2**63:
            raise ValueError("invalid_input")
        value = _unknown(db, match[1], int(match[2]))
        _require(value["claim_id"] == receipt["claim_id"])
        for item in value["evidence_refs"]:
            _evidence(db, item)


def save_receipt(workspace: Path, receipt: dict[str, Any]) -> None:
    data = canonical_bytes(receipt)
    # Check the exact snapshot that will be inserted, even if the caller mutates its dict.
    receipt = json.loads(data)
    run_id = _identifier(receipt.get("run_id"))
    ref = _hash(data)
    with _transaction(workspace, write=True) as db:
        if db.execute("SELECT 1 FROM receipts WHERE run_id=?", (run_id,)).fetchone():
            raise ValueError("revision_conflict")
        _check_references(db, receipt)
        db.execute("INSERT INTO receipts VALUES (?,?,?)", (run_id, ref, data))
        db.execute(
            "INSERT INTO events(kind,run_id,receipt_digest) VALUES ('receipt_committed',?,?)",
            (run_id, ref),
        )


def load_receipt(workspace: Path, run_id: str) -> dict[str, Any]:
    _identifier(run_id)
    with _transaction(workspace) as db:
        row = db.execute(
            """SELECT r.payload, r.digest, e.receipt_digest FROM receipts r
               LEFT JOIN events e ON e.run_id=r.run_id AND e.kind='receipt_committed'
               WHERE r.run_id=?""", (run_id,)
        ).fetchone()
        if row is None:
            raise KeyError(run_id)
        receipt = _verified(row[0], row[1])
        if row[1] != row[2] or receipt.get("run_id") != run_id:
            raise ValueError("integrity_error")
        try:
            _check_references(db, receipt)
        except (KeyError, ValueError) as exc:
            raise ValueError("integrity_error") from exc
        return receipt


def method_readiness(record: dict[str, Any]) -> dict[str, Any]:
    """Evaluate a trusted internal projection, never a user-supplied approval request."""
    _require(isinstance(record, dict))
    reasons = []
    if record.get("active_witnesses"):
        state = "blocked_claim"
        reasons.append("active_witnesses")
    elif record.get("blocking_unknowns"):
        state = "needs_probe"
        reasons.append("blocking_unknowns")
    else:
        for key in ("method_revision", "target_family", "scope", "policy_digest"):
            if not _text(record.get(key)):
                reasons.append(f"missing_{key}")
        for key in ("active_witnesses", "blocking_unknowns"):
            if not isinstance(record.get(key), list):
                reasons.append(f"unchecked_{key}")
        refs = record.get("verified_receipt_refs")
        if not isinstance(refs, list) or not refs or not all(map(_text, refs)):
            reasons.append("unverified_receipts")
        if record.get("evidence_complete") is not True:
            reasons.append("incomplete_evidence")
        if record.get("review") != "approved":
            reasons.append("pending_approval")
        state = "candidate_chain" if reasons else "reusable_in_scope"
    return {"state": state, "reusable": state == "reusable_in_scope", "reasons": reasons}


def owner_mastery(
    events: list[dict[str, Any]], *, owner_id: str, method_revision: str, scope: str
) -> dict[str, Any]:
    """Summarize human-confirmed personal assessments from a trusted event stream.

    A personal event records the assessed rubric level (L1 assumptions, L2 failure
    prediction, L3 implementation and boundary tests, L4 derivation and transfer
    ablations). Only the evidence for the highest confirmed level is returned.
    """
    identity = {"owner_id": owner_id, "method_revision": method_revision, "scope": scope}
    _require(isinstance(events, list) and all(map(_text, identity.values())))
    levels: dict[str, list[str]] = {}
    for event in events:
        _require(isinstance(event, dict))
        if any(event.get(k) != v for k, v in identity.items()):
            continue
        if event.get("kind") != "personal" or event.get("human_confirmed") is not True:
            continue
        if event.keys() - identity.keys() != {"kind", "human_confirmed", "mastery_level", "evidence_refs"}:
            continue
        level = event["mastery_level"]
        refs = event["evidence_refs"]
        if level not in ("L1", "L2", "L3", "L4") or not isinstance(refs, list) or not refs:
            continue
        if all(isinstance(ref, str) and _DIGEST.fullmatch(ref) for ref in refs):
            levels.setdefault(level, []).extend(refs)
    best = max(levels, default=None)
    refs = list(dict.fromkeys(levels[best])) if best else []
    return {**identity, "mastery_level": best, "evidence_refs": refs}
