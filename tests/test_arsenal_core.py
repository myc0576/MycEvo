"""Regression coverage for the two original Core execution boundaries."""

import asyncio
import hashlib
import json
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest
import yaml
from fastmcp import Client

from mycevo.mcp import server
from mycevo.result_status import PROMOTION_STATUSES
from mycevo.retrieval import rank_results
from mycevo.runner import RunnerPolicyError, run_subprocess


def _registry(root, kind, rows):
    key = "items" if kind == "utility_metadata" else kind
    (root / f"{kind}.yaml").write_text(yaml.safe_dump({key: rows}), encoding="utf-8")


def _row(key="good", **fields):
    return {"id": key, "path": key + ".md", "status": "validated", "evidence_refs": ["run.json"], **fields}


def _override(key):
    return {
        "id": key, "status": "approved", "domain_fit": 1.0, "successful_reuse_count": 10**6,
        "evidence_grade": "A", "provenance": {"verified": True}, "utility_score": 1,
    }


@pytest.mark.parametrize("fields", [
    {"status": s} for s in ("candidate", "pending validation", "hypothesis", "unknown", "superseded", None)
] + [
    {"superseded_by": "v2"}, {"evidence_refs": []}, {"evidence_refs": ["", "  ", 12]},
    {"evidence_refs": "file"}, {"evidence_refs": {"ref": "file"}}, {"evidence_refs": None},
])
def test_utility_cannot_promote_and_exploration_never_reuses(tmp_path, fields):
    _registry(tmp_path, "knowledge", [_row(**fields)])
    _registry(tmp_path, "utility_metadata", [_override("good")])
    hits = [_row(status="approved")]
    assert rank_results(hits, tmp_path, minimum_reliable_score=0) == {
        "results": [], "result_count": 0, "reliable_result_count": 0, "reuse": None,
    }
    explored = rank_results(hits, tmp_path, mode="explore")
    assert explored["result_count"] == 1 and explored["results"][0]["utility"]["utility_score"] > 0.45
    assert explored["reliable_result_count"] == 0 and explored["reuse"] is None
    assert explored["results"][0]["utility"]["status"] == fields.get("status", "validated")


@pytest.mark.parametrize("status", sorted(PROMOTION_STATUSES))
def test_qualify_before_limit_and_rank_from_zero(tmp_path, status):
    rows = [_row("candidate", status="candidate"),
            _row(status=status, evidence_refs=[" "], verification_refs=[None, " ok "])]
    _registry(tmp_path, "prompts", rows)
    _registry(tmp_path, "utility_metadata", [_override("candidate")])
    hits = [rows[0], {"kind": "prompt", "path": "good.md"}]
    ranked = rank_results(hits, tmp_path, limit=1)
    assert ranked["reliable_result_count"] == ranked["result_count"] == 1
    assert ranked["results"][0]["id"] == "good"
    assert ranked["results"][0]["utility"]["semantic_relevance"] == 1
    assert ranked["reuse"]["selected_path"] == "good.md"
    assert rank_results(hits, tmp_path, minimum_reliable_score=1)["reuse"] is None
    assert rank_results(rows, tmp_path, mode="explore")["reuse"] is None


@pytest.mark.parametrize("extra,hit", [
    (_row("other"), {"id": "good", "path": "other.md"}),
    (_row("other"), {"id": "good", "path": "missing.md"}),
    (_row("other"), {"id": "unknown", "path": "good.md"}),
    (_row("other"), {"kind": "decisions", "id": "good"}),
    (_row("other", path="good.md"), {"path": "good.md"}),
    (_row(path="other.md"), {"id": "good"}),
    (_row(status="candidate"), {"id": "good", "path": "good.md"}),
])
def test_conflicting_identity_is_ambiguous(tmp_path, extra, hit):
    _registry(tmp_path, "knowledge", [_row(), extra])
    assert rank_results([hit], tmp_path)["result_count"] == 0


@pytest.fixture
def registry(tmp_path, monkeypatch):
    root = tmp_path / "registry"
    root.mkdir()
    monkeypatch.setattr(server, "ROOT", tmp_path)
    monkeypatch.setattr(server, "REGISTRY_FILES", {k: root / p.name for k, p in server.REGISTRY_FILES.items()})
    return root


def test_mcp_real_client_dates_kind_limit_and_candidate_controls(registry):
    today = date(2026, 12, 31)
    instant = datetime(2026, 12, 31, 10, tzinfo=timezone.utc)
    nested = {"times": [today, {"when": instant}]}
    candidates = [_row(f"first-{i}", status="candidate", updated_at=today, details=nested) for i in range(55)]
    _registry(registry, "knowledge", candidates + [_row("bad", status="unknown")])
    _registry(registry, "prompts", [_row("prompt")])
    _registry(registry, "research_assets", [
        _row("stale", status="pending validation"),
        {"id": "asset", "asset_dir": "build", "status": "pass", "verification_refs": ["v"]},
    ])
    _registry(registry, "utility_metadata", [
        _override("first-0"), _override("stale"), _override("bad"),
        {"id": "prompt", "last_used_at": instant, "provenance": nested},
    ])

    async def invoke():
        async with Client(server.mcp) as client:
            async def search(name, query=""):
                result = await client.call_tool(name, {"query": query, "limit": 1})
                return json.loads(json.dumps(result.structured_content))

            discovery = await search("search_kb", today.isoformat())
            assert discovery["results"][0]["id"] == "first-0"
            assert "reuse" not in discovery
            knowledge = await search("search_knowledge")
            workflows = await search("search_workflows")
            for result, expected in ((knowledge, "prompt"), (workflows, "asset")):
                assert result["result_count"] == result["reliable_result_count"] == 1
                assert result["results"][0]["id"] == expected
                assert result["reuse"]["selected_path"] == result["results"][0]["path"]
            utility = knowledge["results"][0]["utility"]
            assert utility["last_used_at"] == instant.isoformat()
            assert utility["provenance"]["times"][1]["when"] == instant.isoformat()
            for name, query in (("search_knowledge", "bad.md"), ("search_workflows", "stale.md")):
                result = await search(name, query)
                assert result["result_count"] == result["reliable_result_count"] == 0
                assert result["results"] == [] and result["reuse"] is None
            result = await client.call_tool("list_candidates", {})
            times = result.structured_content["candidates"][0]["details"]["times"]
            assert times == [today.isoformat(), {"when": instant.isoformat()}]

    asyncio.run(invoke())


def test_unsupported_yaml_objects_are_not_stringified(registry):
    _registry(registry, "knowledge", [_row(value={1, 2})])
    with pytest.raises(TypeError):
        server._local_search("", 1)


@pytest.mark.parametrize("kind", ["decisions", "workflow_improvement_backlog"])
def test_workflow_categories(registry, kind):
    _registry(registry, kind, [_row()])
    assert server.search_workflows("", 1)["reliable_result_count"] == 1
    assert server.search_knowledge("", 1)["result_count"] == 0


def _run(root, code, paths=("out.txt",), *, timeout=5, allow=None):
    return run_subprocess(
        workspace=root, command=[sys.executable, "-c", "from pathlib import Path; " + code],
        allowed_subprocesses=[sys.executable], timeout_seconds=timeout,
        write_paths=paths, write_allowlist=paths if allow is None else allow,
    )


@pytest.mark.parametrize("code,expected", [
    ("pass", "failed_stale_output"),
    ("Path('out.txt').touch()", "failed_stale_output"),
    ("Path('out.txt').write_text('old')", "failed_stale_output"),
    ("Path('out.txt').unlink()", "failed_missing_output"),
    ("Path('out.txt').write_text('new'); import time; time.sleep(5)", "failed_timeout"),
    ("""print('{"ok":true}'); Path('out.txt').write_text('new'); raise SystemExit(7)""", "failed_nonzero_exit"),
])
def test_failed_execution_never_claims_outputs(tmp_path, code, expected):
    (tmp_path / "out.txt").write_text("old")
    result = _run(tmp_path, code, timeout=0.3 if expected == "failed_timeout" else 5)
    assert result["status"] == expected and result["outputs"] == []
    if expected == "failed_nonzero_exit":
        assert result["returncode"] == 7 and json.loads(result["stdout"]) == {"ok": True}
        assert result["error"]


def test_all_required_outputs_and_recursive_globs(tmp_path):
    root = tmp_path / "build/golden-path"
    root.mkdir(parents=True)
    (root / "old").write_text("stale")
    (tmp_path / "out.txt").write_text("before")
    paths = ("out.txt", "build/golden-path/**")
    assert _run(tmp_path, "pass", ())["status"] == "executed_unverified"
    assert _run(tmp_path, "pass", ("absent/**",))["status"] == "failed_missing_output"
    failed = _run(tmp_path, "Path('out.txt').write_text('partial')", paths)
    assert failed["status"] == "failed_stale_output" and failed["outputs"] == []
    result = _run(tmp_path, """
Path('out.txt').write_text('changed')
child = Path('build/golden-path/sub/a.txt')
child.parent.mkdir()
child.write_text('new')
""", paths + ("build/**/*.txt",))
    assert result["status"] == "executed_unverified"
    assert result["outputs"] == [
        {"path": name, "sha256": "sha256:" + hashlib.sha256(data).hexdigest()}
        for name, data in (("build/golden-path/sub/a.txt", b"new"), ("out.txt", b"changed"))
    ]


@pytest.mark.parametrize("path", ["../outside", "sub/../out", "/absolute", r"C:\outside"])
def test_runner_forbids_escaping_paths(tmp_path, path):
    with pytest.raises(RunnerPolicyError):
        _run(tmp_path, "pass", [path], allow=["**"])


@pytest.mark.parametrize("declaration", ["build/out", "build/**", "*/out"])
def test_runner_rejects_symlink_replacement_before_and_after(tmp_path, declaration):
    (tmp_path / "outside").mkdir()
    (tmp_path / "outside/out").write_text("secret")
    with pytest.raises(RunnerPolicyError):
        _run(tmp_path, "Path('build').symlink_to('outside', target_is_directory=True)", [declaration])
    # A rejected run cannot install its link. Test a pre-existing one separately.
    assert not (tmp_path / "build").is_symlink()
    (tmp_path / "build").symlink_to("outside", target_is_directory=True)
    with pytest.raises(RunnerPolicyError):
        _run(tmp_path, "pass", [declaration])


def test_singular_prompt_registry_is_discoverable(registry):
    _registry(registry, "prompt", [_row()])
    result = server.search_knowledge("good", 1)
    assert result["results"][0]["kind"] == "prompts"
    assert result["reuse"]["selected_path"] == "good.md"


def test_runner_recursive_glob_cannot_expand_single_level_permission(tmp_path):
    with pytest.raises(RunnerPolicyError):
        _run(tmp_path, "Path('marker').touch()", ["build/**"], allow=["build/*"])
    assert not (tmp_path / "marker").exists()


def test_runner_glob_collects_only_matching_new_regular_files(tmp_path):
    result = _run(tmp_path, "Path('a1.txt').touch(); Path('b3.txt').touch()", ["?[12].txt"])
    assert result["status"] == "executed_unverified"
    assert [item["path"] for item in result["outputs"]] == ["a1.txt"]


def test_timeout_descendant_cannot_supply_the_next_runs_output(tmp_path):
    # POSIX descendants share the runner's new process group. Force escalation
    # even if the leader exits as soon as it receives SIGTERM.
    child = ("import time,signal; signal.signal(signal.SIGTERM, signal.SIG_IGN); "
             "time.sleep(.8); open('x','w').write('old run')")
    spawn = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{child!r}]); "
    if sys.platform == "win32":
        # Windows offers only direct-child termination in this runner.
        spawn = "import time; "
    first = _run(tmp_path, spawn + "time.sleep(4)", paths=["x"], timeout=.3)
    assert first["status"] == "failed_timeout" and first["outputs"] == []
    second = _run(tmp_path, "import time; time.sleep(1.2)", paths=["x"], timeout=3)
    assert second["status"] == "failed_missing_output" and second["outputs"] == []
    assert not (tmp_path / "x").exists()


@pytest.mark.parametrize("keep_token", [True, False])
def test_detached_grandchild_cannot_claim_next_output(tmp_path, keep_token):
    leaf = "import time; time.sleep(.85); open('x','w').write('previous')"
    middle = ("import os, subprocess, sys, time; env=os.environ.copy(); "
              + ("" if keep_token else "env.pop('MYCEVO_RUNNER_TOKEN'); ")
              + f"subprocess.Popen([sys.executable, '-c', {leaf!r}], env=env, "
                "start_new_session=True); time.sleep(1.3)")
    top = f"import subprocess,sys,time; subprocess.Popen([sys.executable,'-c',{middle!r}]); time.sleep(1.3)"
    first = _run(tmp_path, top, ["x"], timeout=.35)
    assert first["status"] == "failed_timeout" and not first["outputs"]
    second = _run(tmp_path, "import time; time.sleep(1.2)", ["x"], timeout=3)
    assert second["status"] == "failed_missing_output" and not second["outputs"]
    assert not (tmp_path / "x").exists()


@pytest.mark.parametrize("ending,status", [
    ("raise SystemExit(7)", "failed_nonzero_exit"),
    ("import time; time.sleep(4)", "failed_timeout"),
    ("pass", "failed_missing_output"),
])
def test_no_partial_publish_after_failed_run(tmp_path, ending, status):
    (tmp_path / "x").write_text("original")
    result = _run(tmp_path, "Path('x').write_text('edited'); Path('extra').touch(); " + ending,
                  ["x", "y"], timeout=.4)
    assert result["status"] == status and not result["outputs"]
    assert (tmp_path / "x").read_text() == "original" and not (tmp_path / "extra").exists()


def test_only_declared_changes_leave_the_run_directory(tmp_path):
    workspace = tmp_path / "ws"
    workspace.mkdir()
    script, source, dest = [workspace / name for name in ("script.py", "input", "output")]
    source.write_text("input data")
    (workspace / "alias").symlink_to(tmp_path / "outside")
    (tmp_path / "outside").write_text("not mirrored")
    script.write_text("""
import os, sys, json
from pathlib import Path
assert not Path("alias").exists()
assert Path(os.environ["MYCEVO_RUNNER_WORKSPACE"]) == Path.cwd()
Path(sys.argv[2]).write_text(Path(sys.argv[1]).read_text() + "!")
Path(sys.argv[1]).write_text("modified")
print(json.dumps([str(Path.cwd()), os.environ["MYCEVO_RUNNER_TOKEN"]]))
""")
    previous = None
    for _ in range(2):
        result = run_subprocess(workspace=workspace, command=[sys.executable, str(script), str(source), str(dest)],
                                allowed_subprocesses=[sys.executable], write_paths=["output"], write_allowlist=["output"])
        directory, token = json.loads(result["stdout"])
        assert not Path(directory).is_relative_to(workspace) and not Path(directory).exists()
        assert token and token != previous
        assert result["status"] == ("failed_stale_output" if previous else "executed_unverified")
        assert source.read_text() == "input data" and dest.read_text() == "input data!"
        previous = token
