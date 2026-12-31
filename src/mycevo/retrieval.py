"""Deterministic, evidence-weighted ranking for local retrieval results."""

from __future__ import annotations

import math
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from .result_status import PROMOTION_STATUSES


UTILITY_FIELDS = (
    "semantic_relevance",
    "domain_fit",
    "evidence_grade",
    "successful_reuse_count",
    "failed_reuse_count",
    "last_used_at",
    "last_feedback",
    "utility_score",
    "provenance",
)

EVIDENCE_SCORES = {"A": 1.0, "B": 0.8, "C": 0.55, "D": 0.3, "unknown": 0.0}


def _read_yaml(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    try:
        value = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    return value if isinstance(value, dict) else {}


def load_utility_overrides(registry_dir: Path) -> dict[str, dict[str, Any]]:
    """Load optional per-item metadata without changing existing registry files."""
    data = _read_yaml(registry_dir / "utility_metadata.yaml")
    rows = data.get("items", [])
    if not isinstance(rows, list):
        return {}
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = str(row.get("id") or row.get("path") or "").strip()
        if key:
            result[key] = {field: row[field] for field in UTILITY_FIELDS if field in row}
    return result


KNOWLEDGE_KINDS = {"knowledge", "prompts"}
WORKFLOW_KINDS = {"research_assets", "decisions", "workflow_improvement_backlog", "registry"}


def json_dates(value: Any) -> Any:
    """Normalize only YAML dates. Unsupported objects still fail JSON serialization."""
    if isinstance(value, date):
        return value.isoformat()
    if isinstance(value, dict):
        return {json_dates(k): json_dates(v) for k, v in value.items()}
    if isinstance(value, list):
        return [json_dates(v) for v in value]
    return value


def _kind(kind: str) -> str:
    return "prompts" if kind == "prompt" else kind


def registry_rows(path: Path) -> list[dict[str, Any]]:
    kind = _kind(path.stem)
    data = _read_yaml(path)
    records = []
    for name in ("prompts", "prompt") if kind == "prompts" else (kind,):
        rows = data.get(name)
        if not isinstance(rows, list):
            continue
        for item in rows:
            if not isinstance(item, dict):
                continue
            row = {**item, "kind": kind}
            if "id" not in row and "issue_id" in row:
                row["id"] = row["issue_id"]
            if "path" not in row and "asset_dir" in row:
                row["path"] = row["asset_dir"]
            records.append(row)
    return records


_Index = dict[tuple[str, str], dict[str, Any] | None]


def load_registry_items(registry_dir: Path) -> _Index:
    """Index authoritative registries. A conflicting key remains ambiguous."""
    index: _Index = {}
    for kind in KNOWLEDGE_KINDS | WORKFLOW_KINDS | {"prompt"}:
        for row in registry_rows(registry_dir / f"{kind}.yaml"):
            for field in ("id", "path"):
                value = row.get(field)
                if isinstance(value, str) and value.strip():
                    key = (field, value)
                    index[key] = row if index.get(key, row) == row else None
    return index


def _resolve(result: dict[str, Any], index: _Index) -> dict[str, Any] | None:
    row = None
    for field in ("id", "path"):
        if field not in result:
            continue
        value = result[field]
        if not isinstance(value, str) or not value.strip():
            return None
        match = index.get((field, value))
        if match is None or (row is not None and row != match):
            return None
        row = match
    if row is None or _kind(result.get("kind", row["kind"])) != row["kind"]:
        return None
    for field in ("id", "path"):
        if field in row and (not isinstance(row[field], str) or index.get((field, row[field])) != row):
            return None
    return row


def _eligible(row: dict[str, Any]) -> bool:
    status = row.get("status")
    if not isinstance(status, str) or status not in PROMOTION_STATUSES:
        return False
    if row.get("superseded_by") or row.get("superseded"):
        return False
    return any(
        isinstance(refs, list) and any(isinstance(ref, str) and ref.strip() for ref in refs)
        for refs in (row.get("evidence_refs"), row.get("verification_refs"))
    )


def _parse_date(value: Any) -> datetime | None:
    if not value:
        return None
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _evidence_grade(item: dict[str, Any]) -> str:
    explicit = str(item.get("evidence_grade") or "").upper()
    if explicit in EVIDENCE_SCORES:
        return explicit
    status = str(item.get("status") or "").lower()
    refs = item.get("evidence_refs") or item.get("verification_refs") or []
    if status in PROMOTION_STATUSES and refs:
        return "A"
    if status in PROMOTION_STATUSES:
        return "B"
    if status in {"candidate", "pending validation", "hypothesis"}:
        return "C" if status != "hypothesis" else "D"
    return "unknown"


def _freshness(item: dict[str, Any], now: datetime) -> float:
    date = _parse_date(item.get("last_used_at") or item.get("last_verified_at") or item.get("updated_at"))
    if date is None:
        return 0.25
    age_days = max(0.0, (now - date.astimezone(timezone.utc)).total_seconds() / 86400)
    return math.exp(-age_days / 90.0)


def _reuse_score(item: dict[str, Any]) -> float:
    success = max(0, int(item.get("successful_reuse_count", 0) or 0))
    failed = max(0, int(item.get("failed_reuse_count", 0) or 0))
    if success + failed == 0:
        return 0.5
    return success / (success + failed)


def enrich_result(
    result: dict[str, Any],
    rank: int,
    row: dict[str, Any],
    overrides: dict[str, dict[str, Any]],
    now: datetime | None = None,
) -> dict[str, Any]:
    now = now or datetime.now(timezone.utc)
    base = dict(row)
    for field in ("path", "id"):
        base.update(overrides.get(row.get(field), {}))
    semantic = max(0.0, min(1.0, 1.0 / (rank + 1)))
    domain_fit = float(base.get("domain_fit", 0.5) or 0.5)
    evidence_grade = _evidence_grade(base)
    utility = (
        0.30 * semantic
        + 0.15 * domain_fit
        + 0.20 * _reuse_score(base)
        + 0.20 * EVIDENCE_SCORES[evidence_grade]
        + 0.15 * _freshness(base, now)
    )
    metadata = {
        "semantic_relevance": round(semantic, 4),
        "domain_fit": round(domain_fit, 4),
        "evidence_grade": evidence_grade,
        "successful_reuse_count": int(base.get("successful_reuse_count", 0) or 0),
        "failed_reuse_count": int(base.get("failed_reuse_count", 0) or 0),
        "last_used_at": base.get("last_used_at", ""),
        "last_feedback": base.get("last_feedback", ""),
        "utility_score": round(utility, 4),
        "provenance": base.get("provenance") or {"registry": base.get("id", ""), "path": result.get("path", "")},
        "status": base.get("status", "unrated"),
    }
    item = {**result, "kind": row["kind"], "utility": metadata}
    for field in ("id", "path"):
        if field in row:
            item[field] = row[field]
    return json_dates(item)


def rank_results(
    results: list[dict[str, Any]],
    registry_dir: Path,
    limit: int = 10,
    minimum_reliable_score: float = 0.45,
    *,
    mode: str = "strict",
) -> dict[str, Any]:
    """Qualify against authoritative records before ranking or limiting the pool."""
    if mode not in ("strict", "explore"):
        raise ValueError("invalid_input")
    index = load_registry_items(registry_dir)
    overrides = load_utility_overrides(registry_dir)
    now = datetime.now(timezone.utc)
    enriched = []
    for item in results:
        row = _resolve(item, index)
        if row is None or (mode == "strict" and not _eligible(row)):
            continue
        enriched.append(enrich_result(item, len(enriched), row, overrides, now))
    enriched.sort(key=lambda item: item["utility"]["utility_score"], reverse=True)
    enriched = enriched[: max(1, min(int(limit), 50))]
    reliable = [
        item for item in enriched
        if mode == "strict" and item["utility"]["utility_score"] >= minimum_reliable_score
    ]
    selected = reliable[0] if reliable else None
    return {
        "results": enriched,
        "result_count": len(enriched),
        "reliable_result_count": len(reliable),
        "reuse": (
            {
                "selected_path": selected.get("path"),
                "selected_title": selected.get("title"),
                "utility_score": selected["utility"]["utility_score"],
            }
            if selected
            else None
        ),
    }
