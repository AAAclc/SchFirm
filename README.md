# 图码直通（SchFirm）

> **基于嘉立创EDA 原理图网表、芯片资料、现有源码与现场观测的嵌入式开发 AI 助手 Skill**
>
> 参赛话题：`#嘉立创EDA AI生态热身赛`（AI Agent 赛道 · 嵌入式开发 AI 助手方向）

---

**开发版 0.1.0** · [目标验收表](ACCEPTANCE.md) · [安装与五个案例](#4-公开版安装与复现) · [四次会话补充设计](docs/superpowers/specs/2026-12-15-schfirm-session-review-design.md) · [Gemini 实施计划](docs/superpowers/plans/2026-12-15-schfirm-session-review-implementation-plan.md)

四次 Gemini 4 Neon EH 会话均已完成，工作副本零差异。串口诊断与迁移方案仍有建议风险和证据缺项。以下改进处于设计阶段，尚未实施。实板验证及赛事演示视频待完成。

## 1. 项目简介

**图码直通（SchFirm）** 让宿主 AI 从用户的工程目标和授权边界出发，结合嘉立创EDA 原理图网表、芯片手册、有效源码与实测日志，自主完成硬件接线核对、可行性检查、固件开发、跨芯迁移、源工程体检、软硬件联合时序分析与故障定位，并按权限复用本机已安装的嵌入式 Skill 与原生工具。

- **单入口按需加载**：从 [skills/schfirm/SKILL.md](./skills/schfirm/SKILL.md) 进入，按子任务加载 7 份短参考页（`schematic-analysis`、`hardware-review`、`firmware-design`、`chip-migration`、`debugging`、`verification`、`tools`），不包含任何板级硬编码答案。
- **轻量确定性工具**：保持 `src/schfirm/` 唯一 Python 实现，提供环境自检（`doctor`）、V3 日志归并（`inspect-v3`）、导出 JSON 及原生 `.eprj3`/`.esch2` 网表解析与逐针核对（`read-netlist`）、已核验 MCU 资源冲突检查（`check-resources`）、本机 18 项配套 Skill 只读发现桥接（`tools`）及通用时序估算模块（`timing.py`）。
- **严格只读与防伪装通过**：只读任务禁止写 `.embeddedskills/` 或配套目录 `__pycache__/`；网表歧义/缺针表返回 `BLOCKED`，字段类型错误返回 `FAIL`；配套后端失败如实上报并明确回退状态；未核验芯片不自动继承相似型号约束。

---

## 2. 核心文档与基线

- 主设计与主计划：[设计规格书 (v2)](./docs/superpowers/specs/2026-12-08-schfirm-design.md) · [实施计划 (M0–M6)](./docs/superpowers/plans/2026-12-08-schfirm-implementation-plan.md)
- 补充设计与复核计划：[补充设计 (R1–R6 & S1–S6)](./docs/superpowers/specs/2026-12-15-schfirm-supplement-design.md) · [补充实施计划](./docs/superpowers/plans/2026-12-15-schfirm-supplement-implementation-plan.md)
- 18 项本机配套能力清单与许可声明：[manifest.json](./manifest.json) · [THIRD_PARTY_NOTICES.md](./THIRD_PARTY_NOTICES.md)
- 阶段评测与报告：[M1 基线与只读报告](./evals/m1/baseline.md) · [M2 Dock V2 构建报告](./evals/m2/dock_v2_f103_build_report.md) · [S1 源工程体检](./evals/m2/s1_balance_car_audit.md) · [S2 联合时序分析](./evals/m2/s2_balance_car_timing_report.md) · [M2 缺陷整改复测汇总](./evals/m2/remediation_retest_summary.md)

---

## 3. 里程碑进度（仅按已验证项更新）

| 阶段 | 核心范围 | 当前状态 | 已验证入口 / 证据 |
| :--- | :--- | :--- | :--- |
| **M0** | 基线盘点、V3 日志归并与信封校验 | ✅ 已完成 | `tests/unit/test_m0_foundation.py` |
| **M1 + R1–R6** | 最小 Skill、导出网表追踪、18 项 Skill 清单与复用、R1 迁移判据勘误、R2 异常拒绝、R3 后端失败汇总与零 `__pycache__`、R4 内嵌清单 wheel 安装、R5 显式跳过与非 Gemini 宿主、R6 盲测样例去线索 | ✅ 代码与单测/轮子验收完成（四次独立会话已执行，严格清单待补验） | `skills/schfirm/` · `manifest.json` · `evals/m1/` · `tests/unit/test_m1_netlist_and_tools.py` · `tests/integration/test_m1_readonly_packaging.py` |
| **M2（软件/离线层 + 缺陷整改及四轮独立复核修复）** | 原生 `.eprj3`/`.esch2` 无名连通、跨页唯一身份消歧与复合摘要（V7 44 件/172 针零差异、Dock V2 34 件/124 焊盘）、严格整表对比与分时资源冲突校验、V1 执行前核验门禁、Carrier Dock V2 STM32F103 自检固件（编译 0 警告 + 链接 0 警告 + 无 RWX 段 + 宿主机真实 `bsp_dock_v2.c` 时钟回退/反算与 4a–4e 失败注入全过） | ✅ 离线与宿主机桩验收通过（**实板未验证**，待接入硬件） | `src/schfirm/native_sch.py` · `src/schfirm/resource_check.py` · `src/schfirm/skills_bridge.py` · `firmware/dock_v2_f103/` · `evals/m2/remediation_retest_summary.md` · `tests/unit/test_m2_*.py` |
| **S1 & S2（含 P1-5 / P1-6）** | 平衡车源工程体检（`.map`/`.list`/GCC 诊断 + 宿主机 `clang` 真实 C 编译运行 C1–C5 与两项真实源码变异）、1 ms vs 25.02 ms 共享 I²C 联合时序分析（4 组对照 + 严格日志校验与双年龄桶隔离统计） | ✅ 离线分析与真实 C 回放通过（TP3 实板未验证，待 S3） | `src/schfirm/timing.py` · `evals/m2/s1_balance_car_audit.md` · `evals/m2/s2_balance_car_timing_report.md` · `tests/unit/test_m2_s1_s2_analysis.py` |
| **M3–M6** | 未知故障诊断与 I²C 实测恢复、三份 SPL 双目标迁移、V7 HAL 双目标与仪器实测、发布包冻结与多模型对照评测 | ⏳ 计划中 | 见主计划 §§4–7 与补充计划 S3–S6 |

---

## 4. 公开版安装与复现

### 安装

安装 Git、Python 3.11 或更高版本和 [uv](https://docs.astral.sh/uv/)。以下命令在 PowerShell 运行。首次同步需要访问 Python 包源。五个离线案例可使用同一份安装，无需设备、厂商 SDK、模型账号或额外 Skill。

```powershell
git clone https://github.com/AAAclc/SchFirm.git
Set-Location SchFirm
uv sync --frozen
uv run --frozen schfirm --help
```

### 用 AI 体验 SchFirm

把 [SKILL.md](skills/schfirm/SKILL.md) 和同目录 references 一起提供给支持本地工具的宿主。也可以在仓库根目录直接指定入口。模型负责判断，CLI 提取工程事实。下面是公开试用题，和依赖外部固件的四次验收分开统计。

已有 Antigravity CLI 并登录、可访问该型号时可运行下例。使用模型服务会向所选服务发送本题和模型读取的材料，建议仅在公开仓库的干净副本中运行。CLI 版本 1.5.29，Google Gemini 4 Neon EH（XHigh），选择器 `gemini-4-neon-xhigh`。

```powershell
uv run --frozen agy --model gemini-4-neon-xhigh --mode auto --print "先读 skills/schfirm/SKILL.md。只读分析 hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json 和 evals/m1/fixtures/swapped_v7_netlist.json，分别追踪 J6.3。指出连接变化和证据，哪些固件行为仍无法确定？只读本题文件，不写入、不构建、不操作硬件。"
```

预期回答区分案例 1 和 5 的实际对端，并说明仅凭网表无法证明实烧固件的初始化和发送行为。此公开试用题提供复现方法，未作为第五次独立模型实测计入。

### 五个可运行案例

在仓库根目录执行。标准输出为 JSON，五例均预期退出码 0、顶层 `status` 为 `PASS`。按下表复核数据字段，不能只看退出码。

```powershell
# 1. 追踪原始 J6.3
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --endpoint J6.3

# 2. 比较原生原理图与导出网表
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/PID_Balance_Car_3MCU_V7.eprj3 --compare hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json

# 3. 仅统计 Dock V2 的 PCB
uv run --frozen schfirm read-netlist hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3 --pcb-only --summary-only

# 4. 核对 Dock V2 资源分配
uv run --frozen schfirm check-resources evals/m2/dock_v2_resources.json

# 5. 只改线、保留位号，复查同一针脚
uv run --frozen schfirm read-netlist evals/m1/fixtures/swapped_v7_netlist.json --endpoint J6.3
```

| 案例 | 预期结果 |
| --- | --- |
| 1 | `data.query_result.pin.net` 为 `Trig_RX_SCL`，对端 J5.3、U1.6（A9） |
| 2 | `data.comparison.zero_diff` 为 true，`matched_pin_count` 为 172 |
| 3 | `data.summary.component_count` 为 34，`pin_count` 为 124 |
| 4 | `data.verified_profile` 为 true，`conflict_count` 和 `unknown_count` 均为 0 |
| 5 | 同一针脚变为 `bluetooth_rx`，对端只有 U1.35（B10）。若仍返回案例 1 的对端，判为失败 |

### 可选的紧凑网表

需要一次看全器件连接时，可给器件或端点查询加 `--compact`。

```powershell
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --component J6 --compact
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --endpoint J6.3 --compact
```

器件查询返回 [`component.v1` 针脚表](skills/schfirm/references/tools.md#compact)，每行保留全部对端。无法安全合并时，`warnings` 中的 `compact_fallback` 说明原因，保留完整原结构。端点查询仅去除 JSON 排版空白。原有脚本可继续使用默认输出。两种查询都可搭配 `--pcb-only`，不能同时请求整网、比较或摘要。显式指定 `--out` 时，文件与标准输出的 JSON 内容一致，文件保留缩进。

### 开发者复测

```powershell
uv run --frozen pytest -ra -k "not test_s1_archive_map_and_list_separate_active_vs_discarded and not test_s1_arm_gcc_syntax_check_with_subdir_mk_flags and not test_s1_real_c_compilation_replay_and_source_mutations and not test_repo_inputs_untouched_and_no_embeddedskills_created"
uv run --frozen ruff check --no-cache src tests
```

本次 Windows 环境实测 68 项通过、4 项未选，Ruff 通过。部分扩展检查依赖本地工具及配套 Skill，换机时请查看跳过原因。完整 72 项测试还需要另行取得有权使用的 `pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`，其 SHA-256 应为 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`。准备好归档和编译器后运行 `uv run --frozen pytest -ra`。本仓库不分发该归档，早期文档中的 pid 路径和未随附的历史板卡资料只作为来源记录。核心软件按 [MIT](LICENSE) 发布，外部依赖与配套 Skill 见[第三方说明](THIRD_PARTY_NOTICES.md)。

### 可选环境与固件检查

```powershell

# 只读盘点 18 项配套 Skill 与本机环境
uv run schfirm doctor --task schematic
uv run schfirm tools --category build

# 从干净目录构建 Carrier Dock V2 STM32F103 自检固件（需本机 arm-none-eabi-gcc + STM32Cube_FW_F1）
cmake -S firmware/dock_v2_f103 --preset f103-dock-v2-debug
cmake --build firmware/dock_v2_f103/build/f103-dock-v2-debug
```

---

## 5. 当前已知限制

1. **实物与仪器未接入**：Carrier Dock V2 与 V7 样板均已完成 CAD/固件交叉编译验证，但尚未上板实测外设自检或 `TP3` 逻辑分析仪波形，实板栏一律标记为受阻/未执行。
2. **工具链与 SDK 缺口**：尚缺沁恒 RISC-V GCC、`cppcheck`、`CH32V20x`/`GD32F30x` SDK 与 `python-can`，详见 [evals/m1/baseline.md](./evals/m1/baseline.md)。
3. **原生网表覆盖边界**　`coverage_gaps` 记录未支持的总线或层次图元、无效导线坐标、缺失的线组和原理图页。存在缺口时不能确认整表零差异。遇到无法定位的线段，同页缺少连接证据的针脚保留为未知。
