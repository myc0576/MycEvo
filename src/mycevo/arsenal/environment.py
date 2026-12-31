"""Read-only discovery and explicit, host-bound isolated adapter probes."""

from __future__ import annotations

import os
import platform
import re
import shutil
from copy import deepcopy
from importlib import metadata
from pathlib import Path
from typing import Any

from packaging.specifiers import SpecifierSet
from packaging.version import InvalidVersion, Version

from .contracts import resources

J = dict[str, Any]


def describe_environment(environment_id: str) -> J:
    if not isinstance(environment_id, str):
        raise ValueError("invalid_input")
    return deepcopy(resources("environment")[environment_id])


def _probe(spec: J, enabled: bool) -> tuple[str, str | None, str]:
    target, kind = spec["target"], spec["probe_kind"]
    version = None
    try:
        if kind == "builtin":
            version = platform.python_version()
        elif not enabled:
            return "unprobed", None, "Probe disabled."
        elif kind == "external_profile":
            return "unprobed", None, "Independent profile required."
        elif kind == "distribution":
            version = metadata.version(target)
            if not version or not re.fullmatch(r"[a-zA-Z0-9.+_-]{1,64}", version):
                return "unprobed", None, "Distribution version unavailable."
        elif not shutil.which(target):
            return "missing", None, "Executable absent from PATH."
        if spec["version_spec"]:
            if not version:
                return "unprobed", None, "Version cannot be checked without execution."
            if Version(version) not in SpecifierSet(spec["version_spec"]):
                return "incompatible", version, "Outside declared version range."
    except metadata.PackageNotFoundError:
        return "missing", None, "Distribution metadata absent."
    except (OSError, InvalidVersion, UnicodeError, KeyError):
        return "unprobed", None, "Metadata unavailable or invalid."
    return "ready", version, "Declared discovery checks met."


def doctor(*, probe: bool = False, environment_id: str | None = None,
           workspace: Path | None = None) -> list[J]:
    from .adapters import protocol

    if type(probe) is not bool:
        raise ValueError("invalid_input")
    specs = ([describe_environment(environment_id)] if environment_id is not None
             else resources("environment").values())
    rows = []
    for spec in specs:
        engine = spec["environment_id"]
        # Retain the workspace-free metadata discovery API for offline clients.
        # CLI/MCP always bind a workspace and never use host packages for adapters.
        bound = (workspace is not None or "MYCEVO_ARSENAL_BYO_CONFIG" in os.environ
                 or f"MYCEVO_ARSENAL_ENV_{engine.upper()}_PYTHON" in os.environ)
        if probe and bound and engine in protocol.ENGINE_VERSIONS:
            status, runtime = protocol.probe(spec, workspace)
            rows.append({"environment_id": engine, "profile": spec["profile"], "engine": spec["engine"],
                         "capabilities": spec["capabilities"].copy(), "status": status, "reason": status,
                         "version": runtime.get("engine_version"), "config_source": "none", **runtime})
            continue
        status, version, reason = _probe(spec, probe)
        rows.append(dict(environment_id=spec["environment_id"], profile=spec["profile"],
                         engine=spec["engine"], status=status, version=version,
                         reason=reason, capabilities=spec["capabilities"].copy()))
    return rows
