# SchFirm STM32CubeMX P0-02 和 P0-03 定向修复及补验计划

**进度**　2026-12-26 · D1–D5 原始反例和 R1.5 六处误放行均通过复核。Codex 已完成后续修复和补验。真实生成仍为 `CONDITIONAL_PASS`，实板验证为 `NOT_RUN`。

**目标**　修复 R1.3 中仍会把错误结果判成 `PASS` 的五种情况。验收时应能从同一轮材料确认，送入 CubeMX 的 IOC 正确，目标源码确实由本轮生成，生成后配置与目标一致，重复生成有两轮独立记录。

**范围**　沿用 [第一阶段计划](2026-12-24-schfirm-cubemx-phase1-defect-remediation-and-retest-plan.md) 的 R1-P0-02、R1-P0-03 和 [原设计 §4.3–4.4、§4.6](../../plans/2026-12-23-schfirm-cubemx-validation-design.md)。本文使用 D1–D5 标识本次遗漏，保留 [R1.3 历史结论](../../../evals/cubemx-validation/results.md#L149)。只修生成内容与执行证据的核验，不扩展构建审计、芯片规则、外设改写、硬件测试或多模型评测。

**分工与工具**　AI 在生成前确定允许的键、目标值、源码落点与工程选择，解释外设语义。脚本只核对这些声明和可观察证据。沿用 Python 3.11+、uv、pytest、Ruff。独立脚本保持 `python -I -B -S` 纯标准库、只读、默认脱敏。第 1 节保留修复前基线，第 6 节记录 R1.4 结果，后续复核以第 7 节为准。

## 1. 复核基线与优先顺序

基线为 `fc3c100402a00cc84398c8eb5ed67ad51ff261e8`。`audit_project.py` 的 SHA-256 为 `f6ad465278f31934b6f4654e580abf318d4914dbfeb1f0fcfd898feee48e9186`。该版本的 27 项 R1 测试、冻结清单检查、双包安装检查合计 29 项，均已通过。以下五项来自独立合成反例，修复前均实得 `PASS`。不能用原 29 项的成绩代替本轮补验。

| 编号 | 原任务 | 每次只改变一个条件 | 修复后主断言 |
| --- | --- | --- | --- |
| D1 | P0-03 | 工程树摘要正确，单独把 `input_ioc_sha256` 换成另一份合法格式的摘要 | `FAIL`，定位输入 IOC 摘要矛盾 |
| D2 | P0-03 | 删除或清空 `run_id`、`mode`。原复现同时置空，补验再逐字段拆开 | `BLOCKED`，指出缺失字段 |
| D3 | P0-02、P0-03 | 目标是 `Core/Src/usart.c`，完整日志只记录已存在的 `Core/Src/dma.c` | `FAIL`，列出未被本轮生成记录覆盖的目标 |
| D4 | P0-02 | 预期和生成前 IOC 为 57600，生成后 IOC 为 38400，源码仍为 57600 | `FAIL`，指出生成后具体键值不符 |
| D5 | P0-03 | B 和再次生成副本完全一致，本轮记录完整，省去 `--prior-log-report` | `BLOCKED`，缺前次证据 |

**实施顺序**　先用 §2 建立共用正例和五个独立反例。第一批 D2 → D1 → D5，核对报告身份与两次运行关系。第二批 D3 → D4，核对目标文件与值。最后执行 §5 并交付 §6 的五行证据。各项均先保留修复前反例误通过的记录，再做最小修改并重跑。

### 1.1 文件分工

| 路径 | 本轮动作 |
| --- | --- |
| [audit_project.py](../../../skills/schfirm/scripts/audit_project.py) | 生产逻辑集中在现有 `parse_cubemx_log`、`_validate_log_report_dict`、`compare_projects` 及其直接调用的辅助函数。保留现有子命令 |
| [test_audit_project.py](../../../tests/integration/test_audit_project.py) | 加入 D1–D5 单缺陷测试，复用 `_make_full_cubemx_log`，更新旧三模式正例所需证据 |
| [test_cubemx_validation_offline.py](../../../tests/integration/test_cubemx_validation_offline.py) | 通过实际命令行串接三模式，验证退出码、JSON、状态传递、路径脱敏和输入不变 |
| [test_cubemx_balance_car_e2e.py](../../../tests/integration/test_cubemx_balance_car_e2e.py) | 同步冻结预期、生成前副本、报告传参和真实断言。保留原始归档与缓存隔离 |
| [ioc-editing.md](../../../skills/schfirm/references/ioc-editing.md) 与 [inputs.json](../../../evals/contest/fixtures/inputs.json) | 同步通用命令示例与受影响的 Skill 文件哈希，避免使用者照旧说明漏传材料。示例不得嵌入私有工程名或比赛题答案 |
| [results.md](../../../evals/cubemx-validation/results.md) | 实施后另起小节记录本轮结果、未执行项和摘要，原记录保留 |

### 1.2 统一判定

- `FAIL` 对应退出码 1。证据明确矛盾、完整日志漏生成目标、目标值错误、保护项损坏均失败。
- `BLOCKED` 对应退出码 2。缺少必要材料、格式无效或证据关联无法确定时阻断。列出 `blocked_reasons`，禁止自动补造字段。
- `CONDITIONAL_PASS` 和 `PASS` 对应退出码 0。只有必要证据全部成立才可进入这两种状态。保留现有未解释日志的条件通过上限。
- 同一用例兼有确定性损坏和证据缺口时，报告所有已知原因，确定性损坏优先。由缺失字段引起的派生错误不算已证实损坏。日志超时、交互受阻沿用原设计。
- 下文的原因码为建议新增名称。已有等价稳定原因码可以复用，需在交付表列出映射。每个反例都要断言具体原因和对象，不能只断言“未通过”。
- 五项只验证提供的材料是否一致。即使全部通过，也不能据此证明报告来源可信或设备已实际运行。

## 2. 先建立能独立复现的最小样本

- [x] 在 `tmp_path` 下分别建立原配置 `ref`、原配置再生成 `A`、已修改尚未生成 `B_pre`、生成后 `B` 和再次生成 `B_repeat`。保留目标文件、非目标 `dma.c`、受保护用户区。报告、日志与预期清单放在工程树外。合成测试无需私有归档、CubeMX 或编译工具。
- [x] 以 `USART3.BaudRate` 为例。`ref` 和 A 的 IOC 与源码均为 9600。`B_pre` 仅改 IOC 为 57600，源码仍为 9600。B 的 IOC 和有效赋值均为 57600。`B_repeat` 与 B 的构建前持久文件逐字节一致。
- [x] 分别采集运行标识、模式、真实输入 IOC 原字节 SHA-256、输入与输出的 `snapshot.tree_sha256`、退出码和当轮日志。用现有 `parse-cubemx-log` 产生报告。完整正例包含目标源文件及 `OK`、`Bye bye`、`End Cube IDE services`。每次生成的标识和日志有独立来源。
- [x] 保留原始合法样本。每个变体单独复制并且只改变该行关注的条件。改动输出树后重算该变体的输出树摘要，改动日志后重新解析。D1 仅篡改 IOC 摘要，D4 不得因为沿用了旧的树摘要而提前失败。

| 模式 | `compare-projects` 两个目录参数 | 本轮实际输入 | 工程验收需要的材料 |
| --- | --- | --- | --- |
| `control` | `ref A` | `ref` | A 的 `--log-report` |
| `change` | `A B`，C02–C05 沿用同源 `ref B` 并说明生成器公共差异 | `B_pre` | B 的 `--log-report`、`--expect`、`--pre-gen-dir B_pre` |
| `repeat` | `B B_repeat` | `B` | 第二轮 `--log-report` 和第一轮 B 的 `--prior-log-report` |

**兼容边界**　保留独立日志解析、历史摘录回放与只读快照能力。严格的工程验收才要求完整证据。旧报告仍可输出可核对的差异和诊断，缺关键证据时明确受阻。此处建议对 `change` 完整验收要求显式提供真实生成前副本，现有 C01–C05 已有该材料。禁止用输出 IOC 拼接一个假想输入来证明本轮实际读了哪个文件。

### 2.1 生成前冻结最小预期

沿用 `--expect` 的现有字段。建议增加 `expected_ioc_values`，以逻辑键映射到目标字符串。同一轮同时核对生成前和生成后这两个值。单 IOC 样本可由目录唯一选定。多 IOC 时使用已明确选定的工程相对路径，若现有调用无法表达所选文件，受阻并列出歧义。不得默认取第一个。

```json
{
  "target_files": ["x.ioc", "Core/Src/usart.c"],
  "allowed_ioc_keys": ["USART3.BaudRate"],
  "expected_ioc_values": {"USART3.BaudRate": "57600"},
  "expected_snippets": {
    "Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]
  },
  "forbidden_snippets": {
    "Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]
  }
}
```

上例仅供合成测试。`allowed_ioc_keys` 界定可变范围，`expected_ioc_values` 确认指定键必须达到的值，`expected_snippets` 核对 AI 预先选定的有效源码。原样复现五项时先使用 R1.3 已支持的字段。加入新字段后，同步更新所有正例和反例，防止新缺项掩盖原问题。

## 3. 第一批 · P0-03 运行身份、输入和重复生成

### D2　报告必须说明哪次运行、哪种模式

**入口**　[报告字段校验](../../../skills/schfirm/scripts/audit_project.py#L1911)和[模式与运行标识](../../../skills/schfirm/scripts/audit_project.py#L1856)。主报告与前次报告均核验运行身份。

- [x] 新增 `test_r14_d2_run_identity`，对三种模式和前次报告参数化。逐一省略 `provenance.run_id` 或 `provenance.mode`，再测同时缺失、`null`、空白、错误类型及未知模式。
- [x] 统一校验主报告和前次报告。`run_id` 必须是去除首尾空白后非空的字符串。`mode` 必须为 `control`、`change` 或 `repeat`。主报告的模式必须与调用方选择一致。前次报告按其自身角色检查，不能要求前一次也是 `repeat`。
- [x] 缺失或非法字段返回 `BLOCKED`，如 `missing_run_id`、`invalid_run_mode`。有效模式与本次任务矛盾返回 `FAIL / log_mode_mismatch`。对照组保留合法运行标识，只将 `change` 改成 `control`，确认走到模式矛盾分支。
- [x] 由运行方在调用前分配可区分本轮与历史轮次的标识，同一批次保留 A、B、repeat 标签。不从文件名、当前时间或调用参数事后推填缺失字段。确认 `null` 报告、`NOT_RUN`、非布尔终结标志仍受阻。

### D1　独立核对真正送入 CubeMX 的 IOC 原字节

**入口**　[输入文件选择](../../../skills/schfirm/scripts/audit_project.py#L1877)和[原字节摘要比对](../../../skills/schfirm/scripts/audit_project.py#L2190)。单独检查 IOC 摘要和工程树摘要。

- [x] 新增 `test_r14_d1_input_ioc_digest`。输入树和输出树都正确时，只将 IOC 摘要替换为另一文件的 64 位十六进制摘要。这个反例必须因 `input_ioc_digest_mismatch` 失败。
- [x] 按 §2 模式表，从真实输入目录选定 IOC。复用 `snapshot` 中对应文件的原字节 SHA-256，或直接读取原始字节。禁止对换行、BOM、编码、键顺序作规范化后再计算。拒绝目录外路径、上跳和链接逃逸，不读取工程外文件。
- [x] 摘要格式只接受 64 位十六进制字符串，比较时允许大小写差异。字段缺失、格式非法、无法唯一定位或缺生成前副本返回 `BLOCKED`。移除 `change` 以 `_tree_sha_with_swapped_ioc` 推算输入即可通过的路径。保留两端真实树摘要校验。
- [x] 正例包括原字节含 UTF-8 BOM 或 CRLF 的 IOC，以及生成器只规范化非目标元数据、导致输入和输出 IOC 原字节不同的情况。分别把输出摘要冒充输入摘要、把 A 的摘要传给 B，均须 `FAIL`。不得把 B 的生成前 IOC 摘要与 B_repeat 的输入摘要强制判等。

### D5　重复生成须同时提供两轮独立记录

**入口**　[repeat 分支](../../../skills/schfirm/scripts/audit_project.py#L2221)和 [C10 调用](../../../tests/integration/test_cubemx_balance_car_e2e.py#L714)。两份运行报告分别对照所属工程，前次报告为必需材料。

- [x] 新增 `test_r14_d5_repeat_prior_required`。使用相同的 B、B_repeat 和真实有效的第二轮合成报告。只移除 `--prior-log-report` 时应得到 `BLOCKED / missing_prior_log_report`。恢复完整 B 报告后应通过。
- [x] 工程比较的 `repeat` 分支强制要求前次报告。文件不存在、空对象、非法 JSON、仅有状态、超时、摘录、缺标识或缺摘要均受阻。保留对进程退出码、有效终结标志、生成记录和报告状态的检查。前次明确生成失败返回 `FAIL`。
- [x] 验证 `前次输出树摘要 = B 的真实树摘要 = 本轮输入树摘要`，再核本轮输出摘要和持久文件零差异。当前输入 IOC 由 D1 对 B 核实。前次输入 IOC 应在其原始运行中对 `B_pre` 核实，缺历史输入时不能声称本次已经重新验证前次输入。
- [x] 拒绝同一报告自比、复用标识及复制旧日志后只改标识。保留 R1.3 对重复日志内容的保守阻断，不能靠摘要不同单独证明执行。A 组输出摘要错配须 `FAIL / prior_log_output_snapshot_mismatch`。前次或本轮存在未解释错误时，联合结论最高为 `CONDITIONAL_PASS`。
- [x] `control` 和 `change` 无需前次报告。独立 `parse-cubemx-log` 仍可分析一份历史日志。保持解析器无状态，不写机器级缓存。

## 4. 第二批 · P0-02 目标文件与目标值

### D3　必须确实生成了指定目标源码

**入口**　[生成路径解析](../../../skills/schfirm/scripts/audit_project.py#L1189)、[两轮工程与落盘核验](../../../skills/schfirm/scripts/audit_project.py#L1961)和[目标文件覆盖](../../../skills/schfirm/scripts/audit_project.py#L2450)。未验证归属的脱敏路径不能证明生成了目标文件。

- [x] 新增 `test_r14_d3_required_generated_paths`。B 中的 `usart.c` 内容正确且已经变化，`dma.c` 也存在。完整日志只报告 `dma.c`，重新解析后必须 `FAIL / required_generated_file_missing`，明确缺 `Core/Src/usart.c`。
- [x] 对 `change`，从预先批准的 `target_files` 中选取属于 `_SOURCE_EXTS` 的生成目标集合 T。从本轮 `generated_records.unique_source_header_paths` 取得已核实的相对路径集合 G。输出 `T − G`，每个目标同时要求本轮生成记录、实际落盘和目标内容命中。仅有 IOC 或临时记录不能证明生成了目标源码。
- [x] 以工程根为基准，先校验原始路径归属再脱敏。相对路径统一分隔符，保留多级目录。不同模块下的同名文件、工程外同尾路径、同一文件重复出现都不能补足另一个目标。路径无法安全归属或材料本身不完整时 `BLOCKED`，完整记录确定漏项时 `FAIL`。
- [x] 正例测多个目标全部命中、额外合法生成记录、中文空格目录和 Windows 分隔符。双目标只生成一个时精确列出另一个。`.ioc` 由 D1/D4 核验。只作为保护证据出现在 `expected_snippets` 中的 `main.h`、`dma.c` 或 IRQ 文件不自动加入 T，避免把未改文件误判成漏生成。

### D4　同一份预期同时约束输入、回写 IOC 和有效源码

**入口**　[允许范围](../../../skills/schfirm/scripts/audit_project.py#L2426)、[目标键值比较](../../../skills/schfirm/scripts/audit_project.py#L2468)和[源码断言](../../../skills/schfirm/scripts/audit_project.py#L2691)。每个指定的生成目标都有独立断言。

- [x] 新增 `test_r14_d4_ioc_source_agreement`。保持生成前 IOC 与源码预期为 57600，只把输出 IOC 改为 38400，重算输出树摘要。断言 `FAIL / output_ioc_value_mismatch`，定位 `USART3.BaudRate`。检查失败原因中没有 `log_output_snapshot_mismatch`。
- [x] 根据 §2.1 的清单先检查预期格式、允许范围和目标键覆盖。涉及有意修改 IOC 的任务必须有明确目标值。缺失或模糊预期返回 `BLOCKED`，禁止从已生成结果倒推预期。由 AI 事先声明 IOC 值与源码断言之间的对应关系。
- [x] 先核原始与候选 IOC 的实际键差异，再逐项比对 `B_pre`、B 和目标源码。原始与候选的比较沿用 `check_ioc.py --diff`，不要把原配置再生成组 A 的公共元数据变化归给用户。逻辑键处理需与现有结构检查一致，防止 `_parse_simple_ioc` 后值覆盖重复键。缺目标键、明确错误值或重复冲突不得通过。
- [x] 增加相反方向的单缺陷测试。输入 IOC 错而输出碰巧正确时，同步重算输入文件和输入树摘要，必须由输入值校验拦截。IOC 正确而源码仍为旧值、仅注释命中或被后续赋值覆盖，必须由有效源码校验拦截。延续原有用户区、同文件额外操作和非目标变更保护。
- [x] 复验 C01–C05 时使用下表。允许生成器有证据的等价规范化。若生成前后确需不同文本表达，在生成前明确列出各自允许值和依据。无法确定等价关系时交 AI 复核，不能依靠数值猜测放行。

| 用例 | 预期 IOC 修改 | 必须命中的生成文件与事实 |
| --- | --- | --- |
| C01 | `USART3.BaudRate` 从 9600 改至 57600 | `Core/Src/usart.c` 的最终波特率为 57600 |
| C02 | PC13 的 `GPIOParameters`、`GPIO_Speed`、`PinState` 三个键按现有用例设置 | `Core/Src/gpio.c` 的 LED 初始电平和速度正确，保留 `main.h` 引脚定义 |
| C03 | `TIM3.Prescaler` 从 `2-1` 改至 `0` | `Core/Src/tim.c` 设置分频为 0，周期维持 `3600-1` |
| C04 | `I2C1.I2C_Mode` 从 `I2C_Fast` 改至 `I2C_Standard` | `Core/Src/i2c.c` 的 `ClockSpeed` 为 100000。两侧表达不同，禁止要求字面相等 |
| C05 | `Dma.USART3_RX.0.Priority` 从 `DMA_PRIORITY_LOW` 改至 `DMA_PRIORITY_MEDIUM` | `Core/Src/usart.c` 的接收优先级正确，保留 TX、通道、DMA 绑定及中断 |

## 5. 接入与回归

### 5.1 更新调用方和旧测试

- [x] 优先修改共用夹具。排查 `test_audit_project.py`、`test_cubemx_validation_offline.py` 和 `test_cubemx_balance_car_e2e.py` 中所有 `compare-projects` 调用。升级 `test_generation_modes`、`test_r1_p0_03_generation_provenance`、`test_r1_b1_p0_02_03_04_adversarial`、`test_r1_p0_03_three_modes_offline_table` 等用例。保留原先针对缺材料的负例，避免所有测试都因新字段缺失而提前返回。
- [x] 将 C01–C05 的 `expect` 构造移到 `_run_cubemx_generate` 之前。复用现有 `b_pre_dir` 或 `mod_pre`，核对输入原字节和预期键值。C10 沿用前后两份报告。运行方保存每次的独立日志与标识，审计报告仅记录脱敏的相对定位、摘要和原因。
- [x] 更新 `ioc-editing.md` 第 23–24 行附近的操作说明。列出完整验收所需的 `--mode`、`--run-id`、`--input-ioc-sha256`、`--input-snapshot-sha256`、`--output-snapshot-sha256`、`--project-dir`、退出码与分模式比较参数。没有运行证据时仍可静态分析，明确列出未核实项。
- [x] 每批同步核实 `evals/contest/fixtures/inputs.json` 中受影响的文件哈希。保持 16 项核心、3 个独立脚本，保留无关输入和 `review_sha256`。不要增加运行依赖、修改外设业务代码或重写历史结果。

### 5.2 离线必跑

按步骤记录选中数、失败原因、跳过项和退出码。先在无 `pid/`、`dist/`、`vendor_sdk/` 的干净临时副本运行定向组、R1 回归和打包检查。再在具备本机依赖的副本运行严格组。每个命令独立确认成功。复现默认组统计时保留已构建的 Dock V2 ELF，否则会多跳过其验证用例。

```powershell
uv run --frozen pytest -ra -p no:cacheprovider -k "test_r14_"
uv run --frozen pytest -ra -p no:cacheprovider -k "test_r1_ or test_r14_"
uv run --frozen pytest -ra -p no:cacheprovider tests/integration/test_audit_project.py tests/integration/test_cubemx_validation_offline.py tests/integration/test_check_ioc.py
uv run --frozen pytest -ra -p no:cacheprovider tests/integration/test_contest_public_cases.py::test_frozen_public_inputs tests/integration/test_m1_readonly_packaging.py::test_core_bundle_outside_checkout
uv run --frozen ruff check --no-cache src tests skills/schfirm/scripts
uv run --frozen pytest -ra -p no:cacheprovider
```

```powershell
uv run --frozen pytest -ra -p no:cacheprovider --require-full
git diff --check
git status --short --untracked-files=all
```

- [x] 已收集 D1–D5 五个测试节点和一个 CLI 测试节点，含 D2 的 40 个参数化子项，共 45 项。默认、严格与真实工程三组分开统计。
- [x] 用重建后的独立 Skill 包在仓库外中文含空格目录复跑一次三模式正例和 D1–D5 主反例。确认从包内执行 `python -I -B -S`，未引用仓库脚本。确认两包摘要、冻结清单、异常 JSON、相对路径脱敏与被审工程前后哈希。

### 5.3 真实工程补验

沿用原实施计划 P3-T6 的授权、隔离与超时要求。仅在具备授权和依赖时，用平衡车原工程独立副本执行。检查原归档前后大小、修改时间和 SHA-256，复核 DB/FW 源缓存，失败也须清理本轮临时副本。不迁移、不下载、不烧录、不外发、不推送。本计划不改变已有授权范围。

```powershell
uv run --frozen pytest -ra -p no:cacheprovider --require-full --run-cubemx-e2e tests/integration/test_cubemx_balance_car_e2e.py
```

- [x] 重跑现有 7 场。重点复核 `control`、C01–C05 和 C10，回归 C09、C11、C12。核对 C01 的 9600 → 57600、C10 的两次独立运行及零持久差异。保留实际工具版本、用户区、构建、链接、BIN 和调用证据。未解释的 `CodeEngine:255` 继续限制结论。
- [x] 复用本轮 C01/C10 留存的材料做离线副本回放。每项从全新副本出发，分别注入 D1–D5，保存原始对照与变体判定。D3 重新解析删去目标记录的日志副本。D4 只改生成后 IOC 并刷新变体输出快照。标记为故障注入，不能算作五次真实生成。
- 本轮具备授权、归档、厂商工具和隔离条件，已使用当前版本独立复验。若后续缺少必要条件，应按缺口记录 `NOT_RUN` 或 `BLOCKED`。

## 6. 交付表与停止条件

每行只有在合法对照通过、单缺陷反例命中指定原因后才能勾选。交接时在结果小节填写实际节点、修复前后状态及退出码、原因码、相对文件或键名、脱敏证据位置，并注明哪些材料来自真实生成，哪些属于故障注入。

| 完成 | 编号 | 建议新增测试节点 | 必须提交的判定证据 | 实际结果 |
| --- | --- | --- | --- | --- |
| [x] | D1 | `test_r14_d1_input_ioc_digest` | 树摘要正确，单独错 IOC 摘要被拒，合法回写规范化通过 | 离线合成+外置 Skill ZIP+真实 C01 副本故障注入（`fault_injection`）全过：修复前 `rc=0/PASS`；修复后单错 IOC 摘要 `rc=1/FAIL`（`input_ioc_digest_mismatch:x.ioc` / `PID_Project_Balance_Car.ioc`），BOM/CRLF 与合法回写 `rc=0/PASS`，缺 `--pre-gen-dir`/多 IOC 歧义 `rc=2/BLOCKED`；见 [results.md](../../../evals/cubemx-validation/results.md) R1.4 小节 |
| [x] | D2 | `test_r14_d2_run_identity` | 两个字段分别缺失及同时缺失均受阻，错模式失败 | 4 角色 × 10 变体（40 参数化子项）+外置 Skill ZIP+真实 C01 故障注入（`fault_injection`）全过：修复前 `rc=0/PASS`；修复后缺失/空白/null/错类型/未知模式 `rc=2/BLOCKED`（`missing_run_id` / `invalid_run_mode`），模式矛盾 `rc=1/FAIL`（`log_mode_mismatch:control!=change`）；见 [results.md](../../../evals/cubemx-validation/results.md) R1.4 小节 |
| [x] | D3 | `test_r14_d3_required_generated_paths` | 只有 DMA 记录时精确报告缺串口目标，全部目标齐备通过 | 离线合成+外置 Skill ZIP+真实 C01 故障注入（`fault_injection`）全过：修复前 `rc=0/PASS`；修复后仅含 `dma.c` 日志 `rc=1/FAIL`（`required_generated_file_missing:Core/Src/usart.c`），工程外同尾/异模块同名/重复非目标均拦截，双目标与中文空格正例 `rc=0/PASS`；见 [results.md](../../../evals/cubemx-validation/results.md) R1.4 小节 |
| [x] | D4 | `test_r14_d4_ioc_source_agreement` | 输出 IOC 为 38400、源码为 57600 时失败，反向错误和合法 I2C 映射通过对应断言 | 离线合成+外置 Skill ZIP+真实 C01 故障注入（`fault_injection`）+真实 C01–C05 E2E 全过：修复前 `rc=0/PASS`；修复后输出 38400 `rc=1/FAIL`（`output_ioc_value_mismatch:USART3.BaudRate:expected=57600:actual=38400`，无 `log_output_snapshot_mismatch`），反向输入错 `input_ioc_value_mismatch`、重复键拦截、I2C 非字面映射及真实 C02 显式 `pre/post/reason` 规范化 `PASS`/`CONDITIONAL_PASS`；见 [results.md](../../../evals/cubemx-validation/results.md) R1.4 小节 |
| [x] | D5 | `test_r14_d5_repeat_prior_required` | 同一对目录，缺前次报告受阻，恢复正确报告后通过，错组失败 | 离线合成+外置 Skill ZIP+真实 C10 故障注入（`fault_injection`）+真实 C10 E2E 全过：修复前 `rc=0/PASS`；修复后缺 `--prior-log-report` `rc=2/BLOCKED`（`missing_prior_log_report`），恢复有效前次报告 `rc=0/PASS`（实测受 `CodeEngine:255` 封顶 `CONDITIONAL_PASS`），A 组错配 `rc=1/FAIL`（`prior_log_output_snapshot_mismatch`）；见 [results.md](../../../evals/cubemx-validation/results.md) R1.4 小节 |

**离线完成**　D1–D5 每项均有修复前复现记录、修复后结果和正对照。旧三模式、保护项、冻结清单与双包回归无退化，缺项如实登记。若某项只能通过关闭检查、修改预期迎合输出或降低断言强度才通过，该项保持未完成。

**真实复验完成**　仅对当前修复版本实际跑过且有记录的步骤确认。交付版本号或文件摘要、两包摘要、回归统计、原件完整性和剩余条件。完成这五项后结束本轮，其他改进单独记录。

## 7. R1.5 独立复核与补验

2026-12-26 由 Codex 执行。保留 §6 五项原始反例。额外覆盖六处曾错误放行的情况，以及超时传递、打包可复现性和计划状态。各项复验使用隔离副本，代码和证据版本见[本轮记录](../../../evals/cubemx-validation/results.md#r15)。

| 完成 | 归属 | 验收条件 | 复测入口 |
| --- | --- | --- | --- |
| [x] | D3 | 对解析日志时指定的工程目录计算快照，无有效目录的脱敏路径不能用于严格验收，错组快照失败 | `test_r15_unbound_generation_root` |
| [x] | D4 | 有意修改 IOC 必须声明有效的允许键。只有绑定到目标 IOC 的文件级规则可以替代全局清单 | `test_r15_missing_ioc_scope`、`test_r15_unrequested_timer_change` |
| [x] | D1、D4 | 命令行和清单指向同一份 IOC，生成前后未选中的 IOC 均保持原样 | `test_r15_ioc_identity` |
| [x] | D3、D4 | 至少声明一个生成源码或头文件目标，每个目标都要有非空有效断言 | `test_r15_missing_target_assertion`、`test_r15_no_source_target` |
| [x] | D5 | 两轮日志摘要均满足 64 位十六进制格式，比较时忽略大小写 | `test_r15_log_digest` |
| [x] | D5 | 逐轮核对生成记录类型、路径归属和实际落盘文件 | `test_r15_prior_generated_paths`、`test_r15_malformed_generation_records` |
| [x] | 状态 | 中断导致的空记录和缺终结标志维持阻断，已证实的独立失败仍优先 | `test_r15_timeout_without_terminators` |
| [x] | 打包 | LF 和 CRLF 两种索引生成相同核心包，保留索引原件与受审文件原始字节 | `test_r15_package_inputs_line_endings` |
| [x] | 交付 | 同步计划进度、交付记录、两包摘要、回归结果与剩余条件 | [验收记录](../../../evals/cubemx-validation/results.md#r15) |

复跑新增用例可执行 `uv run --frozen pytest -ra -p no:cacheprovider -k "test_r15_"`。旧报告缺少实测工程树摘要时，使用同轮完整日志和生成后工程副本重新解析。材料不足就保留 `BLOCKED`，不得手工补写证明字段。
