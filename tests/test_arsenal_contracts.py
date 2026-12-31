import json
from importlib.resources import files

import pytest
from jsonschema import Draft202012Validator

from mycevo.arsenal import catalog, contracts, environment


def receipt():
    ref = "sha256:" + "a" * 64
    return dict(schema="arsenal.receipt.v1", run_id="b" * 32, tool_id="energy.balance",
                tool_version="1.0.0", claim_id=ref, execution="executed_unverified",
                finding="consistent_on_tests", review="pending_review", summary="守恒",
                evidence_refs=[ref], unknown_refs=["unknown:" + "a" * 32 + "@1"],
                falsification_refs=[], provenance_ref=ref, next=dict(action="verify", ref="b" * 32))


@pytest.mark.parametrize("kind", ["tool", "environment", "receipt"])
def test_closed_contract(kind):
    name = f"arsenal-{kind}.v1.schema.json"
    schema = json.loads(files("mycevo").joinpath("schemas", name).read_text(encoding="utf-8"))
    assert schema["$id"] == "https://mycevo.dev/schemas/" + name
    assert schema["$schema"] == "https://json-schema.org/draft/2020-12/schema"
    Draft202012Validator.check_schema(schema)
    obj = {"receipt": receipt(), "environment": environment.describe_environment("core"),
           "tool": catalog.describe("energy.balance")}[kind]
    assert contracts.validate(kind, obj) is None
    assert set(obj) == set(schema["required"]) == set(schema["properties"])
    for bad in [dict(obj, extra=1), *[{k: v for k, v in obj.items() if k != key} for key in obj]]:
        with pytest.raises(ValueError, match="^invalid_input$"):
            contracts.validate(kind, bad)


@pytest.mark.parametrize("change", [
    dict(run_id="A" * 32), dict(unknown_refs=["unknown:" + "f" * 32 + "@0"]),
    dict(provenance_ref="../file"), dict(next=dict(action="shell", ref=None)),
    dict(next=dict(action="none", ref=None, cmd="extra")), dict(finding="approved"),
    dict(review="consistent_on_tests"), dict(execution="failed"), dict(execution="blocked"),
    dict(execution="failed_timeout"), dict(evidence_refs=[]), dict(summary="\ud800"),
])
def test_receipt_axes_and_references(change):
    with pytest.raises(ValueError, match="^invalid_input$"):
        contracts.validate("receipt", {**receipt(), **change})
    contracts.validate("receipt", dict(receipt(), execution="blocked", finding="not_evaluated",
                                       evidence_refs=[], next=dict(action="none", ref=None)))


@pytest.mark.parametrize("ref", ["https://example.invalid/x", "file:///x", "other.json", "#/absent"])
def test_embedded_schema_is_local_and_resolvable(ref):
    spec = catalog.describe("energy.balance")
    spec["input_schema"]["properties"]["in_w"] = {"$ref": ref}
    with pytest.raises(ValueError, match="^invalid_input$"):
        contracts.validate("tool", spec)


@pytest.mark.parametrize("change", [
    dict(side_effects=["spawn_process"]), dict(side_effects=["read_workspace"] * 2),
    dict(version="latest"), dict(tool_id="a/b"), dict(tool_id="a\n"), dict(limitations=[]),
])
def test_tool_restrictions(change):
    with pytest.raises(ValueError, match="^invalid_input$"):
        contracts.validate("tool", dict(catalog.describe("energy.balance"), **change))


def test_nested_control_and_environment_validation():
    spec = catalog.describe("energy.balance")
    spec["controls"]["negative"]["inputs"]["in_w"] = True
    with pytest.raises(ValueError, match="^invalid_input$"):
        contracts.validate("tool", spec)
    env = environment.describe_environment("cantera")
    for change in [dict(target="x && y"), dict(probe_kind="builtin"), dict(version_spec="!?")]:
        with pytest.raises(ValueError, match="^invalid_input$"):
            contracts.validate("environment", dict(env, **change))
    with pytest.raises(ValueError, match="^invalid_input$"):
        contracts.validate("../x", {})
