"""Independent analytic oracles and metamorphic checks for all offline methods."""

import json
import math
import os
import subprocess
import sys
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

import pytest
from jsonschema import Draft202012Validator

from mycevo.arsenal import builtins, catalog


POWER = "energy.balance"
FORCE = "mechanics.force_balance"
DOT = "inverse.check_adjoint_dot_test"
REACTION = "combustion.balance_audit"
IGNITION = "combustion.ignition_check"
CYCLE = "thermo.cycle_audit"
WALL = "thermo.heat_flux_closure"
GRID = "fluids.grid_convergence"
SPRAY = "fluids.spray_spectrum"
MODES = "fluids.modal_audit"
TOMO = "inverse.tomography_adjoint"
SPARSE = "inverse.sparse_inversion"
CAD = "mechanics.cad_mesh_quality"
FEM = "mechanics.fem_rigid_mode"
BATTERY = "energy.battery_electrothermal"
UQ = "uq.sensitivity_audit"
SOLVER = "verification.solver_pareto"
YES, NO = "consistent_on_tests", "contradicted"

# Each pair includes an analytic positive metric and an independent failure reason.
ORACLES = {
    POWER: ({"residual_w": 0}, "power_nonclosure", {"residual_w": 10}),
    FORCE: ({"residual_n": 0}, "force_nonclosure", {"residual_n": 10}),
    DOT: ({"lhs": 21, "rhs": 21}, "adjoint_mismatch", {"rhs": 24, "dot_error": 3}),
    REACTION: ({"outlet_k": 1300, "mass_g": 0}, "element_imbalance", {"element_mol_1": -2, "element_mol_2": -1}),
    IGNITION: ({"delay_ms": 1.5, "peak_interval": 1}, "peak_censored", {"violations": 1}),
    CYCLE: ({"efficiency": .5}, "negative_entropy_generation", {"entropy_kj_kg_k": -1 / 30, "energy_kj_kg": 0}),
    WALL: ({"face_w_m2_0": 100, "face_w_m2_2": 100}, "flux_nonclosure", {"global_w_m2": -600}),
    GRID: ({"p": 2, "gci": 1.25 / 101, "extrapolated": 100}, "oscillatory_sequence", {"violations": 1}),
    SPRAY: ({"d32": 18, "d32_m": .000018}, "moment_mismatch", {"moment_error": 3}),
    MODES: ({"energy_fraction_0": .5, "energy_fraction_1": .5, "eigen_imag_0": 1,
             "eigen_imag_1": -1}, "snapshot_mismatch", {"prediction_error": math.sqrt(2)}),
    TOMO: ({"rank": 3, "distance": 2, "projection_gap": 0}, "adjoint_mismatch", {"violations": 1}),
    SPARSE: ({"min_residual": 0, "solution_norm_0": 2, "residual_3": .8}, "model_incompatible", {"min_residual": .5}),
    CAD: ({"det_j": 1, "volume": 1 / 6, "edge_ratio": math.sqrt(2)}, "inverted_element", {"det_j": -1}),
    FEM: ({"eigenvalue_0": 0, "eigenvalue_1": 2, "displacement_m_1": 1, "reaction_n_0": -1},
          "unconstrained_mode", {"constrained_min": 0}),
    BATTERY: ({"generated_j": 72, "predicted_delta_k": .72, "predicted_delta_soc": -.1},
              "charge_nonclosure", {"charge_residual_c": 1440}),
    UQ: ({"first_0": .2, "total_1": .8, "mu_star_0": 1, "mu_star_1": 2, "sigma_1": 0},
         "sensitivity_order_mismatch", {"max_error": .6}),
    SOLVER: ({"front": "A,B", "dominance_pairs": "A>C,B>C"}, "evidence_digest_mismatch", {"violations": 1}),
}


def sample(key, polarity="positive"):
    return catalog.describe(key)["controls"][polarity]["inputs"]


def run(key, *, polarity="positive", **changes):
    data = dict(sample(key, polarity), **changes)
    result = builtins.evaluate(key, data)
    assert builtins.recompute(key, data, result)["ok"]
    return result


@pytest.mark.parametrize("key", ORACLES)
@pytest.mark.parametrize("polarity", ["positive", "negative"])
def test_schema_controls_analytic_oracles_and_frozen_replay(key, polarity, monkeypatch):
    inputs = sample(key, polarity)
    frozen = deepcopy(inputs)
    result = builtins.evaluate(key, inputs)
    assert inputs == frozen
    assert result == builtins.evaluate(key, inputs)
    spec = catalog.describe(key)
    Draft202012Validator(spec["output_schema"]).validate(result)
    good, code, bad = ORACLES[key]
    positive = polarity == "positive"
    assert result["finding"] == (YES if positive else NO)
    assert result["metrics"]["code"] == ("ok" if positive else code)
    for metric, expected in (good if positive else bad).items():
        actual = result["metrics"][metric]
        if isinstance(expected, str):
            assert actual == expected
        else:
            assert actual == pytest.approx(expected, rel=1e-8, abs=1e-10)
    value = result["metrics"][result["criterion"]["metric"]]
    assert result["witness"] == (None if positive else dict(inputs=inputs, metric_value=value))
    for name, expected in (("positive", YES), ("negative", NO)):
        control = result["controls"][name]
        assert control["observed_finding"] == control["expected_finding"] == expected
    monkeypatch.setattr(builtins, "evaluate", lambda *_: pytest.fail("recursive evaluation"))
    monkeypatch.setattr(builtins, "_eval_once", lambda *_: pytest.fail("trusted evaluator"))
    replay = builtins.recompute(key, frozen, json.loads(json.dumps(result, allow_nan=False)))
    assert replay == dict(ok=True, finding=result["finding"], metric_value=value, controls_ok=True)


@pytest.mark.parametrize("key", ORACLES)
def test_every_report_field_and_controls_are_checked(key, monkeypatch):
    inputs = sample(key, "negative")
    result = builtins.evaluate(key, inputs)
    metric = result["criterion"]["metric"]
    for field, replacement in [
        ("finding", YES), ("summary", "changed"), ("unknowns", []),
        ("criterion", dict(result["criterion"], threshold=1000)),
        ("metrics", {**result["metrics"], metric: False}),
        ("witness", dict(result["witness"], inputs=sample(key))),
        ("witness", dict(result["witness"], metric_value=0)),
        ("controls", {}), ("extra", "injected"),
    ]:
        replay = builtins.recompute(key, inputs, {**result, field: replacement})
        assert not replay["ok"] and replay["finding"] == NO
        assert replay["controls_ok"] == (field != "controls")
    for name in ("positive", "negative"):
        changed = deepcopy(result)
        changed["controls"][name]["metric_value"] += 1
        assert not builtins.recompute(key, inputs, changed)["controls_ok"]
    spec = catalog.describe(key)
    pos, neg = spec["controls"].values()
    pos["inputs"], neg["inputs"] = neg["inputs"], pos["inputs"]
    monkeypatch.setattr(catalog, "describe", lambda _: spec)
    replay = builtins.recompute(key, inputs, result)
    assert not replay["ok"] and not replay["controls_ok"]


@pytest.mark.parametrize("key,change", [
    (POWER, dict(out_w=89.5)), (FORCE, dict(forces_n=[1, -1.25], atol_n=.25)),
    (DOT, dict(adjoint=[[1, 2], [3, 4]], atol=3)), (REACTION, dict(nu=[-1, -2, 1, 1], atol_mol=2)),
    (WALL, dict(centers_k=[375, 324], atol_w_m2=6)), (SPRAY, dict(reported_d32=15, atol=3)),
    (SPARSE, dict(b=[3, 2, 2, 2], delta=.5)), (SPARSE, dict(delta=0)),
    (BATTERY, dict(delta_k=.75, atol_j=3)), (UQ, dict(expected_first=[.2, .3], atol=.5)),
])
def test_equality_passes(key, change):
    assert run(key, **change)["finding"] == YES


@pytest.mark.parametrize("key,change", [
    (DOT, dict(x=[0, 0])), (DOT, dict(y=[0, 0])), (UQ, dict(outputs=[3] * 4)),
    (IGNITION, dict(temperature_k=[300, 302, 304, 306])),
    (MODES, dict(snapshots=[[0, 0]] * 4)), (GRID, dict(f=[0, 1, 5])),
])
def test_inconclusive_is_never_a_witness(key, change):
    result = run(key, **change)
    assert result["finding"] == "inconclusive" and result["witness"] is None


def test_balances_and_time_transforms():
    assert run(POWER, in_w=1000, out_w=900, loss_w=100)["finding"] == YES
    assert run(FORCE, forces_n=[1e20, 1, -1e20, -1])["finding"] == YES
    assert run(DOT, a=[[2, 3]], adjoint=[[2], [3]], y=[-1])["metrics"]["lhs"] == -8
    d = sample(REACTION)
    for key in ("nu", "hf_j_mol", "cp_j_mol_k"):
        d[key].reverse()
    for row in d["elements"]:
        row.reverse()
    assert run(REACTION, **d)["metrics"]["outlet_k"] == 1300
    curve = sample(IGNITION)
    assert run(IGNITION, time_ms=[0, 2, 4, 6])["metrics"]["delay_ms"] == 3
    assert run(IGNITION, alternate=dict(curve, constraint="volume"))["metrics"]["code"] == "constraint_mismatch"
    half = dict(curve, time_ms=[0, .5, 1, 1.5, 2, 2.5, 3], temperature_k=[300, 301, 302, 310, 311, 312, 313])
    assert run(IGNITION, half_step=half, alternate=curve)["finding"] == "inconclusive"
    assert run(BATTERY, current_a=[2, 2], duration_s=[100, 260], cooling_w=[0, 0],
               total_heat_w=[.2, .2])["metrics"]["generated_j"] == 72
    assert run(BATTERY, delta_k=0)["metrics"]["code"] == "thermal_nonclosure"


def test_cycle_and_spatial_transforms():
    reversed_cycle = run(CYCLE, heat_kj_kg=[-100, 50], work_kj_kg=-50, mode="refrigerator")
    assert reversed_cycle["metrics"]["cop"] == 1 and reversed_cycle["finding"] == YES
    components = dict(h_kj_kg=[0, 50], s_kj_kg_k=[0, 1/6], flow_ratio=[1, 1], work_kj_kg=[50, 0])
    assert run(CYCLE, components=components)["finding"] == YES
    assert run(WALL, centers_k=[325, 375], left_k=300, right_k=400)["metrics"]["face_w_m2_0"] == -100
    assert run(WALL, centers_k=[351], source_w_m3=[4])["finding"] == YES
    assert run(GRID, f=[202, 208, 232])["metrics"]["gci"] == pytest.approx(1.25 / 101)
    co = dict(dt_s=1, volumes_m3=[1, 2], fluxes_m3_s=[[5, -5], [1, -1]])
    mass = dict(inward_kg_s=[1], storage_kg_s=0, source_kg_s=0, atol_kg_s=.01)
    assert run(GRID, courant=co)["metrics"]["max_courant"] == 5
    assert run(GRID, mass=mass)["metrics"]["code"] == "mass_nonclosure"
    phase = dict(rho_g=1, rho_l=1000, mu_l=.001, sigma_n_m=.05, relative_m_s=10, liquid_m_s=1, length_m=.001)
    spray = run(SPRAY, diameters=[.02, .01], weights=[8, 1], basis="volume",
                diameter_unit="mm", reported_d32=.018, phase=phase)
    assert spray["metrics"]["d32_m"] == pytest.approx(18e-6)
    assert spray["metrics"]["we_g"] == 2 and spray["metrics"]["re_l"] == 1000
    assert run(MODES, area_weights=[4, 1])["metrics"]["energy_fraction_0"] == pytest.approx(.8)


def test_inverse_witness_and_row_permutation():
    m = run(TOMO, claim="unique")["metrics"]
    assert m["code"] == "nonunique_witness"
    assert m["plus_0"] + m["plus_3"] == pytest.approx(3)
    assert m["minus_0"] + m["minus_3"] == pytest.approx(1)
    assert run(TOMO, a=[[1, 2]], adjoint=[[3], [3]], domain_weights=[1, 2],
               range_weights=[3])["finding"] == YES
    d = sample(SPARSE, "negative")
    d["a"].reverse()
    d["b"].reverse()
    assert run(SPARSE, **d)["metrics"]["min_residual"] == pytest.approx(.5)


def test_geometry_and_static_permutation():
    d = sample(CAD)
    nodes = [[1000 * x for x in row] for row in reversed(d["points"])]
    mesh = run(CAD, points=nodes, cells=[[3, 2, 1, 0]], length_unit="mm",
               volume_check={"expected_m3": 1/6, "atol_m3": 1e-12})
    assert mesh["finding"] == YES and mesh["metrics"]["max_angle_deg"] is None
    assert run(FEM, load_n=[1, 0], fixed=[1], rigid_basis=[[1, 1]],
               m=[[2, 1], [1, 2]])["metrics"]["reaction_n_1"] == pytest.approx(-1)


def test_uq_and_solver_permutation():
    assert run(UQ, labels=["z", "x"], outputs=[0, 1, 2, 3], expected_first=[.8, .2])["finding"] == YES
    terms = [dict(dimensions=[1, 0, 0, 0, 0, 0, 0], scale=.001, values=[0, 0, 1000, 1000]),
             dict(dimensions=[1, 0, 0, 0, 0, 0, 0], scale=1, values=[0, 2, 0, 2])]
    assert run(UQ, terms=terms)["finding"] == YES
    terms[1]["dimensions"][1] = 1
    assert run(UQ, terms=terms)["metrics"]["code"] == "dimension_mismatch"
    rows = sample(SOLVER)["runs"]
    assert run(SOLVER, runs=rows[::-1])["finding"] == YES
    assert run(SOLVER, winner="A")["metrics"]["counterexample"] == "B"
    rows[0]["hardware"] = "other"
    assert run(SOLVER, runs=rows)["metrics"]["code"] == "incomparable_runs"


def test_cross_process_without_numpy(tmp_path):
    code = """
import json
import sys
sys.modules['numpy'] = None
from mycevo.arsenal import catalog, builtins
reports = []
for spec in catalog.list_tools():
    for case in spec['controls'].values():
        key, data = spec['tool_id'], case['inputs']
        value = builtins.evaluate(key, data)
        assert builtins.recompute(key, data, value)['ok']
        reports.append(value)
print(json.dumps(reports, sort_keys=True, allow_nan=False))
"""
    source = Path(catalog.__file__).resolve().parents[2]
    child = subprocess.run(
        [sys.executable, "-B", "-c", code], cwd=tmp_path, capture_output=True, text=True,
        env=dict(os.environ, PYTHONPATH=str(source), PYTHONHASHSEED="47"), check=True, timeout=30,
    )
    reports = [builtins.evaluate(spec["tool_id"], case["inputs"])
               for spec in catalog.list_tools() for case in spec["controls"].values()]
    assert len(reports) == 34
    assert child.stdout.strip() == json.dumps(reports, sort_keys=True, allow_nan=False)


def test_recompute_derives_threshold_even_if_evaluation_used_wrong_bound(monkeypatch):
    kernel = builtins._KERNELS[POWER]
    # Simulate a bad bound accepting the actual sample while controls retain polarity.
    monkeypatch.setitem(builtins._KERNELS, POWER, lambda d: replace(kernel(d), threshold=5))
    data = dict(sample(POWER), out_w=89)
    wrong = builtins.evaluate(POWER, data)
    assert wrong["finding"] == YES
    assert builtins.recompute(POWER, data, wrong) == dict(
        ok=False, finding=NO, metric_value=1, controls_ok=True,
    )


@pytest.mark.parametrize("power,out,loss,tol,expected", [
    (1., 1., 2**-55, 2**-56, 2**-55),
    (1., 2**-55, 1., 2**-56, 2**-55),
    (1e16, 1., 1e16, 0, 1.),
])
def test_small_power_residual_survives_cancellation(power, out, loss, tol, expected):
    result = run(POWER, in_w=power, out_w=out, loss_w=loss, atol_w=tol)
    assert result["finding"] == NO and result["metrics"]["residual_w"] == expected
    assert result["witness"]["metric_value"] == expected


def _standalone(tmp_path, name, inputs, expected):
    script = Path(__file__).resolve().parents[1] / "skills" / name / "scripts/check.py"
    payload = tmp_path / "input.json"
    payload.write_text(json.dumps(inputs), encoding="utf-8")
    proc = subprocess.run([sys.executable, "-IS", str(script), "--input", str(payload), "--json"],
                          cwd=tmp_path, capture_output=True, text=True, timeout=15)
    assert proc.returncode == expected, (proc.stdout, proc.stderr)
    return json.loads(proc.stdout)


def _check_both(tmp_path, name, key, inputs, finding):
    result = builtins.evaluate(key, inputs)
    assert result["finding"] == finding
    assert builtins.recompute(key, inputs, result)["ok"]
    local = _standalone(tmp_path, name, inputs, 0 if finding == YES else 3)
    assert local["backend"] == "standalone" and local["finding"] == finding
    assert local["Falsification"][0]["code"] == result["metrics"]["code"]
    assert {e["metric"]: e["value"] for e in local["Evidence"]} == {
        k: v for k, v in result["metrics"].items() if k != "code"
    }
    return result["metrics"]


@pytest.mark.parametrize("x,unit", [(1.3, "mm"), (1300., "um")])
@pytest.mark.parametrize("basis,count", [("number", 1), ("volume", 3)])
def test_monodisperse_spray_preserves_input_at_zero_tolerance(tmp_path, x, unit, basis, count):
    inputs = dict(diameters=[x] * count, weights=[1] * count, basis=basis,
                  diameter_unit=unit, reported_d32=x, atol=0)
    metrics = _check_both(tmp_path, "spray-spectrum-audit", SPRAY, inputs, YES)
    assert metrics["d32"] == x and metrics["moment_error"] == 0
    assert metrics["d32_m"] == .0013


@pytest.mark.parametrize("c", [0, 2**52, -(2**52)])
def test_sobol_indices_ignore_common_offset(tmp_path, c):
    inputs = dict(labels=["a", "b"], outputs=[c, c+1, c+1, c+2],
                  expected_first=[.5, .5], atol=1e-9)
    m = _check_both(tmp_path, "uq-sensitivity-audit", UQ, inputs, YES)
    assert m["variance"] == .5
    for key in ("first", "total"):
        assert [m[f"{key}_{i}"] for i in range(2)] == [.5, .5]


@pytest.mark.parametrize("second", [[0, 1, 2, 3], [1, 2, 0, 3], [1, 0, 2, 3]])
def test_duplicate_tetrahedron_never_counts_twice(tmp_path, second):
    inputs = dict(points=[[0, 0, 0], [3, 0, 0], [0, 4, 0], [0, 0, 2]],
                  cells=[[0, 1, 2, 3], second], length_unit="m",
                  volume_check=dict(expected_m3=8, atol_m3=0))
    m = _check_both(tmp_path, "cad-mesh-quality", CAD, inputs, NO)
    assert m["code"] == "duplicate_element" and m["violations"] == 1
    assert m.get("volume_m3") != 8


@pytest.mark.parametrize("tol", [1, 1e-9])
@pytest.mark.parametrize("mass", [[[2, 2], [2, 2]], [[2, 1], [0, 2]],
                                  [[1e6, 0], [0, 1e-6]], [[1e-15, 0], [0, 1e-15]]])
def test_invalid_mass_is_rejected_before_plan_and_run(tmp_path, mass, tol):
    from mycevo.arsenal import service
    from mycevo.arsenal.methods.linalg import cholesky

    inputs = dict(k=[[7, 7], [7, 7]], m=mass, load_n=[0, 14], fixed=[0], atol=tol)
    with pytest.raises(ValueError, match="^invalid_input$"):
        cholesky(mass)
    with pytest.raises(ValueError, match="^invalid_input$"):
        catalog.validate_inputs(FEM, inputs)
    for action in ("plan", "run"):
        response = service.invoke(action, dict(tool_id=FEM, inputs=inputs), workspace=tmp_path)
        assert response["code"] == "invalid_input"
    assert not (tmp_path / ".mycevo").exists()
    assert _standalone(tmp_path, "fem-rigid-mode-audit", inputs, 2)["code"] == "invalid_input"


@pytest.mark.parametrize("offset", [2**53, 2**100, 10**300])
@pytest.mark.parametrize("loss", [0, 1])
def test_exact_power_balance_with_large_integer_offsets(offset, loss):
    y = run(POWER, in_w=offset+1, out_w=offset, loss_w=loss, atol_w=0)
    assert y["metrics"]["residual_w"] == 1 - loss
    assert type(y["metrics"]["residual_w"]) is int
    assert y["finding"] == (YES if loss else NO)


def test_power_comparison_does_not_round_residual_to_threshold():
    y = run(POWER, in_w=1, out_w=2, loss_w=2**-55, atol_w=1)
    assert y["finding"] == NO and y["metrics"]["code"] == "power_nonclosure"


@pytest.mark.parametrize("unit,scale", [("m", .001), ("mm", 1), ("um", 1000)])
@pytest.mark.parametrize("basis,weights", [("number", [15, 3]), ("volume", [15, 81])])
@pytest.mark.parametrize("report,tolerance", [(2, 0), (1.875, .125)])
def test_exact_spray_boundary_across_units(tmp_path, unit, scale, basis, weights, report, tolerance):
    payload = dict(diameters=[.875*scale, 2.625*scale], weights=weights, basis=basis,
                   diameter_unit=unit, reported_d32=report*scale, atol=tolerance*scale)
    m = _check_both(tmp_path, "spray-spectrum-audit", SPRAY, payload, YES)
    assert m["d32"] == 2*scale and m["moment_error"] == tolerance*scale
    if tolerance:
        payload["atol"] = math.nextafter(payload["atol"], 0)
        _check_both(tmp_path, "spray-spectrum-audit", SPRAY, payload, NO)


def test_spray_residual_uses_unrounded_moment(tmp_path):
    # 5/3 and its nearest binary64 representation differ despite identical display.
    payload = dict(diameters=[1, 2], weights=[2, 1], basis="number", diameter_unit="mm",
                   reported_d32=5/3, atol=0)
    m = _check_both(tmp_path, "spray-spectrum-audit", SPRAY, payload, NO)
    assert m["moment_error"] > 0


@pytest.mark.parametrize("clone_all", [False, True])
def test_duplicate_geometry_with_new_node_ids(tmp_path, clone_all):
    vertices = [[0, 0, 0], [1, 0, 0], [0, 2, 0], [0, 0, 3]]
    points = vertices + (vertices if clone_all else [vertices[-1]])
    other = [7, 6, 5, 4] if clone_all else [0, 1, 2, 4]
    payload = dict(points=points, cells=[[0, 1, 2, 3], other], length_unit="m",
                   volume_check=dict(expected_m3=2, atol_m3=0))
    m = _check_both(tmp_path, "cad-mesh-quality", CAD, payload, NO)
    assert m["code"] == "duplicate_element" and m["worst_cell"] == 1
    assert "volume_m3" not in m
