import json

import pytest

from mycevo import cli as product
from mycevo.arsenal import cli, service
from tests.fixtures.arsenal_c import doubles
from tests.fixtures.arsenal_c.support import ENERGY, inject


@pytest.mark.parametrize("args", [
    [], ["not-a-command"], ["setup", "--client", "codex"], ["setup", "--dry", "--client", "cursor"],
    ["run", ENERGY, "--inputs", '{"a":0,"a":1}'], ["run", ENERGY, "--inputs", "NaN"],
    ["run", ENERGY, "--inputs", "{"], ["run", ENERGY, "--inputs", " " * 65537 + "{}"],
    ["list", "--workspace-root", "/private/different"], ["list", "--offset", "x"],
])
def test_cli_parse_failures_are_compact(args, capsys, tmp_path):
    assert cli.main([*args, "--json"], workspace=tmp_path) == 2
    output = capsys.readouterr()
    assert not output.err and output.out == service.compact(service.error("invalid_input")) + "\n"


@pytest.mark.parametrize("code", sorted(service.ERRORS))
def test_exit_status(code, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(service, "invoke", lambda *args, **kwargs: service.error(code))
    expected = 2 if code in {"invalid_input", "not_found", "blocked", "revision_conflict"} else 1
    assert cli.main(["list", "--json"], workspace=tmp_path) == expected
    assert json.loads(capsys.readouterr().out)["code"] == code


def test_global_workspace_binding_and_help(monkeypatch, tmp_path, capsys):
    inject(monkeypatch)
    assert product.main(["--help"]) == 0
    assert "arsenal" in capsys.readouterr().out
    ws = tmp_path / "中文 路径"
    assert product.main(["--workspace-root", str(ws), "arsenal", "run", ENERGY, "--inputs",
                         json.dumps(doubles.NEGATIVE), "--json"]) == 0
    receipt = json.loads(capsys.readouterr().out)["data"]
    assert receipt["finding"] == "contradicted"
    assert doubles.load_receipt(ws, receipt["run_id"]) == receipt
