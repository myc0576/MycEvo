#!/usr/bin/env python3
"""Offline spray-spectrum-audit check. Portable kernel from MycEvo methods/fluids.py."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from dataclasses import dataclass
from fractions import Fraction
from math import sqrt

SKILL = "spray-spectrum-audit"
TOOL = "fluids.spray_spectrum"
VERSION = "1.0.0"
SCOPE = 'Reported D32 and tolerance use diameter_unit. Optional SI phase scales and BYO POT.'
LIMIT = 'Truncation, depth of field and missing small droplets bias the moments.'


@dataclass(frozen=True)
class Observation:
    metric: str
    threshold: float | Fraction
    unit: str
    metrics: dict
    inconclusive: bool = False
    exact_value: Fraction | None = None

    @property
    def within_bound(self):
        if self.exact_value is not None:
            return self.exact_value <= Fraction(self.threshold)
        return self.value <= self.threshold

    @property
    def value(self):
        return self.metrics[self.metric]


def json_number(value):
    """Round only for display. Integral values retain every digit."""
    if isinstance(value, Fraction):
        return value.numerator if value.denominator == 1 else float(value)
    return value


def residual(name, value, threshold, unit, code, *, inconclusive=False, **metrics):
    exact = value if isinstance(value, Fraction) else None
    failed = exact > Fraction(threshold) if exact is not None else value > threshold
    return Observation(name, threshold, unit,
                       {name: json_number(value), "code": code if inconclusive or failed else "ok", **metrics},
                       inconclusive, exact)


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def spray_d32(d):
    # The public units are decimal powers of ten. Use the round-trip JSON
    # spelling so a change of SI prefix cannot introduce a binary scale error.
    second = third = Fraction(0)
    for diameter, weight in zip(d["diameters"], d["weights"], strict=True):
        x, n = Fraction(str(diameter)), Fraction(str(weight))
        if d["basis"] == "volume":
            n /= x**3
        second += n * x**2
        third += n * x**3
    return third / second


def spray(d):
    d32 = spray_d32(d)
    unit = d["diameter_unit"]
    metres = d32 / {"um": 1000000, "mm": 1000, "m": 1}[unit]
    m = dict(d32=json_number(d32), d32_m=json_number(metres))
    if "phase" in d:
        phase = d["phase"]
        rho, mu = phase["rho_l"], phase["mu_l"]
        sigma, length = phase["sigma_n_m"], phase["length_m"]
        m.update(we_g=phase["rho_g"] * phase["relative_m_s"]**2 * length / sigma,
                 oh_l=mu / sqrt(rho * sigma * length),
                 re_l=rho * phase["liquid_m_s"] * length / mu)
    return residual("moment_error", abs(d32 - Fraction(str(d["reported_d32"]))), Fraction(str(d["atol"])), unit,
                    "moment_mismatch", **m)


def validate_inputs(d):
    require(type(d) is dict)
    require(set("diameters weights basis diameter_unit reported_d32 atol".split()) <= d.keys())
    require(d.keys() <= set("diameters weights basis diameter_unit reported_d32 atol phase".split()))
    require(type(d["diameters"]) is list and 1 <= len(d["diameters"]) <= 64)
    for item in d["diameters"]:
        require(type(item) in (int, float) and item > 0)
    require(type(d["weights"]) is list and 1 <= len(d["weights"]) <= 64)
    for item in d["weights"]:
        require(type(item) in (int, float) and item >= 0)
    require(type(d["basis"]) is str and d["basis"] in ('number', 'volume'))
    require(type(d["diameter_unit"]) is str and d["diameter_unit"] in ('m', 'mm', 'um'))
    require(type(d["reported_d32"]) in (int, float) and d["reported_d32"] > 0)
    require(type(d["atol"]) in (int, float) and d["atol"] >= 0)
    if "phase" in d:
        require(type(d["phase"]) is dict)
        require(d["phase"].keys() == set("rho_g rho_l mu_l sigma_n_m relative_m_s liquid_m_s length_m".split()))
        require(type(d["phase"]["rho_g"]) in (int, float) and d["phase"]["rho_g"] > 0)
        require(type(d["phase"]["rho_l"]) in (int, float) and d["phase"]["rho_l"] > 0)
        require(type(d["phase"]["mu_l"]) in (int, float) and d["phase"]["mu_l"] > 0)
        require(type(d["phase"]["sigma_n_m"]) in (int, float) and d["phase"]["sigma_n_m"] > 0)
        require(type(d["phase"]["relative_m_s"]) in (int, float) and d["phase"]["relative_m_s"] >= 0)
        require(type(d["phase"]["liquid_m_s"]) in (int, float) and d["phase"]["liquid_m_s"] >= 0)
        require(type(d["phase"]["length_m"]) in (int, float) and d["phase"]["length_m"] > 0)
    _same(d['diameters'], d['weights'])
    require(any(d['weights']))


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
    observation = spray(inputs)
    metrics = observation.metrics
    if observation.inconclusive:
        finding = "inconclusive"
    elif not observation.within_bound:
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
        "d32": inputs["diameter_unit"],
        "d32_m": 'm',
        "moment_error": inputs["diameter_unit"],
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
                           "metric": observation.metric, "threshold": json_number(observation.threshold),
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
