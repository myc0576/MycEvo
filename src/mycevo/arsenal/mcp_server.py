"""Dedicated stdio endpoint for Arsenal. The host binds the workspace once."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Any

from fastmcp import FastMCP

from mycevo.core import resolve_paths

from . import service

J = dict[str, Any]


def create_server(*, workspace: Path) -> FastMCP:
    server = FastMCP("MycEvo Arsenal", mask_error_details=True, strict_input_validation=True)
    root = workspace.resolve()

    def call(action: str, **params: Any) -> J:
        return service.invoke(action, params, workspace=root)

    @server.tool
    def arsenal_list(offset: int = 0, limit: int = 10) -> J:
        """List installed diagnostic tools."""
        return call("list", offset=offset, limit=limit)

    @server.tool
    def arsenal_search(query: str, domain: str | None = None, offset: int = 0, limit: int = 10) -> J:
        """Search tool declarations by text and optional domain."""
        return call("search", query=query, domain=domain, offset=offset, limit=limit)

    @server.tool
    def arsenal_describe(tool_id: str, offset: int = 0) -> J:
        """Read a tool declaration, paging large declarations by byte offset."""
        return call("describe", tool_id=tool_id, offset=offset)

    @server.tool
    def arsenal_doctor(probe: bool = False, environment_id: str | None = None,
                       offset: int = 0, limit: int = 10) -> J:
        """Check readiness. Explicit probes may launch isolated BYO workers."""
        return call("doctor", probe=probe, environment_id=environment_id, offset=offset, limit=limit)

    @server.tool
    def arsenal_plan(tool_id: str, inputs: J) -> J:
        """Validate inputs and preview the execution policy and digest."""
        return call("plan", tool_id=tool_id, inputs=inputs)

    @server.tool
    def arsenal_run_builtin(tool_id: str, inputs: J, plan_digest: str | None = None) -> J:
        """Execute a core or configured BYO diagnostic and commit a pending-review receipt."""
        return call("run", tool_id=tool_id, inputs=inputs, plan_digest=plan_digest)

    @server.tool
    def arsenal_inspect_evidence(ref: str, offset: int = 0, limit: int = 1536) -> J:
        """Read verified evidence bytes as a base64 page."""
        return call("inspect_evidence", ref=ref, offset=offset, limit=limit)

    @server.tool
    def arsenal_record_unknown(unknown_id: str, expected_revision: int, claim_id: str,
                               question: str, scope: str, closure_criterion: str,
                               status: str = "open", evidence_refs: list[str] | None = None) -> J:
        """Append an unknown revision with optimistic concurrency control."""
        return call("record_unknown", unknown_id=unknown_id, expected_revision=expected_revision,
                    claim_id=claim_id, question=question, scope=scope,
                    closure_criterion=closure_criterion, status=status, evidence_refs=evidence_refs)

    @server.tool
    def arsenal_verify(run_id: str) -> J:
        """Check committed evidence, version bindings, criterion and controls."""
        return call("verify", run_id=run_id)

    @server.tool
    def arsenal_replay_bundle(run_id: str) -> J:
        """Verify and rerun a committed diagnostic with its required engine."""
        return call("replay", run_id=run_id)

    @server.tool
    def arsenal_setup(client: str, dry_run: bool) -> J:
        """Preview client configuration. Requires dry_run=true and never applies it."""
        return call("setup", client=client, dry_run=dry_run)

    return server


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="mycevo-arsenal-mcp")
    parser.add_argument("--workspace-root", type=Path)
    args = parser.parse_args(argv)
    create_server(workspace=resolve_paths(args.workspace_root).workspace).run(
        transport="stdio", show_banner=False
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
