# MycEvo · v0.2.0 Arsenal MVP

**Energy, Power & Mechanical Scientific Arsenal** · Source-Available Technical Preview · Apache-2.0

This milestone builds on PaperFrames v0.2.0-rc.1. The package version remains `0.2.0rc1`. Open `docs/showcase/index.html` locally to explore the bilingual guide without network access.

## What changed

- Start with a claim in combustion, thermal systems, flow and sprays, optical inversion, mechanical CAE and storage, or uncertainty quantification. Each of 14 skill folders contains a standard-library checker, a control and a counterexample with an expected failure code.
- Plan and run 17 deterministic kernels through a shared schema-checked CLI and FastMCP stdio service. Page through the catalog and environment diagnostics within 4096 B of compact JSON per page.
- Verify and replay a run across agents in one trusted workspace. Inspect SQLite evidence, unresolved questions and falsification witnesses together. Method readiness and human-confirmed personal mastery remain separate.
- Inspect 17 optional BYO-Engine profiles and three offline bridge examples. External solvers and SDKs are installed separately. The technical baseline covers discovery and mapping only.

## Try one claim

From the source root with Python 3.10+ run the two commands separately.

```sh
python -IS skills/cfd-grid-convergence/scripts/check.py --demo good --json
python -IS skills/cfd-grid-convergence/scripts/check.py --demo bad --json
```

The first run yields order 2 and fine-grid GCI ≈ 1.2376%. Changing the coarse value from 116 to 100 triggers `oscillatory_sequence` and exits 3. Both outcomes await review.

## Source distribution

| Path | Contents |
|---|---|
| `skills/`, `plugin.json`, `.claude-plugin/` | Portable skill packages and discovery metadata |
| `src/mycevo/arsenal/` | Catalog, kernels, ledger, CLI and MCP service included in the wheel |
| `bridges/`, `docs/integrations/arsenal/` | Jacobian, openPASO and ToolUniverse protocol fixtures and client previews |
| `docs/showcase/`, `docs/release/` | Static page, release notes and default-deny public manifest |
| `tests/test_arsenal_*.py` | Controls, replay, distribution and documentation checks |

## Verification and limits

At `a48f07c` on macOS arm64 with Python 3.12.14, the public export matched all 400 selected files. The exported suite recorded **905 passed, 3 skipped, 0 failed**. A separate offline wheel installation passed dependency checks. Three blind reviews found 10, then 6, then 0 blockers after fixes (final `BLOCKER_COUNT = 0`). These figures predate the showcase and its tests. Recheck the current checkout and a fresh export with development dependencies installed.

```sh
python scripts/validate_arsenal_skills.py --json
python scripts/public_release.py audit
dest=$(mktemp -d)/public
python scripts/public_release.py stage --destination "$dest"
python -m pytest -q -ra -p no:cacheprovider
(cd "$dest" && PYTHONPATH="$PWD/src:$PWD" python -m pytest -q -ra -p no:cacheprovider)
```

Audit and stage should return `ok=true`, `blocked=[]` and matching file hashes. Keep private ledgers and data out of the export. Windows command wrappers, NTFS junctions and the configured Docling/Typst path were skipped. Real client installation, live solver interoperability and physical accuracy require separate checks.

Human decisions, canonical promotion, handoff packages and user-state export lack stable standalone contracts. Inspection, rollback, migration and deletion remain partial. Consult `LICENSE`, `NOTICE` and `THIRD_PARTY_NOTICES.md` for licensing. This technical preview carries no publication approval.

## 中文摘要

本次预览面向能源动力与机械工程，覆盖六个领域、14 项可离线执行的技能和 17 个确定性内核。每项技能都配有正控、反例及预期错误码。CLI 与独立 FastMCP stdio 共用证据账本，可跨 Agent 核验和重放。方法就绪度与个人掌握度分别评估。

在源码目录直接打开 `docs/showcase/index.html` 即可切换中英文。基线提交 `a48f07c` 在 macOS arm64 上通过公开导出与离线 wheel 安装验证，导出树 905 项通过、3 项跳过，三轮盲审后阻断项归零。Windows、真实客户端安装和外部重型求解器仍需另验。可选引擎不随包分发，重放一致也不能代替科学审阅。
