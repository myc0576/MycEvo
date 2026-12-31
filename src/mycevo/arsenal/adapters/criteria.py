"""Deterministic host oracles. Raw measurements never supply verdicts or text."""

from __future__ import annotations

import math

from jsonschema import Draft202012Validator

from ..contracts import canonical
from .runner import require

YES, NO = "consistent_on_tests", "contradicted"
NEGATIVE_CODES = {
    "deepinv": "adjoint_mismatch",
    "mitsuba": "transmission_mismatch",
    "coolprop": "negative_entropy_generation",
    "cantera": "flame_temperature_mismatch",
    "jacobian": "rank_mismatch",
}


def _deepinv(d, m):
    def dot(a, b):
        return math.fsum(x * y for x, y in zip(a, b))

    def mv(a, x):
        return [dot(row, x) for row in a]

    a, adj, x, y = (d[k] for k in ("a", "adjoint", "x", "y"))
    step = 1 / max(1., math.fsum(dot(row, row) for row in a))
    z = [0., 0.]
    for _ in range(8):
        residual = [b - v for b, v in zip(y, mv(a, z))]
        z = [max(0., v + step * g) for v, g in zip(z, mv(adj, residual))]
    reference = dict(lhs=dot(mv(a, x), y), rhs=dot(x, mv(adj, y)), initial=math.hypot(*y),
                     final=math.dist(y, mv(a, z)), minimum=min(z))
    gap = max(abs(m[k] - v) / max(1., abs(v)) for k, v in reference.items())
    error = abs(m["lhs"] - m["rhs"])
    return dict(dot_error=error, reference_error=gap), {
        "adjoint_mismatch": error > d["atol"],
        "residual_not_decreased": m["final"] >= m["initial"] or m["minimum"] < 0,
        "reference_mismatch": gap > 1e-10,
    }


def _mitsuba(d, m):
    require(type(m["escaped"]) is int and 0 <= m["escaped"] <= 32768)
    t = m["escaped"] / 32768
    analytic = math.exp(-d["tau"])
    mc_error = abs(t - analytic)
    claim_error = abs(d["claimed_transmission"] - analytic)
    return dict(transmission=t, analytic=analytic, mc_error=mc_error, claim_error=claim_error), {
        "transmission_mismatch": claim_error > d["atol"],
        "sampling_mismatch": mc_error > d["atol"],
    }


def _coolprop(d, m):
    heat = d["heat_j_kg"]
    energy = math.fsum(heat) - d["work_j_kg"]
    entropy = -math.fsum(q / t for q, t in zip(heat, d["reservoir_k"]))
    temp = abs(d["temperature_k"] - m["recovered_k"])
    state = abs(m["s_j_kg_k"] - m["recovered_s"])
    claim = abs(d.get("claimed_h_j_kg", m["h_j_kg"]) - m["h_j_kg"])
    return dict(energy_j_kg=energy, entropy_j_kg_k=entropy, delta_k=temp, delta_s=state, delta_h=claim), {
        "state_mismatch": temp > 1e-5 or state > 1e-4 or claim > .1,
        "energy_nonclosure": abs(energy) > 1e-6,
        "negative_entropy_generation": entropy < -1e-9,
    }


def _cantera(d, m):
    imbalance = False
    for phase in ("initial", "final"):
        fractions = [m[phase + "_" + e] for e in "HONC"]
        imbalance |= min(fractions) < 0 or abs(sum(fractions) - 1) > 1e-7
    delta = max(abs(m["initial_" + e] - m["final_" + e]) for e in "HONC")
    h = abs(m["initial_h"] - m["final_h"])
    t = abs(m["equilibrium_k"] - d["claimed_k"])
    return dict(element_error=delta, enthalpy_error=h, temperature_error=t), {
        "element_imbalance": imbalance or delta > 1e-8,
        "enthalpy_nonclosure": h > .1,
        "flame_temperature_mismatch": t > d["atol_k"],
    }


def _jacobian(d, m):
    (a, b), (c, e) = d["matrix"]
    det = a * e - b * c
    trace = a*a + b*b + c*c + e*e
    rank = 2 if det else int(trace != 0)
    high = math.sqrt((trace + math.sqrt(trace**2 - 4 * det**2)) / 2)
    low = abs(det) / high if high else 0.
    hi, lo = d["claimed_singular_values"]
    error = max(abs(m["high"] - high), abs(m["low"] - low))
    require(type(m["rank"]) is int and 0 <= m["rank"] <= 2)
    return dict(reference_rank=rank, reference_high=high, reference_low=low, svd_error=error), {
        "rank_mismatch": m["rank"] != rank or d["claimed_rank"] != m["rank"],
        "gram_mismatch": m["gram_trace"] != trace,
        "singular_value_mismatch": max(error, abs(hi - m["high"]), abs(lo - m["low"])) > 1e-8,
    }


_ORACLES = dict(deepinv=_deepinv, mitsuba=_mitsuba, coolprop=_coolprop,
                cantera=_cantera, jacobian=_jacobian)


def reconstruct(tool, inputs, raw):
    engine = tool["environment_id"]
    schema = tool["output_schema"]
    require(type(raw) is dict and set(raw) == {"actual", "positive", "negative"})
    canonical(raw)
    validator = Draft202012Validator(schema["$defs"]["raw"])

    def assess(case, m):
        require(validator.is_valid(m))
        derived, errors = _ORACLES[engine](case, m)
        failures = [name for name, failed in errors.items() if failed]
        code = failures[0] if failures else "ok"
        return NO if failures else YES, dict(m, **derived, code=code, violations=len(failures))

    controls = {}
    for name, case in tool["controls"].items():
        observed, metrics = assess(case["inputs"], raw[name])
        expected_code = NEGATIVE_CODES[engine] if name == "negative" else "ok"
        if (observed != case["expected_finding"] or metrics["code"] != expected_code
                or metrics["violations"] != int(name == "negative")):
            raise ValueError("control_failed")
        controls[name] = dict(expected_finding=case["expected_finding"],
                              observed_finding=observed, code=metrics["code"])
        if canonical(inputs) == canonical(case["inputs"]):
            require(canonical(raw["actual"]) == canonical(raw[name]))

    finding, metrics = assess(inputs, raw["actual"])
    result = dict(finding=finding, summary=f"{tool['title']} ({metrics['code']})",
                  metrics=metrics, controls=controls, measurements=raw, unknowns=[],
                  criterion=dict(metric="violations", operator="le", threshold=0, unit="count"),
                  witness=None if finding == YES else dict(code=metrics["code"], metric_value=metrics["violations"]))
    require(Draft202012Validator(schema).is_valid(result))
    canonical(result)
    return result


def matches(original, replayed, original_binding, current_binding):
    if original_binding != current_binding:
        return False
    if any(original[k] != replayed[k] for k in ("finding", "controls", "witness", "criterion")):
        return False
    for name, values in original["measurements"].items():
        for key, value in values.items():
            current = replayed["measurements"][name][key]
            if not math.isclose(value, current, rel_tol=1e-10, abs_tol=1e-9):
                return False
    return True
