# Arsenal in a trusted project

Use the public source distribution for the skill folders and protocol samples. The wheel provides the CLI, tool declarations and stdio server. All fourteen scripts run on Python 3.10+ with the standard library. The source validator uses PyYAML and checks catalog input schemas with jsonschema when the catalog is present.

## Preview and discover

Start in the distribution root. Validate before copying. Preview the client configuration with an Arsenal-enabled install.

```sh
python scripts/validate_arsenal_skills.py --json
mycevo arsenal setup --client codex --dry-run --json
mycevo arsenal setup --client claude --dry-run --json
mycevo arsenal setup --client cursor --dry-run --json
mycevo arsenal setup --client antigravity --dry-run --json
```

Each preview should report `applied: false`. Review the returned command, workspace argument and environment. To use the skills locally, copy one whole `skills/<id>/` folder to the project location below, preserving scripts, assets and references. Compare the copied files to the originals. Stop on conflicting content or duplicate names. Leave user-wide configuration alone.

| Client | Project destination | Discovery check |
|---|---|---|
| [Codex](https://developers.openai.com/codex/skills/) | `.agents/skills/<id>/` | Select `$cfd-grid-convergence` in a project session. |
| [Claude Code](https://code.claude.com/docs/en/skills) | `.claude/skills/<id>/` | Try `/cfd-grid-convergence`. For the marketplace route, select the local plugin once and check `/mycevo-arsenal:cfd-grid-convergence` instead. |
| [Cursor](https://cursor.com/docs/context/skills) | `.agents/skills/<id>/` | Verify the entry in the project skill list. Use `.cursor/skills/` only if needed for the installed version. |
| [Antigravity](https://antigravity.google/docs/skills/) | `.agents/skills/<id>/` | Inspect active skills and request a three-grid check. Use the legacy `.agent/skills/` only as a fallback. |

The [Agent Plugins manifest](https://agent-plugins.org/schemas/1.0.0/plugin.schema.json) and Claude plugin use default sibling skill discovery. The marketplace points to the repository root. These files convey no Core execution permission. This guide covers project placement and dry runs. Live client installation and discovery still need verification.

## Reproduce and hand off

Run these shell commands in the source root. A standalone counterexample exits 3. The service CLI returns 0 for a completed operation even when its finding is contradicted.

```sh
python -IS skills/cfd-grid-convergence/scripts/check.py --demo good --json
python -IS skills/cfd-grid-convergence/scripts/check.py --demo bad --json
mycevo arsenal doctor --json
inputs='{"r":2,"f":[101,104,100]}'
mycevo arsenal plan fluids.grid_convergence --inputs "$inputs" --json
mycevo arsenal run fluids.grid_convergence --inputs "$inputs" --json
```

Check for `oscillatory_sequence`. Keep the service response's `data.run_id`. For a second client, bind the same trusted workspace at server startup with `mycevo-arsenal-mcp --workspace-root .` and use stdio. Check `arsenal_list`, then pass that run ID to `arsenal_verify` and `arsenal_replay_bundle`. The CLI equivalents are `mycevo arsenal verify RUN_ID --json` and `mycevo arsenal replay RUN_ID --json`. Compare findings and evidence digests. Keep .mycevo/arsenal/ private.

## Trust boundaries

- Without isolation flags the checker first calls the installed service, then computes the portable diagnostics and compares the claim and finding. Only absence of the module allows a standalone run. A failed service, invalid evidence or disagreement stops the check.
- Only configured Core builtins may execute. External environment detection cannot establish physical validity. The Jacobian, openPASO and ToolUniverse folders under `bridges/` illustrate offline mapping. No downloads, remote calls, SDK imports or provider execution are needed. Use separate interpreters and lockfiles for those SDKs.
- Synthetic tolerances apply to their stated examples. Preserve units, signed quantities, declared measurement claims and raw inputs. The submitted D32, first-order indices and Pareto front are claims to test. The kernel recomputes them from independent observations. An evidence digest binds content only to a supplied reference.
- Treat all results as pending human review. Report scope, observed metrics, applicable counterexamples and unresolved assumptions. Stop on failed controls or a missing engine. A successful replay establishes consistency with frozen evidence only.
