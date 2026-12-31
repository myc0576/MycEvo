"""Cross-process parity. Never import a transport handler in place of a client."""

import asyncio
import base64
import json

from fastmcp import Client

from tests.fixtures.arsenal_c import doubles, support
from tests.fixtures.arsenal_c.support import ENERGY, NAMES, UNKNOWN, check, cli, stdio


async def _read(fetch, ref):
    raw = bytearray()
    while True:
        page = (await fetch(ref, len(raw)))["data"]
        assert page["offset"] == len(raw) and page["ref"] == ref
        raw.extend(base64.b64decode(page["data"], validate=True))
        if page["next_offset"] is None:
            assert len(raw) == page["total_bytes"]
            value = json.loads(raw)
            assert doubles.digest(value) == ref
            return value
        assert page["next_offset"] == len(raw)


def _stable(data):
    # Only host-generated identifiers and timestamps can vary across processes.
    fields = dict(data)
    run_id = fields.pop("run_id")
    if "next" in fields:
        assert fields["next"] == {"action": "verify", "ref": run_id}
        fields.pop("next")
        fields.pop("provenance_ref")
    if "created_at" in fields:
        fields.pop("created_at")
        assert fields.pop("replay") == {"action": "replay", "run_id": run_id}
    return fields


async def _compare(tmp_path):
    left, right = tmp_path / "命令 行", tmp_path / "工具 端"
    for workspace in (left, right):
        workspace.mkdir()
    seen = set()

    async with Client(stdio(right, tmp_path)) as client:
        assert {tool.name for tool in await client.list_tools()} == NAMES

        async def rpc(name, params):
            tool = "arsenal_" + name
            seen.add(tool)
            response = await client.call_tool(tool, params)
            return check(response.structured_content)

        async def pair(name, params, *args, code="ok"):
            actual = await rpc(name, params)
            expected = cli(left, tmp_path, *args)
            assert actual == expected
            assert actual["code"] == code
            return actual["data"]

        async def cli_page(ref, offset):
            return cli(left, tmp_path, "inspect-evidence", ref, "--offset", str(offset), "--limit", "2048")

        async def mcp_page(ref, offset):
            return await rpc("inspect_evidence", {"ref": ref, "offset": offset, "limit": 2048})

        await pair("list", {"limit": 2}, "list", "--limit", "2")
        await pair("search", {"query": "energy", "domain": "energy"}, "search", "energy", "--domain", "energy")
        await pair("describe", {"tool_id": ENERGY}, "describe", ENERGY)
        await pair("doctor", {"probe": True, "environment_id": "core"}, "doctor", "--probe", "--environment-id", "core")
        await pair("setup", {"client": "cursor", "dry_run": True}, "setup", "--client", "cursor", "--dry-run")
        await pair("setup", {"client": "codex", "dry_run": False}, "setup", "--client", "codex", code="invalid_input")
        await pair("describe", {"tool_id": "missing.demo"}, "describe", "missing.demo", code="not_found")
        await pair("run_builtin", {"tool_id": ENERGY, "inputs": {}}, "run", ENERGY, "--inputs", "{}", code="invalid_input")
        await pair("run_builtin", {"tool_id": ENERGY, "inputs": doubles.POSITIVE, "plan_digest": "bad"},
                   "run", ENERGY, "--inputs", json.dumps(doubles.POSITIVE), "--plan-digest", "bad", code="blocked")
        if support.INTEGRATED:
            from mycevo.arsenal import catalog
        else:
            catalog = doubles
        bridges = [t for t in catalog.list_tools() if t["implementation"] == "bridge_plan"]
        # A distribution may omit optional bridge declarations entirely.
        external = bridges[0] if bridges else doubles.EXTERNAL
        tool_id, inputs = external["tool_id"], external["controls"]["positive"]["inputs"]
        await pair("run_builtin", {"tool_id": tool_id, "inputs": inputs},
                   "run", tool_id, "--inputs", json.dumps(inputs), code="blocked" if bridges else "not_found")
        assert not any((ws / ".mycevo" / "arsenal").exists() for ws in (left, right))

        for inputs, finding in ((doubles.POSITIVE, "consistent_on_tests"), (doubles.NEGATIVE, "contradicted")):
            params = {"tool_id": ENERGY, "inputs": inputs}
            args = [ENERGY, "--inputs", json.dumps(inputs)]
            plan = await pair("plan", params, "plan", *args)
            assert plan["executable"]
            a = cli(left, tmp_path, "run", *args, "--plan-digest", plan["plan_digest"])
            b = await rpc("run_builtin", {**params, "plan_digest": plan["plan_digest"]})
            assert a["ok"] and b["ok"]
            assert {**a, "data": _stable(a["data"])} == {**b, "data": _stable(b["data"])}
            first, second = a["data"], b["data"]
            assert first["finding"] == finding and first["review"] == "pending_review"
            assert first["execution"] == "executed_unverified"
            assert bool(first["falsification_refs"]) == (finding == "contradicted")
            for ref in first["evidence_refs"] + first["falsification_refs"]:
                assert await _read(cli_page, ref) == await _read(mcp_page, ref)
            prov_a = await _read(cli_page, first["provenance_ref"])
            prov_b = await _read(mcp_page, second["provenance_ref"])
            assert prov_a["run_id"] == first["run_id"] and prov_b["run_id"] == second["run_id"]
            assert _stable(prov_a) == _stable(prov_b)
            for action, tool in (("verify", "verify"), ("replay", "replay_bundle")):
                a = cli(left, tmp_path, action, first["run_id"])
                b = await rpc(tool, {"run_id": second["run_id"]})
                assert a["ok"] and b["ok"]
                assert a["data"]["run_id"] == first["run_id"] and b["data"]["run_id"] == second["run_id"]
                assert {**a, "data": _stable(a["data"])} == {**b, "data": _stable(b["data"])}
                assert a["data"]["finding"] == finding

        flags = [part for key, value in UNKNOWN.items() for part in ("--" + key.replace("_", "-"), str(value))]
        await pair("record_unknown", UNKNOWN, "record-unknown", *flags)
        await pair("record_unknown", UNKNOWN, "record-unknown", *flags, code="revision_conflict")
        assert seen == NAMES


def test_all_tools_over_stdio_and_cli(tmp_path):
    asyncio.run(_compare(tmp_path))
