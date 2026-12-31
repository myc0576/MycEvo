"""The bridge contract can be exercised without any SDK, host, or network."""
import hashlib
import json
from pathlib import Path
import runpy

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1] / "bridges"


@pytest.fixture(params=["jacobian", "openpaso", "tooluniverse"])
def bridge(request):
    root = ROOT / request.param
    mapper = runpy.run_path(str(root / "mapper.py"))
    files = [json.loads((root / "fixtures" / (name + ".json")).read_text())
             for name in ("request_valid", "request_invalid", "response_sample")]
    return mapper, json.loads((root / "bridge.json").read_text()), *files


def test_stable_plan_and_observation(bridge):
    mapper, spec, req, _, sample = bridge
    plan = mapper["map_request"](req)
    assert plan["executable"] is False
    assert plan["environment_id"] == spec["environment_id"]
    assert plan["capability"] in spec["capabilities"]
    assert plan == mapper["map_request"](dict(reversed(list(req.items()))))
    data = {k: v for k, v in plan.items() if k != "plan_digest"}
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    assert plan["plan_digest"] == "sha256:" + hashlib.sha256(canonical).hexdigest()
    for tool_id in spec["tool_ids"]:
        mapped = mapper["map_request"]({**req, "tool_id": tool_id})
        assert mapped["request"]["operation"] == spec["operations"][tool_id]
        assert (mapped["plan_digest"] == plan["plan_digest"]) == (tool_id == req["tool_id"])
    observation = mapper["map_response"](plan, sample)
    assert observation["review"] == "pending_review"
    assert observation["finding"] == "not_evaluated"
    assert observation["status"] == "unverified"
    for patch in [{"review": "approved"}, {"status": "approved"}, {"observation": "approved"},
                  {"plan_digest": "sha256:" + "0" * 64}, {"command": "run"}]:
        with pytest.raises(ValueError):
            mapper["map_response"](plan, {**sample, **patch})


def test_invalid_mapping_never_executes(bridge):
    mapper, _, req, invalid, _ = bridge
    for patch in [invalid, {"tool_id": "unknown"}, {"environment_id": "wrong"},
                  {"params": {}}, {"params": {"input_ref": True}}, {"execute": True},
                  {"action": "run"}, {"url": "https://example.invalid"}, {"approved": True},
                  {"params": {"input_ref": "file:///example"}}, {"params": {"input_ref": "$(id)"}},
                  {"params": {**req["params"], "command": "id"}}]:
        with pytest.raises(ValueError):
            mapper["map_request"]({**req, **patch})


def test_tooluniverse_template_is_metadata_only():
    root = ROOT / "tooluniverse"
    profile = yaml.safe_load((root / "profile.yaml").read_text())
    assert profile["required_env"] == []
    tool, = json.loads((root / "tools.json").read_text())
    assert tool["parameter"]["additionalProperties"] is False
    assert tool["parameter"]["required"] == ["input_ref"]
    assert 'project.entry-points."tooluniverse.plugins"' in (root / "README.md").read_text()
