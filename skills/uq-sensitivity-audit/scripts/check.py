#!/usr/bin/env python3
"""Offline uq-sensitivity-audit check. Portable kernel from MycEvo methods/verification.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from math import fsum
from statistics import fmean, pstdev, pvariance

SKILL = "uq-sensitivity-audit"
TOOL = "uq.sensitivity_audit"
VERSION = "1.0.0"
SCOPE = 'Lexicographic full factorial outputs on independent equiprobable binary inputs. Optional SI additive terms and BYO SALib or Jacobian.'
LIMIT = 'Correlated inputs, extrapolation and sample confidence intervals require other models.'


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


def indexed(name, values):
    return {f"{name}_{i}": value for i, value in enumerate(values)}


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def sensitivity(d):
    y, labels = d["outputs"], d["labels"]
    if "terms" in d:
        terms = d["terms"]
        if any(t["dimensions"] != terms[0]["dimensions"] for t in terms):
            return checks("dimension_mismatch")
        for j, expected in enumerate(y):
            actual = fsum(t["scale"] * t["values"][j] for t in terms)
            if abs(actual - expected) > d["atol"]:
                return checks("scale_mismatch")
    # Preserve small differences before taking any conditional means.
    y = [v - y[0] for v in y]
    variance = pvariance(y)
    if not variance:
        return checks("constant_output", variance=variance, inconclusive=True)
    first, total, mu, sigma = [], [], [], []
    for i in range(len(labels)):
        bit = 1 << (len(labels) - i - 1)
        pairs = [(a, y[j | bit]) for j, a in enumerate(y) if not j & bit]
        effects = [b - a for a, b in pairs]
        # Binary factors have equal weights. The conditional variance within
        # each pair is (b-a)²/4, avoiding subtraction from a nearly equal 1.
        first.append((fsum(effects) / len(effects))**2 / (4 * variance))
        total.append(fsum(v**2 for v in effects) / len(effects) / (4 * variance))
        if not (0 <= first[-1] <= 1 and 0 <= total[-1] <= 1):
            return checks("index_out_of_range", inconclusive=True, variance=variance)
        mu.append(fmean(map(abs, effects)))
        sigma.append(pstdev(effects))
    error = max(abs(a - b) for a, b in zip(first, d["expected_first"]))
    return checks("sensitivity_order_mismatch" if error > d["atol"] else None,
                  max_error=error, variance=variance, **indexed("first", first),
                  **indexed("total", total), **indexed("mu_star", mu), **indexed("sigma", sigma))


def validate_inputs(d):
    require(type(d) is dict)
    require(set("labels outputs expected_first atol".split()) <= d.keys())
    require(d.keys() <= set("labels outputs expected_first atol terms".split()))
    require(type(d["labels"]) is list and 1 <= len(d["labels"]) <= 6)
    for item in d["labels"]:
        require(type(item) is str and item.strip())
        require(len(item) <= 64)
    require(len(d["labels"]) == len(set(d["labels"])))
    require(type(d["outputs"]) is list and 2 <= len(d["outputs"]) <= 64)
    for item in d["outputs"]:
        require(type(item) in (int, float))
    require(type(d["expected_first"]) is list and 1 <= len(d["expected_first"]) <= 6)
    for item in d["expected_first"]:
        require(type(item) in (int, float) and item >= 0 and item <= 1)
    require(type(d["atol"]) in (int, float) and d["atol"] >= 0)
    if "terms" in d:
        require(type(d["terms"]) is list and 2 <= len(d["terms"]) <= 6)
        for v in d["terms"]:
            require(type(v) is dict)
            require(v.keys() == set("dimensions scale values".split()))
            require(type(v["dimensions"]) is list and 7 <= len(v["dimensions"]) <= 7)
            for z in v["dimensions"]:
                require(type(z) is int and z >= -32 and z <= 32)
            require(type(v["scale"]) in (int, float) and v["scale"] > 0)
            require(type(v["values"]) is list and 1 <= len(v["values"]) <= 64)
            for z in v["values"]:
                require(type(z) in (int, float))
    _same(d['labels'], d['expected_first'])
    require(len(d['outputs']) == 2 ** len(d['labels']))
    for term in d.get('terms', []):
        _same(d['outputs'], term['values'])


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
    observation = sensitivity(inputs)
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
        "variance": 'output^2',
        "mu_star": 'output',
        "sigma": 'output',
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
