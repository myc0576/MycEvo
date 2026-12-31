"""Constrained subprocess runner boundary for external MycEvo plugins."""

from __future__ import annotations

import hashlib
import os
import signal
import subprocess
import time
from fnmatch import fnmatchcase
from pathlib import Path, PureWindowsPath
from typing import Any, Iterator, Sequence


class RunnerPolicyError(ValueError):
    pass


def _parts(value: str) -> tuple[str, ...]:
    path = Path(value)
    windows = PureWindowsPath(value)
    if not path.parts or path.anchor or windows.anchor or ".." in windows.parts or ".." in path.parts:
        raise RunnerPolicyError(f"path is outside declared capability: {value}")
    return path.parts


def _matches(parts: tuple[str, ...], pattern: tuple[str, ...]) -> bool:
    """Match from the workspace root. Only ** may span directories."""
    if parts == pattern:
        return True
    if not pattern:
        return not parts
    if pattern[0] == "**":
        return _matches(parts, pattern[1:]) or bool(parts and _matches(parts[1:], pattern))
    if not parts or parts[0] == "**":
        return False
    return fnmatchcase(parts[0], pattern[0]) and _matches(parts[1:], pattern[1:])


def _no_link(path: Path) -> None:
    if path.is_symlink():
        raise RunnerPolicyError(f"symbolic link outside declared capability: {path}")


def validate_paths(root: Path, paths: Sequence[str], patterns: Sequence[str]) -> list[Path]:
    checked: list[Path] = []
    for value in paths:
        parts = _parts(value)
        if not any(_matches(parts, _parts(pattern)) for pattern in patterns):
            raise RunnerPolicyError(f"path is outside declared capability: {value}")
        candidate = root
        for part in parts:
            candidate = candidate / part
            _no_link(candidate)
        checked.append(candidate)
    return checked


def _files(directory: Path, parts: tuple[str, ...]) -> Iterator[Path]:
    """Walk matching components without traversing a symlink, even for terminal **."""
    if not parts:
        if directory.is_file():
            yield directory
        return
    if not directory.is_dir():
        return
    head, rest = parts[0], parts[1:]
    if not any(char in head for char in "*?["):
        child = directory / head
        _no_link(child)
        yield from _files(child, rest)
        return
    if head == "**" and rest:
        yield from _files(directory, rest)
    for child in directory.iterdir():
        if not fnmatchcase(child.name, head):
            continue
        _no_link(child)
        if head == "**" and child.is_dir():
            yield from _files(child, parts)
        elif head != "**" or not rest:
            yield from _files(child, rest)


def _snapshot(
    root: Path, declarations: Sequence[str], allowlist: Sequence[str]
) -> list[dict[str, str]]:
    _no_link(root)
    if root.resolve() != root:
        raise RunnerPolicyError("workspace moved outside declared capability")
    validate_paths(root, declarations, allowlist)
    snapshots = []
    for declaration in declarations:
        files = {}
        for path in _files(root, _parts(declaration)):
            relative = path.relative_to(root).as_posix()
            validate_paths(root, [relative], allowlist)
            files[relative] = _hash_file(path)
        snapshots.append(files)
    return snapshots


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return f"sha256:{digest.hexdigest()}"


def _stop_timed_out(proc: subprocess.Popen[str]) -> None:
    try:
        if os.name != "posix":
            proc.kill()
            return
        # The group may still have writers even after its leader exits. Don't
        # reap the leader (and release its PID) before signalling the group.
        try:
            os.killpg(proc.pid, signal.SIGTERM)
            time.sleep(0.1)
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except PermissionError:
                # macOS reports EPERM for a group containing only zombies.
                # Reap the leader and require the group to be gone or killable.
                if proc.poll() is None:
                    raise
                os.killpg(proc.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass
    finally:
        proc.wait()


def run_subprocess(
    *,
    workspace: Path,
    command: Sequence[str],
    read_paths: Sequence[str] = (),
    write_paths: Sequence[str] = (),
    read_allowlist: Sequence[str] = (),
    write_allowlist: Sequence[str] = (),
    allowed_subprocesses: Sequence[str] = (),
    network: bool = False,
    timeout_seconds: int = 300,
) -> dict[str, Any]:
    """Run one explicitly declared command and return an unverified receipt."""

    if not command or command[0] not in set(allowed_subprocesses):
        raise RunnerPolicyError("subprocess is not declared by plugin capabilities")
    if network:
        raise RunnerPolicyError("network execution is not enabled by the local runner")
    workspace = workspace.resolve()
    workspace.mkdir(parents=True, exist_ok=True)
    validate_paths(workspace, read_paths, read_allowlist)
    before = _snapshot(workspace, write_paths, write_allowlist)
    outputs = []
    started = time.time()
    try:
        with subprocess.Popen(
            list(command), cwd=workspace, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, errors="replace", start_new_session=os.name == "posix",
            env={**os.environ, "MYCEVO_RUNNER_WORKSPACE": str(workspace)},
        ) as proc:
            try:
                stdout, stderr = proc.communicate(timeout=timeout_seconds)
            except subprocess.TimeoutExpired:
                _stop_timed_out(proc)
                raise
            completed = subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)
        if completed.returncode:
            status = "failed_nonzero_exit"
            error = f"subprocess exited with code {completed.returncode}"
        else:
            after = _snapshot(workspace, write_paths, write_allowlist)
            changed = [
                {name: sha for name, sha in new.items() if old.get(name) != sha}
                for old, new in zip(before, after)
            ]
            if not all(after):
                status = "failed_missing_output"
                error = "a required output is missing"
            elif not all(changed):
                status = "failed_stale_output"
                error = "a required output has no new or changed files"
            else:
                status = "executed_unverified"
                error = None
                files = {name: sha for group in changed for name, sha in group.items()}
                outputs = [{"path": name, "sha256": files[name]} for name in sorted(files)]
    except subprocess.TimeoutExpired as exc:
        completed = None
        status = "failed_timeout"
        error = str(exc)
    return {
        "status": status,
        "command": list(command),
        "workspace": str(workspace),
        "returncode": completed.returncode if completed else None,
        "stdout": completed.stdout if completed else "",
        "stderr": completed.stderr if completed else "",
        "error": error,
        "outputs": outputs,
        "duration_seconds": round(time.time() - started, 6),
    }
