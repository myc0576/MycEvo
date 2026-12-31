#!/usr/bin/env python3
"""Offline solver-pareto-replay check. Portable kernel from MycEvo methods/verification.py."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import sys
from dataclasses import dataclass


SKILL = "solver-pareto-replay"
TOOL = "verification.solver_pareto"
VERSION = "1.0.0"
SCOPE = 'Minimize error, wall seconds and peak RSS bytes. SHA-256 covers compact sorted label-to-objectives JSON. Optional BYO openPASO or ToolUniverse.'
LIMIT = 'Timing noise, memory coverage and independent reference quality remain open.'


@dataclass(frozen=True)
class Observation:
    metric: str
    threshold: float
    unit: str
    metrics: dict
    inconclusive: bool = False

    @property
    def value(self):
        return self.metrics[self.metric]


def residual(name, value, threshold, unit, code, *, inconclusive=False, **metrics):
    return Observation(name, threshold, unit,
                       {name: value, "code": code if inconclusive or value > threshold else "ok", **metrics},
                       inconclusive)


def checks(code=None, *, inconclusive=False, **metrics):
    """A composite claim fails if any component violates its own bound."""
    return residual("violations", int(bool(code) and not inconclusive), 0, "1",
                    code, inconclusive=inconclusive, **metrics)


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def pareto(d):
    runs = d["runs"]
    rows = {r["label"]: r["objectives"] for r in runs}
    m = dict(run_count=len(rows))
    if digest(rows) != d["digest"]:
        return checks("evidence_digest_mismatch", **m)
    keys = ("problem", "reference", "hardware", "budget", "tolerance", "units")
    if any(r["status"] != "ok" or r["units"] != "error,s,bytes" or
           any(r[k] != runs[0][k] for k in keys) for r in runs):
        return checks("incomparable_runs", **m)

    def dominates(a, b):
        return rows[a] != rows[b] and all(x <= y for x, y in zip(rows[a], rows[b]))

    labels = sorted(rows)
    pairs = [(a, b) for a in labels for b in labels if dominates(a, b)]
    front = sorted(set(labels) - {b for _, b in pairs})
    m.update(front=",".join(front), dominance_pairs=",".join(f"{a}>{b}" for a, b in pairs))
    if front != sorted(d["claimed_front"]):
        return checks("front_mismatch", **m)
    if "winner" in d:
        for rival in labels:
            if rival != d["winner"] and not dominates(d["winner"], rival):
                return checks("dominance_counterexample", counterexample=rival, **m)
    return checks(**m)


def validate_inputs(d):
    require(type(d) is dict)
    require(set("runs digest claimed_front".split()) <= d.keys())
    require(d.keys() <= set("runs digest claimed_front winner".split()))
    require(type(d["runs"]) is list and 2 <= len(d["runs"]) <= 32)
    for item in d["runs"]:
        require(type(item) is dict)
        require(item.keys() == set("label objectives problem reference hardware budget tolerance units status".split()))
        require(type(item["label"]) is str and item["label"].strip())
        require(re.fullmatch(r"^[A-Za-z0-9_-]{1,32}", item["label"]))
        require(type(item["objectives"]) is list and 3 <= len(item["objectives"]) <= 3)
        for v in item["objectives"]:
            require(type(v) in (int, float) and v >= 0)
        require(type(item["problem"]) is str and item["problem"].strip())
        require(type(item["reference"]) is str and item["reference"].strip())
        require(type(item["hardware"]) is str and item["hardware"].strip())
        require(type(item["budget"]) is str and item["budget"].strip())
        require(type(item["tolerance"]) in (int, float) and item["tolerance"] >= 0)
        require(type(item["units"]) is str and item["units"].strip())
        require(type(item["status"]) is str and item["status"] in ('ok', 'failed'))
    require(type(d["digest"]) is str and d["digest"].strip())
    require(re.fullmatch(r"^sha256:[a-f0-9]{64}", d["digest"]))
    require(type(d["claimed_front"]) is list and 1 <= len(d["claimed_front"]) <= 32)
    for item in d["claimed_front"]:
        require(type(item) is str and item.strip())
    require(len(d["claimed_front"]) == len(set(d["claimed_front"])))
    if "winner" in d:
        require(type(d["winner"]) is str and d["winner"].strip())
    labels = {r['label'] for r in d['runs']}
    require(len(labels) == len(d['runs']) and set(d['claimed_front']) <= labels)
    require('winner' not in d or d['winner'] in labels)


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, allow_nan=False,
                         sort_keys=True, separators=(",", ":")).encode()
    return "sha256:" + hashlib.sha256(encoded).hexdigest()


def unique(pairs):
    data = dict(pairs)
    require(len(data) == len(pairs))
    return data


class InvalidInput(ValueError):
    pass


class Parser(argparse.ArgumentParser):
    def error(self, message):
        print(json.dumps({"skill_id": SKILL, "tool_id": TOOL, "finding": "not_evaluated",
                          "status": "blocked", "code": "invalid_input"}))
        self.exit(2)


def service_run(inputs):
    try:
        from mycevo.arsenal.service import invoke
    except ModuleNotFoundError as error:
        if error.name in {"mycevo", "mycevo.arsenal", "mycevo.arsenal.service"}:
            return None
        raise
    response = invoke("run", {"tool_id": TOOL, "inputs": inputs}, workspace=Path.cwd())
    if not response["ok"]:
        if response["code"] == "invalid_input":
            raise InvalidInput
        raise RuntimeError("service failed")
    receipt = response["data"]
    if (receipt["execution"] != "executed_unverified" or receipt["review"] != "pending_review"
            or receipt["tool_id"] != TOOL or not receipt["evidence_refs"]):
        raise RuntimeError("invalid receipt")
    return receipt


def audit(inputs):
    receipt = service_run(inputs)
    # Recompute the evidence locally, including after a successful service call.
    observation = pareto(inputs)
    metrics = observation.metrics
    if observation.inconclusive:
        finding = "inconclusive"
    elif observation.value > observation.threshold:
        finding = "contradicted"
    else:
        finding = "consistent_on_tests"
    claim = digest({"tool_id": TOOL, "tool_version": VERSION, "scope": SCOPE,
                    "input_digest": digest(inputs)})
    if receipt and (receipt["finding"] != finding or receipt["claim_id"] != claim):
        raise RuntimeError("service and local check disagree")
    defect = finding == "contradicted"
    source = digest(inputs)
    evidence = [{"metric": key, "value": value, "source_ref": source,
                 "unit": "1"}
                for key, value in metrics.items() if key != "code"]
    result = {
        "skill_id": SKILL, "tool_id": TOOL, "claim_id": claim,
        "status": "executed_unverified", "review": "pending_review", "finding": finding,
        "backend": "service" if receipt else "standalone", "Evidence": evidence,
        "Unknowns": [{"item": LIMIT, "scope": SCOPE}],
        "Falsification": [{"observed": defect, "code": metrics["code"],
                           "metric": observation.metric, "threshold": observation.threshold,
                           "unit": observation.unit, "value": observation.value}],
    }
    if receipt:
        result.update(run_id=receipt["run_id"], evidence_refs=receipt["evidence_refs"])
    return result, {"consistent_on_tests": 0, "contradicted": 3, "inconclusive": 2}[finding]


def main():
    parser = Parser(description=__doc__, allow_abbrev=False)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--input", type=Path)
    source.add_argument("--demo", choices=("good", "bad"))
    parser.add_argument("--engine", default="builtin", help="external engines are plan-only")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = {"skill_id": SKILL, "tool_id": TOOL, "finding": "not_evaluated"}
    if args.engine != "builtin":
        result.update(status="blocked", code="engine_unavailable")
        print(json.dumps(result))
        return 4
    try:
        path = args.input or Path(__file__).resolve().parents[1] / "assets" / (args.demo + ".json")
        with path.open("rb") as stream:
            raw = stream.read(65537)
        require(len(raw) <= 65536)
        inputs = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
        validate_inputs(inputs)
        digest(inputs)
    except (OSError, ValueError, TypeError, ArithmeticError, RecursionError):
        print(json.dumps(dict(result, status="blocked", code="invalid_input")))
        return 2
    try:
        report, exit_code = audit(inputs)
        print(json.dumps(report, allow_nan=False, indent=None if args.json else 2))
        return exit_code
    except InvalidInput:
        print(json.dumps(dict(result, status="blocked", code="invalid_input")))
        return 2
    except Exception:
        print(json.dumps(dict(result, status="failed", code="execution_error")))
        return 5


if __name__ == "__main__":
    sys.exit(main())
