"""Run publication checks on source and exported trees, including trees without Git."""
import hashlib
import json
import os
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
