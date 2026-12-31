"""Steady power, thermodynamic cycle, wall and battery balances."""

from fractions import Fraction
from math import fsum

from .common import checks, indexed, residual
from .linalg import dot


def power(d):
    value = abs(Fraction(d["in_w"]) - Fraction(d["out_w"]) - Fraction(d["loss_w"]))
    return residual("residual_w", value, d["atol_w"], "W", "power_nonclosure")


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


def wall(d):
    centers = d["centers_k"]
    dx = d["length_m"] / len(centers)
    conductance = d["k_w_m_k"] / dx
    faces = [2 * conductance * (d["left_k"] - centers[0])]
    faces.extend(conductance * (a - b) for a, b in zip(centers, centers[1:]))
    faces.append(2 * conductance * (centers[-1] - d["right_k"]))
    sources = [q * dx for q in d["source_w_m3"]]
    local = [b - a - q for a, b, q in zip(faces, faces[1:], sources)]
    total = faces[-1] - faces[0] - fsum(sources)
    return residual("max_residual_w_m2", max(map(abs, [total, *local])), d["atol_w_m2"],
                    "W/m2", "flux_nonclosure", global_w_m2=total,
                    **indexed("face_w_m2", faces), **indexed("local_w_m2", local))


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
