#!/usr/bin/env python3
"""Offline battery-electrothermal-audit check. Portable kernel from MycEvo methods/thermal.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from math import fsum

SKILL = "battery-electrothermal-audit"
TOOL = "energy.battery_electrothermal"
VERSION = "1.0.0"
SCOPE = 'Discharge positive. Piecewise constant current and cooling. Optional total heat replaces ohmic heat for BYO PyBaMM.'
LIMIT = 'Entropic and reaction heating, ageing and local temperature gradients can affect real cells.'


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


def dot(x, y):
    return fsum(a * b for a, b in zip(x, y, strict=True))


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def battery(d):
    current, times = d["current_a"], d["duration_s"]
    capacity = 3600 * d["capacity_ah"]
    charge = dot(current, times)
    heat = (d["total_heat_w"] if "total_heat_w" in d
            else [i * i * d["resistance_ohm"] for i in current])
    generated, removed = dot(heat, times), dot(d["cooling_w"], times)
    c = capacity * d["delta_soc"] + charge
    j = d["heat_capacity_j_k"] * d["delta_k"] - (generated - removed)
    code = None
    if abs(c) > d["atol_c"]:
        code = "charge_nonclosure"
    elif abs(j) > d["atol_j"]:
        code = "thermal_nonclosure"
    return checks(code, charge_residual_c=c, thermal_residual_j=j, generated_j=generated,
                  removed_j=removed, duration_s=fsum(times), predicted_delta_soc=-charge / capacity,
                  predicted_delta_k=(generated - removed) / d["heat_capacity_j_k"])


def validate_inputs(d):
    require(type(d) is dict)
    require(set("capacity_ah current_a duration_s resistance_ohm heat_capacity_j_k cooling_w delta_soc delta_k atol_c atol_j".split()) <= d.keys())
    require(d.keys() <= set("capacity_ah current_a duration_s resistance_ohm heat_capacity_j_k cooling_w delta_soc delta_k atol_c atol_j total_heat_w".split()))
    require(type(d["capacity_ah"]) in (int, float) and d["capacity_ah"] > 0)
    require(type(d["current_a"]) is list and 1 <= len(d["current_a"]) <= 64)
    for item in d["current_a"]:
        require(type(item) in (int, float))
    require(type(d["duration_s"]) is list and 1 <= len(d["duration_s"]) <= 64)
    for item in d["duration_s"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["resistance_ohm"]) in (int, float) and d["resistance_ohm"] >= 0)
    require(type(d["heat_capacity_j_k"]) in (int, float) and d["heat_capacity_j_k"] > 0)
    require(type(d["cooling_w"]) is list and 1 <= len(d["cooling_w"]) <= 64)
    for item in d["cooling_w"]:
        require(type(item) in (int, float))
    require(type(d["delta_soc"]) in (int, float) and d["delta_soc"] >= -1 and d["delta_soc"] <= 1)
    require(type(d["delta_k"]) in (int, float))
    require(type(d["atol_c"]) in (int, float) and d["atol_c"] >= 0)
    require(type(d["atol_j"]) in (int, float) and d["atol_j"] >= 0)
    if "total_heat_w" in d:
        require(type(d["total_heat_w"]) is list and 1 <= len(d["total_heat_w"]) <= 64)
        for v in d["total_heat_w"]:
            require(type(v) in (int, float))
    _same(d['duration_s'], d['current_a'], d['cooling_w'], d.get('total_heat_w', d['current_a']))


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
    observation = battery(inputs)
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
    units = {
        "charge_residual_c": 'C',
        "thermal_residual_j": 'J',
        "generated_j": 'J',
        "removed_j": 'J',
        "duration_s": 's',
        "predicted_delta_k": 'K',
    }
    evidence = [{"metric": key, "value": value, "source_ref": source,
                 "unit": units.get(key, units.get(key.rsplit("_", 1)[0], "1"))}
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
