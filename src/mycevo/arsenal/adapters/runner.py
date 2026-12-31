"""Trusted host configuration and a bounded, single-use POSIX worker."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import selectors
import signal
import subprocess
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from ..contracts import canonical

MAX_BYTES = 1024 * 1024
RUN_TOKEN = "MYCEVO_ARSENAL_RUN_TOKEN"
WORKER = Path(__file__).resolve().parent / "_workers" / "measure.py"
TOOLS = {
    "deepinv": "inverse.deepinv_adjoint_verify",
    "mitsuba": "inverse.mitsuba_beer_lambert",
    "coolprop": "thermo.coolprop_cycle_verify",
    "cantera": "combustion.cantera_equilibrium_verify",
    "jacobian": "math.jacobian_cross_check",
}


def require(ok):
    if not ok:
        raise ValueError("failed")


def _unique(items):
    obj = dict(items)
    require(len(items) == len(obj))
    return obj


def strict_object(raw: bytes) -> dict:
    require(len(raw) <= MAX_BYTES)
    value = json.loads(raw.decode("utf-8"), object_pairs_hook=_unique)
    require(type(value) is dict)
    canonical(value)  # Includes non-finite exponents, invalid Unicode and excessive depth.
    return value


@dataclass(frozen=True)
class Config:
    python: str
    source: str
    env: dict[str, str]
    timeout: float

    @property
    def digest(self):
        launcher = _file(self.python, executable=True)
        binary = launcher.resolve(strict=True)
        content = hashlib.sha256()
        with binary.open("rb") as stream:
            for chunk in iter(lambda: stream.read(1024 * 1024), b""):
                content.update(chunk)
        # Resolve the venv directory separately so launcher aliases within the same
        # venv agree without collapsing distinct venvs using one base interpreter.
        venv = launcher.parent.parent.resolve(strict=True)
        identity = [str(venv), str(binary), content.hexdigest(), "-IS", self.env, float(self.timeout)]
        return hashlib.sha256(canonical(identity)).hexdigest()


def _native_binary(path: Path) -> bool:
    with path.open("rb") as stream:
        header = stream.read(64)
        if len(header) < 64:
            return False
        if header[:2] == b"MZ":
            stream.seek(int.from_bytes(header[60:64], "little"))
            return stream.read(4) == b"PE\0\0"
        magic = header[:4]
        mach = {bytes.fromhex(code) for code in ("feedface", "feedfacf", "cafebabe", "cafebabf")}
        return magic == b"\x7fELF" or magic in mach or magic[::-1] in mach


def _file(value, *, executable=False):
    require(isinstance(value, str) and re.fullmatch(r"/[\w./+-]+", value))
    p = Path(value)
    require(".." not in p.parts and p.is_file())
    # macOS provides root-owned aliases for temporary directories.
    aliases = {Path("/tmp"), Path("/var")} if sys.platform == "darwin" else set()
    require(all(not parent.is_symlink() or parent in aliases for parent in p.parents))
    real = p.resolve(strict=True)
    require(re.fullmatch(r"/[\w./+-]+", str(real)))
    if executable:
        python = r"python(?:3(?:\.\d+)?)?"
        require(re.fullmatch(python, p.name) and os.access(p, os.X_OK))
        require(_native_binary(real))
        # A venv launcher is usually a symlink to the Python in pyvenv.cfg's home.
        # Retain its lexical path so the child can locate its own site-packages.
        if p.is_symlink():
            cfg = p.parent.parent / "pyvenv.cfg"
            require(p.parent.name == "bin" and cfg.is_file() and not cfg.is_symlink())
            require(cfg.stat().st_size <= 65536)
            home = re.search(r"(?m)^home\s*=\s*(.+)$", cfg.read_text(encoding="utf-8"))
            require(home and Path(home[1]).is_absolute() and real.parent == Path(home[1]).resolve(strict=True)
                    and re.fullmatch(python, real.name))
    else:
        require(not p.is_symlink())
    return p


def _parse(entry, source):
    require(type(entry) is dict and entry.keys() <= {"python", "env", "timeout_s"})
    path = _file(entry["python"], executable=True)
    timeout = entry.get("timeout_s", 30)
    require(type(timeout) in (int, float) and math.isfinite(timeout) and 0 < timeout <= 120)
    extra = entry.get("env", {})
    require(type(extra) is dict)
    for key, value in extra.items():
        require(key in ("OMP_NUM_THREADS", "OPENBLAS_NUM_THREADS"))
        require(type(value) is str and re.fullmatch(r"[1-9][0-9]?", value) and int(value) <= 64)
    return Config(str(path), source, extra, timeout)


def configuration(engine: str, workspace: Path | None) -> Config | None:
    require(engine in TOOLS)
    key = f"MYCEVO_ARSENAL_ENV_{engine.upper()}_PYTHON"
    if key in os.environ:
        return _parse({"python": os.environ[key]}, "env_var")
    sources = []
    if "MYCEVO_ARSENAL_BYO_CONFIG" in os.environ:
        sources.append(("config_file", os.environ["MYCEVO_ARSENAL_BYO_CONFIG"]))
    if workspace is not None:
        sources.append(("workspace_config", str(workspace.absolute() / ".mycevo/arsenal/byo_envs.json")))
    for source, name in sources:
        if source == "workspace_config":
            p = Path(name)
            require(not any(x.is_symlink() for x in (workspace, p.parent.parent, p.parent, p)))
            if not p.exists():
                continue
        path = _file(name)
        with path.open("rb") as f:
            obj = strict_object(f.read(65537))
        require(path.stat().st_size <= 65536 and set(obj) == {"schema", "environments"})
        require(obj["schema"] == "arsenal.byo_config.v1")
        entries = obj["environments"]
        require(type(entries) is dict and entries.keys() <= TOOLS.keys())
        if engine in entries:
            return _parse(entries[engine], source)
    return None


def _tagged_processes(token: str) -> dict[int, int]:
    """Find this invocation even after a child has reparented or called setsid."""
    marker = f"{RUN_TOKEN}={token}".encode()
    uid = os.getuid()
    found = {}
    if sys.platform == "darwin":
        # Never log the ps output or put the token in ps arguments.
        rows = subprocess.check_output(
            ["/bin/ps", "-Eww", "-U", str(uid), "-o", "pid=,pgid=,uid=,command="],
            stderr=subprocess.DEVNULL, timeout=2,
        )
        for line in rows.splitlines():
            if marker not in line:
                continue
            fields = line.split(None, 3)
            if (len(fields) == 4 and all(n.isdigit() for n in fields[:3])
                    and int(fields[2]) == uid and marker in fields[3].split()):
                found[int(fields[0])] = int(fields[1])
    else:
        for directory in Path("/proc").iterdir():
            if not directory.name.isdigit():
                continue
            try:
                if directory.stat().st_uid == uid and marker in (directory / "environ").read_bytes().split(b"\0"):
                    pid = int(directory.name)
                    found[pid] = os.getpgid(pid)
            except (FileNotFoundError, ProcessLookupError, PermissionError):
                continue
    return found


def _reap_detached(token: str):
    deadline = time.monotonic() + 3
    while owned := _tagged_processes(token):
        require(time.monotonic() < deadline)
        for pid, group in owned.items():
            if pid <= 1 or pid == os.getpid():
                continue
            try:
                # Only kill a whole group led by a tagged process.
                if group == pid and group != os.getpgrp():
                    os.killpg(group, signal.SIGKILL)
                else:
                    os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        time.sleep(.02)


def _stop(proc):
    for sig in (signal.SIGTERM, signal.SIGKILL):
        try:
            try:
                os.killpg(proc.pid, sig)
            except PermissionError:
                # macOS may return EPERM for a group with only a zombie
                # leader. Reap it and verify disappearance or retry delivery.
                if proc.poll() is None:
                    raise
                os.killpg(proc.pid, sig)
        except ProcessLookupError:
            break
        if sig == signal.SIGTERM:
            time.sleep(.05)
    proc.wait()


def _exchange(proc, payload, timeout):
    deadline = time.monotonic() + timeout
    buf = bytearray()
    with proc.stdin, proc.stdout, selectors.DefaultSelector() as selector:
        for pipe, event in ((proc.stdin, selectors.EVENT_WRITE), (proc.stdout, selectors.EVENT_READ)):
            os.set_blocking(pipe.fileno(), False)
            selector.register(pipe, event)
        while selector.get_map():
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise TimeoutError
            for key, event in selector.select(min(.05, remaining)):
                if event == selectors.EVENT_WRITE:
                    payload = payload[os.write(key.fd, payload):]
                    if not payload:
                        selector.unregister(proc.stdin)
                        proc.stdin.close()
                else:
                    chunk = os.read(key.fd, min(65536, MAX_BYTES + 1 - len(buf)))
                    if not chunk:
                        selector.unregister(proc.stdout)
                    buf.extend(chunk)
                    require(len(buf) <= MAX_BYTES)
            require(proc.poll() in (None, 0))
        try:
            require(proc.wait(timeout=deadline - time.monotonic()) == 0)
        except subprocess.TimeoutExpired:
            raise TimeoutError from None
    return strict_object(bytes(buf))


def execute(config: Config, engine: str, cases: list, workspace: Path | None) -> dict:
    require(engine in TOOLS and os.name == "posix" and 0 < config.timeout <= 120)
    _file(config.python, executable=True)
    token = secrets.token_hex(16)
    nonce = secrets.token_hex(32)
    payload = canonical({"engine": engine, "cases": cases, "nonce": nonce})
    # Select a system temp parent independent of host TMPDIR and of the ledger.
    parent = Path("/tmp").resolve()
    if workspace is not None:
        require(not parent.is_relative_to(workspace.resolve()))
    with tempfile.TemporaryDirectory(dir=parent, prefix="arsenal-") as run_dir:
        env = dict.fromkeys(("TMPDIR", "HOME", "MPLCONFIGDIR", "DRJIT_CACHE_DIR"), run_dir)
        proc = subprocess.Popen(
            [config.python, "-IS", str(WORKER)], stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, start_new_session=True, cwd=run_dir,
            env={**env, **config.env, RUN_TOKEN: token},
        )
        try:
            response = _exchange(proc, payload, config.timeout)
            version = response.get("python_version")
            require(isinstance(version, str) and re.fullmatch(r"[0-9]{1,5}(\.[0-9]{1,5}){2}", version))
            info = [*map(int, version.split(".")), "final", 0]
            expected = hashlib.sha256(canonical([nonce, engine, "cpython", info])).hexdigest()
            require(response.pop("proof", None) == expected)
            if "status" in response:
                response.pop("python_version")
            return response
        finally:
            # A worker can exit before descendants release their inherited pipes.
            try:
                _stop(proc)
            finally:
                _reap_detached(token)
