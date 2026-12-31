#!/usr/bin/env python3
"""Offline ignition-mechanism-check check. Portable kernel from MycEvo methods/combustion.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass

SKILL = "ignition-mechanism-check"
TOOL = "combustion.ignition_check"
VERSION = "1.0.0"
SCOPE = 'Interval midpoint in ms under matched constraints. Optional half-step and alternative mechanism curves from BYO Cantera.'
LIMIT = 'Multiple peaks, censored peaks and unresolved step drift prevent unique ranking.'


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


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def _peak(curve):
    t, temp = curve["time_ms"], curve["temperature_k"]
    rates = [(b - a) / (v - u) for a, b, u, v in zip(temp, temp[1:], t, t[1:])]
    j = rates.index(max(rates))
    if rates[j] <= 0 or rates.count(rates[j]) > 1:
        return "ambiguous_peak", {}
    if j == 0 or j == len(rates) - 1:
        return "peak_censored", {}
    peaks = [x for a, x, b in zip(rates, rates[1:], rates[2:]) if x > max(a, b, 0)]
    if len(peaks) != 1:
        return "ambiguous_peak", {}
    return None, dict(delay_ms=(t[j] + t[j + 1]) / 2, peak_interval=j, rate_k_ms=rates[j])


def ignition(d):
    code, m = _peak(d)
    if code:
        return checks(code, inconclusive=code == "ambiguous_peak")
    for key, metric in (("half_step", "drift_ms"), ("alternate", "mechanism_gap_ms")):
        if key not in d:
            continue
        if d[key]["constraint"] != d["constraint"]:
            return checks("constraint_mismatch")
        code, other = _peak(d[key])
        if code:
            return checks(code, inconclusive=code == "ambiguous_peak")
        m[metric] = abs(other["delay_ms"] - m["delay_ms"])
    if "mechanism_gap_ms" in m and m.get("drift_ms", 0) > m["mechanism_gap_ms"]:
        return checks("unresolved_ranking", inconclusive=True, **m)
    return checks(**m)


def validate_inputs(d):
    require(type(d) is dict)
    require(set("time_ms temperature_k constraint".split()) <= d.keys())
    require(d.keys() <= set("time_ms temperature_k constraint half_step alternate".split()))
    require(type(d["time_ms"]) is list and 3 <= len(d["time_ms"]) <= 1024)
    for item in d["time_ms"]:
        require(type(item) in (int, float) and item >= 0)
    require(type(d["temperature_k"]) is list and 3 <= len(d["temperature_k"]) <= 1024)
    for item in d["temperature_k"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["constraint"]) is str and d["constraint"] in ('pressure', 'volume'))
    if "half_step" in d:
        require(type(d["half_step"]) is dict)
        require(d["half_step"].keys() == set("time_ms temperature_k constraint".split()))
        require(type(d["half_step"]["time_ms"]) is list and 3 <= len(d["half_step"]["time_ms"]) <= 1024)
        for v in d["half_step"]["time_ms"]:
            require(type(v) in (int, float) and v >= 0)
        require(type(d["half_step"]["temperature_k"]) is list and 3 <= len(d["half_step"]["temperature_k"]) <= 1024)
        for v in d["half_step"]["temperature_k"]:
            require(type(v) in (int, float) and v > 0)
        require(type(d["half_step"]["constraint"]) is str and d["half_step"]["constraint"] in ('pressure', 'volume'))
    if "alternate" in d:
        require(type(d["alternate"]) is dict)
        require(d["alternate"].keys() == set("time_ms temperature_k constraint".split()))
        require(type(d["alternate"]["time_ms"]) is list and 3 <= len(d["alternate"]["time_ms"]) <= 1024)
        for v in d["alternate"]["time_ms"]:
            require(type(v) in (int, float) and v >= 0)
        require(type(d["alternate"]["temperature_k"]) is list and 3 <= len(d["alternate"]["temperature_k"]) <= 1024)
        for v in d["alternate"]["temperature_k"]:
            require(type(v) in (int, float) and v > 0)
        require(type(d["alternate"]["constraint"]) is str and d["alternate"]["constraint"] in ('pressure', 'volume'))
    for curve in (d, d.get('half_step'), d.get('alternate')):
        if curve:
            t = curve['time_ms']
            _same(t, curve['temperature_k'])
            require(all((v > u for u, v in zip(t, t[1:]))))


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
    observation = ignition(inputs)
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
        "delay_ms": 'ms',
        "rate_k_ms": 'K/ms',
        "drift_ms": 'ms',
        "mechanism_gap_ms": 'ms',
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
