"""Adapter identity, version binding and strict worker response checks."""

from __future__ import annotations

import re

from packaging.specifiers import SpecifierSet

from . import runner
from .runner import require

VERSION = "1.1.0"
ENGINE_VERSIONS = {
    "cantera": ">=3.1,<4", "deepinv": "~=0.5.0", "mitsuba": ">=3.9,<4",
    "coolprop": ">=7,<9", "jacobian": "~=0.23.0",
}
SOURCES = {"env_var", "config_file", "workspace_config"}
IDENTITY = ("environment_id", "engine_version", "python_version", "adapter_version", "executable_digest")


def binding(runtime):
    return {key: runtime[key] for key in IDENTITY}


class RuntimeDrift(ValueError):
    def __init__(self, current):
        super().__init__("failed")
        self.current = binding(current)


def _version(value):
    require(type(value) is str and re.fullmatch(r"[0-9]{1,5}(?:\.[0-9]{1,5}){1,3}", value))
    return value


def validate_runtime(spec, runtime, *, recorded=False):
    require(type(runtime) is dict and set(runtime) == {
        "environment_id", "engine", "engine_version", "python_version", "adapter_version",
        "executable_digest", "config_source",
    })
    require(runtime["environment_id"] == spec["environment_id"] and runtime["engine"] == spec["engine"])
    require(runtime["config_source"] in SOURCES)
    adapter = _version(runtime["adapter_version"])
    require(recorded or adapter == VERSION)
    # Old receipts remain verifiable offline, but their path-only digests
    # cannot match the current executable binding during a live replay.
    digest_length = 16 if recorded and adapter == "1.0.0" else 64
    require(re.fullmatch(f"[0-9a-f]{{{digest_length}}}", runtime["executable_digest"]))
    engine_version = _version(runtime["engine_version"])
    require(engine_version in SpecifierSet(ENGINE_VERSIONS[spec["environment_id"]]))
    require(engine_version in SpecifierSet(spec["version_spec"]))
    require(_version(runtime["python_version"]) in SpecifierSet(">=3.10,<4"))


def _response(spec, config, workspace, cases):
    engine = spec["environment_id"]
    digest = config.digest
    obj = runner.execute(config, engine, cases, workspace)
    if obj in ({"status": "missing"}, {"status": "incompatible"}):
        return obj["status"], {}, []
    require(set(obj) == {"engine_version", "python_version", "measurements"})
    measurements = obj["measurements"]
    require(type(measurements) is list and len(measurements) == len(cases))
    runtime = dict(environment_id=engine, engine=spec["engine"], config_source=config.source,
                   executable_digest=digest, adapter_version=VERSION,
                   engine_version=_version(obj["engine_version"]), python_version=_version(obj["python_version"]))
    after = config.digest
    if after != digest:
        raise RuntimeDrift({**runtime, "executable_digest": after})
    try:
        validate_runtime(spec, runtime)
    except ValueError:
        return "incompatible", runtime, []
    return "ready", runtime, measurements


def probe(spec, workspace):
    try:
        config = runner.configuration(spec["environment_id"], workspace)
        if config is None:
            return "missing", {}
    except (OSError, ValueError, KeyError, TypeError, RuntimeError):
        return "invalid_config", {}
    try:
        status, runtime, _ = _response(spec, config, workspace, [])
        return status, runtime
    except TimeoutError:
        return "failed_timeout", {}
    except Exception:
        return "failed", {}


def evaluate(workspace, tool, inputs, spec, runtime):
    from .criteria import reconstruct

    try:
        config = runner.configuration(spec["environment_id"], workspace)
        require(config is not None)
        digest = config.digest
        if digest != runtime["executable_digest"]:
            raise RuntimeDrift({**runtime, "executable_digest": digest})
        cases = [inputs, tool["controls"]["positive"]["inputs"], tool["controls"]["negative"]["inputs"]]
        status, current, observations = _response(spec, config, workspace, cases)
        if current and binding(current) != binding(runtime):
            raise RuntimeDrift(current)
        require(status == "ready")
        raw = dict(zip(("actual", "positive", "negative"), observations))
        return reconstruct(tool, inputs, raw)
    except (RuntimeDrift, TimeoutError):
        raise
    except Exception as exc:
        if isinstance(exc, ValueError) and str(exc) == "control_failed":
            raise
        raise ValueError("failed") from None
