"""Offline, plan-only adapter. Never import the provider or dereference a digest."""
import hashlib
import json
import re

ENVIRONMENT = 'openpaso'
CAPABILITY = 'solver-reports'
OPERATIONS = {
    "mechanics.fem_rigid_mode": "reports.bar_reactions",
    "fluids.grid_convergence": "reports.grid_series",
    "verification.solver_pareto": "reports.benchmark"
}


def map_request(request):
    """Map a reviewed local evidence reference to a non-executable protocol plan."""
    if type(request) is not dict or set(request) != {"tool_id", "environment_id", "action", "params"}:
        raise ValueError("invalid_request")
    if request["action"] != "plan":
        raise ValueError("execution_denied")
    if request["environment_id"] != ENVIRONMENT:
        raise ValueError("environment_mismatch")
    tool = request["tool_id"]
    if type(tool) is not str or tool not in OPERATIONS:
        raise ValueError("unknown_tool")
    params = request["params"]
    if type(params) is not dict or set(params) != {"input_ref"}:
        raise ValueError("invalid_parameters")
    ref = params["input_ref"]
    if type(ref) is not str or not re.fullmatch(r"sha256:[0-9a-f]{64}", ref):
        raise ValueError("invalid_reference")
    plan = {
        "environment_id": ENVIRONMENT,
        "namespace": "mycevo." + ENVIRONMENT,
        "capability": CAPABILITY,
        "tool_id": tool,
        "request": {"operation": OPERATIONS[tool], "input_ref": ref},
        "executable": False,
        "reason": "offline_mapping_only",
        "summary": "Plan " + OPERATIONS[tool] + " against a frozen input",
    }
    encoded = json.dumps(plan, sort_keys=True, separators=(",", ":")).encode()
    return {**plan, "plan_digest": "sha256:" + hashlib.sha256(encoded).hexdigest()}


def map_response(plan, response):
    """Bind a fixture to its plan and retain only an unverified observation."""
    if type(response) is not dict or set(response) != {"plan_digest", "observation"}:
        raise ValueError("invalid_response")
    if response["plan_digest"] != plan["plan_digest"] or plan["environment_id"] != ENVIRONMENT:
        raise ValueError("plan_mismatch")
    observation = response["observation"]
    if type(observation) is not str or observation not in ("available", "missing"):
        raise ValueError("invalid_observation")
    return {"observation": observation, "status": "unverified", "review": "pending_review",
            "finding": "not_evaluated", "plan_digest": plan["plan_digest"]}
