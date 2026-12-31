#!/usr/bin/env python3
"""Offline thermal-cycle-audit check. Portable kernel from MycEvo methods/thermal.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from math import fsum

SKILL = "thermal-cycle-audit"
TOOL = "thermo.cycle_audit"
VERSION = "1.0.0"
SCOPE = 'Signed heat into cycle and work out, kJ per kg. Optional closed component states in flow order with one reference from BYO CoolProp.'
LIMIT = 'Effective reservoir temperatures and omitted flows limit the balance.'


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


def cycle(d):
    heat, work = d["heat_kj_kg"], d["work_kj_kg"]
    entropy_flux = [q / t for q, t in zip(heat, d["reservoir_k"])]
    energy = fsum(heat) - work
    entropy = -fsum(entropy_flux)
    e_tol, s_tol = d["atol_kj_kg"], d["atol_kj_kg_k"]
    m = dict(energy_kj_kg=energy, entropy_kj_kg_k=entropy)
    q_in = fsum(q for q in heat if q > 0)
    if d["mode"] == "engine":
        if work < 0 or not q_in:
            return checks("mode_mismatch", **m)
        m["efficiency"] = work / q_in
    else:
        if work >= 0 or not q_in:
            return checks("mode_mismatch", **m)
        m["cop"] = q_in / -work
    energies, entropies = [energy], [entropy]
    if "components" in d:
        data = d["components"]
        h, s, flows = data["h_kj_kg"], data["s_kj_kg_k"], data["flow_ratio"]
        energies.append(fsum(data["work_kj_kg"]) - work)
        for i, ratio in enumerate(flows):
            j = (i + 1) % len(heat)
            e = heat[i] - data["work_kj_kg"][i] - ratio * (h[j] - h[i])
            g = ratio * (s[j] - s[i]) - entropy_flux[i]
            m[f"component_energy_{i}"], m[f"component_entropy_{i}"] = e, g
            energies.append(e)
            entropies.append(g)
    if max(map(abs, energies)) > e_tol:
        return checks("energy_nonclosure", **m)
    return checks("negative_entropy_generation" if min(entropies) < -s_tol else None, **m)


def validate_inputs(d):
    require(type(d) is dict)
    require(set("heat_kj_kg reservoir_k work_kj_kg mode atol_kj_kg atol_kj_kg_k".split()) <= d.keys())
    require(d.keys() <= set("heat_kj_kg reservoir_k work_kj_kg mode atol_kj_kg atol_kj_kg_k components".split()))
    require(type(d["heat_kj_kg"]) is list and 1 <= len(d["heat_kj_kg"]) <= 64)
    for item in d["heat_kj_kg"]:
        require(type(item) in (int, float))
    require(type(d["reservoir_k"]) is list and 1 <= len(d["reservoir_k"]) <= 64)
    for item in d["reservoir_k"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["work_kj_kg"]) in (int, float))
    require(type(d["mode"]) is str and d["mode"] in ('engine', 'refrigerator'))
    require(type(d["atol_kj_kg"]) in (int, float) and d["atol_kj_kg"] >= 0)
    require(type(d["atol_kj_kg_k"]) in (int, float) and d["atol_kj_kg_k"] >= 0)
    if "components" in d:
        require(type(d["components"]) is dict)
        require(d["components"].keys() == set("h_kj_kg s_kj_kg_k flow_ratio work_kj_kg".split()))
        require(type(d["components"]["h_kj_kg"]) is list and 1 <= len(d["components"]["h_kj_kg"]) <= 64)
        for v in d["components"]["h_kj_kg"]:
            require(type(v) in (int, float))
        require(type(d["components"]["s_kj_kg_k"]) is list and 1 <= len(d["components"]["s_kj_kg_k"]) <= 64)
        for v in d["components"]["s_kj_kg_k"]:
            require(type(v) in (int, float))
        require(type(d["components"]["flow_ratio"]) is list and 1 <= len(d["components"]["flow_ratio"]) <= 64)
        for v in d["components"]["flow_ratio"]:
            require(type(v) in (int, float) and v > 0)
        require(type(d["components"]["work_kj_kg"]) is list and 1 <= len(d["components"]["work_kj_kg"]) <= 64)
        for v in d["components"]["work_kj_kg"]:
            require(type(v) in (int, float))
    _same(d['heat_kj_kg'], d['reservoir_k'], *d.get('components', {}).values())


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
    observation = cycle(inputs)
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
        "energy_kj_kg": 'kJ/kg',
        "entropy_kj_kg_k": 'kJ/(kg K)',
        "component_energy": 'kJ/kg',
        "component_entropy": 'kJ/(kg K)',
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
