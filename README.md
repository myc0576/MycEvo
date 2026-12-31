# MycEvo

**English** | [简体中文](README.zh-CN.md) · [Interactive showcase](docs/showcase/index.html) · [Arsenal release notes](docs/release/RELEASE_NOTES_v0.2.0-arsenal-mvp.md)

MycEvo keeps a local record of how a research method changes across Codex, Claude Code, Cursor and other agents. A run can supply evidence, expose an assumption or disprove a claim. A person decides what to reuse. The deterministic examples need no model or API key.

> **Source-Available Technical Preview** · PaperFrames v0.2.0-rc.1 with Arsenal MVP · [Apache-2.0](LICENSE). Open the showcase file in a browser after downloading the source. GitHub’s file viewer displays HTML as code.

## Energy, Power & Mechanical Scientific Arsenal

**Does your CFD result converge as you refine the mesh?** Choose a physical claim, run its control and change one input to see what would refute it. The [K-Dense index](https://github.com/K-Dense-AI/scientific-agent-skills/tree/cf1d86a151032053f89089b79f24642240b754cb) informs skill distribution. REA informs the shared tool catalog, bounded responses and replayable evidence. Both are design references.

```text
14 skills in 6 domains ── python -IS ──► standalone checks
        │ same controls
CLI + FastMCP stdio ──► unified service + schema checks ──► 22 tools
                           ├─ 17 standard-library kernels
                           └─ 5 isolated BYO-Engine adapters
Both paths ──► SQLite evidence ──► verification, replay, unknowns and counterexamples
```

### Run the controls offline

From the source root, use Python 3.10+ with its standard library. All 14 skill folders include independent controls. The wheel provides the service, CLI and stdio server. Download the source for the checkers and bridge fixtures.

```sh
python -IS skills/cfd-grid-convergence/scripts/check.py --demo good --json
python -IS skills/cfd-grid-convergence/scripts/check.py --demo bad --json
```

For refinement ratio 2, values [101, 104, 116] from fine to coarse give order 2 and a fine-grid GCI of 1.2376% (`consistent_on_tests`, exit 0). Change 116 to 100 and the differences reverse sign (`contradicted`, `oscillatory_sequence`, exit 3). A completed service command can exit 0 even on a contradiction. Read the finding.

### Find a claim

Each link gives inputs, assumptions and examples. Run `python -IS scripts/check.py --demo good --json` inside that skill folder. Substitute `bad` for its counterexample. Three additional catalog kernels check power balance, force balance and the adjoint dot product.

| Domain | Check | Skill | Counterexample → code | Optional BYO profile |
|---|---|---|---|---|
| Combustion | Element balance | [combustion-balance-audit](skills/combustion-balance-audit/SKILL.md) | H₂O → 1 mol → `element_imbalance` | cantera |
| Combustion | Ignition delay | [ignition-mechanism-check](skills/ignition-mechanism-check/SKILL.md) | Drop final sample → `peak_censored` | cantera |
| Thermal systems | Cycle entropy | [thermal-cycle-audit](skills/thermal-cycle-audit/SKILL.md) | Qout 50 → 40, W 50 → 60 → `negative_entropy_generation` | coolprop |
| Thermal systems | Wall heat flux | [heat-flux-closure](skills/heat-flux-closure/SKILL.md) | Halve right RHS → `flux_nonclosure` | coolprop |
| Flow & sprays | Grid convergence | [cfd-grid-convergence](skills/cfd-grid-convergence/SKILL.md) | Coarse 116 → 100 → `oscillatory_sequence` | openfoam, openpaso |
| Flow & sprays | Sauter mean | [spray-spectrum-audit](skills/spray-spectrum-audit/SKILL.md) | Report 15 μm → `moment_mismatch` | pot |
| Flow & sprays | POD and DMD | [flow-modal-audit](skills/flow-modal-audit/SKILL.md) | Swap first two targets → `snapshot_mismatch` | openpiv |
| Optical inversion | Weighted adjoint | [tomography-adjoint-audit](skills/tomography-adjoint-audit/SKILL.md) | B → Aᵀ + I → `adjoint_mismatch` | pylops, deepinv |
| Optical inversion | Noise compatibility | [sparse-view-inversion](skills/sparse-view-inversion/SKILL.md) | b₁ + 1 → `model_incompatible` | deepinv, pylops, mitsuba |
| CAE & storage | Mesh orientation | [cad-mesh-quality](skills/cad-mesh-quality/SKILL.md) | Swap two nodes → `inverted_element` | cadquery, freecad, gmsh |
| CAE & storage | Rigid modes | [fem-rigid-mode-audit](skills/fem-rigid-mode-audit/SKILL.md) | Remove support → `unconstrained_mode` | openpaso, dolfinx |
| CAE & storage | Charge and heat | [battery-electrothermal-audit](skills/battery-electrothermal-audit/SKILL.md) | Reverse ΔSOC → `charge_nonclosure` | pybamm |
| UQ & falsification | Sensitivity and SI units | [uq-sensitivity-audit](skills/uq-sensitivity-audit/SKILL.md) | Add m and s → `dimension_mismatch` | salib, jacobian |
| UQ & falsification | Pareto evidence | [solver-pareto-replay](skills/solver-pareto-replay/SKILL.md) | Alter C, retain digest → `evidence_digest_mismatch` | openpaso, tooluniverse |

### Record and replay across agents

In a virtual environment, run these POSIX shell commands from a trusted checkout. Review the plan before running. Keep `.mycevo/arsenal/` private.

```sh
python -m pip install -e .
export MYCEVO_WORKSPACE_ROOT="$PWD"
mycevo arsenal doctor --json
inputs='{"r":2,"f":[101,104,116]}'
mycevo arsenal plan fluids.grid_convergence --inputs "$inputs" --json
result=$(mycevo arsenal run fluids.grid_convergence --inputs "$inputs" --json)
run_id=$(printf '%s' "$result" | python -c 'import json,sys; print(json.load(sys.stdin)["data"]["run_id"])')
mycevo arsenal verify "$run_id" --json
mycevo arsenal replay "$run_id" --json
```

Review **Evidence, Unknowns and Falsification** together. The SQLite ledger stores content-addressed evidence, versioned open questions and references to counterexamples. Matching a replay establishes agreement with frozen inputs. Scientific review stays pending. `MethodReadiness` accounts for scope, evidence, blockers and review. `OwnerMastery` needs human-confirmed personal evidence at L1 (assumptions), L2 (predict failures), L3 (implement and test boundaries) or L4 (derive and test transfer).

Preview the client configuration, then start the dedicated FastMCP stdio service in a separate terminal. Bind the same workspace and pass `data.run_id` to `arsenal_verify` and `arsenal_replay_bundle`. Follow `next_offset` for list, search and doctor pages. The 4096 B budget counts compact UTF-8 JSON before transport framing.

```sh
mycevo arsenal setup --client codex --dry-run --json
mycevo-arsenal-mcp --workspace-root .
```

### Bring your own engine

The 18 environment declarations cover one core and 17 optional profiles. Five engines ran positive and negative controls over both CLI and real FastMCP stdio. The other 12 optional profiles have no live results here. The skill index lists possible pairings. The table below shows the tested adapters.

| Tested engine | Tool ID | Scope |
|---|---|---|
| DeepInverse 0.5.0 | `inverse.deepinv_adjoint_verify` | 2×2 adjoint identity and eight projected Landweber steps |
| Mitsuba 3.9.1 | `inverse.mitsuba_beer_lambert` | Scalar absorption through a slab, 32,768 samples |
| CoolProp 8.2.0 | `thermo.coolprop_cycle_verify` | Water state round trip and two-reservoir cycle balances |
| Cantera 3.2.0 | `combustion.cantera_equilibrium_verify` | Methane–air HP equilibrium, element and enthalpy balances |
| Jacobian 0.23.0 / MCP 2.2.0 | `math.jacobian_cross_check` | Exact 2×2 rank and Gram trace checked alongside SciPy SVD |

Install Cantera 3.2.0 in a separate virtual environment. Replace the example path with its absolute interpreter path. Use a native CPython executable and a path without whitespace, including the resolved target. Use only trusted configurations. Check for `ready` and an executable plan before running.

```sh
export MYCEVO_ARSENAL_ENV_CANTERA_PYTHON=/absolute/path/to/cantera-venv/bin/python
mycevo arsenal doctor --probe --environment-id cantera --json
inputs='{"temperature_k":300,"pressure_pa":101325,"phi":1,"claimed_k":2225.52,"atol_k":1}'
mycevo arsenal plan combustion.cantera_equilibrium_verify --inputs "$inputs" --json
mycevo arsenal run combustion.cantera_equilibrium_verify --inputs "$inputs" --json
```

Expect `consistent_on_tests`. Change `claimed_k` to 1500 and repeat the plan and run for `contradicted`. Verify and replay as above using the new receipt’s `data.run_id`. Verification works offline. Replay checks the environment ID, engine, Python and adapter versions, and the interpreter and venv digest. Changing the configuration source alone is allowed. A different binding returns `replay_mismatch`. For multiple engines, point `MYCEVO_ARSENAL_BYO_CONFIG` at a local JSON file as shown in the [release notes](docs/release/RELEASE_NOTES_v0.2.0-arsenal-mvp.md). Configure the stdio host before launch too. Engines ship separately. Process isolation provides no OS sandbox. Cleanup cannot guarantee termination of a malicious descendant that clears its environment.

For comparison, inspect a discovery-only profile and list the Jacobian profile without probing.

```sh
mycevo arsenal doctor --probe --environment-id openfoam --json
mycevo arsenal doctor --environment-id jacobian --json
```

[Jacobian](bridges/jacobian/README.md), [openPASO](bridges/openpaso/README.md) and [ToolUniverse](bridges/tooluniverse/README.md) provide offline protocol examples. See [setup and trust boundaries](docs/integrations/arsenal/README.md) and [third-party notices](THIRD_PARTY_NOTICES.md).

## The research workflow

An agent records a proposed method change with inputs, evidence, diffs and provenance. A reviewer checks the candidate. The next agent can inspect the reasoning in a [handoff example](examples/cross-agent-handoff/README.md). For the [PaperFrames preview](docs/releases/v0.2.0-rc.1.md), Docling extracts a paper into an intermediate representation and Typst builds the PDF. Both are optional runtimes. Corpus Factory handles metadata and Shortcraft produces candidate cards for review.

After installation, try the [five-minute demo](docs/getting-started/five-minute-demo.md) in a temporary workspace.

```sh
workspace=$(mktemp -d)
export MYCEVO_USER_ROOT="$workspace/user"
mycevo --root "$workspace/project" init --json
mycevo --root "$workspace/project" demo --json
mycevo --root "$workspace/project" doctor --json
mycevo --root "$workspace/project" mcp install claude --dry-run
```

Expect `pending validation` and `promotion_performed: false`. `mycevo status`, `workspace` and `provenance` cover diagnostics, registration and append-only history. L0 uses portable files and commands. L1 covers tested adapter paths such as configuration previews. Native L2 capture remains a roadmap item.

The [release contract](docs/release/community-release-contract.md) reserves **Community** for a complete single-user lifecycle. Inspection, rollback, migration and deletion are partial. Stable human decisions, canonical promotion, handoff packages and state export are outstanding. Legacy recall, intake, closeout and evaluation paths remain checkout compatibility features. Shared state, roles and sync belong to the [future Team scope](docs/product/community-team-boundary.md).

## Development and verification

```sh
python -m pip install pytest
python -m pytest -q -ra -p no:cacheprovider
python scripts/validate_arsenal_skills.py --json
python scripts/public_release.py audit
python scripts/public_release.py stage --destination "$(mktemp -d)/public"
```

On macOS arm64 with Python 3.12.14, all 416 public files matched. The source, export and offline wheel environments each recorded 997 passed, 3 skipped, 0 failed. All 11 CLI and stdio operations agreed. Five engines passed 20 control runs, 30 verifications and 30 replays. Windows, cross-hardware reproducibility, live client installs, other solvers and configured Docling/Typst remain unverified. Independent blind review and formal legal approval are pending for this integration.

## Licensing

[LICENSE](LICENSE) and [NOTICE](NOTICE) cover this Apache-2.0 distribution. See the [FAQ](LICENSING_FAQ.md), [commercial guide](COMMERCIAL-LICENSE.md) and [license provenance](docs/release/license-provenance.md). The historical candidate license is a separate review artifact.

[Contributions](CONTRIBUTING.md) during preview include reproducibility reports, adapter proposals and minor documentation corrections. Substantive code awaits the contributor process. Follow [security guidance](SECURITY.md) and the [public manifest](docs/release/public-file-manifest.yaml). Keep prompts, raw data, credentials, private paths, unpublished work and local ledgers out of reports.
