import subprocess

import pytest

from mycevo.arsenal import environment


DISTRIBUTIONS = dict(cantera="cantera", coolprop="CoolProp", pot="POT", openpiv="openpiv",
                     pylops="pylops", deepinv="deepinv", mitsuba="mitsuba", cadquery="cadquery",
                     gmsh="gmsh", dolfinx="fenics-dolfinx", pybamm="pybamm", salib="SALib")
EXECUTABLES = dict(openfoam="foamVersion", freecad="FreeCADCmd")
EXTERNAL = {"openpaso", "jacobian", "tooluniverse"}


def test_only_declared_probes(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    packages, paths = [], []
    monkeypatch.setattr(subprocess, "Popen", lambda *a, **kw: pytest.fail("spawned"))
    monkeypatch.setattr(environment.metadata, "version", lambda x: packages.append(x) or "3.0")
    monkeypatch.setattr(environment.shutil, "which", lambda x: paths.append(x) or "/private/exe")
    rows = environment.doctor()
    assert not packages and not paths
    keys = sorted(set(DISTRIBUTIONS) | set(EXECUTABLES) | EXTERNAL | {"core"})
    assert [r["environment_id"] for r in rows] == keys
    for row in rows:
        assert set(row) == {"environment_id", "profile", "engine", "status", "version", "reason", "capabilities"}
        key = row["environment_id"]
        assert row["status"] == ("ready" if key == "core" else "unprobed")
        spec = environment.describe_environment(key)
        assert spec["profile"] == ("core" if key == "core" else "byo")
        if key in EXTERNAL:
            assert spec["probe_kind"] == "external_profile"
        row["capabilities"].clear()
    for row in environment.doctor(probe=True):
        assert row["capabilities"]
        assert row["status"] == ("unprobed" if row["environment_id"] in EXTERNAL else "ready")
        assert "/private" not in str(row)
    assert sorted(packages) == sorted(DISTRIBUTIONS.values())
    assert sorted(paths) == sorted(EXECUTABLES.values())
    assert not list(tmp_path.iterdir())


def test_missing_unknown_and_incompatible(monkeypatch):
    def missing(name):
        raise environment.metadata.PackageNotFoundError(name)

    monkeypatch.setattr(environment.metadata, "version", missing)
    monkeypatch.setattr(environment.shutil, "which", lambda _: None)
    for key in [*DISTRIBUTIONS, *EXECUTABLES]:
        assert environment.doctor(probe=True, environment_id=key)[0]["status"] == "missing"
    assert environment.doctor(probe=True, environment_id="core")[0]["status"] == "ready"
    with pytest.raises(KeyError):
        environment.doctor(environment_id="../../x")
    with pytest.raises(ValueError, match="^invalid_input$"):
        environment.doctor(probe=1)
    original = environment.describe_environment
    monkeypatch.setattr(environment, "describe_environment",
                        lambda name: dict(original(name), version_spec=">=3"))
    monkeypatch.setattr(environment.metadata, "version", lambda name: "2.0")
    assert environment.doctor(probe=True, environment_id="cantera")[0]["status"] == "incompatible"
    monkeypatch.setattr(environment.metadata, "version", lambda name: "unknown")
    monkeypatch.setattr(environment.shutil, "which", lambda name: "/private/exe")
    for key in ("openfoam", "cantera"):
        assert environment.doctor(probe=True, environment_id=key)[0]["status"] == "unprobed"
