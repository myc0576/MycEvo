# MycEvo · v0.2.0 Arsenal MVP

**Energy, Power & Mechanical Scientific Arsenal** · Source-Available Technical Preview · Apache-2.0

This milestone builds on PaperFrames v0.2.0-rc.1. The package version remains `0.2.0rc1`. Open `docs/showcase/index.html` locally to explore the bilingual guide without network access.

## What changed

- Start with a claim in combustion, thermal systems, flow and sprays, optical inversion, mechanical CAE and storage, or uncertainty quantification. Each of 14 skill folders contains a standard-library checker, a control and a counterexample with an expected failure code.
- Plan and run 22 tools (17 standard-library kernels and 5 isolated BYO-Engine adapters) through a shared schema-checked CLI and FastMCP stdio service. Page through the catalog and environment diagnostics within 4096 B of compact JSON per page.
- Verify and replay a run across agents in one trusted workspace. Inspect SQLite evidence, unresolved questions and falsification witnesses together. Method readiness and human-confirmed personal mastery remain separate.
- Inspect 18 environment declarations (1 core and 17 optional) and three offline bridge examples. Five optional profiles have live adapter tests. Install external engines separately.

## Try one claim

From the source root with Python 3.10+ run the two commands separately.

```sh
python -IS skills/cfd-grid-convergence/scripts/check.py --demo good --json
python -IS skills/cfd-grid-convergence/scripts/check.py --demo bad --json
```

The first run yields order 2 and fine-grid GCI ≈ 1.2376%. Changing the coarse value from 116 to 100 triggers `oscillatory_sequence` and exits 3. Both outcomes await review.

## Five live BYO-Engine checks

Both channels ran each control independently on macOS arm64. Each positive case returned `consistent_on_tests`. Each negative case returned `contradicted` with the code shown.

| Tested environment | Positive observation | Negative code | CLI +/− | FastMCP stdio +/− |
|---|---|---|---|---|
| DeepInverse 0.5.0 | 2×2 adjoint identity and eight projected Landweber steps · 16 = 16 · 3.605551 → 0.422912 | `adjoint_mismatch` | ✓ / ✓ | ✓ / ✓ |
| Mitsuba 3.9.1 | Scalar absorption through a slab, 32,768 samples · abs(0.373199 − exp(−1)) ≈ 0.00532 &lt; 0.02 | `transmission_mismatch` | ✓ / ✓ | ✓ / ✓ |
| CoolProp 8.2.0 | Water state round trip and two-reservoir cycle balances · ΔT ≈ 6.08 × 10⁻¹² K | `negative_entropy_generation` | ✓ / ✓ | ✓ / ✓ |
| Cantera 3.2.0 | Methane–air HP equilibrium, element and enthalpy balances · T ≈ 2225.52 K | `flame_temperature_mismatch` | ✓ / ✓ | ✓ / ✓ |
| Jacobian 0.23.0 / MCP 2.2.0 | Exact 2×2 rank and Gram trace checked alongside SciPy SVD · rank = 2 · tr = 13 · σ = (3, 2) | `rank_mismatch` | ✓ / ✓ | ✓ / ✓ |

The 20 runs produced 10 expected findings of each kind. Both channels verified and replayed their own runs. Stdio also checked the 10 CLI receipts, bringing the totals to **30/30 verifications** (integrity and controls) and **30/30 replays**. Offline verification reads the ledger. Live replay requires the bound environment and checks measurements with `rtol=1e-10`, `atol=1e-9` and exact decisions. Core replay compares digests.

These checks cover individual cases. The adjoint example tests one vector pair. Mitsuba used `scalar_rgb` with seed 719. The water state and aggregate cycle balances do not resolve a full process. Cantera used methane and air with `gri30.yaml` at equilibrium, without kinetics. Jacobian supplied exact matrix operations with SymPy. SciPy supplied the singular values.

### Interpreter and replay checks

Adapter 1.1.0 requires a native CPython release build. The configured interpreter and its resolved path must contain no whitespace. Each probe and run uses a fresh challenge bound to the engine and CPython version. This rejects stale replies. It does not authenticate a malicious native executable. Trust the interpreter, dependencies and host configuration. On macOS and Linux, cleanup targets the worker process group and same-user descendants carrying its unique run token. A malicious descendant that clears the environment may escape cleanup.

Replay checks the original environment ID, engine version, Python version, adapter version and executable digest before comparing measurements. The digest covers the resolved binary path and bytes, venv location, interpreter flags, allowed environment overrides and timeout. It does not hash every installed package. Different configuration sources can identify the same environment. A changed binding returns `replay_mismatch` with `match=false`. Earlier 1.0.0 receipts retain offline verification, but their shorter path-based digests cannot establish the new binding.

### Reproduce a live check

Install the engine in a trusted, separate virtual environment. Save this example outside the repository, replacing the Python path with an absolute path. Add entries for `deepinv`, `mitsuba`, `coolprop` and `jacobian` under `environments` for the full matrix.

```json
{"schema":"arsenal.byo_config.v1","environments":{"cantera":{"python":"/absolute/path/to/cantera-venv/bin/python","timeout_s":30}}}
```

Set `MYCEVO_ARSENAL_BYO_CONFIG` to the file’s absolute path in both hosts before launch. An engine-specific override such as `MYCEVO_ARSENAL_ENV_CANTERA_PYTHON` takes precedence. Keep machine paths private. The fixed worker isolates dependencies and supplies no OS sandbox. Follow the README for a single run. With all five entries ready, run `python -m tests.test_arsenal_byo_adapters` from the source root with the service and pytest installed.

## Source distribution

| Path | Contents |
|---|---|
| `skills/`, `plugin.json`, `.claude-plugin/` | Portable skill packages and discovery metadata |
| `src/mycevo/arsenal/` | Catalog, kernels, ledger, CLI, MCP service, `adapters/specs/` and `adapters/_workers/measure.py` in the wheel |
| `bridges/`, `docs/integrations/arsenal/` | Jacobian, openPASO and ToolUniverse protocol fixtures and client previews |
| `docs/showcase/`, `docs/release/` | Static page, release notes and default-deny public manifest |
| `tests/test_arsenal_*.py` | Controls, replay, distribution and documentation checks |

## Verification and limits

On macOS arm64 with Python 3.12.14 the public export matched **416 files** by size, bytes and SHA-256. Each regression run reported **997 passed, 3 skipped, 0 failed**.

| Environment | Additional checks |
|---|---|
| Source checkout | 14 skills, 3 bridges, zero validation errors |
| Public export | Audit and stage agreed, no blocked or missing required files |
| Fresh offline wheel installation | `uv pip check`, 17 core and 5 adapter specs, 18 environments, 9 schemas, fixed worker, 11 CLI ↔ stdio operations |

The wheel suite uses exported test fixtures, with the main process importing the installed package. Some fixture subprocesses explicitly set a source path. A separate parity run exercises the installed CLI and `mycevo-arsenal-mcp` outside the export. To repeat the offline source and export checks, clear BYO configuration and engine overrides first.

```sh
python scripts/validate_arsenal_skills.py --json
python scripts/public_release.py audit
dest=$(mktemp -d)/public
python scripts/public_release.py stage --destination "$dest"
python -m pytest -q -ra -p no:cacheprovider
(cd "$dest" && PYTHONPATH="$PWD/src:$PWD" python -m pytest -q -ra -p no:cacheprovider)
```

Audit and stage should return `ok=true`, `blocked=[]` and matching file hashes. Audit checks credential patterns, manifest comments and personal paths. Public prefixes reject nested state directories and SQLite files. Keep private ledgers and data out of the export. The exported suite leaves no state directory. Windows command wrappers, NTFS junctions and the configured Docling/Typst path were skipped. Windows execution, cross-hardware numerical reproducibility, native client installation, the remaining 12 optional profiles and broader physical accuracy remain unverified. Independent blind sign-off for this integration and formal legal approval are pending.

Human decisions, canonical promotion, handoff packages and user-state export lack stable standalone contracts. Inspection, rollback, migration and deletion remain partial. Consult `LICENSE`, `NOTICE` and `THIRD_PARTY_NOTICES.md` for licensing. This technical preview carries no publication approval.

## 中文摘要

本次预览覆盖能源动力与机械工程的六个领域、14 项离线技能和 22 项工具，其中 17 项为纯标准库内置计算，5 项为隔离 BYO-Engine 适配器。上表所列引擎均在 CLI 和真实 FastMCP stdio 下实跑，20 次正反例、30 次核验与 30 次重放全部符合预期。引擎需独立安装。重放先核对五项环境绑定，匹配后仍需科学审阅。进程隔离不提供操作系统级沙箱，不能保证清理主动移除环境变量的恶意后代进程。

直接打开 `docs/showcase/index.html` 可切换中英文。macOS arm64 公开导出 416 个文件逐项一致。源码、导出树和离线 wheel 环境各 997 项通过、3 项跳过、0 项失败。Windows、跨硬件数值重现、真实客户端安装、其余 12 个可选环境和 Docling/Typst 仍需另验。本次集成尚待独立盲审签发及正式法务核准。
