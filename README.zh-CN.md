# MycEvo

[English](README.md) | **简体中文** · [交互展示页](docs/showcase/index.html) · [武器库发布说明](docs/release/RELEASE_NOTES_v0.2.0-arsenal-mvp.md)

MycEvo 是面向科研自进化的本地治理内核。研究者在 Codex、Claude Code、Cursor 等 Agent 之间切换时，可以追溯方法为何改变、哪些证据支持它、什么反例会推翻它。是否采纳由人决定。确定性示例无需模型或 API 密钥。

> **Source-Available Technical Preview（技术预览版）** · PaperFrames v0.2.0-rc.1 与科研武器库 MVP · [Apache-2.0](LICENSE)。GitHub 文件页显示 HTML 源码，下载后可直接用浏览器打开交互展示页。

## 能源动力与机械工程科研武器库

**网格加密后，CFD 结果真的收敛了吗？** 从要检验的物理主张出发，先跑正控，再改变一个输入，观察什么条件会推翻主张。技能分发参考 [K-Dense 技能目录](https://github.com/K-Dense-AI/scientific-agent-skills/tree/cf1d86a151032053f89089b79f24642240b754cb)，工具发现、响应预算和证据重放借鉴 REA 的架构设计。

```text
6 个领域、14 项技能 ── python -IS ──► 独立离线检查
        │ 共用正反例
CLI + FastMCP stdio ──► 统一服务与输入契约校验 ──► 22 项工具
                           ├─ 17 项纯标准库内置计算
                           └─ 5 项隔离 BYO-Engine 适配器
两条执行路径 ──► SQLite 证据账本 ──► 核验、重放、未决问题与反例
```

### 离线运行正反例

在源码根目录使用 Python 3.10 或更高版本。14 项技能都带有仅依赖标准库的独立脚本和正反例。wheel 提供服务、CLI 和 stdio 入口，独立脚本及桥接样例随源码分发。

```sh
python -IS skills/cfd-grid-convergence/scripts/check.py --demo good --json
python -IS skills/cfd-grid-convergence/scripts/check.py --demo bad --json
```

细、中、粗网格的值依次为 [101, 104, 116]，加密比为 2，得到观测阶数 2、细网格收敛指数 GCI 约 1.2376%。正控返回 `consistent_on_tests`，退出码为 0。把粗网格值改为 100，相邻差分变号，反例返回 `contradicted` 和 `oscillatory_sequence`，退出码为 3。服务命令即使发现矛盾也可能正常退出，须查看判定结果。

### 按物理主张查找技能

点击技能名查看输入、假设与样例。在对应技能目录运行 `python -IS scripts/check.py --demo good --json`，把 `good` 换为 `bad` 即可复现表中反例。统一工具目录还提供功率平衡、力平衡和伴随点积检验三个内核。

| 领域 | 待检验的主张 | 技能 | 反例 → 错误码 | 可选 BYO 环境 |
|---|---|---|---|---|
| 燃烧动力学 | 元素是否守恒 | [combustion-balance-audit](skills/combustion-balance-audit/SKILL.md) | H₂O 减至 1 mol → `element_imbalance` | cantera |
| 燃烧动力学 | 点火峰值是否被截断 | [ignition-mechanism-check](skills/ignition-mechanism-check/SKILL.md) | 删除末次采样 → `peak_censored` | cantera |
| 热力学与传热 | 循环熵产是否非负 | [thermal-cycle-audit](skills/thermal-cycle-audit/SKILL.md) | 放热 50 → 40，做功 50 → 60 → `negative_entropy_generation` | coolprop |
| 热力学与传热 | 壁面热流是否闭合 | [heat-flux-closure](skills/heat-flux-closure/SKILL.md) | 右端源项减半 → `flux_nonclosure` | coolprop |
| 流体与喷雾 | 三网格是否单调收敛 | [cfd-grid-convergence](skills/cfd-grid-convergence/SKILL.md) | 粗网格值 116 → 100 → `oscillatory_sequence` | openfoam, openpaso |
| 流体与喷雾 | 索特平均直径是否正确 | [spray-spectrum-audit](skills/spray-spectrum-audit/SKILL.md) | 误报 15 μm → `moment_mismatch` | pot |
| 流体与喷雾 | 流场快照演化是否一致 | [flow-modal-audit](skills/flow-modal-audit/SKILL.md) | 交换前两个目标快照 → `snapshot_mismatch` | openpiv |
| 光学层析逆问题 | 加权伴随关系是否成立 | [tomography-adjoint-audit](skills/tomography-adjoint-audit/SKILL.md) | B 改为 Aᵀ + I → `adjoint_mismatch` | pylops, deepinv |
| 光学层析逆问题 | 投影残差是否在噪声界内 | [sparse-view-inversion](skills/sparse-view-inversion/SKILL.md) | 首个读数加 1 → `model_incompatible` | deepinv, pylops, mitsuba |
| 机械 CAE 与储能 | 四面体朝向是否正确 | [cad-mesh-quality](skills/cad-mesh-quality/SKILL.md) | 交换两节点 → `inverted_element` | cadquery, freecad, gmsh |
| 机械 CAE 与储能 | 支承能否消除刚体模态 | [fem-rigid-mode-audit](skills/fem-rigid-mode-audit/SKILL.md) | 移除支承 → `unconstrained_mode` | openpaso, dolfinx |
| 机械 CAE 与储能 | 电量与热量是否闭合 | [battery-electrothermal-audit](skills/battery-electrothermal-audit/SKILL.md) | 反转 ΔSOC 符号 → `charge_nonclosure` | pybamm |
| UQ 与科研证伪 | 灵敏度与量纲是否一致 | [uq-sensitivity-audit](skills/uq-sensitivity-audit/SKILL.md) | 米与秒相加 → `dimension_mismatch` | salib, jacobian |
| UQ 与科研证伪 | 帕累托前沿能否复现 | [solver-pareto-replay](skills/solver-pareto-replay/SKILL.md) | 改动 C 并保留旧摘要 → `evidence_digest_mismatch` | openpaso, tooluniverse |

### 记录证据并跨 Agent 重放

在可信源码目录中启用虚拟环境，使用 POSIX shell 运行下列命令。先审阅计划，再执行计算。`.mycevo/arsenal/` 仅在本地保留。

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

一起审阅**证据（Evidence）、未决问题（Unknowns）与证伪记录（Falsification）**。SQLite 账本按内容摘要索引证据，保留问题修订与反例引用。确定性重放匹配只能说明冻结输入下结果一致，科学结论仍待人工复核。

- 方法就绪度 `MethodReadiness` 取决于适用范围、证据、阻断项和审阅状态。
- 个人掌握度 `OwnerMastery` 单独记录，必须有人工确认的个人证据。L1 能解释假设，L2 能预判失效，L3 能实现并测试边界，L4 能推导并检验迁移效果。工具运行成功不会自动升级个人掌握度。

先预览客户端配置，再在另一终端启动独立 FastMCP stdio 服务。绑定同一工作区，把运行结果中的 `data.run_id` 交给 `arsenal_verify` 与 `arsenal_replay_bundle`。目录、搜索和环境诊断按 `next_offset` 翻页。首屏及后续各页按紧凑 UTF-8 JSON 计，预算为 4096 B，不含传输协议外壳。

```sh
mycevo arsenal setup --client codex --dry-run --json
mycevo-arsenal-mcp --workspace-root .
```

### 隔离接入自备引擎（BYO-Engine）

18 份环境声明包括 1 份核心环境和 17 份可选环境。下列 5 个引擎已在 CLI 和真实 FastMCP stdio 中分别跑过正反例。其余 12 个可选环境未实跑。上方技能表列出可选关联，实际适配器范围见下表。

| 实测引擎 | 工具 ID | 检验范围 |
|---|---|---|
| DeepInverse 0.5.0 | `inverse.deepinv_adjoint_verify` | 2×2 伴随点积与八步非负 Landweber 迭代 |
| Mitsuba 3.9.1 | `inverse.mitsuba_beer_lambert` | 均匀平板纯吸收，标量模式采样 32,768 次 |
| CoolProp 8.2.0 | `thermo.coolprop_cycle_verify` | 水的状态往返、双热源循环能量与熵平衡 |
| Cantera 3.2.0 | `combustion.cantera_equilibrium_verify` | 甲烷空气定焓定压平衡、元素与焓守恒 |
| Jacobian 0.23.0 / MCP 2.2.0 | `math.jacobian_cross_check` | 2×2 矩阵精确秩、Gram 矩阵迹与 SciPy 奇异值交叉检验 |

在独立虚拟环境安装 Cantera 3.2.0，将示例路径替换为该环境解释器的绝对路径。请使用可信配置和原生 CPython 可执行文件。解释器路径和解析后的目标路径均不得含空白字符。确认探测结果为 `ready`、计划可执行后再运行。

```sh
export MYCEVO_ARSENAL_ENV_CANTERA_PYTHON=/absolute/path/to/cantera-venv/bin/python
mycevo arsenal doctor --probe --environment-id cantera --json
inputs='{"temperature_k":300,"pressure_pa":101325,"phi":1,"claimed_k":2225.52,"atol_k":1}'
mycevo arsenal plan combustion.cantera_equilibrium_verify --inputs "$inputs" --json
mycevo arsenal run combustion.cantera_equilibrium_verify --inputs "$inputs" --json
```

预期为 `consistent_on_tests`。将 `claimed_k` 改为 1500 后重新计划并运行，预期为 `contradicted`。沿用上文的核验和重放步骤，传入本次回执的 `data.run_id`。核验可离线执行。重放会比对环境 ID、引擎版本、Python 版本、适配器版本及解释器与虚拟环境的摘要。仅改变配置来源可以重放，绑定不符会返回 `replay_mismatch`。多引擎配置可将 `MYCEVO_ARSENAL_BYO_CONFIG` 指向[发布说明](docs/release/RELEASE_NOTES_v0.2.0-arsenal-mvp.md)所示的本地 JSON 文件，启动 stdio 前也须设置。自备引擎不随包分发，进程隔离不提供操作系统级沙箱，无法保证终止主动清除环境变量的恶意后代进程。

以下命令仅探测 OpenFOAM 的可执行文件，并在不探测的情况下查看 Jacobian 环境声明。

```sh
mycevo arsenal doctor --probe --environment-id openfoam --json
mycevo arsenal doctor --environment-id jacobian --json
```

[Jacobian](bridges/jacobian/README.md)、[openPASO](bridges/openpaso/README.md) 和 [ToolUniverse](bridges/tooluniverse/README.md) 提供离线协议映射样例。详见[客户端设置与信任边界](docs/integrations/arsenal/README.md)和[第三方许可清单](THIRD_PARTY_NOTICES.md)。

## 科研工作流

Agent 记录方法变更候选、输入、证据、差异与来源。研究者审阅候选，后续 Agent 通过[交接示例](examples/cross-agent-handoff/README.md)了解推理依据。[PaperFrames 预览版](docs/releases/v0.2.0-rc.1.md) 使用 Docling 将论文提取为中间表示，再由 Typst 构建 PDF。两者需要单独配置。Corpus Factory 处理元数据，Shortcraft 生成待审候选卡。

安装后，可在临时工作区运行[五分钟演示](docs/getting-started/five-minute-demo.md)。

```sh
workspace=$(mktemp -d)
export MYCEVO_USER_ROOT="$workspace/user"
mycevo --root "$workspace/project" init --json
mycevo --root "$workspace/project" demo --json
mycevo --root "$workspace/project" doctor --json
mycevo --root "$workspace/project" mcp install claude --dry-run
```

预期得到 `pending validation` 和 `promotion_performed: false`。`mycevo status`、`mycevo workspace`、`mycevo provenance` 分别用于状态诊断、工作区登记和只追加的来源记录。L0 通过文件和命令交接，L1 覆盖已测试的适配路径，例如客户端配置预览。L2 原生事件捕获仍在规划中。

依据[发布契约](docs/release/community-release-contract.md)，单用户生命周期完整交付后才使用 **Community** 名称。候选检查、回滚、迁移和删除仍有缺口。人工裁决、正式晋升、交接包及状态导出尚无完整稳定的公开接口。旧版召回、采集、收尾和评估入口仅用于源码兼容。共享状态、角色和同步属于[未来 Team 版范围](docs/product/community-team-boundary.md)。

## 开发与验证

```sh
python -m pip install pytest
python -m pytest -q -ra -p no:cacheprovider
python scripts/validate_arsenal_skills.py --json
python scripts/public_release.py audit
python scripts/public_release.py stage --destination "$(mktemp -d)/public"
```

macOS arm64、Python 3.12.14 实测，公开导出 416 个文件逐项匹配。源码树、导出树、离线 wheel 安装环境各 997 项通过、3 项跳过、0 项失败。11 项 CLI 与 stdio 操作一致。5 个引擎的 20 次正反例、30 次核验、30 次重放均符合预期。Windows、跨硬件数值重现、真实客户端安装、其他外部求解器和配置后的 Docling/Typst 尚待验证。本次集成仍待独立盲审和正式法务核准。

## 许可、贡献与隐私

本发行包采用 [Apache-2.0](LICENSE)，详见 [NOTICE](NOTICE)、[许可问答](LICENSING_FAQ.md)、[商业许可说明](COMMERCIAL-LICENSE.md)和[许可来源](docs/release/license-provenance.md)。历史候选许可文本仅供独立审阅。

预览期间欢迎按[贡献指南](CONTRIBUTING.md)提交复现报告、适配建议和小幅文档修正。实质性代码贡献待贡献流程获批。请遵循[安全规范](SECURITY.md)和[公开文件清单](docs/release/public-file-manifest.yaml)，不要提交私有提示词、原始数据、凭据、本机绝对路径、未发表研究或本地账本。
