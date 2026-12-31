#!/usr/bin/env python3
"""Offline combustion-balance-audit check. Portable kernel from MycEvo methods/combustion.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from math import fsum

SKILL = "combustion-balance-audit"
TOOL = "combustion.balance_audit"
VERSION = "1.0.0"
SCOPE = 'Rows are elements, columns are species. Positive nu denotes products. Optional BYO Cantera.'
LIMIT = 'Constant heat capacities and fixed products exclude dissociation and equilibrium changes.'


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


def indexed(name, values):
    return {f"{name}_{i}": value for i, value in enumerate(values)}


def dot(x, y):
    return fsum(a * b for a, b in zip(x, y, strict=True))


def mv(a, x):
    return [dot(row, x) for row in a]


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def balance(d):
    nu = d["nu"]
    atoms = mv(d["elements"], nu)
    delta_h = dot(nu, d["hf_j_mol"])
    cp = fsum(a * c for a, c in zip(nu, d["cp_j_mol_k"]) if a > 0)
    return residual("max_element_mol", max(map(abs, atoms)), d["atol_mol"], "mol",
                    "element_imbalance", mass_g=dot(atoms, d["atomic_mass_g_mol"]),
                    delta_h_j=delta_h, product_cp_j_k=cp, outlet_k=d["initial_k"] - delta_h / cp,
                    **indexed("element_mol", atoms))


def validate_inputs(d):
    require(type(d) is dict)
    require(d.keys() == set("elements atomic_mass_g_mol nu hf_j_mol cp_j_mol_k initial_k atol_mol".split()))
    require(type(d["elements"]) is list and 1 <= len(d["elements"]) <= 64)
    for item in d["elements"]:
        require(type(item) is list and 1 <= len(item) <= 64)
        for v in item:
            require(type(v) in (int, float) and v >= 0)
    require(type(d["atomic_mass_g_mol"]) is list and 1 <= len(d["atomic_mass_g_mol"]) <= 64)
    for item in d["atomic_mass_g_mol"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["nu"]) is list and 1 <= len(d["nu"]) <= 64)
    for item in d["nu"]:
        require(type(item) in (int, float))
    require(type(d["hf_j_mol"]) is list and 1 <= len(d["hf_j_mol"]) <= 64)
    for item in d["hf_j_mol"]:
        require(type(item) in (int, float))
    require(type(d["cp_j_mol_k"]) is list and 1 <= len(d["cp_j_mol_k"]) <= 64)
    for item in d["cp_j_mol_k"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["initial_k"]) in (int, float) and d["initial_k"] > 0)
    require(type(d["atol_mol"]) in (int, float) and d["atol_mol"] >= 0)
    _same(d['nu'], d['hf_j_mol'], d['cp_j_mol_k'], *d['elements'])
    _same(d['elements'], d['atomic_mass_g_mol'])
    require(min(d['nu']) < 0 < max(d['nu']))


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
    observation = balance(inputs)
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
        "element_mol": 'mol',
        "mass_g": 'g',
        "max_element_mol": 'mol',
        "delta_h_j": 'J',
        "product_cp_j_k": 'J/K',
        "outlet_k": 'K',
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
