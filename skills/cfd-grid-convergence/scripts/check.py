#!/usr/bin/env python3
"""Offline cfd-grid-convergence check. Portable kernel from MycEvo methods/fluids.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from math import fsum, log

SKILL = "cfd-grid-convergence"
TOOL = "fluids.grid_convergence"
VERSION = "1.0.0"
SCOPE = 'Fine to coarse. Optional volumetric face fluxes for Courant numbers and signed inlet mass flows from BYO OpenFOAM or openPASO.'
LIMIT = 'Near-zero reference values and iterative error can invalidate GCI. No universal Courant limit.'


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


def convergence(d):
    a, b, c = d["f"]
    fine, coarse = b - a, c - b
    if not fine or not coarse or not a or not b:
        return checks("degenerate_sequence", inconclusive=True)
    if (fine < 0) != (coarse < 0):
        return checks("oscillatory_sequence")
    ratio = coarse / fine
    if ratio <= 1:
        return checks("nonpositive_order")
    p = log(ratio) / log(d["r"])
    gci = 1.25 * abs(fine / a) / (ratio - 1)
    gci23 = 1.25 * abs(coarse / b) / (ratio - 1)
    m = dict(p=p, gci=gci, gci_percent=100 * gci, extrapolated=a - fine / (ratio - 1),
             asymptotic_ratio=gci23 / (ratio * gci))
    if "courant" in d:
        co = d["courant"]
        values = [co["dt_s"] * fsum(map(abs, row)) / (2 * volume)
                  for row, volume in zip(co["fluxes_m3_s"], co["volumes_m3"])]
        m.update(max_courant=max(values), cell=values.index(max(values)))
    if "mass" in d:
        mass = d["mass"]
        diff = fsum(mass["inward_kg_s"]) + mass["source_kg_s"] - mass["storage_kg_s"]
        m["mass_residual_kg_s"] = diff
        if abs(diff) > mass["atol_kg_s"]:
            return checks("mass_nonclosure", **m)
    return checks(**m)


def validate_inputs(d):
    require(type(d) is dict)
    require(set("r f".split()) <= d.keys())
    require(d.keys() <= set("r f mass courant".split()))
    require(type(d["r"]) in (int, float) and d["r"] > 1)
    require(type(d["f"]) is list and 3 <= len(d["f"]) <= 3)
    for item in d["f"]:
        require(type(item) in (int, float))
    if "mass" in d:
        require(type(d["mass"]) is dict)
        require(d["mass"].keys() == set("inward_kg_s source_kg_s storage_kg_s atol_kg_s".split()))
        require(type(d["mass"]["inward_kg_s"]) is list and 1 <= len(d["mass"]["inward_kg_s"]) <= 64)
        for v in d["mass"]["inward_kg_s"]:
            require(type(v) in (int, float))
        require(type(d["mass"]["source_kg_s"]) in (int, float))
        require(type(d["mass"]["storage_kg_s"]) in (int, float))
        require(type(d["mass"]["atol_kg_s"]) in (int, float) and d["mass"]["atol_kg_s"] >= 0)
    if "courant" in d:
        require(type(d["courant"]) is dict)
        require(d["courant"].keys() == set("dt_s volumes_m3 fluxes_m3_s".split()))
        require(type(d["courant"]["dt_s"]) in (int, float) and d["courant"]["dt_s"] > 0)
        require(type(d["courant"]["volumes_m3"]) is list and 1 <= len(d["courant"]["volumes_m3"]) <= 64)
        for v in d["courant"]["volumes_m3"]:
            require(type(v) in (int, float) and v > 0)
        require(type(d["courant"]["fluxes_m3_s"]) is list and 1 <= len(d["courant"]["fluxes_m3_s"]) <= 64)
        for v in d["courant"]["fluxes_m3_s"]:
            require(type(v) is list and 1 <= len(v) <= 64)
            for z in v:
                require(type(z) in (int, float))
    if "courant" in d:
        c = d['courant']
        _same(c['volumes_m3'], c['fluxes_m3_s'])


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
    observation = convergence(inputs)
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
        "gci_percent": '%',
        "extrapolated": 'same as f',
        "mass_residual_kg_s": 'kg/s',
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
