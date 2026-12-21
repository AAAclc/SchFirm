# 图码直通 SchFirm

**让 AI 结合嘉立创 EDA 原理图和实际固件，解释接口为什么没反应。**

[独立安装](evals/contest/install.md) · [开发与两次盲修](evals/contest/engineering.md) · [三道公开题](evals/contest/public-cases.md) · [目标验收表](ACCEPTANCE.md) · [Skill 入口](skills/schfirm/SKILL.md) · 开发版 0.1.0 · `#嘉立创EDA AI生态热身赛`

> **Dock V2 上电一阵才开始看串口，没有日志就能判断 TX 坏了吗？**

**预期判断**　还不能。这个版本在启动时调用一次自检，随后主循环只做延时。晚打开串口可能已错过日志。要区分启动时已发出与一直没有输出，需要确认板上镜像，并查看覆盖启动时刻的记录。

```mermaid
flowchart LR
    subgraph 固件
        A["main<br/>USART1 目标 115200"] --> B["app_selftest_run<br/>启动时调用一次"]
        B --> C["drv_uart1_write_str"]
        B --> D["返回后循环延时 500 ms"]
    end
    subgraph 原理图
        E["PA9 · P4.6"] --- F["J_UART1.3"]
    end
    C -->|"配置的 TX"| E
```

对照[原生工程](hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3)、[初始化和主循环](firmware/dock_v2_f103/src/main.c#L9-L24)、[自检输出](firmware/dock_v2_f103/src/app_selftest.c#L47)和[串口驱动](firmware/dock_v2_f103/src/drv_uart1.c#L9-L34)。图中展示的是设计连接与源码行为，实板信号待测。

## 快速体验

已有核心 ZIP 可按 [Windows 快速安装](evals/contest/INSTALL-core.md) 直接使用。用源码构建同版 ZIP，完成下方同步后运行 `uv run --frozen python tools/build_core.py`，产物和校验文件在 `dist/`。

安装 Git、Python 3.11 或更高版本和 [uv](https://docs.astral.sh/uv/)。在 PowerShell 中运行，已有本版仓库可跳过前两行。首次安装需要包源，以下查询无需模型账号、开发板、厂商 SDK 或配套 Skill。

```powershell
git clone https://github.com/AAAclc/SchFirm.git
Set-Location SchFirm
uv sync --frozen
uv run --frozen schfirm --help
uv run --frozen schfirm read-netlist hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3 --component J_UART1 --pcb-only --compact
```

在 `data.query_result.matches[0].pin_rows` 找第 3 和第 4 针。预期分别是 `PA9 → P4.6` 和 `PA10 → P4.7`。请保留工程相邻的 `sch` 目录。只读网表无法证明固件已发送数据。

### 交给 AI 试一次

在干净的公开副本中，让支持本地工具的宿主读取 [SKILL.md](skills/schfirm/SKILL.md) 与按需加载的 [references](skills/schfirm/references/)。在仓库根目录复制以下问题。只向模型提供允许共享的公开材料，模型服务可能计费。

> 先读 skills/schfirm/SKILL.md。只读检查 hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/ 下的原生工程和 firmware/dock_v2_f103/src/。Dock V2 上电一阵才开始看串口，没有日志就能判断 TX 坏了吗？请用 uv run --frozen schfirm 查线，结合实际调用位置给出判断、未知项和下一步。不改文件、不构建、不操作设备。

这是引导体验。要独立检验回答是否随证据变化，请用[公开题的六份输入](evals/contest/public-cases.md)，让模型只看当次材料。[DSH 第二轮复测](evals/contest/dsh-r2/results.md)在专用只读配置下六场首答均通过，详见[模型兼容性与限制](COMPATIBILITY.md)。不同候选和工具环境的成绩分开登记。

| 题目 | 换一个条件再问 |
| --- | --- |
| [PUB-1 · 接口换线](evals/contest/public-cases.md#pub-1) | 只换参考网表，同一个 J6.3 的对端和差异清单会怎样变化？ |
| [PUB-2 · 启动日志](evals/contest/public-cases.md#pub-2) | 拿走源码，还能断言发送时机吗？ |
| [PUB-3 · 自检覆盖](evals/contest/public-cases.md#pub-3) | 只给最后一行，还能确定具体跳过了哪些测试吗？ |

## 五个基础案例

在仓库根目录运行。五例均应退出 0、JSON 顶层 `status` 为 `PASS`。继续对照表中的字段，不能只看退出码。

```powershell
# 1. 追踪原始 J6.3
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --endpoint J6.3

# 2. 比较原生原理图与导出网表
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/PID_Balance_Car_3MCU_V7.eprj3 --compare hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json

# 3. 在 Dock V2 原理图上按 Convert to PCB 属性筛选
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
| 3 | `data.summary.component_count` 为 34，`pin_count` 为 124，均来自原理图 |
| 4 | `data.verified_profile` 为 true，`conflict_count` 和 `unknown_count` 均为 0 |
| 5 | 同一针脚变为 `bluetooth_rx`，对端只有 U1.35（B10）。若仍返回案例 1 的对端，判为失败 |

### 紧凑网表

需要一次看全器件连接时，可给器件或端点查询加 `--compact`。

```powershell
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --component J6 --compact
uv run --frozen schfirm read-netlist hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json --endpoint J6.3 --compact
```

器件查询返回 [`component.v1` 针脚表](skills/schfirm/references/tools.md#compact)，每行保留全部对端。无法安全合并时，`warnings` 中的 `compact_fallback` 说明原因，保留完整原结构。端点查询仅去除 JSON 排版空白。原有脚本可继续使用默认输出。两种查询都可搭配 `--pcb-only`，不能同时请求整网、比较或摘要。显式指定 `--out` 时，文件与标准输出的 JSON 内容一致，文件保留缩进。

## 分层复测

| 层次 | 依赖和检查范围 |
| --- | --- |
| 基础 | 安装后运行默认 pytest。首次构建和安装测试 wheel 需要包源或缓存。包括公开三题、网表差分、资源检查、离线时序与可移植集成检查。缺少可选依赖时会列出跳过原因 |
| 工程 | 宿主 clang、gcc 或 cc 可编译 C 驱动与模拟寄存器测试。构建 F103 另需 Arm GNU 工具链、CMake 3.21+、Ninja、STM32Cube F1 SDK。ELF 实查需要目标文件、readelf 和 nm |
| 扩展 | 授权平衡车归档、Arm GCC 与本机 Gemini 配套插件用于额外回放和发现测试。仅本机复用，无需向模型发请求 |

```powershell
uv run --frozen pytest -ra
uv run --frozen ruff check --no-cache src tests
```

本批 Windows [复测记录](ACCEPTANCE.md#公开复测)中，只装 Python 工具时 127 项通过、9 项跳过。加上宿主 C 编译器后 130 项通过、6 项跳过。本机具备全部依赖时 136 项通过。请按实际环境核对每项跳过原因。

要验证完整环境，在具备依赖的干净副本运行以下命令。SDK 不在常规位置时设置 `STM32CUBE_F1_DIR` 指向含 `Drivers` 的目录。严格模式遇到缺依赖返回非零。未选择的用例不计通过，验全套时不要加筛选参数。

```powershell
cmake -S firmware/dock_v2_f103 --preset f103-dock-v2-debug
cmake --build firmware/dock_v2_f103/build/f103-dock-v2-debug
uv run --frozen pytest -ra --require-full
```

私人归档不随仓库分发。只有持有使用权时才在本地提供 `pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`，SHA-256 为 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`。提供损坏或不匹配的输入会失败。测试范围和环境差异见[验收表](ACCEPTANCE.md)。

## 能力和边界

- **AI 与工具分工**　宿主 AI 选择证据、判断风险并提出验证步骤。CLI 负责读图、逐针对照、核查资源分配、归并 V3 日志与发现本机工具。`uv run --frozen schfirm doctor --task schematic` 可检查环境。
- **读图范围**　`--pcb-only` 在原理图中排除标记为不转 PCB 的器件。本例统计 34 件、124 条针脚记录，未读取 `.epcb2` 检查实际布线、铜层或 DRC。遇到缺页、歧义或不支持的图元请核对 `coverage_gaps`。资源检查仅覆盖给定分配表及 `checked_scope`。
- **离线成果**　[Dock V2](evals/m2/dock_v2_f103_build_report.md) 已交叉编译并运行宿主机替身。[V7](evals/m2/s1_balance_car_audit.md) 复核过历史构建产物、语法与宿主机回放。没有据此确认 V7 完整重建、目标芯片迁移或实板效果。
- **历史模型评测**　[首轮缺陷](docs/superpowers/specs/2026-12-15-schfirm-session-review-design.md)已保留。[B1-r4](evals/session-review/b1-r4-retest.md) 在 `7a39c27` 完成同版六场复验。[Q5](evals/session-review/q5-compact-evaluation.md) 的三场在 `fd9b739`，修复版 `2155044` 已复核 590 组等价性。三场网表截断合计从 10 次降至 1 次，未证明整体提速。
- **短问怎么用**　问“最可能是什么原因，先查哪里”即可得到快速诊断和证据短表。需要追调用链时补充“深入分析”，需要逐项覆盖和复测判据时要求“工程审计”。三种深度的只读权限相同。[T08 离线复核与 Q7 记录](evals/session-review/retest.md)已准备，正式会话 0/12，自然触发 0/2，提效待测。

[主设计](docs/superpowers/specs/2026-12-08-schfirm-design.md) · [开发计划](docs/superpowers/plans/2026-12-08-schfirm-implementation-plan.md) · [会话复验](docs/superpowers/plans/2026-12-15-schfirm-session-review-implementation-plan.md) · [配套清单](manifest.json) · [第三方说明](THIRD_PARTY_NOTICES.md) · [MIT](LICENSE)
