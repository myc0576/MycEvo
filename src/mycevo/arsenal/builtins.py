"""Stateless evaluation and replay of the allowlisted offline diagnostics."""

from __future__ import annotations

from copy import deepcopy
from typing import Any

from jsonschema import Draft202012Validator

from . import catalog
from .contracts import canonical
from .methods import combustion, fluids, inverse, mechanics, thermal, verification
from .methods.common import Observation
from .methods.replay import reconstruct

J = dict[str, Any]

_KERNELS = {
    "energy.balance": thermal.power,
    "mechanics.force_balance": mechanics.forces,
    "inverse.check_adjoint_dot_test": inverse.adjoint,
    "combustion.balance_audit": combustion.balance,
    "combustion.ignition_check": combustion.ignition,
    "thermo.cycle_audit": thermal.cycle,
    "thermo.heat_flux_closure": thermal.wall,
    "fluids.grid_convergence": fluids.convergence,
    "fluids.spray_spectrum": fluids.spray,
    "fluids.modal_audit": fluids.modal,
    "inverse.tomography_adjoint": inverse.tomography,
    "inverse.sparse_inversion": inverse.inversion,
    "mechanics.cad_mesh_quality": mechanics.mesh,
    "mechanics.fem_rigid_mode": mechanics.rigid_mode,
    "energy.battery_electrothermal": thermal.battery,
    "uq.sensitivity_audit": verification.sensitivity,
    "verification.solver_pareto": verification.pareto,
}
_EXPECTED = {"positive": "consistent_on_tests", "negative": "contradicted"}


def _measure(tool_id: str, inputs: J) -> Observation:
    catalog.validate_inputs(tool_id, inputs)
    try:
        observation = _KERNELS[tool_id](inputs)
        canonical(observation.metrics)
        return observation
    except (ArithmeticError, ValueError):
        raise ValueError("invalid_input") from None


def _eval_once(tool_id: str, inputs: J) -> tuple[str, Observation]:
    observation = _measure(tool_id, inputs)
    if observation.inconclusive:
        return "inconclusive", observation
    passed = observation.value <= observation.threshold
    return ("consistent_on_tests" if passed else "contradicted"), observation


def _report(spec, inputs, observation, finding, controls):
    criterion = dict(metric=observation.metric, operator="le",
                     threshold=observation.threshold, unit=observation.unit)
    witness = None
    if finding == "contradicted":
        witness = dict(inputs=deepcopy(inputs), metric_value=observation.value)
    summary = (f"{spec['title']} — {finding} ({observation.metrics['code']}). "
               f"{observation.metric} = {observation.value} {observation.unit}.")
    unknowns = [dict(question="Do the stated limitations affect this application?",
                     scope=spec["scope"], closure_criterion="Document an independent check. " + limit)
                for limit in spec["limitations"]]
    return dict(finding=finding, summary=summary, metrics=observation.metrics,
                criterion=criterion, controls=controls, witness=witness, unknowns=unknowns)


def evaluate(tool_id: str, inputs: J) -> J:
    spec = catalog.describe(tool_id)
    finding, observation = _eval_once(tool_id, inputs)
    controls = {}
    for key, control in spec["controls"].items():
        observed, sample = _eval_once(tool_id, control["inputs"])
        controls[key] = dict(expected_finding=control["expected_finding"],
                             observed_finding=observed, metric_value=sample.value)
    result = _report(spec, inputs, observation, finding, controls)
    if not Draft202012Validator(spec["output_schema"]).is_valid(result):
        raise ValueError("invalid_input")
    return result


def _recheck(tool_id: str, inputs: J) -> tuple[str, Observation]:
    """Re-run the raw formula and decide from its numeric criterion, bypassing evaluate."""
    observation = reconstruct(tool_id, inputs, _measure(tool_id, inputs))
    if observation.inconclusive:
        return "inconclusive", observation
    failed = observation.metrics[observation.metric] > observation.threshold
    return ("contradicted" if failed else "consistent_on_tests"), observation


def recompute(tool_id: str, inputs: J, result: J) -> J:
    spec = catalog.describe(tool_id)
    finding, observation = _recheck(tool_id, inputs)
    verdict = dict(ok=False, finding=finding, metric_value=observation.value, controls_ok=False)
    # Reconstruct both controls from frozen inputs. Never learn the expected
    # polarity from the submitted report or from a swapped control declaration.
    controls = {}
    try:
        for name, expected in _EXPECTED.items():
            control = spec["controls"][name]
            observed, sample = _recheck(tool_id, control["inputs"])
            if observed != expected or control["expected_finding"] != expected:
                return verdict
            controls[name] = dict(expected_finding=expected, observed_finding=observed,
                                  metric_value=sample.value)
        if type(result) is not dict or canonical(result.get("controls")) != canonical(controls):
            return verdict
        verdict["controls_ok"] = True
        rebuilt = _report(spec, inputs, observation, finding, controls)
        # Exact canonical equality covers all metrics, threshold, units, witness
        # inputs, unknowns and summary, including bool/int and float/int swaps.
        verdict["ok"] = canonical(result) == canonical(rebuilt)
    except (KeyError, ValueError, TypeError):
        return verdict
    return verdict
