# MycEvo

**A local external workflow brain for people who work across Codex, Claude Code, Cursor, and other Agents.**

![MycEvo system flow](assets/readme/resevo-technical-architecture.svg)

[简体中文](README.zh-CN.md)

> Release status: **PaperFrames v0.2.0-rc.1**. This Source-Available Technical Preview release candidate is distributed under Apache-2.0. See [Licensing](#licensing).

Agents can finish a task and still lose the method behind it: why a decision was made, which evidence mattered, what failed, which constraints are non-negotiable, and what the next Agent must verify. MycEvo turns those task outcomes into a local, reviewable workflow memory.

It is not another chat UI or Agent runtime. It sits above execution tools and manages:

- candidate workflow improvements;
- evidence, diffs, decisions, and provenance;
- human-controlled promotion;
- reusable handoff context across Agents;
- local workspace state that remains inspectable and portable.

## Why MycEvo

```text
Agent A executes work
  -> captures evidence and a proposed method change
  -> MycEvo stores a candidate
  -> a human reviews the evidence
  -> a future Agent recalls the accepted context
```

MycEvo is intentionally model-agnostic. It does not bundle an LLM and the deterministic demo does not require another model API key.

## What ships in this Technical Preview

| Capability | Entry point | Status |
|---|---|---|
| Portable local workspace | `mycevo init` | Shipped and tested |
| Deterministic candidate-first loop | `mycevo demo` | Shipped and tested |
| Installation/workspace diagnostics | `mycevo doctor`, `mycevo status` | Shipped and tested |
| Workspace registration | `mycevo workspace` | Shipped and tested |
| Recall, intake, closeout, evaluation | legacy source-checkout services | Compatibility only; not part of the wheel contract |
| Append-only provenance | `mycevo provenance` | Shipped and tested |
| Codex and Claude Code MCP configuration | `mycevo mcp install ... --dry-run` | Shipped and tested as dry-run configuration |
| Human decision and canonical promotion | — | Not yet a standalone public contract |
| Complete handoff, rollback, import, export, delete lifecycle | — | Roadmap; not claimed as shipped |
| Team collaboration, RBAC, sync, shared canonical state | — | Future Team product; not in this repository |

The normative status table is [the release contract](docs/release/community-release-contract.md). MycEvo will use the **Community** label only after every required single-user lifecycle row is shipped and tested.

## Energy & Mechanical Engineering Scientific Arsenal

**能源动力与机械工程垂直科研武器库 · 14 Skills · 6 Domains**

From the source root, test three-grid convergence with the Python standard library. The control gives second-order convergence and a fine-grid GCI of 1.2376%. Changing the coarse value from 116 to 100 produces `oscillatory_sequence` and exit 3. The distribution validator needs PyYAML. The second block requires an Arsenal-enabled MycEvo installation and ends by starting the stdio server.

```sh
python -IS skills/cfd-grid-convergence/scripts/check.py --demo good --json
python -IS skills/cfd-grid-convergence/scripts/check.py --demo bad --json
python scripts/validate_arsenal_skills.py --json
```

```sh
mycevo arsenal doctor --json
inputs='{"r":2,"f":[101,104,116]}'
mycevo arsenal plan fluids.grid_convergence --inputs "$inputs" --json
mycevo arsenal run fluids.grid_convergence --inputs "$inputs" --json
mycevo arsenal setup --client codex --dry-run --json
mycevo-arsenal-mcp --workspace-root .
```

As in the [K-Dense skill index](https://github.com/K-Dense-AI/scientific-agent-skills/tree/cf1d86a151032053f89089b79f24642240b754cb), choose a claim and open its skill for inputs, criteria and counterexamples. Run each command inside the linked skill directory. Replace `good` with `bad` to reproduce the fault.

| Domain | Claim | Skill | Offline command | Fault injection | Optional BYO |
|---|---|---|---|---|---|
| combustion | Reaction closure | [combustion-balance-audit](skills/combustion-balance-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | H₂O × ½ → `element_imbalance` | cantera |
| combustion | Interior ignition peak | [ignition-mechanism-check](skills/ignition-mechanism-check/SKILL.md) | `python -IS scripts/check.py --demo good --json` | drop last sample → `peak_censored` | cantera |
| thermodynamics | Cycle entropy | [thermal-cycle-audit](skills/thermal-cycle-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | Qout 50 → 40, W 50 → 60 → `negative_entropy_generation` | coolprop |
| thermodynamics | Wall flux | [heat-flux-closure](skills/heat-flux-closure/SKILL.md) | `python -IS scripts/check.py --demo good --json` | halve right RHS → `flux_nonclosure` | coolprop |
| fluids | Grid convergence | [cfd-grid-convergence](skills/cfd-grid-convergence/SKILL.md) | `python -IS scripts/check.py --demo good --json` | 116 → 100 → `oscillatory_sequence` | openfoam, openpaso |
| fluids | Sauter mean | [spray-spectrum-audit](skills/spray-spectrum-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | 18 → 15 μm → `moment_mismatch` | pot |
| fluids | POD and DMD | [flow-modal-audit](skills/flow-modal-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | swap targets → `snapshot_mismatch` | openpiv |
| inverse-optics | Weighted adjoint | [tomography-adjoint-audit](skills/tomography-adjoint-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | B = Aᵀ + I → `adjoint_mismatch` | pylops, deepinv |
| inverse-optics | Noise compatibility | [sparse-view-inversion](skills/sparse-view-inversion/SKILL.md) | `python -IS scripts/check.py --demo good --json` | b₁ + 1 → `model_incompatible` | deepinv, pylops, mitsuba |
| mechanical-cae | Mesh orientation | [cad-mesh-quality](skills/cad-mesh-quality/SKILL.md) | `python -IS scripts/check.py --demo good --json` | swap nodes → `inverted_element` | cadquery, freecad, gmsh |
| mechanical-cae | Static uniqueness | [fem-rigid-mode-audit](skills/fem-rigid-mode-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | remove support → `unconstrained_mode` | openpaso, dolfinx |
| mechanical-cae | Charge and heat | [battery-electrothermal-audit](skills/battery-electrothermal-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | reverse ΔSOC → `charge_nonclosure` | pybamm |
| uq-verification | Sensitivity and SI | [uq-sensitivity-audit](skills/uq-sensitivity-audit/SKILL.md) | `python -IS scripts/check.py --demo good --json` | m + s → `dimension_mismatch` | salib, jacobian |
| uq-verification | Pareto evidence | [solver-pareto-replay](skills/solver-pareto-replay/SKILL.md) | `python -IS scripts/check.py --demo good --json` | alter C → `evidence_digest_mismatch` | openpaso, tooluniverse |

Use the returned `data.run_id` with `mycevo arsenal verify RUN_ID --json` and `mycevo arsenal replay RUN_ID --json`. Review Evidence, Unknowns and Falsification together. Results remain pending review. External providers support discovery and planning only. See [client setup and bridge boundaries](docs/integrations/arsenal/README.md).

## Five-minute local demo

Requirements: Python 3.10 or newer.

```powershell
python -m pip install -e .

$workspace = Join-Path $env:TEMP "mycevo-demo"
$env:MYCEVO_USER_ROOT = Join-Path $env:TEMP "mycevo-demo-user"
mycevo --root $workspace init --json
mycevo --root $workspace demo --json
mycevo --root $workspace doctor --json
```

The demo writes a `pending validation` candidate and explicitly reports `promotion_performed: false`.

Try the Agent configuration dry-runs:

```powershell
mycevo --root $workspace mcp install codex --dry-run
mycevo --root $workspace mcp install claude --dry-run
```

See [the complete demo](docs/getting-started/five-minute-demo.md) and [cross-Agent example](examples/cross-agent-handoff/README.md).

## Product boundary

The public single-user product owns local workflow capture, candidates, evidence, provenance, human authority, portable formats, CLI/MCP surfaces, public packs, and security fixes.

Future paid Team value starts where collaboration complexity starts: members, roles, shared canonical state, review queues, multi-person approvals, synchronization, conflict handling, team audit, and administration.

MycEvo does not plan to paywall user-data export/deletion, single-user provenance, human promotion authority, security fixes, or compatibility with published formats. See [Community and Team boundary](docs/product/community-team-boundary.md).

## Architecture

MycEvo is local-first and Agent-agnostic:

```mermaid
flowchart LR
  A["Codex / Claude Code / Cursor"] --> B["CLI or stdio MCP"]
  B --> C["MycEvo public engine"]
  C --> D["Local workspace"]
  D --> E["Candidate + evidence + provenance"]
  E --> F["Human decision"]
```

## Relationship to other tools

- Agent runtimes execute tasks; MycEvo preserves and governs reusable methods.
- Dify, n8n, and Flowise compose applications or automations; MycEvo records why a workflow should change and whether evidence supports that change.
- Langfuse and LangSmith trace model/application runs; MycEvo also governs non-LLM artifacts, decisions, workflow candidates, and cross-Agent handoff.

## Capture levels

- **L0 portable:** file and command protocol usable by any Agent.
- **L1 verified adapter:** tested configuration or MCP integration.
- **L2 native capture:** richer tool-specific event capture; roadmap unless explicitly proven.

Documentation must not describe an L0/L1 path as full native capture.

## Development

```powershell
python -m pip install -e .
$env:PYTEST_DISABLE_PLUGIN_AUTOLOAD='1'
python -m pytest -q
```

The current verified local baseline is 50 passing tests on Windows. GitHub Actions defines Windows/Ubuntu, Python 3.10–3.12, editable/wheel coverage.

## Licensing

The intended model is **source-available**, not OSI open source.

MycEvo is licensed under [Apache-2.0](LICENSE). Third-party dependencies and assets retain their original licenses; see [NOTICE](NOTICE) and [third-party notices](THIRD_PARTY_NOTICES.md).

No pricing is defined in this repository. See:

- [Licensing FAQ](LICENSING_FAQ.md)
- [Commercial licensing guide](COMMERCIAL-LICENSE.md)
- [License provenance and approval gate](docs/release/license-provenance.md)

## Contributing

Issues, design feedback, reproducibility reports, adapter proposals, and non-substantive documentation corrections are welcome during the preview. Substantive code contributions remain blocked until the contributor-license process is approved. See [CONTRIBUTING.md](CONTRIBUTING.md).

## Security and privacy

Do not submit private prompts, task traces, credentials, unpublished research, raw data, databases, or absolute user paths. See [SECURITY.md](SECURITY.md) and the [public file manifest](docs/release/public-file-manifest.yaml).
