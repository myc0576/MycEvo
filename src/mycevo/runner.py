"""Constrained subprocess runner boundary for external MycEvo plugins."""

from __future__ import annotations

import hashlib
import os
import shutil
import signal
import stat
import subprocess
import sys
import tempfile
import time
import uuid
from contextlib import ExitStack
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


def _detached_descendants(leader: int) -> set[int]:
    """Best-effort discovery before group termination reparents descendants."""
    try:
        rows = subprocess.check_output(
            ["/bin/ps", "-ax", "-o", "pid=,ppid=,pgid="], timeout=1, stderr=subprocess.DEVNULL,
        )
        processes = [tuple(map(int, line.split())) for line in rows.splitlines()]
        family = {leader}
        while children := {pid for pid, parent, _ in processes if parent in family} - family:
            family.update(children)
        return {pid for pid, _, group in processes if pid in family and group != leader and pid != leader}
    except (OSError, subprocess.SubprocessError, ValueError):
        return set()


def _signal_owned(pids: set[int], token: str, sig: int) -> None:
    # Check only descendants found above, and recheck ownership before KILL.
    marker = f"MYCEVO_RUNNER_TOKEN={token}".encode()
    for pid in pids:
        try:
            if sys.platform == "darwin":
                data = subprocess.check_output(
                    ["/bin/ps", "-Eww", "-p", str(pid), "-o", "command="],
                    stderr=subprocess.DEVNULL, timeout=1,
                ).split()
            else:
                data = Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")
            if marker in data:
                os.kill(pid, sig)
        except (OSError, subprocess.SubprocessError):
            continue


def _stop_failed(proc: subprocess.Popen[str], token: str) -> None:
    try:
        if os.name != "posix":
            proc.kill()
            return
        detached = _detached_descendants(proc.pid)
        _signal_owned(detached, token, signal.SIGTERM)
        # Isolation, not successful signal delivery, determines output ownership.
        try:
            os.killpg(proc.pid, signal.SIGTERM)
        except ProcessLookupError:
            pass
        try:
            time.sleep(0.1)
            _signal_owned(detached, token, signal.SIGKILL)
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


def _mirror(source: Path, target: Path) -> None:
    # Skip links, devices, FIFOs and sockets. Copy regular files, never hard-link.
    for entry in source.iterdir():
        kind = entry.lstat().st_mode
        dest = target / entry.name
        if stat.S_ISDIR(kind):
            dest.mkdir()
            _mirror(entry, dest)
        elif stat.S_ISREG(kind):
            shutil.copy2(entry, dest, follow_symlinks=False)


def _isolated_command(command: Sequence[str], workspace: Path, run_dir: Path) -> list[str]:
    args = []
    for arg in command:
        arg = os.fspath(arg)
        flag, sep, value = arg.partition("=") if arg.startswith("-") else ("", "", arg)
        path = Path(value)
        if path.is_absolute():
            # Recognize aliases such as macOS /tmp without following links
            # beneath the workspace when choosing the mirrored argument.
            absolute = path
            for ancestor in (*reversed(path.parents), path):
                if ancestor == workspace or ancestor.resolve() == workspace:
                    absolute = workspace / path.relative_to(ancestor)
                    break
            if absolute.is_relative_to(workspace):
                relative = absolute.relative_to(workspace)
                if ".." in relative.parts:
                    raise RunnerPolicyError("absolute argument escapes the run directory")
                arg = flag + sep + str(run_dir / relative)
        args.append(arg)
    return args


def _publish(workspace: Path, run_dir: Path, files: dict[str, str], allowlist: Sequence[str]) -> None:
    # Prepare every file and check the snapshot hash before publishing any.
    # A new inode prevents a late writer with an open fd changing the receipt.
    pending = []
    with ExitStack() as cleanup:
        for name, digest in sorted(files.items()):
            source, = validate_paths(run_dir, [name], allowlist)
            target, = validate_paths(workspace, [name], allowlist)
            if target.exists() and not target.is_file():
                raise RunnerPolicyError("output would replace a directory")
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=target.parent, delete=False) as stream:
                staged = Path(stream.name)
                cleanup.callback(staged.unlink, missing_ok=True)
                with source.open("rb") as data:
                    mode = os.fstat(data.fileno()).st_mode
                    if not stat.S_ISREG(mode):
                        raise RunnerPolicyError("output is not a regular file")
                    shutil.copyfileobj(data, stream)
            if _hash_file(staged) != digest:
                raise RunnerPolicyError("output changed during publication")
            staged.chmod(mode & 0o777)
            pending.append((staged, target))
        for staged, target in pending:
            os.replace(staged, target)


def _execute(command: Sequence[str], run_dir: Path, timeout: float) -> subprocess.CompletedProcess[str]:
    # Scope the token to the child environment. The caller never inherits it.
    env = {**os.environ, "MYCEVO_RUNNER_WORKSPACE": str(run_dir), "PWD": str(run_dir),
           "MYCEVO_RUNNER_TOKEN": uuid.uuid4().hex}
    with subprocess.Popen(
        command, cwd=run_dir, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
        text=True, errors="replace", start_new_session=os.name == "posix", env=env,
    ) as proc:
        try:
            stdout, stderr = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            _stop_failed(proc, env["MYCEVO_RUNNER_TOKEN"])
            raise
        if proc.returncode:
            _stop_failed(proc, env["MYCEVO_RUNNER_TOKEN"])
        return subprocess.CompletedProcess(proc.args, proc.returncode, stdout, stderr)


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
    for pattern in write_allowlist:
        _parts(pattern)
    before = _snapshot(workspace, write_paths, write_allowlist)
    parent = Path(tempfile.gettempdir()).resolve()
    if parent.is_relative_to(workspace):
        parent = workspace.parent
    if parent.is_relative_to(workspace):
        raise RunnerPolicyError("no isolated directory outside workspace")
    outputs = []
    started = time.time()
    try:
        with tempfile.TemporaryDirectory(prefix="mycevo-run-", dir=parent) as temp:
            run_dir = Path(temp)
            _mirror(workspace, run_dir)
            if _snapshot(run_dir, write_paths, write_allowlist) != before:
                raise RunnerPolicyError("workspace changed during input copy")
            args = _isolated_command(command, workspace, run_dir)
            completed = _execute(args, run_dir, timeout_seconds)
            if completed.returncode:
                status = "failed_nonzero_exit"
                error = f"subprocess exited with code {completed.returncode}"
            else:
                after = _snapshot(run_dir, write_paths, write_allowlist)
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
                    files = {name: sha for group in changed for name, sha in group.items()}
                    if _snapshot(workspace, write_paths, write_allowlist) != before:
                        raise RunnerPolicyError("workspace changed during execution")
                    _publish(workspace, run_dir, files, write_allowlist)
                    status = "executed_unverified"
                    error = None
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
