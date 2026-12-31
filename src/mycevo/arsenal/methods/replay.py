"""Reconstruct criteria from input bounds and freshly calculated physical data.

Never pass submitted metrics into these functions. Replay shares the dense
matrix and domain calculations, but derives the decision separately from
the evaluation wrapper, including the polarity of compound tests.
"""

from fractions import Fraction
from math import fsum

from .common import J, Observation, json_number
from .fluids import spray_d32


def _compound_failure(key: str, d: J, m: J) -> bool:
    if key == "energy.battery_electrothermal":
        return (abs(m["charge_residual_c"]) > d["atol_c"] or
                abs(m["thermal_residual_j"]) > d["atol_j"])
    if key == "thermo.cycle_audit":
        if not any(k in m for k in ("efficiency", "cop")):
            return True
        energies = [m["energy_kj_kg"]]
        entropies = [m["entropy_kj_kg_k"]]
        if "components" in d:
            energies.append(fsum(d["components"]["work_kj_kg"]) - d["work_kj_kg"])
            energies.extend(v for k, v in m.items() if k.startswith("component_energy_"))
            entropies.extend(v for k, v in m.items() if k.startswith("component_entropy_"))
        return (any(abs(e) > d["atol_kj_kg"] for e in energies) or
                any(s < -d["atol_kj_kg_k"] for s in entropies))
    if key == "combustion.ignition_check":
        return "delay_ms" not in m
    if key == "fluids.grid_convergence":
        a, b, c = d["f"]
        return ((c - b) / (b - a) <= 1 or
                ("mass" in d and abs(m["mass_residual_kg_s"]) > d["mass"]["atol_kg_s"]))
    if key == "inverse.tomography_adjoint":
        return (m["dot_error"] > d["atol"] or
                (d["claim"] == "unique" and m.get("distance", 0) > 0 and
                 m["projection_gap"] <= d["atol"]))
    if key == "mechanics.cad_mesh_quality":
        cells = {tuple(sorted(cell)) for cell in d["cells"]}
        vertices = {tuple(sorted(tuple(d["points"][i]) for i in cell)) for cell in cells}
        return (len(cells) != len(d["cells"]) or len(vertices) != len(cells) or
                m["det_j"] <= 0 or m["code"] == "nonmanifold_face" or
                ("volume_check" in d and m["volume_error_m3"] > d["volume_check"]["atol_m3"]))
    if key == "mechanics.fem_rigid_mode":
        return (any(v > d["atol"] for k, v in m.items() if k.startswith("rigid_error_")) or
                ("constrained_min" in m and m["constrained_min"] <= d["atol"]))
    if key == "uq.sensitivity_audit":
        return "variance" not in m or any(abs(m[f"first_{i}"] - value) > d["atol"]
                                          for i, value in enumerate(d["expected_first"]))
    if key == "verification.solver_pareto":
        return ("front" not in m or sorted(d["claimed_front"]) != m["front"].split(",") or
                "counterexample" in m)
    raise ValueError("invalid_input")


def reconstruct(key: str, d: J, raw: Observation) -> Observation:
    m = raw.metrics.copy()
    if key == "energy.balance":
        metric, bound, unit = "residual_w", d["atol_w"], "W"
        value = abs(Fraction(d["in_w"]) - Fraction(d["out_w"]) - Fraction(d["loss_w"]))
    elif key == "mechanics.force_balance":
        metric, bound, unit = "residual_n", d["atol_n"], "N"
        value = abs(fsum(d["forces_n"]))
    elif key == "inverse.check_adjoint_dot_test":
        metric, bound, unit = "dot_error", d["atol"], "1"
        value = abs(m["lhs"] - m["rhs"])
    elif key == "combustion.balance_audit":
        metric, bound, unit = "max_element_mol", d["atol_mol"], "mol"
        value = max(abs(v) for k, v in m.items() if k.startswith("element_mol_"))
    elif key == "thermo.heat_flux_closure":
        metric, bound, unit = "max_residual_w_m2", d["atol_w_m2"], "W/m2"
        value = max(abs(v) for k, v in m.items() if k.startswith(("local_w_m2_", "global_w_m2")))
    elif key == "fluids.spray_spectrum":
        metric, bound, unit = "moment_error", Fraction(str(d["atol"])), d["diameter_unit"]
        value = abs(Fraction(str(d["reported_d32"])) - spray_d32(d))
    elif key == "fluids.modal_audit":
        metric, bound, unit = "max_error", d["atol"], "1"
        value = 0 if raw.inconclusive else max(m["orthogonality"], m["fit_error"], m["prediction_error"])
    elif key == "inverse.sparse_inversion":
        from math import hypot

        metric, bound, unit = "min_residual", d["delta"], "1"
        value = hypot(*(m[f"left_residual_{i}"] for i in range(len(d["b"]))))
    else:
        metric, bound, unit = "violations", 0, "1"
        value = int(not raw.inconclusive and _compound_failure(key, d, m))
    m[metric] = json_number(value)
    return Observation(metric, bound, unit, m, raw.inconclusive,
                       value if isinstance(value, Fraction) else None)
