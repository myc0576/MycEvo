import asyncio

from fastmcp import Client

from mycevo.arsenal.mcp_server import create_server
from tests.fixtures.arsenal_c.support import NAMES, UNKNOWN, inject


def test_workspace_cannot_be_overridden(tmp_path, monkeypatch):
    inject(monkeypatch)
    ws = tmp_path / "bound"
    other = tmp_path / "untrusted"

    async def exercise():
        async with Client(create_server(workspace=ws)) as client:
            tools = await client.list_tools()
            assert {tool.name for tool in tools} == NAMES
            for tool in tools:
                schema = tool.input_schema if hasattr(tool, "input_schema") else tool.inputSchema
                assert not {"workspace", "workspace_root"} & schema["properties"].keys()
            result = await client.call_tool("arsenal_record_unknown",
                                            {**UNKNOWN, "workspace": str(other)}, raise_on_error=False)
            assert result.is_error
            assert not other.exists() and not ws.exists()
            result = await client.call_tool("arsenal_record_unknown", UNKNOWN)
            assert result.structured_content["ok"] and ws.exists() and not other.exists()
            for bad in ({"client": "claude"}, {"client": "claude", "dry_run": "true"}):
                assert (await client.call_tool("arsenal_setup", bad, raise_on_error=False)).is_error

    asyncio.run(exercise())
