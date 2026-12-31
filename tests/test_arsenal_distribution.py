"""Run publication checks on source and exported trees, including trees without Git."""
import hashlib
import json
import os
import re
from pathlib import Path
import subprocess
import sys

import pytest
import yaml


ROOT = Path(__file__).resolve().parents[1]


def command(root, script, *args, expected=0):
    result = subprocess.run([sys.executable, "scripts/" + script + ".py", *args], cwd=root,
                            env={**os.environ, "PYTHONPATH": os.pathsep.join(map(str, (root / "src", root)))},
                            capture_output=True, text=True, timeout=60)
    assert result.returncode == expected, (result.stderr, result.stdout[:600])
    return json.loads(result.stdout)


def validated(root):
    assert command(root, "validate_arsenal_skills", "--json") == {
        "ok": True, "errors": [], "skill_count": 14, "bridge_count": 3,
    }


def test_default_plugin_discovery():
    plugin = json.loads((ROOT / "plugin.json").read_text())
    claude = json.loads((ROOT / ".claude-plugin/plugin.json").read_text())
    market = json.loads((ROOT / ".claude-plugin/marketplace.json").read_text())
    entry, = market["plugins"]
    assert plugin.pop("$schema") == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
    assert plugin == claude
    assert plugin["license"] == "Apache-2.0"
    assert entry["version"] == plugin["version"] == "0.2.0-rc.1"
    assert entry["name"] == plugin["name"] == "mycevo-arsenal"
    assert entry["source"] == "./" and "skills" not in entry and "skills" not in plugin
    validated(ROOT)


@pytest.fixture(scope="module")
def exported(tmp_path_factory):
    destination = tmp_path_factory.mktemp("release") / "public"
    audit = command(ROOT, "public_release", "audit")
    stage = command(ROOT, "public_release", "stage", "--destination", destination)
    for report in (audit, stage):
        assert report["ok"] and not report["blocked"] and not report["missing_exact"]
    assert stage["staged"] and audit["selected"] == stage["selected"]
    return destination, {entry["path"]: entry["sha256"] for entry in stage["selected"]}


def test_default_deny_export_and_hashes(exported):
    root, selected = exported
    manifest = yaml.safe_load((root / "docs/release/public-file-manifest.yaml").read_text())
    assert manifest["default_deny"] is True and "skills/" not in manifest["allow"]["prefixes"]
    assert {"plugin.json", ".claude-plugin/plugin.json", ".claude-plugin/marketplace.json",
            "scripts/starter_workflow_installer.py", "scripts/visual_to_editable_router.py",
            "workflows/visual_to_editable/router_rules.yaml", "docs/integrations/arsenal/README.md",
            "scripts/validate_arsenal_skills.py"} <= selected.keys()
    assert "visual_ref_dir: .\n" in (root / "examples/visual_to_editable_minimal/figure_card.md").read_text()
    assert len(list((root / "skills").glob("*/SKILL.md"))) == 14
    assert len(list((root / "bridges").glob("*/mapper.py"))) == 3
    assert not list((root / "skills").glob("*.md"))
    for rel, digest in selected.items():
        parts = set(Path(rel).parts)
        if "registry" in parts:
            # The wheel carries empty starter registries, never the workspace registry.
            assert rel.startswith("src/mycevo/resources/workspace/registry/")
        assert not parts.intersection({"logs", ".venv", ".mycevo", "gpu_evo", "research_assets", ".git"}), rel
        assert hashlib.sha256((root / rel).read_bytes()).hexdigest() == digest
    validated(root)


@pytest.mark.parametrize("file,original,replacement", [
    ("SKILL.md", "assets/good.json", "assets/absent.json"),
    ("SKILL.md", "license: Apache-2.0", "license: unknown"),
    ("SKILL.md", "fluids.grid_convergence", "thermo.cycle_audit"),
    ("references/method.md", "# ", "# " + "/" + "Users" + "/example/workspace "),
    ("references/method.md", "# ", "# " + "api_" + "key=" + "x"*20 + " "),
    ("SKILL.md", "# ", "\n"*501 + "# "),
])
def test_invalid_skill_fails_closed(exported, file, original, replacement):
    root, _ = exported
    path = root / "skills/cfd-grid-convergence" / file
    before = path.read_text()
    try:
        path.write_text(before.replace(original, replacement, 1))
        result = command(root, "validate_arsenal_skills", "--json", expected=1)
        assert not result["ok"] and result["errors"]
        assert replacement not in str(result["errors"])
    finally:
        path.write_text(before)


def test_new_unmapped_catalog_tool_is_rejected(exported):
    root, _ = exported
    folder = root / "src/mycevo/arsenal/specs/tools"
    folder.mkdir(parents=True, exist_ok=True)
    extra = folder / "test.unmapped.json"
    try:
        extra.write_text('{"tool_id":"test.unmapped"}')
        result = command(root, "validate_arsenal_skills", "--json", expected=1)
        assert any("without skill" in message for message in result["errors"])
    finally:
        extra.unlink()
        if not any(folder.iterdir()):
            folder.rmdir()


def test_swapped_demos_and_wrong_negative_code_fail_validation(exported):
    root, _ = exported
    assets = root / "skills/cfd-grid-convergence/assets"
    good, bad = assets / "good.json", assets / "bad.json"
    positive, negative = good.read_bytes(), bad.read_bytes()
    try:
        good.write_bytes(negative)
        bad.write_bytes(positive)
        swapped = command(root, "validate_arsenal_skills", "--json", expected=1)
        assert not swapped["ok"] and any("good.json" in e for e in swapped["errors"])
        good.write_bytes(positive)
        bad.write_text(json.dumps({"f": [1, 3, 4], "r": 2}))
        wrong = command(root, "validate_arsenal_skills", "--json", expected=1)
        assert not wrong["ok"] and any("bad.json" in e and "oscillatory_sequence" in e
                                       for e in wrong["errors"])
    finally:
        good.write_bytes(positive)
        bad.write_bytes(negative)


def test_export_excludes_private_history(exported):
    root, selected = exported
    # Construct the signatures here so the exported test is itself clean.
    for rel in selected:
        content = (root / rel).read_bytes().lower()
        assert b"-".join([b"sc", b"nmt"]) not in content, rel
        assert b"_".join([b"sc", b"nmt"]) not in content, rel
        assert not re.search(rb"\b\d+\b[^\n]*\bsessions?\b[^\n]*\b\d+\b", content), rel


def test_local_encoding_repairs_are_explicit_and_text_only(tmp_path, monkeypatch):
    monkeypatch.setenv("MYCEVO_WORKSPACE_ROOT", str(tmp_path))
    registry = tmp_path / "registry/knowledge.yaml"
    registry.parent.mkdir()
    registry.write_text("knowledge: [{id: demo, title: original}]")
    config = tmp_path / "repairs.local.yaml"
    config.write_text("knowledge: {demo: {title: fixed}}")
    assert command(ROOT, "registry_tool", "repair-known-encoding")["changed_count"] == 0
    args = ("repair-known-encoding", "--repairs-file", config)
    assert command(ROOT, "registry_tool", *args)["changed"] == ["knowledge:demo:title"]
    assert yaml.safe_load(registry.read_text())["knowledge"][0]["title"] == "fixed"
    config.write_text("knowledge: {demo: {status: approved}}")
    before = registry.read_bytes()
    proc = subprocess.run([sys.executable, "scripts/registry_tool.py", *args],
                          cwd=ROOT, capture_output=True, timeout=15)
    assert proc.returncode != 0 and registry.read_bytes() == before


@pytest.mark.parametrize("kind", ["file", "directory", "dangling", "manifest", "Users", "home"])
def test_audit_and_stage_block_unsafe_sources(exported, tmp_path, kind):
    from scripts.public_release import audit, stage
    from shutil import copytree

    root = copytree(exported[0], tmp_path / "source")
    manifest = root / "docs/release/public-file-manifest.yaml"
    out = tmp_path / "out"
    extra = root / "skills/cfd-grid-convergence/assets/extra.md"
    outside = tmp_path / "outside.md"
    outside.write_text("synthetic note only")
    if kind == "manifest":
        target = tmp_path / "external.yaml"
        manifest.rename(target)
        manifest.symlink_to(target)
        extra = manifest
    elif kind == "directory":
        extra = extra.parent
        extra.rename(tmp_path / "external")
        extra.symlink_to(tmp_path / "external", target_is_directory=True)
    elif kind in {"file", "dangling"}:
        extra.symlink_to(outside if kind == "file" else tmp_path / "missing")
    else:
        extra.write_text("note " + "/" + kind + "/example/work/file.txt")
    for report in (audit(root, manifest), stage(root, manifest, out)):
        assert not report["ok"]
        assert extra.relative_to(root).as_posix() in {r["path"] for r in report["blocked"]}
    assert not out.exists()


@pytest.mark.parametrize("change", ["link", "parent", "contents", "escape"])
def test_stage_rechecks_sources_before_writing(tmp_path, monkeypatch, change):
    from scripts import public_release

    root = tmp_path / "src"
    source = root / "docs/guide.md"
    source.parent.mkdir(parents=True)
    source.write_text("public")
    outside = tmp_path / "outside.md"
    outside.write_text("synthetic note only")
    manifest = root / "manifest.yaml"
    names = ["../outside.md"] if change == "escape" else ["docs/guide.md"]
    manifest.write_text(yaml.safe_dump({"schema": "mycevo.public_file_manifest.v1",
                                        "default_deny": True, "allow": {"exact": names}}))
    audit = public_release.audit

    def swapped(*args):
        report = audit(*args)
        if change == "link":
            source.unlink()
            source.symlink_to(outside)
        elif change == "parent":
            source.parent.rename(tmp_path / "other")
            source.parent.symlink_to(tmp_path / "other", target_is_directory=True)
        elif change == "contents":
            source.write_text("changed after audit")
        return report

    monkeypatch.setattr(public_release, "audit", swapped)
    result = public_release.stage(root, manifest, tmp_path / "out")
    assert not result["ok"] and result["blocked"] and not result["staged"]
    assert not (tmp_path / "out").exists()


@pytest.mark.parametrize("case", ["doc_good", "doc_bad", "doc_code", "script_code", "script_exit"])
def test_skill_documentation_and_standalone_must_agree(exported, case):
    root, _ = exported
    file = "SKILL.md" if case.startswith("doc") else "scripts/check.py"
    path = root / "skills/cfd-grid-convergence" / file
    original = path.read_text()
    if case == "script_code":
        changed = (original.replace("oscillatory_sequence", "__TEMP__")
                   .replace("nonpositive_order", "oscillatory_sequence")
                   .replace("__TEMP__", "nonpositive_order"))
    else:
        before, after = {
            "doc_good": ("exits 0 with `consistent_on_tests`", "exits 3 with `contradicted`"),
            "doc_bad": ("exits 3 with `contradicted`", "exits 0 with `consistent_on_tests`"),
            "doc_code": ("and `oscillatory_sequence`.", "and `other`. See oscillatory_sequence."),
            "script_exit": ('"contradicted": 3', '"contradicted": 0'),
        }[case]
        changed = original.replace(before, after)
    assert changed != original
    try:
        path.write_text(changed)
        report = command(root, "validate_arsenal_skills", "--json", expected=1)
        assert not report["ok"] and any("cfd-grid-convergence" in e for e in report["errors"])
    finally:
        path.write_text(original)
