"""Cross-field invariants which JSON Schema cannot express."""

from math import isclose
from typing import Any


def require(condition: bool) -> None:
    if not condition:
        raise ValueError("invalid_input")


def _same(*vectors):
    require(len({len(v) for v in vectors}) == 1)


def _matrix(matrix, rows, cols):
    require(len(matrix) == rows and all(len(row) == cols for row in matrix))


def check_dimensions(tool_id: str, d: dict[str, Any]) -> None:
    if tool_id.startswith("inverse."):
        m, n = len(d["a"]), len(d["a"][0])
        _matrix(d["a"], m, n)
        if "adjoint" in d:
            _matrix(d["adjoint"], n, m)
            _same(d["a"][0], d.get("x", d.get("domain_weights")))
            _same(d["a"], d.get("y", d.get("range_weights")))
        else:
            _same(d["a"], d["b"])
            if "holdout" in d:
                _same(d["a"][0], d["holdout"]["row"])
    elif tool_id == "combustion.balance_audit":
        _same(d["nu"], d["hf_j_mol"], d["cp_j_mol_k"], *d["elements"])
        _same(d["elements"], d["atomic_mass_g_mol"])
        require(min(d["nu"]) < 0 < max(d["nu"]))
    elif tool_id == "combustion.ignition_check":
        for curve in (d, d.get("half_step"), d.get("alternate")):
            if curve:
                t = curve["time_ms"]
                _same(t, curve["temperature_k"])
                require(all(v > u for u, v in zip(t, t[1:])))
    elif tool_id == "thermo.cycle_audit":
        _same(d["heat_kj_kg"], d["reservoir_k"], *d.get("components", {}).values())
    elif tool_id == "thermo.heat_flux_closure":
        _same(d["centers_k"], d["source_w_m3"])
    elif tool_id == "fluids.grid_convergence" and "courant" in d:
        c = d["courant"]
        _same(c["volumes_m3"], c["fluxes_m3_s"])
    elif tool_id == "fluids.spray_spectrum":
        _same(d["diameters"], d["weights"])
        require(any(d["weights"]))
    elif tool_id == "fluids.modal_audit":
        t = d["time_s"]
        _same(t, d["snapshots"], d["targets"], d["valid"])
        require(t[1] > t[0] and all(isclose(v - u, t[1] - t[0]) for u, v in zip(t, t[1:])))
    elif tool_id == "mechanics.cad_mesh_quality":
        for cell in d["cells"]:
            require(all(type(i) is int and i < len(d["points"]) for i in cell))
    elif tool_id == "mechanics.fem_rigid_mode":
        from .linalg import cholesky, transpose

        n = len(d["load_n"])
        _matrix(d["k"], n, n)
        require(d["k"] == transpose(d["k"]))
        _matrix(d["m"], n, n)
        cholesky(d["m"])  # Same symmetry and pivot checks as the mode solver.
        require(all(type(i) is int and i < n for i in d["fixed"]))
        _same(d["load_n"], *d.get("rigid_basis", []))
    elif tool_id == "energy.battery_electrothermal":
        _same(d["duration_s"], d["current_a"], d["cooling_w"], d.get("total_heat_w", d["current_a"]))
    elif tool_id == "uq.sensitivity_audit":
        _same(d["labels"], d["expected_first"])
        require(len(d["outputs"]) == 2 ** len(d["labels"]))
        for term in d.get("terms", []):
            _same(d["outputs"], term["values"])
    elif tool_id == "verification.solver_pareto":
        labels = {r["label"] for r in d["runs"]}
        require(len(labels) == len(d["runs"]) and set(d["claimed_front"]) <= labels)
        require("winner" not in d or d["winner"] in labels)
