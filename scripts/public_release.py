from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import stat
import tempfile
import subprocess
import sys
from pathlib import Path
from typing import Any

import yaml


STATE_MARKERS = ("/state/", "/.mycevo/")
DATABASE_EXTENSIONS = {ext + suffix for ext in (".db", ".sqlite", ".sqlite3")
                       for suffix in ("", "-wal", "-shm", "-journal")}
SECRET = re.compile(
    rb"(?:gh[pousr]_|github_pat_|sk-|xox[baprs]-)[A-Za-z0-9_-]{12,}"
    rb"|AKIA[0-9A-Z]{16}|-----BEGIN (?:[A-Z0-9-]+ )*PRIVATE KEY-----"
    rb"|https?://[^/\s:@]+:[^/\s@]+@",
    re.IGNORECASE,
)


TEXT_SUFFIXES = {
    ".cfg",
    ".css",
    ".html",
    ".ini",
    ".js",
    ".json",
    ".md",
    ".mmd",
    ".py",
    ".toml",
    ".txt",
    ".yaml",
    ".yml",
}


def load_manifest(raw: bytes) -> dict[str, Any]:
    data = yaml.safe_load(raw.decode("utf-8")) or {}
    if data.get("schema") != "mycevo.public_file_manifest.v1":
        raise ValueError(f"unsupported public manifest schema: {data.get('schema')!r}")
    if data.get("default_deny") is not True:
        raise ValueError("public manifest must be default_deny: true")
    return data


def normalize(path: Path) -> str:
    return path.as_posix()


def is_allowed(relative: str, manifest: dict[str, Any]) -> bool:
    allow = manifest.get("allow") or {}
    exact = {str(item).strip("/") for item in allow.get("exact") or []}
    prefixes = [str(item).lstrip("/") for item in allow.get("prefixes") or []]
    return relative in exact or any(relative.startswith(prefix) for prefix in prefixes)


def is_ignored(relative: str, manifest: dict[str, Any]) -> bool:
    padded = f"/{relative.lower()}/"
    if any(marker in padded for marker in STATE_MARKERS) and is_allowed(relative + "/", manifest):
        return False
    return any(
        str(marker).lower() in padded
        for marker in (manifest.get("ignore") or {}).get("path_markers") or []
    )


def deny_reasons(relative: str, path: Path, manifest: dict[str, Any]) -> list[str]:
    deny = manifest.get("deny") or {}
    lowered = relative.lower()
    padded = f"/{lowered}/"
    reasons: list[str] = []
    for marker in (*STATE_MARKERS, *(deny.get("path_markers") or [])):
        if str(marker).lower() in padded:
            reasons.append(f"denied_path_marker:{marker}")
    for marker in deny.get("filename_markers") or []:
        if str(marker).lower() in path.name.lower():
            reasons.append(f"denied_filename_marker:{marker}")
    if path.suffix.lower() in DATABASE_EXTENSIONS | {str(item).lower() for item in deny.get("extensions") or []}:
        reasons.append(f"denied_extension:{path.suffix.lower()}")
    return reasons


def _without_marker_literals(text: str) -> str:
    """Mask only YAML list scalars, retaining comments, siblings and line breaks."""
    tree = yaml.compose(text, Loader=yaml.SafeLoader)
    chars = list(text)
    for key, node in tree.value:
        if key.value != "deny" or not isinstance(node, yaml.MappingNode):
            continue
        for field, entries in node.value:
            if field.value != "content_markers" or not isinstance(entries, yaml.SequenceNode):
                continue
            for item in entries.value:
                if (isinstance(item, yaml.ScalarNode) and item.style in (None, "'", '"')
                        and item.start_mark.index >= entries.start_mark.index
                        and item.start_mark.line == item.end_mark.line):
                    start, end = item.start_mark.index, item.end_mark.index
                    chars[start:end] = " " * (end - start)
    return "".join(chars)


def content_reasons(path: Path, raw: bytes, manifest: dict[str, Any], *, is_manifest=False) -> list[str]:
    reasons = []
    if raw.startswith(b"SQLite format 3\x00"):
        reasons.append("sqlite_header")
    if SECRET.search(raw):
        reasons.append("secret_token_pattern")
    if re.search(rb"/(?:users|home)/|[a-z]:[\\/]+users[\\/]+", raw, re.IGNORECASE):
        reasons.append("user_absolute_path")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:
        if path.suffix.lower() in TEXT_SUFFIXES:
            reasons.append("non_utf8_text_candidate")
        return reasons
    if is_manifest:
        text = _without_marker_literals(text)
    for marker in (manifest.get("deny") or {}).get("content_markers") or []:
        if str(marker) in text:
            reasons.append(f"denied_content_marker:{marker}")
    return reasons


def source_issue(root: Path, relative: Path) -> str | None:
    """Inspect each component before resolving, including dangling links."""
    if relative.anchor or ".." in relative.parts:
        return "outside_root"
    path = root
    for part in relative.parts:
        path = path / part
        if path.is_symlink():
            return "symlink"
    if not path.resolve().is_relative_to(root):
        return "outside_root"
    return None


def read_source(root: Path, relative: Path) -> tuple[bytes, int]:
    """Read content and mode from one file, pinning parent directories on POSIX."""
    issue = source_issue(root, relative)
    if issue:
        raise ValueError(issue)
    if os.name == "posix":
        flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
        directory = os.open(root, flags)
        try:
            for part in relative.parts[:-1]:
                child = os.open(part, flags, dir_fd=directory)
                os.close(directory)
                directory = child
            fd = os.open(relative.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
            stream = os.fdopen(fd, "rb")
        finally:
            os.close(directory)
    else:
        stream = (root / relative).open("rb")
    with stream:
        mode = os.fstat(stream.fileno()).st_mode
        if not stat.S_ISREG(mode):
            raise ValueError("non_regular_file")
        return stream.read(), mode


def git_snapshot(root: Path) -> dict[str, Any]:
    if not (root / ".git").exists():
        return {"head": None, "status_porcelain_v1_uall": None, "remotes": None}

    def run(*args: str) -> str | None:
        completed = subprocess.run(
            ["git", *args],
            cwd=root,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=30,
        )
        return completed.stdout.strip() if completed.returncode == 0 else None

    return {
        "head": run("rev-parse", "HEAD"),
        "status_porcelain_v1_uall": run("status", "--porcelain=v1", "-uall"),
        "remotes": run("remote", "-v"),
    }


def audit(root: Path, manifest_path: Path) -> dict[str, Any]:
    original = root.absolute()
    if not manifest_path.is_absolute():
        manifest_path = original / manifest_path
    root = original.parent.resolve() / original.name
    manifest_rel = manifest_path
    for base in (original, root):
        if manifest_path.is_relative_to(base):
            manifest_rel = manifest_path.relative_to(base)
            break
    selected: list[dict[str, Any]] = []
    blocked: list[dict[str, Any]] = []
    ignored_count = 0
    manifest = {}
    if root.is_symlink():
        blocked.append({"path": ".", "reasons": ["symlink"]})
    else:
        try:
            raw, _ = read_source(root, manifest_rel)
        except (OSError, ValueError) as exc:
            reason = str(exc) if isinstance(exc, ValueError) else "unreadable_manifest"
            blocked.append({"path": manifest_rel.as_posix(), "reasons": [reason]})
        else:
            manifest = load_manifest(raw)

    exact = [str(item) for item in (manifest.get("allow") or {}).get("exact") or []]
    for name in exact:
        relative_path = Path(name)
        if relative_path.anchor or ".." in relative_path.parts:
            blocked.append({"path": name, "reasons": ["outside_root"]})
    pending = [root] if manifest else []
    while pending:
        directory = pending.pop()
        issue = source_issue(root, directory.relative_to(root))
        if issue:
            blocked.append({"path": normalize(directory.relative_to(root)), "reasons": [issue]})
            continue
        for path in sorted(directory.iterdir()):
            rel = path.relative_to(root)
            relative = normalize(rel)
            issue = source_issue(root, rel)
            if issue:
                blocked.append({"path": relative, "reasons": [issue]})
                continue
            if relative == ".git" or is_ignored(relative, manifest):
                ignored_count += 1
                continue
            if path.is_dir():
                pending.append(path)
                continue
            if not is_allowed(relative, manifest):
                ignored_count += 1
                continue
            reasons = deny_reasons(relative, path, manifest)
            if not reasons:
                try:
                    raw, _ = read_source(root, rel)
                except (OSError, ValueError):
                    reasons.append("unsafe_or_unreadable_source")
                else:
                    reasons.extend(content_reasons(path, raw, manifest, is_manifest=rel == manifest_rel))
            if reasons:
                blocked.append({"path": relative, "reasons": sorted(set(reasons))})
                continue
            selected.append({"path": relative, "sha256": hashlib.sha256(raw).hexdigest(), "size": len(raw)})

    selected.sort(key=lambda item: item["path"])
    present = {item["path"] for item in selected}
    missing_exact = [name for name in exact if name not in present]
    return {
        "ok": not blocked and not missing_exact,
        "schema": "mycevo.public_release_audit.v1",
        "root": str(root),
        "manifest": str(manifest_path),
        "release_identity": manifest.get("release_identity"),
        "source_git": git_snapshot(root) if not blocked else None,
        "selected_count": len(selected),
        "selected": selected,
        "blocked": blocked,
        "missing_exact": missing_exact,
        "ignored_count": ignored_count,
        "required_gates": manifest.get("required_gates") or [],
    }


def stage(root: Path, manifest_path: Path, destination: Path) -> dict[str, Any]:
    result = audit(root, manifest_path)
    if not result["ok"]:
        return {**result, "staged": False}
    destination = destination.parent.resolve() / destination.name
    if destination.is_symlink() or destination.exists():
        return {
            **result,
            "ok": False,
            "staged": False,
            "stage_error": f"destination already exists: {destination}",
        }
    destination.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=destination.parent) as staging:
        for item in result["selected"]:
            rel = Path(item["path"])
            try:
                raw, mode = read_source(Path(result["root"]), rel)
            except (OSError, ValueError):
                reasons = ["unsafe_or_unreadable_source"]
            else:
                reasons = [] if hashlib.sha256(raw).hexdigest() == item["sha256"] else ["source_changed"]
            if reasons:
                return {**result, "ok": False, "staged": False,
                        "blocked": [{"path": item["path"], "reasons": reasons}]}
            target = Path(staging) / rel
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(raw)
            target.chmod(mode & 0o777)
        Path(staging).rename(destination)
    return {**result, "staged": True, "destination": str(destination)}


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Audit and stage a default-deny MycEvo public release tree.")
    parser.add_argument("action", choices=["audit", "stage"])
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--manifest", type=Path, default=Path("docs/release/public-file-manifest.yaml"))
    parser.add_argument("--destination", type=Path)
    parser.add_argument("--report", type=Path)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    if args.action == "stage":
        if args.destination is None:
            raise SystemExit("stage requires --destination")
        result = stage(args.root, args.manifest, args.destination)
    else:
        result = audit(args.root, args.manifest)
    text = json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
    if args.report:
        args.report.parent.mkdir(parents=True, exist_ok=True)
        args.report.write_text(text, encoding="utf-8")
    sys.stdout.write(text)
    return 0 if result.get("ok") else 1


if __name__ == "__main__":
    raise SystemExit(main())
