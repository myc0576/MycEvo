"""Check the offline distribution and run allowlisted demos in isolated interpreters."""
import argparse
import ast
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

ROOT = Path(__file__).resolve().parents[1]
VERSION = "0.2.0-rc.1"
# The three regression probes have no dedicated client skill.
SMOKE = {"energy.balance", "mechanics.force_balance", "inverse.check_adjoint_dot_test"}
SKILLS = {
    "combustion-balance-audit": ("combustion.balance_audit", "combustion", "element_imbalance"),
    "ignition-mechanism-check": ("combustion.ignition_check", "combustion", "peak_censored"),
    "thermal-cycle-audit": ("thermo.cycle_audit", "thermodynamics", "negative_entropy_generation"),
    "heat-flux-closure": ("thermo.heat_flux_closure", "thermodynamics", "flux_nonclosure"),
    "cfd-grid-convergence": ("fluids.grid_convergence", "fluids", "oscillatory_sequence"),
    "spray-spectrum-audit": ("fluids.spray_spectrum", "fluids", "moment_mismatch"),
    "flow-modal-audit": ("fluids.modal_audit", "fluids", "snapshot_mismatch"),
    "tomography-adjoint-audit": ("inverse.tomography_adjoint", "inverse-optics", "adjoint_mismatch"),
    "sparse-view-inversion": ("inverse.sparse_inversion", "inverse-optics", "model_incompatible"),
    "cad-mesh-quality": ("mechanics.cad_mesh_quality", "mechanical-cae", "inverted_element"),
    "fem-rigid-mode-audit": ("mechanics.fem_rigid_mode", "mechanical-cae", "unconstrained_mode"),
    "battery-electrothermal-audit": ("energy.battery_electrothermal", "mechanical-cae", "charge_nonclosure"),
    "uq-sensitivity-audit": ("uq.sensitivity_audit", "uq-verification", "dimension_mismatch"),
    "solver-pareto-replay": ("verification.solver_pareto", "uq-verification", "evidence_digest_mismatch"),
}
BRIDGES = {
    "jacobian": {"uq.sensitivity_audit"},
    "openpaso": {"mechanics.fem_rigid_mode", "fluids.grid_convergence", "verification.solver_pareto"},
    "tooluniverse": {"verification.solver_pareto"},
}
PRIVATE = re.compile(
    r"(?i)(?:/(?:users|home|root|private/var|mnt|volumes)/|(?<!\w)[a-z]:[\\/]|"
    r"-----BEGIN (?:[A-Z ]+ )?PRIVATE KEY-----|(?:sk-|gh[pousr]_|github_pat_|xox[baprs]-)[\w-]{12,}|"
    r"AKIA[A-Z0-9]{16}|bearer\s+[\w.=-]{8,}|https?://[^/\s:@]+:[^/\s@]+@|"
    r"""(?:api[_-]?key|access[_-]?token|secret|password|token)["']?\s*[:=]\s*["']?[^\s"']{4,})"""
)


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def unique(pairs):
    data = dict(pairs)
    require(len(pairs) == len(data), "duplicate key")
    return data


def read(path):
    return json.loads(path.read_text(encoding="utf-8"), object_pairs_hook=unique,
                      parse_constant=lambda _: require(False, "nonfinite input"))


class HeaderLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        return unique(self.construct_pairs(node, deep=deep))


def check_private(path):
    require(not path.is_symlink(), "symlink")
    text = path.read_text(encoding="utf-8")
    require(not PRIVATE.search(text), "private path or credential")
    return text


def scan(root):
    for path in [root, *root.rglob("*")]:
        if "__pycache__" in path.parts:
            continue
        require(not path.is_symlink(), "symlink")
        if not path.is_file():
            continue
        text = check_private(path)
        if path.suffix == ".json":
            read(path)
        if path.suffix == ".py":
            ast.parse(text)
        if path.suffix == ".md":
            for target in re.findall(r"\]\(([^)\n]+)\)", text):
                if target.startswith(("https://", "#")):
                    continue
                ref = Path(target.split("#")[0])
                dest = (path.parent / ref).resolve()
                require(not ref.is_absolute() and dest.is_relative_to(root.resolve())
                        and dest.is_file(), "invalid relative reference")
            base = root.parents[2] if root.parts[-3:] == ("docs", "integrations", "arsenal") else root
            for target in re.findall(r"(?<![\w./-])(?:scripts|assets|references)/[\w./-]+\.(?:py|json|md)\b", text):
                dest = (base / target).resolve()
                require(dest.is_relative_to(base.resolve()) and dest.is_file(), "invalid example path")


def skill(path, ids):
    name = path.name
    tool, domain, code = SKILLS[name]
    for item in ("SKILL.md", "scripts/check.py", "assets/good.json", "assets/bad.json",
                 "references/method.md"):
        require((path / item).is_file() and (path / item).stat().st_size, "missing " + item)
    text = (path / "SKILL.md").read_text(encoding="utf-8")
    match = re.match(r"\A---\n(.*?)\n---\n(.*)", text, re.S)
    require(match and len(text.splitlines()) <= 500, "frontmatter or length")
    header = yaml.load(match[1], Loader=HeaderLoader)
    require(set(header) == {"name", "description", "license", "compatibility", "metadata"}
            and header["name"] == name and header["license"] == "Apache-2.0", "skill header")
    for key, limit in [("description", 1024), ("compatibility", 500)]:
        require(isinstance(header[key], str) and header[key].strip() and len(header[key]) <= limit, key)
    require(not re.search("[<>]", header["description"]), "description")
    metadata = header["metadata"]
    require(all(isinstance(k, str) and isinstance(v, str) and v.strip()
                for k, v in metadata.items()), "metadata strings")
    require(metadata["tool_id"] not in ids, "duplicate tool_id")
    require(metadata["tool_id"] == tool and metadata["domain"] == domain
            and metadata["contract"] == "1" and metadata["skill-author"] == "MycEvo"
            and metadata["version"] == VERSION, "skill metadata")
    require(all("mycevo arsenal " + action in match[2]
                for action in ("doctor", "plan", "run", "verify", "replay")), "missing command")
    require(all(x in match[2] for x in [tool, code, "--demo good", "--demo bad", "--input"]),
            "skill example")
    bindings = [line.split(". ", 1)[0].removesuffix(".") for line in match[2].splitlines()
                if re.search(r"\]\(assets/(?:good|bad)\.json\)", line)]
    require(bindings == [
        "- [Control](assets/good.json) exits 0 with `consistent_on_tests`",
        f"- [Counterexample](assets/bad.json) exits 3 with `contradicted` and `{code}`",
    ], "demo documentation must bind good/bad to the expected exit, finding and code")
    tree = ast.parse((path / "scripts/check.py").read_text(encoding="utf-8"))
    constants = {n.value for n in ast.walk(tree) if isinstance(n, ast.Constant)}
    require({name, tool, code} <= constants, "script binding")
    examples = [read(path / "assets" / (case + ".json")) for case in ("good", "bad")]
    require(examples[0] != examples[1] and all(type(v) is dict for v in examples), "controls")
    binding = {node.targets[0].id: node.value.value for node in tree.body
               if isinstance(node, ast.Assign) and isinstance(node.targets[0], ast.Name)
               and isinstance(node.value, ast.Constant)}
    require(binding["TOOL"] == tool and binding["SKILL"] == name, "incorrect script ID")
    ids[tool] = (examples, domain, binding["SCOPE"], binding["VERSION"])


def catalog(root, ids):
    if not root.exists():
        return
    from jsonschema import Draft202012Validator

    seen = set()
    for path in root.glob("*.json"):
        spec = read(path)
        tool = spec["tool_id"]
        require(path.stem == tool and tool not in seen, "tool file or duplicate ID")
        seen.add(tool)
        if tool in SMOKE:
            continue
        require(tool in ids, "catalog tool without skill")
        examples, domain, scope, version = ids[tool]
        require((spec["domain"], spec["scope"], spec["version"]) == (domain, scope, version),
                "catalog binding " + tool)
        schema = spec["input_schema"]
        require(not re.search(r'"\$(?:dynamicR|r)ef":\s*"(?!#)', json.dumps(schema)), "external reference")
        validator = Draft202012Validator(schema)
        require(all(validator.is_valid(case) for case in examples), "fixture schema " + tool)
    require(seen == ids.keys() | SMOKE, "missing tool declaration")


def standalone(path, label, expected_exit):
    # Copy only the reviewed entry point and its data. Do not expose the
    # caller's environment, cwd, user site or project imports to the demo.
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        for name in ("scripts/check.py", "assets/good.json", "assets/bad.json"):
            (root / name).parent.mkdir(exist_ok=True)
            shutil.copyfile(path / name, root / name)
        env = {k: os.environ[k] for k in ("SYSTEMROOT", "WINDIR") if k in os.environ}
        env.update(HOME=tmp, TMPDIR=tmp, TEMP=tmp, TMP=tmp, PATH=os.defpath)
        try:
            proc = subprocess.run(
                [sys.executable, "-IS", "scripts/check.py", "--demo", label, "--json"],
                cwd=root, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=10,
            )
        except subprocess.TimeoutExpired:
            raise ValueError(f"standalone {label} timed out") from None
        require(proc.returncode == expected_exit, f"standalone {label} must exit {expected_exit}")
        return json.loads(proc.stdout, object_pairs_hook=unique)


def check_demos(path, examples):
    from mycevo.arsenal.builtins import evaluate

    tool, _, code = SKILLS[path.name]
    for label, payload, finding in zip(("good", "bad"), examples,
                                       ("consistent_on_tests", "contradicted"), strict=True):
        result = evaluate(tool, payload)
        require(result["finding"] == finding, f"{label}.json must produce {finding}")
        if label == "bad":
            require(code and result["metrics"]["code"] == code, f"bad.json must produce {code}")
        local = standalone(path, label, 0 if label == "good" else 3)
        require(local["tool_id"] == tool and local["skill_id"] == path.name
                and local["backend"] == "standalone" and local["finding"] == finding,
                f"standalone {label} must produce {finding}")
        expected = result["metrics"]["code"]
        require(local["Falsification"][0]["code"] == expected,
                f"standalone {label} must produce {expected}")


def plugins(root):
    index = read(root / "plugin.json")
    claude = read(root / ".claude-plugin/plugin.json")
    market = read(root / ".claude-plugin/marketplace.json")
    require(index.pop("$schema") == "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json",
            "plugin schema")
    require(index == claude and index["name"] == "mycevo-arsenal" and index["version"] == VERSION
            and index["license"] == "Apache-2.0", "plugin metadata")
    required = "energy combustion cfd tomography inverse-problems mechanical-engineering scientific-skills"
    require(set(required.split()) <= set(index["keywords"]), "plugin keywords")
    entry, = market["plugins"]
    require(entry == {"source": "./", **{k: index[k] for k in ("name", "version", "description")}},
            "marketplace entry")
    require(not any(k in index for k in ("skills", "commands", "hooks", "mcpServers")),
            "unexpected plugin registration")


def bridge(path):
    spec = read(path / "bridge.json")
    tools = BRIDGES[path.name]
    require(spec["environment_id"] == path.name and set(spec["tool_ids"]) == tools
            and set(spec["operations"]) == tools and spec["capabilities"], "bridge binding")
    require(spec["mode"] == "offline_mapping_only" and all(
        spec[x] is False for x in ("executable", "network", "auto_approve")), "bridge policy")
    for item in ("README.md", "mapper.py"):
        require((path / item).stat().st_size, "empty bridge file")
    fixture = path / "fixtures"
    req = read(fixture / "request_valid.json")
    require(req["tool_id"] in tools and req["environment_id"] == path.name
            and req["action"] == "plan", "invalid plan")
    require(read(fixture / "request_invalid.json")["action"] == "execute", "negative control")
    response = read(fixture / "response_sample.json")
    require(set(response) == {"plan_digest", "observation"}
            and response["observation"] in {"available", "missing"}, "unsafe response")
    if path.name == "tooluniverse":
        require(yaml.safe_load((path / "profile.yaml").read_text())["required_env"] == []
                and read(path / "tools.json")[0]["parameter"]["additionalProperties"] is False,
                "ToolUniverse template")


def validate(root=ROOT):
    errors, ids = [], {}

    def check(path, fn, *args):
        try:
            fn(path, *args)
        except (OSError, SyntaxError, ValueError, KeyError, TypeError, IndexError, AttributeError,
                yaml.YAMLError, ImportError, RecursionError) as exc:
            # Neither raw inputs nor host paths belong in the diagnostic.
            detail = str(exc) if type(exc) is ValueError else type(exc).__name__
            errors.append(f"{path.relative_to(root)}: {detail}")

    groups = {}
    for parent, expected, fn in (("skills", SKILLS, skill), ("bridges", BRIDGES, bridge)):
        folder = root / parent
        names = {p.name for p in folder.glob("*") if p.is_dir() and p.name != "__pycache__"}
        groups[parent] = len(names)
        if names != set(expected):
            errors.append(parent + ": directory inventory mismatch")
        for name in sorted(names & expected.keys()):
            path = folder / name
            check(path, scan)
            check(path, fn, *([ids] if parent == "skills" else []))
    check(root, plugins)
    for item in ("plugin.json", ".claude-plugin", "docs/integrations/arsenal"):
        check(root / item, scan)
    for item in ("README.md", "README.zh-CN.md", "scripts/validate_arsenal_skills.py",
                 "examples/visual_to_editable_minimal/figure_card.md",
                 "tests/test_arsenal_skills.py", "tests/test_arsenal_bridges.py",
                 "tests/test_arsenal_distribution.py"):
        if (root / item).exists():
            check(root / item, check_private)
    check(root / "src/mycevo/arsenal/specs/tools", catalog, ids)
    if not errors:
        for name, (tool, _, _) in SKILLS.items():
            check(root / "skills" / name, check_demos, ids[tool][0])
    return {"ok": not errors, "errors": errors, "skill_count": groups["skills"],
            "bridge_count": groups["bridges"]}


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "src"))
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()
    result = validate()
    print(json.dumps(result, indent=None if args.json else 2))
    sys.exit(0 if result["ok"] else 1)
