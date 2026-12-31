from copy import deepcopy

import pytest

from mycevo.arsenal import catalog


DOMAINS = {
    "energy": ["energy.balance"],
    "mechanics": ["mechanics.force_balance"],
    "inverse-optics": ["inverse.check_adjoint_dot_test", "inverse.tomography_adjoint", "inverse.sparse_inversion"],
    "combustion": ["combustion.balance_audit", "combustion.ignition_check"],
    "thermodynamics": ["thermo.cycle_audit", "thermo.heat_flux_closure"],
    "fluids": ["fluids.grid_convergence", "fluids.spray_spectrum", "fluids.modal_audit"],
    "mechanical-cae": ["mechanics.cad_mesh_quality", "mechanics.fem_rigid_mode", "energy.battery_electrothermal"],
    "uq-verification": ["uq.sensitivity_audit", "verification.solver_pareto"],
}

ADAPTERS = {
    "inverse-optics": ["inverse.deepinv_adjoint_verify", "inverse.mitsuba_beer_lambert"],
    "combustion": ["combustion.cantera_equilibrium_verify"],
    "thermo-heat": ["thermo.coolprop_cycle_verify"],
    "verification-uq": ["math.jacobian_cross_check"],
}


def test_catalog_search_and_copy_isolation(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    specs = catalog.list_tools()
    assert [s["tool_id"] for s in specs] == sorted(k for ids in DOMAINS.values() for k in ids)
    for domain in DOMAINS.keys() | ADAPTERS.keys():
        keys = DOMAINS.get(domain, []) + ADAPTERS.get(domain, [])
        assert [s["tool_id"] for s in catalog.search("", domain=domain)] == sorted(keys)
    assert catalog.search("ADJOINT DOT")[0]["tool_id"] == "inverse.check_adjoint_dot_test"
    assert catalog.search("energy", domain="fluids") == []
    assert catalog.search("not-found-anywhere") == []
    for spec in specs:
        key = spec["tool_id"]
        assert spec == catalog.describe(key)
        assert spec["implementation"] == "builtin" and spec["environment_id"] == "core"
        assert spec["side_effects"] == ["read_workspace", "write_workspace"]
        assert "BYO" in spec["scope"]
        for control in spec["controls"].values():
            catalog.validate_inputs(key, control["inputs"])
        spec["controls"].clear()
        assert catalog.describe(key)["controls"]
    with pytest.raises(KeyError) as err:
        catalog.describe("../../pyproject.toml")
    assert err.value.args == ("../../pyproject.toml",)
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf"), True, False,
                                    "100", 0, -1, 10**500, (100,), None])
def test_reject_bad_power(value):
    with pytest.raises(ValueError, match="^invalid_input$"):
        catalog.validate_inputs("energy.balance", dict(in_w=value, out_w=90, loss_w=10, atol_w=0))


@pytest.mark.parametrize("key,change", [
    ("energy.balance", {"atol_w": -1}), ("energy.balance", {0: 0}),
    ("energy.balance", {"in_kw": 1}),
    ("mechanics.force_balance", {"forces_n": [1] * 1025}),
    ("mechanics.force_balance", {"forces_n": [10**80] * 1024}),
    ("mechanics.force_balance", {"forces_n": [True]}),
    ("inverse.check_adjoint_dot_test", {"a": [[1], [2, 3]]}),
    ("inverse.check_adjoint_dot_test", {"a": [[1]] * 65}),
    ("inverse.check_adjoint_dot_test", {"adjoint": [[1, 2]]}),
    ("inverse.check_adjoint_dot_test", {"y": [1]}),
    ("inverse.check_adjoint_dot_test", {"x": [0, float("nan")]}),
    ("inverse.tomography_adjoint", {"domain_weights": [1, 1]}),
    ("inverse.sparse_inversion", {"b": [2, 2]}),
    ("combustion.balance_audit", {"nu": [1, 1, 1, 1]}),
    ("combustion.ignition_check", {"time_ms": [0, 2, 2, 3]}),
    ("thermo.cycle_audit", {"reservoir_k": [1]}),
    ("thermo.heat_flux_closure", {"centers_k": [300]}),
    ("fluids.grid_convergence", {"r": 1}),
    ("fluids.spray_spectrum", {"diameter_unit": "kg"}),
    ("fluids.spray_spectrum", {"diameters": [0, 1]}),
    ("fluids.modal_audit", {"valid": [1, 0, 1]}),
    ("mechanics.cad_mesh_quality", {"cells": [[0, 1, 2, 4]]}),
    ("mechanics.fem_rigid_mode", {"m": [[1, 2], [2, 1]]}),
    ("mechanics.fem_rigid_mode", {"k": [[1, 2], [3, 4]]}),
    ("energy.battery_electrothermal", {"current_a": [1, 2]}),
    ("uq.sensitivity_audit", {"outputs": [1, 2, 3]}),
    ("verification.solver_pareto", {"claimed_front": ["unknown"]}),
])
def test_invalid_inputs(key, change):
    inputs = catalog.describe(key)["controls"]["positive"]["inputs"]
    with pytest.raises(ValueError, match="^invalid_input$"):
        catalog.validate_inputs(key, {**inputs, **change})


def test_unknown_keys_everywhere():
    for spec in catalog.list_tools():
        sample = deepcopy(spec["controls"]["positive"]["inputs"])
        sample["command"] = "invalid"
        with pytest.raises(ValueError, match="^invalid_input$"):
            catalog.validate_inputs(spec["tool_id"], sample)
