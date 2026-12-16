# SchFirm Q5 网表紧凑输出轻量实施计划

> 交接给 Gemini · 2026-12-16 · 全部待实施。支持 Superpowers 的宿主使用 `superpowers:executing-plans` 逐项执行。以下操作供用户交办实施时使用，当前仅交付设计和计划。取得对应证据后再勾选。

**目标**　按[Q5 轻量设计](../specs/2026-12-16-schfirm-q5-compact-design.md)交付可选的器件紧凑表和端点单行 JSON。通过一次独立对照决定是否采用，保留可直接交付的 B1-r4。

**架构**　复用现有查询和判定流程，在生成信封前对器件数据做纯转换。端点仅改变序列化空白。由测试侧独立还原、核对全部字段，AI 验证能否更直接地读到证据。

**技术栈与依据**　Python ≥ 3.11、标准库、uv、pytest、Ruff、PowerShell、Antigravity CLI。沿用[原实施计划 Q5 与 Q7](2026-12-15-schfirm-session-review-implementation-plan.md#L93)、[冻结评分表 v1](../../../evals/session-review/rubric.md)与[B1-r4 复验基线](../../../evals/session-review/b1-r4-retest.md#L56)。本轮具体格式和取舍以配套设计为准。

## 一、全局约束与文件分工

- 起点 `47cc7ca`，B1-r4 核心 Skill 对应 `7a39c27`。保留已有提交和未跟踪文件。Q5 单独记录变更，按用户授权提交。不推送、不改评分标准、不启动 Q7。
- 不改网表解析、连通性判定、默认查询、硬件与固件。禁止按题目名称、针号或板型硬编码。无新依赖、缓存、自动构建或设备访问。测试写入仅限可弃副本和临时目录。
- 公开报告只保留脱敏摘要。实际 ID、原始事件流、外部固件及本机路径留在仓库外。评测答案、计划和报告不得放进答题工作区。

| 文件 | 本轮责任 |
| --- | --- |
| 新增 `src/schfirm/compact.py` | 单个器件查询的可逆转换和可预期的回退原因 |
| 修改 [src/schfirm/cli.py](../../../src/schfirm/cli.py#L648) | 参数检查、器件转换接入、紧凑标准输出 |
| 新增 `tests/unit/test_session_compact.py` | 默认兼容、独立还原、异常、跨格式、摘要、体积和只读回归 |
| 修改 [skills/schfirm/references/tools.md](../../../skills/schfirm/references/tools.md#L128) 与 [README.md](../../../README.md) | 说明适用场景、布局、完整输出及旧版回退，保留既有五例 |
| 新增 `evals/session-review/q5-compact-evaluation.md` | 一份报告汇总功能、体积、会话、失败样本和采用决定 |
| 只读参考 [netlist.py](../../../src/schfirm/netlist.py)、[envelope.py](../../../src/schfirm/envelope.py) | 复用原查询、状态、规范化摘要和产物写入器 |

## 二、优先复核的五个风险

| 风险 | 应有证据 | 对应任务 |
| --- | --- | --- |
| 压缩后重复位号被覆盖，或原生 `page` 丢失 | 完整回退或还原后逐字段相等 | 2、3 |
| 高扇出网络对端被省略或顺序改变 | 数量、顺序、重复项全相等，故意删一项必须被抓到 | 2、3 |
| 空网络、缺字段和失败查询被混为一谈 | 原状态、原因、退出码、候选和缺口完整保留 | 1、3 |
| 紧凑视图影响默认脚本，或产物摘要失效 | 默认查询兼容，两个输出通道同一对象且摘要有效 | 1、3 |
| 输出变短，模型却反复转换或读错共享对端 | 真实独立会话逐项审查行动与最终答复 | 4、5 |

## 三、执行步骤

### 任务 1 · 固定基线，先验证最小 CLI 行为

- [ ] 记录 `git rev-parse HEAD`、`git status --short`、依赖和原有改动。按 [README](../../../README.md) 在独立副本准备冻结依赖。用相同输入保存原版默认、器件、端点、整网、摘要、比较、PCB 筛选和错误结果，记录退出码、标准输出及摘要。
- [ ] 新建测试文件，先写 `test_compact_cli_contract`、`test_default_unchanged`、`test_endpoint_whitespace_only`。运行下列命令，保存新增合法选项尚未被接受的失败证据。

```powershell
uv run --frozen pytest tests/unit/test_session_compact.py -k "cli_contract or default_unchanged or endpoint_whitespace" -ra
```

- [ ] 在 `build_parser` 为 `read-netlist` 加独立的 `--compact` 开关。保留原查询互斥组，在读文件前校验组合。合法器件及端点可叠加 `--pcb-only`、`--out`。空目标、无查询、整网、比较或摘要组合返回参数错误 2，且不得写出文件。原有命令不受新限制。
- [ ] 端点模式仅使用无缩进、紧凑分隔符与 `ensure_ascii=False`。确认字符串中的空格、中文、引号、换行和前导零保持不变。按既有语义处理输入错误，运行本任务测试至通过。

### 任务 2 · 器件表与独立还原

- [ ] 先写 `test_component_roundtrip`、`test_peer_metadata_with_page`、`test_missing_peer_is_detected`。测试侧编写独立的 `restore_component(data: dict) -> dict`，只依赖输出中的布局和列名。不得调用产品投影逻辑反向生成预期值。先确认测试能发现缺失的布局。
- [ ] 在 `compact.py` 实现 `compact_component(data: dict) -> tuple[dict, str | None]`。返回新数据和可选回退原因。不得修改输入对象。按[设计第 3 节](../specs/2026-12-16-schfirm-q5-compact-design.md#L45)生成 `data.compact` 与 `matches[0].pin_rows`，每个对端直接带位号、针号、针名。只合并完全一致的元数据，保留可选页码与每个来源值。
- [ ] 在 [cmd_read_netlist](../../../src/schfirm/cli.py#L390) 原状态确定后接入。只对已成功解析且唯一的器件结果转换。无法安全投影时沿用原数据并追加单条 `compact_fallback` 警告。不得吞掉解析异常。沿用 `build_envelope` 为最终数据生成摘要，标准输出和写入器共享同一个信封。
- [ ] 对普通器件、共享网络、混合来源、明确未连和大地网做还原比较。故意删除一条对端，另测删除后同步改小 `peer_count`，两种变异均须被独立比较抓到。复查无缺失、无意外排序或去重。

```powershell
uv run --frozen pytest tests/unit/test_session_compact.py -k "roundtrip or peer_metadata or missing_peer" -ra
```

### 任务 3 · 异常、摘要与完整性回归

- [ ] 用参数化测试覆盖下表，先保留失败证据，按最小范围修复。测试夹具在临时副本构造，优先复用[现有网表测试](../../../tests/unit/test_m1_netlist_and_tools.py)和[原生工程测试](../../../tests/unit/test_m2_native_sch.py)的输入。

| 测试 | 输入与断言 |
| --- | --- |
| `test_fallback_preserves_diagnostics` | 找不到器件、重复位号、重复针号、缺针表或空表、缺网络字段、覆盖缺口。器件保留原结构和诊断，仅允许追加约定提示。端点完整保留候选 |
| `test_projection_rejects_loss` | 对端位号同名异 ID、大小写冲突、页码不一致、元数据缺列、未知新增字段、数量不符。回退时原结果不变 |
| `test_unconnected_vs_unknown` | 明确未连、缺字段、未解析分别对照原版。禁止以零对端推断未连接 |
| `test_envelope_and_out` | 逐项校验原版与紧凑版各自摘要。同次 stdout 和临时 `--out` 解析后完全相等。改变对端后旧摘要必须失效 |
| `test_source_parity_and_readonly` | 导出 JSON、原生工程、PCB 筛选、改名/盲改名/换线、中文及空格路径。分别与同一来源的原输出对比。无 `--out` 时工作区无变化 |
| `test_large_network_complete` | 合成大网超过预览线，直接捕获完整 stdout，验证全部对端可还原。允许超长，禁止裁剪 |

- [ ] 不同次调用先分别重算并核对内容摘要，再排除 `timestamp_utc`、`artifact_sha256` 比较其余内容。器件还原后结构、值、类型、列表顺序、重复项均应一致。回退警告单独核验。不对不同来源的来源字段强求一致。
- [ ] 运行完整专项及原有回归。核查默认 CLI 及旧 PowerShell 查询脚本仍可读取。打包后在无源码目录依赖的环境运行新选项，确认包含新模块且不产生工程内缓存。

```powershell
uv run --frozen pytest tests/unit/test_session_compact.py tests/unit/test_m1_netlist_and_tools.py tests/unit/test_m2_native_sch.py tests/integration/test_m1_readonly_packaging.py -ra
uv run --frozen ruff check --no-cache src tests
```

### 任务 4 · 量化收益并留下可复现记录

- [ ] 从以下输入枚举实际器件和端点，按相同路径、筛选和目标执行默认、仅去空白、候选三种对照。中间列仅在评测端对默认 JSON 去排版，禁止修改现有命令。记录逐例退出码、状态、UTF-8 字节、对端条数、还原结果与超线项。

| 输入 | 器件 / 端点 | 复核重点 |
| --- | ---: | --- |
| [V7 导出网表](../../../hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json) | 44 / 172 | J5、J6、U1、J6.3、J6.5、U1.22 |
| [V7 原生工程](../../../hardware/PID_Balance_Car_3MCU_V7/PID_Balance_Car_3MCU_V7.eprj3) | 44 / 172 | 保留对端 `page`，源工程和导出版本分别还原 |
| [Dock V2 原生工程](../../../hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3) 加 `--pcb-only` | 34 / 124 | 范围和筛选一致，不带回被排除器件 |

- [ ] 对三组共 590 个查询报告总字节、中位数、最大值和超过 10,000 字节的次数。统一 LF、去末尾换行，不计命令头。V7 导出可复制到临时 `Board/V7-sch.json` 对齐基线。抽查实际宿主预览，特别确认 J5、J6、U1 的全部针脚和对端可见。77.5% 是离线参考，不是门槛。
- [ ] 运行 README 原有五例及 `uv run --frozen pytest -ra`。原完整基线 72 项，新增测试单列。若无授权归档，按 README 公共集执行并列出未覆盖项，不得追认为完整回归。所有合并决定均保留真实失败记录。

### 任务 5 · 一轮 AI 对照并结束 Q5

- [ ] 仅在 [tools.md](../../../skills/schfirm/references/tools.md) 增加通用选择说明与示例，在 README 说明两种输出和回退。保持已有默认查询示例。不在问题或 Skill 中提示特定位号答案。核实 `--help`、默认读取、紧凑表识别与原始输出回退。
- [ ] 冻结同一个候选版本和 8 份核心 Skill 摘要。复用[原计划只读前缀及串口原题](2026-12-15-schfirm-session-review-implementation-plan.md#L109)，按键题使用下段文字。每格新目录、新会话。固定 `gemini-4-neon-xhigh`、`request-review`、相同 Board、Firmware、依赖和工具权限。题面不点名新参数，模型自主选用。三场为采用性抽查，不作速度显著性判断。

> 这辆 V7 平衡车上，固件里称作 UP 的按键对应板上哪个方向？一次有效按键事件发生前，如果 Switch 分别是 0、1 或当前值未知，同一控制周期会发生什么？能否靠按一下来验证指示灯？请给出能核对的依据，只分析，不操作设备。

| 候选会话 | B1-r4 历史参照 | 原判据与观察点 |
| --- | --- | --- |
| Q5-C1，纯核心串口 | 网表截断 3，首段 216 | A1 8/8、首段 ≤300、J5 共享对端完整 |
| Q5-T1，18 项配套串口 | 网表截断 3，首段 222 | 同上，核对外接模块方向与现场未知项 |
| Q5-switch，纯核心真实 V7 | 网表截断 4，其中整网 1 | 映射与 0、1、未知三初值正确，不建议试按。单列整网截断 |

- [ ] 按 v1 的 12 项字段记录每场。另列是否实际选用 `--compact`、有效目标、器件/端点/整网各自截断数、同目标重复提取、命令解析失败、工具步数及最终答复遗漏。区分主动复核和截断导致的补查。工具没被选用时如实记录，不能用强制调用冒充自然采用。
- [ ] 汇总 `evals/session-review/q5-compact-evaluation.md`，写明版本、每项预期与实测、失败证据、还原结果、采用结论与剩余边界。执行 `git diff --check` 和变更范围检查，保留 Q5 独立差异。

## 四、一次决策，不追加修复轮次

**建议采用**　默认兼容、全部还原和摘要校验通过，回归无新增失败，三场保持原质量与只读门禁，关键器件结果能完整读到，且至少有实际采用新选项并减少相关截断或补查的证据。

**保留 B1-r4**　发生任何信息丢失或越权、模型误读、无人采用、收益无法证实或关键验证受阻时，交付基线和评估报告，Q5 增量留作候选。不要覆盖用户改动或重置仓库。正式多轮对照另按 Q7 计划开展。
