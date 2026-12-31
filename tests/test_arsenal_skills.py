"""Exercise a copied package with no site packages, repo imports or service."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys

import pytest


ROOT = Path(__file__).resolve().parents[1]
# Numerical oracles are deliberately separate from all submitted inputs.
CASES = {
    "combustion-balance-audit": (
        "combustion.balance_audit", "element_imbalance",
        {"mass_g": 0, "delta_h_j": -100000, "product_cp_j_k": 100, "outlet_k": 1300}),
    "ignition-mechanism-check": (
        "combustion.ignition_check", "peak_censored",
        {"delay_ms": 1.5, "peak_interval": 1, "rate_k_ms": 10}),
    "thermal-cycle-audit": (
        "thermo.cycle_audit", "negative_entropy_generation",
        {"entropy_kj_kg_k": 0, "efficiency": 0.5}),
    "heat-flux-closure": (
        "thermo.heat_flux_closure", "flux_nonclosure",
        {"face_w_m2_0": 100, "face_w_m2_2": 100, "global_w_m2": 0}),
    "cfd-grid-convergence": (
        "fluids.grid_convergence", "oscillatory_sequence",
        {"p": 2, "extrapolated": 100, "gci": 0.012376237623762377}),
    "spray-spectrum-audit": (
        "fluids.spray_spectrum", "moment_mismatch",
        {"d32": 18, "d32_m": 0.000018}),
    "flow-modal-audit": (
        "fluids.modal_audit", "snapshot_mismatch",
        {"energy_fraction_0": 0.5, "energy_fraction_1": 0.5, "eigen_imag_0": 1, "eigen_imag_1": -1}),
    "tomography-adjoint-audit": (
        "inverse.tomography_adjoint", "adjoint_mismatch",
        {"rank": 3, "distance": 2, "projection_gap": 0, "plus_0": 1.5, "minus_0": 0.5}),
    "sparse-view-inversion": (
        "inverse.sparse_inversion", "model_incompatible",
        {"min_residual": 0, "holdout_error_0": 1}),
    "cad-mesh-quality": (
        "mechanics.cad_mesh_quality", "inverted_element",
        {"volume": 0.16666666666666666, "edge_ratio": 1.4142135623730951, "det_j": 1}),
    "fem-rigid-mode-audit": (
        "mechanics.fem_rigid_mode", "unconstrained_mode",
        {"eigenvalue_0": 0, "eigenvalue_1": 2, "reaction_n_0": -1, "displacement_m_1": 1}),
    "battery-electrothermal-audit": (
        "energy.battery_electrothermal", "charge_nonclosure",
        {"generated_j": 72, "predicted_delta_k": 0.72, "predicted_delta_soc": -0.1}),
    "uq-sensitivity-audit": (
        "uq.sensitivity_audit", "dimension_mismatch",
        {"first_0": 0.2, "first_1": 0.8, "total_1": 0.8, "mu_star_0": 1, "sigma_1": 0}),
    "solver-pareto-replay": (
        "verification.solver_pareto", "evidence_digest_mismatch",
        {"front": "A,B", "dominance_pairs": "A>C,B>C"}),
}


def run(folder, *args, expected=0, isolated=True):
    command = [sys.executable, "-IS" if isolated else "-S",
               str(folder / "scripts/check.py"), *args, "--json"]
    result = subprocess.run(command, cwd=folder.parent, capture_output=True, text=True,
                            env={**os.environ, "PYTHONPATH": str(folder.parent)}, timeout=15)
    assert result.returncode == expected, (result.stdout, result.stderr)
    return json.loads(result.stdout)


@pytest.mark.parametrize("name", CASES)
@pytest.mark.parametrize("case", ["good", "bad"])
def test_offline_cli(tmp_path, name, case):
    skill = shutil.copytree(ROOT / "skills" / name, tmp_path / name)
    tool, code, metrics = CASES[name]
    bad = case == "bad"
    report = run(skill, "--demo", case, expected=3 if bad else 0)
    assert report["skill_id"] == name and report["tool_id"] == tool
    assert report["backend"] == "standalone" and report["claim_id"].startswith("sha256:")
    assert report["status"] == "executed_unverified" and report["review"] == "pending_review"
    assert report["finding"] == ("contradicted" if bad else "consistent_on_tests")
    assert report["Evidence"] and all(m["source_ref"].startswith("sha256:") and m["unit"]
                                      for m in report["Evidence"])
    assert report["Unknowns"][0]["item"]
    condition, = report["Falsification"]
    assert condition["observed"] is bad
    assert condition["code"] == (code if bad else "ok")
    assert (condition["value"] > condition["threshold"]) is bad
    if not bad:
        measured = {e["metric"]: e["value"] for e in report["Evidence"]}
        for metric, expected in metrics.items():
            if isinstance(expected, str):
                assert measured[metric] == expected
            else:
                assert measured[metric] == pytest.approx(expected, abs=1e-10, rel=1e-8)


def change(name, d):
    if name == "combustion-balance-audit":
        d["nu"] = [v * 2 for v in d["nu"]]
        return "outlet_k", 1300
    if name == "ignition-mechanism-check":
        d["time_ms"] = [2*t for t in d["time_ms"]]
        return "delay_ms", 3
    if name == "thermal-cycle-audit":
        d.update(heat_kj_kg=[200, -100], work_kj_kg=100)
        return "efficiency", 0.5
    if name == "heat-flux-closure":
        d.update(left_k=410, right_k=310, centers_k=[385, 335])
        return "face_w_m2_1", 100
    if name == "cfd-grid-convergence":
        d["f"] = [2*x for x in d["f"]]
        return "gci", 1.25/101
    if name == "spray-spectrum-audit":
        d.update(weights=[1, 8], basis="volume", diameter_unit="mm",
                 diameters=[0.01, 0.02], reported_d32=0.018)
        return "d32_m", 18e-6
    if name == "flow-modal-audit":
        d.update(area_weights=[2, 2])
        return "energy_fraction_0", 0.5
    if name == "tomography-adjoint-audit":
        d.update(domain_weights=[3]*4, range_weights=[3]*4)
        return "rank", 3
    if name == "sparse-view-inversion":
        d["b"] = [4]*4
        return "solution_norm_0", 4
    if name == "cad-mesh-quality":
        d["length_unit"] = "mm"
        d["points"] = [[1000*x for x in p] for p in d["points"]]
        return "volume_m3", 1/6
    if name == "fem-rigid-mode-audit":
        d["load_n"] = [0, 2]
        return "reaction_n_0", -2
    if name == "battery-electrothermal-audit":
        d.update(duration_s=[180, 180], current_a=[2, 2], cooling_w=[0, 0])
        return "generated_j", 72
    if name == "uq-sensitivity-audit":
        d["terms"][0].update(scale=0.001, values=[0, 0, 1000, 1000])
        return "first_0", 0.2
    assert name == "solver-pareto-replay"
    d["runs"].reverse()
    return "run_count", 3


@pytest.mark.parametrize("name", CASES)
def test_metamorphic_inputs_and_refusals(tmp_path, name):
    skill = shutil.copytree(ROOT / "skills" / name, tmp_path / name)
    d = json.loads((skill / "assets/good.json").read_text())
    metric, expected = change(name, d)
    path = tmp_path / "changed.json"
    path.write_text(json.dumps(d))
    report = run(skill, "--input", path)
    assert {m["metric"]: m["value"] for m in report["Evidence"]}[metric] == pytest.approx(expected)
    d["unknown_unit"] = "unregistered"
    path.write_text(json.dumps(d))
    assert run(skill, "--input", path, expected=2)["code"] == "invalid_input"
    blocked = run(skill, "--demo", "good", "--engine", "external", expected=4)
    assert blocked["finding"] == "not_evaluated"


@pytest.mark.parametrize("name,patch,code", [
    ("tomography-adjoint-audit", {"claim": "unique"}, "nonunique_witness"),
    ("battery-electrothermal-audit", {"total_heat_w": [0]}, "thermal_nonclosure"),
    ("solver-pareto-replay", {"winner": "A"}, "dominance_counterexample"),
    ("cfd-grid-convergence", {"mass": {"inward_kg_s": [5], "source_kg_s": 0,
                                      "storage_kg_s": 0, "atol_kg_s": 0.01}}, "mass_nonclosure"),
])
def test_additional_claims(tmp_path, name, patch, code):
    skill = shutil.copytree(ROOT / "skills" / name, tmp_path / name)
    inputs = json.loads((skill / "assets/good.json").read_text())
    path = tmp_path / "claim.json"
    path.write_text(json.dumps({**inputs, **patch}))
    assert run(skill, "--input", path, expected=3)["Falsification"][0]["code"] == code


@pytest.mark.parametrize("error,exit_code", [("failed", 5), ("invalid_input", 2)])
def test_failed_service_cannot_fall_back(tmp_path, error, exit_code):
    skill = shutil.copytree(ROOT / "skills/cfd-grid-convergence", tmp_path / "skill")
    module = tmp_path / "mycevo/arsenal/service.py"
    module.parent.mkdir(parents=True)
    module.write_text(f"def invoke(*args, **kwargs):\n    return dict(ok=False, code={error!r})\n")
    result = run(skill, "--demo", "good", expected=exit_code, isolated=False)
    assert result["finding"] == "not_evaluated"


@pytest.mark.parametrize("raw", [
    '{"r":2,"r":3,"f":[1,2,3]}', '{"r":NaN,"f":[1,2,3]}', '{"r":2,"f":[1,Infinity,3]}',
    '{"r":2,"f":[false,2,3]}', '{"r":2,"f":[1,2]}', '{"r":2}', '[]', '{',
])
def test_invalid_json_and_dimensions(tmp_path, raw):
    skill = shutil.copytree(ROOT / "skills/cfd-grid-convergence", tmp_path / "skill")
    path = tmp_path / "input.json"
    path.write_text(raw)
    assert run(skill, "--input", path, expected=2)["code"] == "invalid_input"


def test_usage_and_degenerate_inputs(tmp_path):
    skill = shutil.copytree(ROOT / "skills/cfd-grid-convergence", tmp_path / "skill")
    assert run(skill, "--demo", "unknown", expected=2)["code"] == "invalid_input"
    path = tmp_path / "degenerate.json"
    path.write_text('{"r":2,"f":[1,1,1]}')
    result = run(skill, "--input", path, expected=2)
    assert result["finding"] == "inconclusive"
    assert result["Falsification"][0]["observed"] is False


def test_noise_bound_includes_equality(tmp_path):
    skill = shutil.copytree(ROOT / "skills/sparse-view-inversion", tmp_path / "skill")
    path = tmp_path / "boundary.json"
    for case, delta in [("good", 0), ("bad", 0.5)]:
        data = json.loads((skill / "assets" / (case + ".json")).read_text())
        path.write_text(json.dumps({**data, "delta": delta}))
        result = run(skill, "--input", path)
        assert result["Falsification"][0]["value"] == delta


def test_reported_sensitivity_cannot_override_observations(tmp_path):
    skill = shutil.copytree(ROOT / "skills/uq-sensitivity-audit", tmp_path / "skill")
    data = json.loads((skill / "assets/good.json").read_text())
    path = tmp_path / "wrong-order.json"
    data["expected_first"].reverse()
    path.write_text(json.dumps(data))
    result = run(skill, "--input", path, expected=3)
    assert result["Falsification"][0]["code"] == "sensitivity_order_mismatch"
