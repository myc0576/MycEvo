"""Signed reaction tables and interval-based ignition observations."""

from math import fsum

from .common import checks, indexed, residual
from .linalg import dot, mv


def balance(d):
    nu = d["nu"]
    atoms = mv(d["elements"], nu)
    delta_h = dot(nu, d["hf_j_mol"])
    cp = fsum(a * c for a, c in zip(nu, d["cp_j_mol_k"]) if a > 0)
    return residual("max_element_mol", max(map(abs, atoms)), d["atol_mol"], "mol",
                    "element_imbalance", mass_g=dot(atoms, d["atomic_mass_g_mol"]),
                    delta_h_j=delta_h, product_cp_j_k=cp, outlet_k=d["initial_k"] - delta_h / cp,
                    **indexed("element_mol", atoms))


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
