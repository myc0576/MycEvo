"""Offline worker fixtures plus an explicit dual-transport live entry point."""

import asyncio
import json
import os
import sys
import tempfile
import time
from pathlib import Path

import pytest

from mycevo.arsenal import catalog, ledger, service
from mycevo.arsenal.adapters import criteria, protocol, runner
from tests.fixtures.arsenal_c.support import NAMES, check, cli, stdio

CONFIG = "MYCEVO_ARSENAL_BYO_CONFIG"


def clean(value, workspace):
    raw = service.compact(value)
    for fragment in ("/" + "Users/", "/" + "home/", str(workspace), str(Path.home()),
                     str(Path(sys.executable).parent)):
        assert fragment not in raw
    return value


async def live(workspace):
    """Run with python -m tests.test_arsenal_byo_adapters and an explicit config."""
    from fastmcp import Client

    transport = stdio(workspace, workspace)
    transport.env[CONFIG] = os.environ[CONFIG]
    async with Client(transport) as client:
        assert {t.name for t in await client.list_tools()} == NAMES

        async def call(channel, action, params, *args):
            start = time.monotonic()
            if channel == "cli":
                response = cli(workspace, workspace, action, *args)
            else:
                name = {"run": "run_builtin", "replay": "replay_bundle"}.get(action, action)
                result = await client.call_tool("arsenal_" + name, params)
                response = check(result.structured_content)
            clean(response, workspace)
            assert response["ok"], response
            return response["data"], round(time.monotonic() - start, 3)

        for engine, tool_id in runner.TOOLS.items():
            spec = catalog.describe(tool_id)
            doctors = []
            for channel in ("cli", "stdio"):
                data, seconds = await call(channel, "doctor", dict(environment_id=engine, probe=True),
                                           "--environment-id", engine, "--probe")
                row, = data["items"]
                assert row["status"] == "ready" and row["version"]
                doctors.append(row)
                print(json.dumps(dict(channel=channel, doctor=row, seconds=seconds)), flush=True)
            assert doctors[0] == doctors[1]
            for polarity, case in spec["controls"].items():
                params = dict(tool_id=tool_id, inputs=case["inputs"])
                args = (tool_id, "--inputs", json.dumps(case["inputs"]))
                plans, evaluations = [], []
                for channel in ("cli", "stdio"):
                    times = {}
                    plan, times["plan"] = await call(channel, "plan", params, *args)
                    plans.append(plan)
                    assert plan["executable"] and plan == plans[0]
                    digest = plan["plan_digest"]
                    receipt, times["run"] = await call(channel, "run", dict(params, plan_digest=digest),
                                                       *args, "--plan-digest", digest)
                    assert receipt["finding"] == case["expected_finding"]
                    rid = receipt["run_id"]
                    for ref in [*receipt["evidence_refs"], *receipt["falsification_refs"], receipt["provenance_ref"]]:
                        clean(ledger.get_evidence(workspace, ref), workspace)
                    evaluation = ledger.get_evidence(workspace, receipt["evidence_refs"][0])
                    evaluations.append(evaluation)
                    assert evaluation == evaluations[0]
                    metrics = evaluation["result"]["metrics"]
                    assert metrics["code"] == ("ok" if polarity == "positive" else criteria.NEGATIVE_CODES[engine])
                    for reader in (("cli", "stdio") if channel == "cli" else ("stdio",)):
                        verified, times[reader + "_verify"] = await call(reader, "verify", {"run_id": rid}, rid)
                        assert verified["integrity_ok"] and verified["controls_ok"]
                        replay, times[reader + "_replay"] = await call(reader, "replay", {"run_id": rid}, rid)
                        assert replay["match"] and replay["original_metrics"] == metrics
                        assert replay["original_digest"] == ledger.digest(evaluation["result"])
                    print(json.dumps(dict(engine=engine, channel=channel, polarity=polarity, run_id=rid,
                                          finding=receipt["finding"], metrics=metrics, plan_digest=digest,
                                          digest=replay["original_digest"], replay_digest=replay["replayed_digest"],
                                          evidence=receipt["evidence_refs"][0], provenance=receipt["provenance_ref"],
                                          seconds=times)), flush=True)
    assert {str(p.relative_to(workspace)) for p in workspace.rglob("*") if p.is_file()} == {
        ".mycevo/arsenal/ledger.sqlite3"
    }


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        asyncio.run(live(Path(directory)))


VERSIONS = dict(deepinv="0.5.0", mitsuba="3.9.1", coolprop="8.2.0",
                cantera="3.2.0", jacobian="0.23.0")
KEY = "MYCEVO_ARSENAL_ENV_MITSUBA_PYTHON"


@pytest.fixture(autouse=True)
def isolated(monkeypatch):
    monkeypatch.delenv(CONFIG, raising=False)
    for name in runner.TOOLS:
        monkeypatch.delenv(f"MYCEVO_ARSENAL_ENV_{name.upper()}_PYTHON", raising=False)


@pytest.fixture
def launcher(tmp_path):
    file = tmp_path / "bin" / "python"
    file.parent.mkdir()
    file.write_bytes(b"fixture")
    file.chmod(0o700)
    return str(file)


def request(engine, polarity="positive", **updates):
    tool = catalog.describe(runner.TOOLS[engine])
    return dict(tool_id=tool["tool_id"], inputs={**tool["controls"][polarity]["inputs"], **updates})


def invoke(workspace, action, **args):
    return clean(check(service.invoke(action, args, workspace=workspace)), workspace)


def configure(path, **entry):
    path.parent.mkdir(exist_ok=True, parents=True)
    path.write_text(json.dumps({"schema": "arsenal.byo_config.v1", "environments": {"mitsuba": entry}}))


def synthetic(engine, d):
    if engine == "deepinv":
        bad = d["adjoint"][0][1] != 0
        return dict(lhs=16., rhs=18. if bad else 16., initial=3.605551275463989,
                    final=.8698080786215777 if bad else .42291211445007937,
                    minimum=1.1012755296448713 if bad else .7543819539704313)
    if engine == "mitsuba":
        return dict(escaped=12229)
    if engine == "jacobian":
        return dict(rank=2, gram_trace=13, high=3., low=2.)
    if engine == "coolprop":
        return dict(h_j_kg=112655., s_j_kg_k=393., recovered_k=300., recovered_s=393.)
    return dict(equilibrium_k=2225.52, initial_h=-250000., final_h=-250000.,
                **{phase + "_" + e: .25 for phase in ("initial", "final") for e in "HONC"})


@pytest.fixture
def configured(launcher, monkeypatch):
    calls = []

    def execute(config, engine, cases, workspace):
        calls.append((engine, cases))
        return dict(engine_version=VERSIONS[engine], python_version="3.12.2",
                    measurements=[synthetic(engine, d) for d in cases])

    for engine in runner.TOOLS:
        monkeypatch.setenv(f"MYCEVO_ARSENAL_ENV_{engine.upper()}_PYTHON", launcher)
    monkeypatch.setattr(runner, "execute", execute)
    return calls


def test_discovery_and_paging(tmp_path):
    offline = catalog.list_tools()
    assert len(offline) == 17 and all(t["implementation"] == "builtin" for t in offline)
    ids = []
    offset = 0
    while offset is not None:
        page = invoke(tmp_path, "list", offset=offset, limit=100)["data"]
        ids.extend(row["tool_id"] for row in page["items"])
        offset = page["next_offset"]
    assert ids == sorted([t["tool_id"] for t in offline] + list(runner.TOOLS.values()))
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("engine", runner.TOOLS)
def test_unconfigured_and_closed_inputs(tmp_path, engine, monkeypatch):
    monkeypatch.setattr(runner, "execute", lambda *a: pytest.fail("unconfigured launch"))
    assert invoke(tmp_path, "doctor", probe=True, environment_id=engine)["data"]["items"][0]["status"] == "missing"
    assert not invoke(tmp_path, "plan", **request(engine))["data"]["executable"]
    assert invoke(tmp_path, "run", **request(engine))["code"] == "blocked"
    for field in ("python", "command", "env", "worker", "timeout_s", "PYTHONPATH"):
        assert invoke(tmp_path, "run", **request(engine, **{field: sys.executable}))["code"] == "invalid_input"
        assert invoke(tmp_path, "run", **request(engine), **{field: "x"})["code"] == "invalid_input"
    assert not list(tmp_path.iterdir())


@pytest.mark.parametrize("engine", runner.TOOLS)
@pytest.mark.parametrize("polarity", ["positive", "negative"])
def test_both_controls_and_portable_verification(tmp_path, configured, engine, polarity, monkeypatch):
    params = request(engine, polarity)
    result = invoke(tmp_path, "plan", **params)["data"]
    assert result["executable"] and result["runtime"]["engine_version"] == VERSIONS[engine]
    assert invoke(tmp_path, "run", **params, plan_digest="stale")["code"] == "blocked"
    receipt = invoke(tmp_path, "run", **params, plan_digest=result["plan_digest"])["data"]
    rid = receipt["run_id"]
    assert receipt["finding"] == (criteria.YES if polarity == "positive" else criteria.NO)
    assert bool(receipt["falsification_refs"]) == (polarity == "negative")
    assert len(configured[-1][1]) == 3
    prov = clean(ledger.get_evidence(tmp_path, receipt["provenance_ref"]), tmp_path)
    assert prov["runtime"] == [result["runtime"]]
    raw = clean(ledger.get_evidence(tmp_path, receipt["evidence_refs"][0]), tmp_path)
    expected = "ok" if polarity == "positive" else criteria.NEGATIVE_CODES[engine]
    assert raw["result"]["metrics"]["code"] == expected
    before = len(configured)
    assert invoke(tmp_path, "replay", run_id=rid)["data"]["match"]
    assert len(configured) == before + 2
    monkeypatch.delenv(f"MYCEVO_ARSENAL_ENV_{engine.upper()}_PYTHON")
    verified = invoke(tmp_path, "verify", run_id=rid)["data"]
    assert verified["integrity_ok"] and verified["controls_ok"]
    assert invoke(tmp_path, "replay", run_id=rid)["code"] == "blocked"
    assert len(configured) == before + 2


def test_configuration_priority_and_no_fallback(tmp_path, launcher, monkeypatch):
    local = tmp_path / ".mycevo/arsenal/byo_envs.json"
    configure(local, python=launcher)
    assert runner.configuration("mitsuba", tmp_path).source == "workspace_config"
    config = tmp_path / "explicit.json"
    configure(config, python=launcher, timeout_s=120, env={"OMP_NUM_THREADS": "2"})
    monkeypatch.setenv(CONFIG, str(config))
    assert runner.configuration("mitsuba", tmp_path) == runner.Config(launcher, "config_file",
                                                                     {"OMP_NUM_THREADS": "2"}, 120)
    monkeypatch.setenv(KEY, launcher)
    assert runner.configuration("mitsuba", tmp_path) == runner.Config(launcher, "env_var", {}, 30)
    monkeypatch.setenv(KEY, launcher + ";echo")
    assert invoke(tmp_path, "run", **request("mitsuba"))["code"] == "blocked"
    monkeypatch.delenv(KEY)
    config.write_text('{"schema":"arsenal.byo_config.v1","environments":{},"environments":{}}')
    assert invoke(tmp_path, "run", **request("mitsuba"))["code"] == "blocked"


@pytest.mark.parametrize("change", [
    {"timeout_s": 121}, {"timeout_s": 0}, {"timeout_s": True}, {"shell": False},
    *[{"env": {k: "1"}} for k in ("PYTHONPATH", "LD_PRELOAD", "DYLD_LIBRARY_PATH", "PYTHONSTARTUP",
                                   "HOME", "PATH", "DRJIT_LIBLLVM_PATH")],
    {"env": {"OMP_NUM_THREADS": "1;whoami"}}, {"env": {"OPENBLAS_NUM_THREADS": "0"}},
])
def test_forbidden_config(tmp_path, monkeypatch, launcher, change):
    configure(tmp_path / ".mycevo/arsenal/byo_envs.json", python=launcher, **change)
    monkeypatch.setattr(runner, "execute", lambda *a: pytest.fail("bad configuration reached worker"))
    assert invoke(tmp_path, "run", **request("mitsuba"))["code"] == "blocked"


def test_no_symlink_escape_or_shell(tmp_path, launcher, monkeypatch):
    link = tmp_path / "python"
    link.symlink_to(launcher)
    for name in (str(link), str(tmp_path), launcher + " $HOME", "python", str(tmp_path / "missing")):
        monkeypatch.setenv(KEY, name)
        with pytest.raises(ValueError):
            runner.configuration("mitsuba", tmp_path)
    monkeypatch.delenv(KEY)
    config = tmp_path / "file"
    configure(config, python=launcher)
    (tmp_path / ".mycevo/arsenal").mkdir(parents=True)
    (tmp_path / ".mycevo/arsenal/byo_envs.json").symlink_to(config)
    with pytest.raises(ValueError):
        runner.configuration("mitsuba", tmp_path)


@pytest.mark.parametrize("raw", [b'{"v":NaN}', b'{"v":Infinity}', b'{"v":1e999}',
                                 b'{"v":{"x":1,"x":2}}', b'{}{}', b'[]', b'\xff', b'{"a":"\\ud800"}'])
def test_invalid_wire(raw):
    with pytest.raises(ValueError):
        runner.strict_object(raw)


def worker(monkeypatch, tmp_path, source, timeout=3):
    script = tmp_path / "fixture.py"
    script.write_text("import sys, json, os, time\njson.load(sys.stdin)\n" + source)
    monkeypatch.setattr(runner, "WORKER", script)
    config = runner.Config(sys.executable, "env_var", {}, timeout)
    return runner.execute(config, "mitsuba", [], tmp_path)


def test_child_isolation(monkeypatch, tmp_path):
    monkeypatch.setenv("PRIVATE_TEST", "secret")
    monkeypatch.setenv("TMPDIR", str(tmp_path))
    result = worker(monkeypatch, tmp_path, """
assert sys.flags.isolated and sys.flags.no_site
assert not {'PYTHONPATH', 'PRIVATE_TEST', 'PATH'} & os.environ.keys()
assert all(os.environ[key] == os.getcwd() for key in ('TMPDIR','HOME','MPLCONFIGDIR','DRJIT_CACHE_DIR'))
assert os.getpid() == os.getsid(0)
print(json.dumps(dict(cwd=os.getcwd())))
""")
    cwd = Path(result["cwd"])
    assert not cwd.is_relative_to(tmp_path) and not cwd.exists()


@pytest.mark.parametrize("source", ["print('x' * 1048577)", "sys.exit(9)", "print('invalid')"])
def test_bounded_pipe_and_exit(monkeypatch, tmp_path, source):
    with pytest.raises(ValueError):
        worker(monkeypatch, tmp_path, source)


@pytest.mark.parametrize("crash", [False, True])
def test_group_cleanup(tmp_path, monkeypatch, crash):
    marker = tmp_path / "orphan"
    source = f"""
import signal
signal.signal(signal.SIGTERM, signal.SIG_IGN)
if os.fork() == 0:
    time.sleep(.7)
    open({str(marker)!r}, 'w').close()
    os._exit(0)
if {crash}:
    sys.exit(3)
time.sleep(60)
"""
    with pytest.raises(ValueError if crash else TimeoutError):
        worker(monkeypatch, tmp_path, source, timeout=.25)
    time.sleep(.8)
    assert not marker.exists()


@pytest.mark.parametrize("fault", ["timeout", "crash", "extra", "text", "version", "incompatible"])
def test_no_downgrade_or_private_errors(tmp_path, configured, monkeypatch, fault):
    execute = runner.execute

    def faulty(config, engine, cases, workspace):
        obj = execute(config, engine, cases, workspace)
        if fault in ("version", "incompatible"):
            obj["engine_version"] = str(tmp_path) if fault == "version" else "0.1.0"
        elif cases:
            if fault == "timeout":
                raise TimeoutError(str(tmp_path))
            if fault == "crash":
                raise RuntimeError(str(tmp_path))
            obj["measurements"][0]["escaped" if fault == "text" else "extra"] = str(tmp_path)
        return obj

    monkeypatch.setattr(runner, "execute", faulty)
    result = invoke(tmp_path, "run", **request("mitsuba"))
    if fault == "incompatible":
        assert result["code"] == "blocked"
        return
    assert result["code"] == ("failed_timeout" if fault == "timeout" else "failed")
    assert result["data"]["finding"] == "not_evaluated"
    for ref in result["data"].get("evidence_refs", []):
        assert clean(ledger.get_evidence(tmp_path, ref), tmp_path)["kind"] == "diagnostic"


def test_replay_detects_changed_measurement(tmp_path, configured, monkeypatch):
    rid = invoke(tmp_path, "run", **request("mitsuba"))["data"]["run_id"]
    execute = runner.execute

    def changed(*args):
        data = execute(*args)
        for raw in data["measurements"]:
            raw["escaped"] += 1
        return data

    monkeypatch.setattr(runner, "execute", changed)
    result = invoke(tmp_path, "replay", run_id=rid)
    assert result["code"] == "replay_mismatch" and result["data"]["match"] is False


@pytest.mark.parametrize("attack", ["runtime", "criterion", "measurements", "controls", "witness"])
def test_verify_rejects_tampering(tmp_path, configured, monkeypatch, attack):
    receipt = invoke(tmp_path, "run", **request("mitsuba", "negative"))["data"]
    get = ledger.get_evidence

    def tampered(ws, ref):
        obj = get(ws, ref)
        if attack == "runtime" and obj["kind"] == "provenance":
            obj["runtime"][0]["executable_digest"] = str(tmp_path)
        elif obj["kind"] == "evaluation" and attack != "runtime":
            obj["result"][attack] = {}
        return obj

    monkeypatch.setattr(ledger, "get_evidence", tampered)
    monkeypatch.setattr(runner, "execute", lambda *a: pytest.fail("verify launched worker"))
    assert invoke(tmp_path, "verify", run_id=receipt["run_id"])["code"] == "integrity_error"


@pytest.mark.parametrize(("engine", "changes", "code"), [
    ("jacobian", {"claimed_singular_values": [2, 1]}, "singular_value_mismatch"),
    ("coolprop", {"work_j_kg": 100}, "energy_nonclosure"),
    ("coolprop", {"claimed_h_j_kg": 3000}, "state_mismatch"),
    ("mitsuba", {"tau": 2}, "transmission_mismatch"),
])
def test_alternative_counterexamples(tmp_path, configured, engine, changes, code):
    receipt = invoke(tmp_path, "run", **request(engine, **changes))["data"]
    assert receipt["finding"] == "contradicted"
    assert ledger.get_evidence(tmp_path, receipt["evidence_refs"][0])["result"]["metrics"]["code"] == code


def test_bad_control_prevents_finding(tmp_path, configured, monkeypatch):
    execute = runner.execute

    def failed_control(*args):
        data = execute(*args)
        if data["measurements"]:
            data["measurements"][2]["escaped"] = 0
        return data

    monkeypatch.setattr(runner, "execute", failed_control)
    result = invoke(tmp_path, "run", **request("mitsuba"))
    assert result["code"] == "control_failed"
    assert result["data"]["finding"] == "not_evaluated"
    assert not result["data"]["falsification_refs"]


def test_tolerant_replay_and_crash(tmp_path, configured, monkeypatch):
    rid = invoke(tmp_path, "run", **request("coolprop"))["data"]["run_id"]
    execute = runner.execute

    def changed(*args):
        data = execute(*args)
        for raw in data["measurements"]:
            raw["h_j_kg"] += 1e-7
        return data

    monkeypatch.setattr(runner, "execute", changed)
    data = invoke(tmp_path, "replay", run_id=rid)["data"]
    assert data["match"] and data["original_digest"] != data["replayed_digest"]

    def crash(config, engine, cases, workspace):
        if cases:
            raise TimeoutError
        return execute(config, engine, cases, workspace)

    monkeypatch.setattr(runner, "execute", crash)
    result = invoke(tmp_path, "replay", run_id=rid)
    assert result["code"] == "failed_timeout" and result["data"]["finding"] == "not_evaluated"


def test_element_conservation_and_hp(tmp_path, configured, monkeypatch):
    execute = runner.execute

    def changed(*args):
        data = execute(*args)
        if data["measurements"]:
            actual = data["measurements"][0]
            actual["final_N"] += .01
            actual["final_h"] += 10
        return data

    monkeypatch.setattr(runner, "execute", changed)
    result = invoke(tmp_path, "run", **request("cantera", claimed_k=2226))
    assert result["data"]["finding"] == "contradicted"
    metrics = ledger.get_evidence(tmp_path, result["data"]["evidence_refs"][0])["result"]["metrics"]
    assert metrics["code"] == "element_imbalance" and metrics["violations"] == 2
