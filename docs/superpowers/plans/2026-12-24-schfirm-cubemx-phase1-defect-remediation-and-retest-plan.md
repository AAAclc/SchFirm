# SchFirm STM32CubeMX 第一阶段缺陷修复和补验计划

> 交接给 Gemini 实施 · 2026-12-24 · 待实施，待独立复核
>
> 范围为 P1-T1 至 P1-T3 及直接消费这些结果的测试。本文用 `R1-P0-01` 至 `R1-P0-05`、`R1-P1-01` 至 `R1-P1-06` 追踪本轮 11 项发现。原实施计划 §5 的勾选记录保留，不能用来关闭本轮问题。

**目标**　让合法工程能通过预检，让误改配置、缺少生成证据、伪构建和资源冲突在进入下一步之前被拦住。每项都要用一个应通过的对照和可定位原因的反例验收。

**分工**　AI 在执行前确定授权范围、工程配置、允许差异和目标语义，解释无法机械判断的变化。三个独立脚本只读采集与比较事实，完整 CLI 核验已覆盖芯片的资源规则。测试负责隔离、实测记录和断言。不增加外设专用改写脚本或后台状态库。

**依据**　[原设计 §4.2–4.7、§6](../../plans/2026-12-23-schfirm-cubemx-validation-design.md) · [原实施计划 §1.2、P1-T1 至 P1-T3、P3-T5/T6](../../plans/2026-12-23-schfirm-cubemx-validation-implementation-plan.md) · [Gemini 已有结果](../../../evals/cubemx-validation/results.md)

**工具**　Python 3.11+、uv、pytest、Ruff。独立脚本保持 `python -I -B -S` 纯标准库运行。日常离线回归使用自编夹具，无需安装 CubeMX、Arm GCC 或取得私有工程。

## 1. 从哪个版本开始

2026-12-24 独立复核使用含未跟踪文件的工作树。HEAD 为 `6905b50838a56b4d9e8f476e144a37f0f01d70c8`，原设计 §7 的 34 项摘要记录的是 Gemini 实施前状态。当前核心包已有 **16 项、3 个脚本**。以下摘要用于确认复现版本，后续有差异时先逐项核实并保留已有工作。

| 复核时的相对路径 | SHA-256 |
| --- | --- |
| `skills/schfirm/scripts/check_env.py` | `d30d0f580f630803a1a56beb8da38b4a56b4be7a8897c5612668585fa701c5f0` |
| `skills/schfirm/scripts/check_ioc.py` | `44292c884e0f24e8cc9c0f158fe6be057d662b0b0c21208dbb6a07ed7e0a22f7` |
| `skills/schfirm/scripts/audit_project.py` | `f8c8cd1a63dca3995feaa5a14a1939f4d17870f6e8cba9f7132c56d73af74655` |
| `src/schfirm/resource_check.py` | `f0077d7da53b1891ed04630e64cd8338074ab01d787dc677e6f6f2d2286e1275` |
| `src/schfirm/cli.py` | `3075d33451f22d3ba40019bf546475e555da3d3f44e007e6fa11fd6f9299284b` |
| `tests/integration/test_cubemx_balance_car_e2e.py` | `c48df4fcb3865075beff3674794d88753ee2cfefe50f7ac60ab2245000dd5518` |
| `evals/contest/fixtures/inputs.json` | `dbba0dfb0502fda808fe051d4361abac7290e5957f6a9dfc6cc3e60ba8e2da6a` |

| 已独立运行的检查 | 当时结果 | 证据边界 |
| --- | --- | --- |
| Ruff、默认回归 | Ruff 通过，187 通过，7 未选中 | 7 场真实 E2E 本次未重跑 |
| 第一阶段原 8 文件，`--require-full` | 90 通过 | 与默认集重叠 |
| 移除 `pid/`、`dist/` 后的 4 文件子集 | 44 通过，2 跳过 | 跳过历史 IOC 和构建日志。新增合成反例不得依赖这些材料 |
| 仓库外中文空格路径重新打两包 | 通过 | 旧 `dist/portable/` 包缺新审计脚本，不得代替本次构建 |

以上是修复前参照。各组数字不相加，也不锁成修复后的预期总数。下文“复现”列出本轮已观察到的现象，“补验”同时覆盖相邻边界。所有新测试名均为建议新增的 pytest 用例，尚未实施。

### 1.1 全局约束

- [ ] 实施前记录工作树已改和未跟踪文件、上表摘要及测试环境。只在临时目录构造反例。原工程与既有证据只读，不把未跟踪工作覆盖成 HEAD。
- [ ] 若使用本地 `pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`，核对 SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`。记录大小、修改时间和摘要，异常、失败、超时也做结束核对。只在解到临时目录的独立副本上操作。
- [ ] 不把私有源码、原始日志、设备路径、ELF/MAP 或归档写进公开夹具。公开测试只用合成数据。真实生成与构建按 §5.3 单独处理。本计划不授权迁移、下载、烧录、硬件操作、外发或推送。
- [ ] 每项先写反例，记录修复前实际错误，再做最小修复并重跑同一用例。每个反例只改变一个条件，其他输入满足成功要求。断言状态、具体原因、受影响对象和必要的零调用次数。不能靠缺另一份材料、异常退出或一律拒绝让负例变绿。
- [ ] 修改 Skill 文件的同一批次按原计划 §1.2 复核并更新 `evals/contest/fixtures/inputs.json` 中受影响的哈希。保留未改输入与 `review_sha256`，无入口变化时维持 16 项核心范围与 `manifest.json` 中的 3 个脚本。每批跑 §5.2 的冻结与打包测试。

### 1.2 统一判据

| 事实 | 允许的结论与后续动作 |
| --- | --- |
| 发现资源冲突、未授权差异、原有内容损坏，或完整执行记录证明生成或构建失败 | 受影响步骤 `FAIL`，指出对象与原因。保留已经证实的失败，即便另有缺证项 |
| 缺必要输入、运行来源不明、超时或对话框受阻、关键内容无法读取 | 对应核验 `BLOCKED`，列出缺项。可继续收集独立证据，不得自动进入依赖它的步骤 |
| 独立日志只有摘录或仍有未解释错误，其他必要检查成立 | 日志最高 `CONDITIONAL_PASS`，向上层传递。日志摘录单独不能证明一次新运行 |
| 所需证据完整、正向命中、保护项无异常 | 仅该范围 `PASS`。编译、链接、有效调用、产物可比性和实板表现分别记录 |

保留各入口原有 JSON 与退出码约定。结构检查器沿用自身状态名，能力项沿用 `candidate / ready / missing / blocked / unknown`。调用者同时检查进程结果、报告状态、覆盖范围和阻断原因。错误或未知状态不得默认放行。若扩展清单格式，明确版本并兼容旧报告的只读诊断，证据不足的旧输入不能升级为已验证。

## 2. 实施顺序和复核重点

| 批次 | 顺序 | 完成后能证明什么 |
| --- | --- | --- |
| A · 先堵住错误放行 | R1-P0-05 → R1-P0-01 | 错芯片、丢调试脚、错选工程在生成前停止，原本正确的路径可用 |
| B · 验证生成内容与来源 | R1-P0-03 → R1-P0-02 | 三种模式各有本轮证据，目标值生效且没有越界变更 |
| C · 验证编译与链接 | R1-P0-04 | 可区分实编、实链、有效节和真实调用。到此复跑全部 P0 |
| D · 补齐输入与环境处理 | R1-P1-05 → R1-P1-01 → R1-P1-02 → R1-P1-03 → R1-P1-04 | 损坏输入、不可用工具、跨平台诊断和异常输出不会误导使用者 |
| E · 校准补验方法 | R1-P1-06 → §5 → §6 | 历史回放、修复后离线结果与获准实测分别交付 |

脚本简称均指 `skills/schfirm/scripts/`，CLI 文件位于 `src/schfirm/`。测试文件名默认位于 `tests/integration/`，单元测试标明 `tests/unit/`。下文行号对应 §1 快照，实施中以函数名定位。每批只改受影响的生产入口、测试、清单及必要的接口说明。

## 3. 五项 P0 修复与补验

### R1-P0-01　预检同时误报正常路径、漏掉新源码和歧义输入

**定位**　P1-T3，设计 §4.4–4.5。`audit_project.py` 的路径匹配与 `preflight_project`（68–70、391–429、507–600），`test_cubemx_balance_car_e2e.py` 459–468。

**复现**　修正链接路径的历史副本仍报 34 条错误。`.cproject` 第 24、29、61、108、111、137 行的 `${workspace_loc:/…}` 被当成盘符路径，另有 28 条 `MISSING_INCLUDE_DIR` 源于按 `subdir.mk` 所在目录解析。新目录 `Core/Custom/extra.c` 漏登未报，已登记目录同类变体能报。空环境报告配合无 IOC，或同时存在安全的 `a.ioc` 与禁用用户区保护的 `b.ioc`，预检都可能通过。

- [ ] 在 `test_audit_project.py` 增加 `test_r1_p0_01_preflight`。合成同构的嵌套 Make 目录和 IDE 宏，分别测真实绝对路径、缺失 `-T`/`-I` 目标、带引号的空格、Windows、UNC 和 POSIX 路径。
- [ ] 按所选配置的实际工作目录解析参数。本例相对路径基准为 `Debug/`。识别 IDE 宏语法，仍检查宏外的真实硬编码路径。根据配置源根、显式排除、编译规则和源树独立确定应编集合，与 `subdir.mk`、`objects.list` 双向对照。不能仅枚举 `SUBDIRS`，也不能把排除目录里的示例全算进去。
- [ ] 分开报告生成与已有源码构建。缺 IOC、多 IOC 未明确选择、空环境或配置无法确定时阻断依赖项，不默认选首个文件。明确选择 `KeepUserCode=false` 的工程必须失败。
- [ ] 补验时要求合法合成工程无上述错误，新增应编 C 或汇编文件漏登均命中 `STATIC_MAKEFILE_OUT_OF_SYNC`，显式排除不误报。本地回放必须定位原归档 `Debug/makefile` 第 65、66 行的两处 `.ld`，修正副本的 **6 + 28 条误报全部归零**。保留真实风险，不能用“任意绝对路径告警”代替指定行断言。

### R1-P0-02　修改命中依赖字符串，未保护同文件和其他文件

**定位**　P1-T3，设计 §4.4、§4.6。`audit_project.py` 的 `compare_projects`（924–971），同步修正所有 `change` 调用方。

**复现**　零差异配空 `--expect` 对象、赋值仍为 9600 而 57600 只出现在注释中、删除非目标 `dma.c`，这三种情况均可获 `PASS`。历史副本保留目标波特率，删去 `usart.c` 两处 `__HAL_LINKDMA`，再把 `main.c` 的 `RCC_PLL_MUL9` 改为 `RCC_PLL_MUL6`，工程仍仅因日志得到条件通过。

- [ ] 在 `test_audit_project.py` 增加 `test_r1_p0_02_change_scope`。以合法波特率变更为正例，分别注入上述四类破坏。DMA 删除和时钟漂移拆开测，另测改 IRQ、编译选项、用户区、未列入固定目录的自定义源码和越界路径。
- [ ] 生成前由 AI 冻结输入键的前后值、非空目标文件、可核对的目标值、逐项允许差异和保护项。校验 `target_files`、`expected_snippets`、`allowed_changes` 及其他路径字段的类型、相对范围和一致性。读取前拒绝绝对路径、上跳与链接逃逸。空或无效预期阻断核验，禁止据实际结果反推白名单。
- [ ] 先比较原 IOC 与生成前候选，再比较生成后、构建前的 A/B。逐项处理新增、修改、删除，目标文件内只放行声明的变化。区分赋值与注释、字符串、显然失效的代码。简单文本匹配不能证明代码生效。无法确定有效分支时列明待核实范围，由 AI 结合构建证据判断。
- [ ] 补验要求纯目标修改通过，旧值未变、只变元数据、任一未授权破坏均 `FAIL`，报告相对文件和原因。旧用户区按路径、标签、序号配对，缺失、篡改或标记破损失败，仅换行变化单列。日志条件通过不能掩盖工程失败。

### R1-P0-03　三种生成模式缺少本轮执行证据

**定位**　P1-T3，设计 §4.4。`audit_project.py` 的 `parse_cubemx_log`、`compare_projects`（662–790、862–876、941–946、972–982），E2E 的 `_run_cubemx_generate`。

**复现**　`repeat` 不传报告会受阻，传 `{}` 却通过。B 与自身比较并复用 A 的旧摘录能获条件通过。`control` 无日志或仅改 IOC 波特率也可通过。只有 `MXTmpFiles/license.tmp` 的生成日志、缺 `End Cube IDE services` 的 CubeIDE 日志均可能获 `PASS`。

- [ ] 在 `test_audit_project.py` 增加 `test_r1_p0_03_generation_provenance`。三模式分别测试不传报告、空报告、仅状态、错组、复用首次报告、无退出码、同目录自比、临时文件独占、缺终结标志、清单所列必需文件未落盘。
- [ ] 让运行方在生成前留存分组、独立调用标识、输入 IOC 和工程快照摘要、预期输出。结束时绑定退出码、超时、当轮独立日志范围及摘要、生成记录和构建前输出快照。只读审计器核对两侧来源与前后关系，三种模式都必须有本轮生成证据。禁止用临时状态库追踪历史。重复审阅同一记录可以复现结论，不能算第二次执行。仅换标识、仅比较日志内容是否不同均不足以证明独立运行。
- [ ] 对当前 CubeIDE 样本要求 `OK`、`Bye bye`、`End Cube IDE services` 全齐，存在持久生成记录且与磁盘对应。缺执行证明或超时 `BLOCKED`，正常返回非零、空生成、必需文件缺失、完整日志缺终结标志均 `FAIL`。摘录和未解释 `CodeEngine:255` 遵循 §1.2。
- [ ] 在 `test_cubemx_validation_offline.py` 用下表逐组补验。让每组具有完整的合成运行记录，检查日志、工程和汇总状态分别正确。

| 模式 | 应通过的对照 | 必须拦截 |
| --- | --- | --- |
| `control`，原始快照 ref → 原配置再生成 A | 源码无变化，仅已列明的等价规范化 | 波特率变化、IDE 编译选项漂移。不可按整个 IOC 或 IDE 类别豁免 |
| `change`，原配置 A → 修改组 B | 生成前键差异与生成后目标一致，满足 R1-P0-02 | A 日志冒充 B，本轮无输出，目标值未命中 |
| `repeat`，B → B 的独立副本再生成 | 第二次输入来自 B，独立执行，两轮构建前持久文件差异为 0 | 同一次调用充当两轮、旧日志错配、持久文件漂移。只排除预先声明的外部日志及构建输出 |

### R1-P0-04　清单自报覆盖率，漏编、漏链和无效符号可能通过

**定位**　P1-T3，设计 §4.5–4.6。`audit_project.py` 的 `_evaluate_single_build`、`_check_map_symbol`、`compare_builds`（1116–1226、1306–1413）。E2E 的 `_collect_expected_mappings`、`_clean_build`（262、359、385–398）。

**复现**　没有链接命令、实际只链接 `Other.o` 但清单声称已链接 `Core/main.o`，均能报 `link_verified=true`。缺退出码、零编译加空预期和无关对象、显式指定不存在的 ELF/MAP/BIN 也能通过。丢弃节的符号再次出现在交叉引用表时被算作有效。

- [ ] 在 `test_audit_project.py` 新增 `test_r1_p0_04_build_evidence`，将上述反例分别放在基线端和候选端。补充对象未生成、陈旧对象、缺响应文件、同名不同目录、路径碰撞、汇编和明确排除项。
- [ ] 构建前依据所选配置、源树与编译规则独立冻结非空预期映射 E。`objects.list` 只用于核对链接输入。由本轮成功命令、输出对象与干净构建记录形成唯一实编映射 U。核实两端退出码，给出交集、差集、重复与碰撞。35 次命令中一次重复且漏一个，应为 **34/35**。
- [ ] 解析实际链接命令、工作目录和 `@响应文件`，逐个核对应链对象、本轮对象和 ELF/MAP 来源。清单声明、磁盘存在或总数不能单独令 `coverage_verified` 或 `link_verified` 成真。缺必要证据时阻断相应结论，已证实空构建、漏链、命令矛盾或构建失败则 `FAIL`。
- [ ] 把编译、链接输入、符号所在有效节和调用关系分列。排除 `Discarded input sections`、交叉引用表、仅有声明或调试信息的命中。提供有效节、ELF 和调用点证据的正例应通过。同名符号仅在丢弃节和交叉引用表中出现时不得报 `active_linked`。缺工具时保留未核实项。
- [ ] 补验显式传入但缺失或无效的每类产物，均不可静默跳过。只给历史日志时仍输出诊断和命令计数，保持编译覆盖及链接未证实。用合成成功记录验证完整路径，不能让所有输入都被判阻塞。

### R1-P0-05　器件身份、基线和 SWD 保护没有贯穿调用方

**定位**　P1-T2，设计 §4.3、C06。`resource_check.py` 的规则表、`_resolve_ioc_identity`、`_extract_ioc_model`、`check_mcu_resources_from_ioc`（169–174、1004–1076、1158、1244–1258、1312–1346），`cli.py` 936–964。E2E 的资源检查点包括 561、748、848、950、1053 行。

**复现**　CB 料号配 C8 用户名被接受。合法 CB 组合却报告 C8。H743 基线与 F103 候选仍报 `baseline_compared=true`。删除 PA13 后同步重排引脚索引，或令 PA13 与 PA14 都使用 SWCLK，只剩 BOOT0 未知提示。部分 E2E 只检查返回码和冲突数。

- [ ] 在 `tests/unit/test_m2_resource_check.py` 新增 `test_r1_p0_05_identity_baseline_swd`。覆盖 C8、CB 各自精确料号与合法别名、交叉混填、仅通配、封装不符、空基线、重复键、不同芯片，以及结构正确的删脚、错用、互换和 GPIO 复用。
- [ ] 器件身份与可共享规则分开保存，逐字段交叉核对。`STM32F103CBT6` 配 `STM32F103CBTx` 应保留 CB 身份，不能依靠规则对象相同来判等。未核验或矛盾的身份为 `BLOCKED`。基线和候选均先验证，仅同器件且可比时报告已比较。缺基线仍可做单文件检查。
- [ ] 对已核验 F103 逐脚核对 PA13 的 SWDIO、PA14 的 SWCLK 和基线必要信号。未授权移除、换用、错位均 `FAIL` 并给出脚位和原因。复跑 PB8、合法整组迁移、USART3_RX 正确 Channel3 与错误 Channel5，避免原有检查退化。
- [ ] 在 `test_cubemx_validation_offline.py` 增加 `test_r1_p0_05_stop_before_generate`，复用真实 E2E 的判断逻辑并用替身记录调用。注入 `rc=0`、`conflict_count=0`、`status=BLOCKED` 时，生成调用次数必须为 **0**。同测 `FAIL`、缺状态和必要覆盖缺口。合法对照可进入替身一次，与修改无关的 BOOT0 未知须单列，不能据此宣称板级已验证。

## 4. 六项 P1 修复与补验

### R1-P1-01　探活返回零和空目录会抬高能力等级

**定位**　P1-T1，设计 §4.2、§4.7。`check_env.py` 的 `_scan_firmware_and_dbs`、`_probe_launch`、`_evaluate_capabilities`（571–595、674–771、810–844、891–901、1048）。

**复现**　仅返回 0、无身份输出的假 CubeMX，配合名称正确但缺 `Drivers/` 的空固件目录，在 `--verify-launch --probe-gui` 下得到 `executable` 和 T2。GCC 可输出版本，同目录配套工具实际退出 7，产物检查仍报 `ready`。

- [ ] 在 `test_capabilities.py` 增加 `test_r1_p1_01_probe_evidence`。把空输出、非目标程序、空目录、缺匹配 DB/FW、配套工具未探活、非零退出、超时逐项隔离。使用带调用标记的替身，公共测试不得启动真实 GUI。
- [ ] 默认零启动。显式探活需有界、能识别对应工具身份并区分失败原因。就绪要求目标依赖匹配且内容可用，不能仅认目录名。针对实际所需的 `objcopy/objdump/size/readelf` 分项留证，未探活只报候选，不能继承 GCC 的状态。
- [ ] 在离线 C07/C08 测试完整正例和混合环境。无 CubeMX 仍可独立判断已有源码构建。仅有候选、缺目标依赖或失败的能力均不得报 `ready`，静态报告 `end_to_end_verified=false`。无身份输出保留未核实原因。

### R1-P1-02　独立脚本与安装版 doctor 发现固件结果不一致

**定位**　P1-T1，设计 §3.2、§4.2。`check_env.py` 610–636，`cli.py` 的固件发现和 `cmd_doctor`（287–316 等）。

**复现**　隔离 HOME、USERPROFILE 和 PATH，仅令 `STM32CUBE_FW_DIR` 指向自定义仓库。独立脚本报告已安装，安装版 `doctor --task build` 未找到对应固件。

- [ ] 在 `tests/unit/test_m1_netlist_and_tools.py` 增加 `test_r1_p1_02_doctor_firmware_sources`，覆盖自定义仓库、直接包目录、默认仓库、无效路径、重复版本和相互冲突的来源。
- [ ] 统一共有搜索范围、版本归一、冲突优先级、去重、来源和四态语义。建议显式指定优先于环境变量，随后检查默认仓库。未找到指定版本时要说明缺口。保留脚本 `--path-only` 隔离约定，禁止 wheel 运行时回仓库导入脚本。
- [ ] 在 `test_m1_readonly_packaging.py` 的仓库外测试中对照独立包与新装 wheel 的 `doctor --task build`、`--task all`。同一环境下归一后的固件族、版本、来源、可用性和缺口一致，默认无绝对路径。只在一端提供的选项单列验证。

### R1-P1-03　Windows 绝对路径导致新增编译诊断漏计

**定位**　P1-T3，设计 §4.5。`audit_project.py` 的诊断匹配及 `_parse_build_log`（92–94、1095）。

**复现**　新增 `C:/build/Core/main.c:1:2: warning: missing return [-Wreturn-type]` 被计为 0 条并通过。改成相对路径后正确识别 1 条并失败。

- [ ] 在 `test_audit_project.py` 增加 `test_r1_p1_03_diagnostic_paths`。同一条诊断参数化为盘符正反斜杠、UNC、POSIX、中文空格和相对路径，并测试无列号、错误级别与重复出现。
- [ ] 从位置和级别识别诊断，正确保留盘符和文件边界。在本地归一为工程相对标识后再脱敏。按相对路径、级别、类别和消息摘要做多重集比较，区分不同目录的同名文件。
- [ ] 同一工程只换根目录时新增为 0。单边新增上述警告时 `new_warning_count=1` 且 `FAIL`。同条警告一次变两次应报新增一次。已有硬错误仍须判构建失败。

### R1-P1-04　失败输出泄露路径或丢失结构化报告

**定位**　P1-T1 至 P1-T3，原实施计划 §1。`check_env.py` 821、824，`cli.py` 的 `cmd_check_resources`、`resource_check.py` 的身份报告、`check_ioc.py` 的差异输出及 `audit_project.py` 的输入和 JSON 异常处理。

**复现**　给 `--target-fw` 传入带盘符的异常值，报告原因回显原串。把路径放入 `Mcu.CPN`，身份或覆盖缺口中也可能泄露。损坏的报告 JSON 可抛出 `JSONDecodeError`，调用方拿不到 JSON。

- [ ] 在 `test_cubemx_validation_offline.py` 增加 `test_r1_p1_04_failure_redaction`。把唯一哨兵分别埋入盘符路径、UNC、用户主目录、POSIX 路径、未知键值和嵌套错误信息。另测无法读取、截断 JSON、错误类型和空必需字段。
- [ ] 校验输入类型并在输出边界统一脱敏，覆盖身份、原因、嵌套对象、异常和调试文本。保留稳定原因码、相对位置和可公开版本。合法 IDE 宏与工程内相对路径仍可定位。
- [ ] 对机器接口分别捕获 stdout、stderr 和退出码。数据异常时 stdout 可解析为单份失败或受阻 JSON，stderr 无未处理堆栈。检查原始文本与 JSON 解码后的全部键值，绝对路径及哨兵命中数为 0。`doctor --show-paths` 只能显式启用，不能扩大其他接口的输出范围。

### R1-P1-05　基线重复键被覆盖，必要源码不可读仍能条件通过

**定位**　P1-T2、P1-T3，设计 §4.3、§4.6。`check_ioc.py` 的 `diff_ioc_files`（1063–1113），`audit_project.py` 的 `snapshot_project`、`compare_projects`（270–290、961、990）。

**复现**　只在基线末尾重复同值 `USART3.BaudRate`，与干净候选做 `--diff` 仍得到 `no_structural_issues` 和零变化。必要 C 文件无法按已知编码解码，工程比较只给条件通过。

- [ ] 在 `test_check_ioc.py` 增加 `test_r1_p1_05_diff_both_inputs`，覆盖基线或候选重复同值、异值、损坏索引和转义键。构造字典前检查两端结构并保留各自错误位置。无效输入不得输出可信的零差异，资源入口对相同输入也应阻断。
- [ ] 在 `test_audit_project.py` 增加 `test_r1_p1_05_required_text`。对前后两侧目标、用户区所在源码和保护文件逐一注入不可解码字节。预检和比较均复用严格结果，禁止靠替换字符判断相等或命中。
- [ ] 必要文本不可读时阻断依赖其内容的结论，保留原字节哈希、相对路径和原因。已证实破坏仍按失败处理。PNG/ELF/对象文件按二进制哈希，不触发文本错误。合法 BOM、CRLF、同名用户区和真实单键变化为正对照。

### R1-P1-06　实测断言绑定历史常量，无法可靠跨机复验

**定位**　P1-T3 的下游验收，设计 §4.6、C01/C09–C12。`audit_project.py` 的 `_eval_hash_comparability`（1257 起）。`test_cubemx_balance_car_e2e.py` 的 `_clean_build`、各场断言（387–398、476、493–497、616–617、1176 等），并检查 `_prepare_isolated_cube_home`（102–157）。

**复核依据**　静态检查发现部分 DB/FW、编译与链接参数使用常量，实测强制匹配历史 BIN 哈希、恰好变化 2 字节、指定记录数量及条件通过状态。本次没有在另一台机器上重跑真实 E2E。目录联接与符号链接本身不提供只读保护，尚无证据表明原缓存发生过写入。

- [ ] 在 `test_audit_project.py` 增加 `test_r1_p1_06_measured_fingerprint`，在离线集测试 E2E 实际使用的采集及判定逻辑。逐一改变真实命令、输入摘要、版本及链接顺序，保持手填标志不变，验证可比性随证据改变。
- [ ] 从实际日志、命令、响应文件和输入快照记录 CubeMX、DB、FW、编译器、binutils、依赖和启动文件、宏与优化、链接脚本内容、对象顺序及 BIN 导出参数。不能把预期参数或 `same_functional_input=true` 单独当作实测。路径对照只忽略事先声明的目录差异。
- [ ] 同输入同条件且证据齐全时，要求 `hash_comparable=true`，BIN 一致才通过，故意翻转一个字节必须失败。异环境、缺字段或有意变更输入时，输出 `hash_comparable=false` 及具体原因，继续核验目标参数、有效节、反汇编和调用关系。缺少必要语义证据仍受阻。
- [ ] 固定历史哈希、差异字节数、日志计数和诊断数只在相应历史证据齐全时断言。新运行依据本轮基线、预期输出及异常实际判定。无异常且证据完整允许通过，有未解释错误不得升级。C11 只完成中文目录编译时，生成结果须另列。
- [ ] 在下一次真实运行前，将可写的 DB/FW 联接替换为独立副本或可验证的只读隔离，临时配置与生成输出限制在测试范围内。用合成缓存验证写入不会回流到源目录，并验证失败清理。无法隔离就停在离线层。

## 5. 补验运行手册

以下命令供 Gemini **修复时** 在仓库根目录执行。先确认锁定依赖已备好，离线环境可设 `$env:UV_OFFLINE = '1'`。逐条检查退出码并保留失败原因。真实 E2E 不在默认命令内。

### 5.1 逐项复现和无私有输入回归

每项先用对应前缀筛选，如 `-k r1_p0_05`。确认确实选中用例，修复前因目标缺陷失败，修复后所有参数化正反例通过。共享逻辑必须在默认会收集的测试中覆盖，不能只放进被取消选择的 E2E 模块。

```powershell
uv run --frozen pytest -ra -p no:cacheprovider -k r1_p0_05
uv run --frozen pytest -ra -p no:cacheprovider -k r1_p0_
uv run --frozen pytest -ra -p no:cacheprovider -k "r1_p0_ or r1_p1_"
```

另建保留当前改动及必要未跟踪文件的干净临时副本，复制时排除 `pid/`、`dist/`、已有虚拟环境和缓存，勿删除原目录。确认以下测试用合成夹具通过，包括 §4 中新增的 CLI 单测。历史两项可选跳过单列，11 项新增测试零意外跳过、零真实厂商程序调用。

```powershell
$public = @(
    'tests/integration/test_cubemx_validation_offline.py'
    'tests/integration/test_check_ioc.py'
    'tests/integration/test_audit_project.py'
    'tests/integration/test_capabilities.py'
)
uv run --frozen pytest -ra -p no:cacheprovider @public
uv run --frozen pytest -ra -p no:cacheprovider -k "r1_p0_ or r1_p1_"
```

### 5.2 冻结清单、两包与本地回归

每批执行第一条命令中的两个指定测试。最终在当前完整工作树的隔离副本运行 Ruff、原 8 文件严格组和默认集，依赖齐备时再跑全量严格组。逐项列出跳过与未选中原因。`--require-full` 只改变适用依赖的缺失处理，不能证明运行过真实 E2E。历史用例自行跳过的情况仍须查明。

```powershell
uv run --frozen pytest -ra -p no:cacheprovider tests/integration/test_contest_public_cases.py::test_frozen_public_inputs tests/integration/test_m1_readonly_packaging.py::test_core_bundle_outside_checkout
uv run --frozen ruff check --no-cache src tests skills/schfirm/scripts
$phase1 = @(
    'tests/integration/test_capabilities.py'
    'tests/integration/test_check_ioc.py'
    'tests/integration/test_audit_project.py'
    'tests/integration/test_dependency_modes.py'
    'tests/unit/test_m1_netlist_and_tools.py'
    'tests/unit/test_m2_resource_check.py'
    'tests/integration/test_contest_public_cases.py'
    'tests/integration/test_m1_readonly_packaging.py'
)
uv run --frozen pytest -ra -p no:cacheprovider --require-full @phase1
uv run --frozen pytest -ra -p no:cacheprovider
uv run --frozen pytest -ra -p no:cacheprovider --require-full
```

- [ ] 核对 `test_core_bundle_outside_checkout` 实际重建独立 Skill 和完整核心 ZIP，包含正确的 16 个核心文件。分别在仓库外中文空格路径用 `python -I -B -S` 运行三个脚本。验证只在全新环境安装本轮 wheel 后调用 CLI，覆盖 doctor 一致性、资源阻断和异常脱敏。记录两包 SHA-256。
- [ ] 在原工作树检查 `git diff --check`、`git status --short --untracked-files=all`，另查未跟踪文件内容。核对原归档指纹，区分预存变更和本轮改动。不得重算无关摘要掩盖差异。

### 5.3 本地历史回放和真实工程分开交付

历史材料根目录为 `dist/cubemx-balance-car-9c461428/`。有授权材料就只读回放，不齐时逐项记缺，不影响独立合成验证。

| 材料 | 要核对的事实 | 禁止外推 |
| --- | --- | --- |
| 原归档 IOC 与 `input/PID_Project_Balance_Car.ioc` | 生成前仅 `USART3.BaudRate` 由 9600 改为 57600 | 不与生成后的元数据规范化混算 |
| 原归档与 `PID_Project_Balance_Car-USART3-57600.zip` 的临时副本 | 路径正反例见 R1-P0-01。修正副本快照 128 文件、160 个用户区、26 个非空。单独注入 DMA 和时钟破坏 | 两个不同阶段的归档不能替代同轮 A/B。缺运行记录只做范围内检查 |
| `evidence/` 下 A、B、repeat 的 `*.CubeMX-extract.log` | 以摘录模式和历史记录的退出码回放。每份 18 条生成记录含 16 条源码或头文件、2 条临时记录，21 条导入提示，10 条未解释 CodeEngine，日志为 `CONDITIONAL_PASS` | 不能当作本轮三次执行凭据 |
| `ref.build.log`、`fullB.build.log`、`rawB.build.log` | 前两份分别 35 条编译命令，13 条既有警告、0 新增。rawB 的链接脚本路径失败应保留 | 日志不能单独证明两端所有对象、原始 ELF 或 BIN 已验 |

真实复验按原计划 P3-T6 的授权和工具条件执行。先满足 §4 的隔离要求，确认同轮输入、依赖、路径与输出范围。满足后才单独启用下列命令。**若未获授权或缺条件，交付离线结果，真实复验单列未执行或受阻。**

```powershell
uv run --frozen pytest -ra -p no:cacheprovider --require-full --run-cubemx-e2e tests/integration/test_cubemx_balance_car_e2e.py
```

按实际收集的用例核对 C01–C05、C09–C12。留存 ref/A/B/repeat 生成前后、构建前后证据。先测原样失败，再对相应副本使用相同的最小路径修正。C10 保留两次独立运行，C11 分开记录生成与构建，C12 分开既有、新增、可移植性和证据不足的诊断。已启动的失败不能改为依赖跳过。

## 6. Gemini 交付与停止条件

每项填写测试节点、修复前实际值、修复后实际值、正例与反例、脱敏证据位置和剩余缺口。可以在交接报告中填表。原结果单独保留，注明对应版本和执行时间，不能把历史结论复制为本轮通过。下表只跟踪修复与离线补验，真实复验另附状态。

| 完成 | 编号 | 最低可复核证据 | 测试节点、前后结果与证据位置 |
| --- | --- | --- | --- |
| [x] | R1-P0-01 | 真路径定位、误报清零、歧义与新目录漏登拦截 | 节点：`tests/integration/test_audit_project.py::test_r1_p0_01_preflight`。修前：合法工程因 `.cproject` `${workspace_loc:/...}` 与 `subdir.mk` `-I../Core/Inc` 报 `rc=1`（历史修正副本误报 6+28=34 条）。修后：合法合成与历史修正副本误报清零（0 error，`build_pf=PASS`）；原归档精确命中 `Debug/makefile` L65/L66；新增未登记 C/汇编目录命中 `STATIC_MAKEFILE_OUT_OF_SYNC`；显式排除不误报；缺 IOC/多 IOC/空 `--env-json` 阻断，`KeepUserCode=false` 判 `FAIL`。证据：`evals/cubemx-validation/results.md` §5.2。 |
| [x] | R1-P0-02 | 纯目标通过，注释伪命中、同文件与跨文件破坏均失败 | 节点：`tests/integration/test_audit_project.py::test_r1_p0_02_change_scope`。修前：零差异配空 `{}`、`/* 57600 */` 注释伪命中、删除 `dma.c` 均 `rc=0 PASS`。修后：纯目标变更 `PASS`；空/无效/越界 manifest 阻断或 `FAIL`；注释/字符串/`#if 0` 伪命中、同文件删 `__HAL_LINKDMA`、跨文件改 `dma.c`/`main.c`/`stm32f1xx_it.c`/`.cproject`/自定义目录源码全部 `rc=1 FAIL`；历史回放注入 DMA 与时钟破坏均准确判 `FAIL`。证据：`results.md` §5.2。 |
| [x] | R1-P0-03 | 三模式正对照、错组和复用拦截、完整日志判据 | 节点：`tests/integration/test_audit_project.py::test_r1_p0_03_generation_provenance`、`tests/integration/test_cubemx_validation_offline.py::test_r1_p0_03_three_modes_offline_table`。修前：仅含 `.tmp` 的日志 `rc=0 PASS`，`repeat` 传 `{}` 通过，自比与错组通过。修后：三模式均强校验本轮日志来源、退出码、持久文件落盘与 CubeIDE `End Cube IDE services`；自比/空报告/摘录/复用旧 `run_id` 或日志摘要/错组/`control` 功能漂移全部拦截；`AdobePublisher` 后台遥测超时留计 `other_errors` 维持 `CONDITIONAL_PASS` 而非误阻塞。证据：`results.md` §5.2–§5.3。 |
| [x] | R1-P0-04 | 两端实编实链、34/35、丢弃节与缺产物反例 | 节点：`tests/integration/test_audit_project.py::test_r1_p0_04_build_evidence`。修前：0 条链接命令仍报 `link_verified=True` 且 `rc=0 PASS`，丢弃节符号在交叉引用表出现误判有效，显式缺失产物静默跳过。修后：`.cproject` `<sourceEntries>` 独立冻结预期映射；两端对称门禁，解析真实链接命令与 `@objects.list`，35 命令重复+漏 1 判 34/35 `FAIL`，无链接命令/命令与清单矛盾/丢弃节+交叉引用表/显式缺 BIN/ELF/MAP/无效 ELF 全判 `FAIL` 或 `BLOCKED`。证据：`results.md` §5.2。 |
| [x] | R1-P0-05 | C8/CB 身份准确、基线有效、SWD 错配及受阻后零生成调用 | 节点：`tests/unit/test_m2_resource_check.py::test_r1_p0_05_identity_baseline_swd`、`tests/integration/test_cubemx_validation_offline.py::test_r1_p0_05_stop_before_generate`。修前：CB 误报 C8、CB+C8 混填被接受、H743 基线报 `baseline_compared=True`、删 PA13/双 SWCLK 漏报。修后：C8/CB 独立规则身份，交叉混填/通配/跨芯片基线均 `BLOCKED` 且 `baseline_compared=False`；PA13=`SYS_JTMS-SWDIO`、PA14=`SYS_JTCK-SWCLK` 逐脚校验；统一门禁 `evaluate_pre_generation_gate` 接入 E2E 全部 5 处，替身验证 `BLOCKED`/`FAIL`/缺状态/缺口时生成调用为 **0**，合法对照为 **1**。证据：`results.md` §5.2。 |
| [x] | R1-P1-01 | 空探活、坏固件、坏配套工具不报就绪 | 节点：`tests/integration/test_capabilities.py::test_r1_p1_01_probe_evidence`。修前：空 stdout 假 CubeMX 报 `executable`、缺 `Drivers/` 空固件目录报就绪、坏 `objcopy` 继承 GCC 状态。修后：空输出判 `empty_output`、非目标输出判 `unexpected_output`，固件须 `has_drivers=True` 方为可用，`objcopy/objdump/size/readelf` 逐项探活留证，C07/C08 正例与混合环境全过，`end_to_end_verified=false`。证据：`results.md` §5.2。 |
| [x] | R1-P1-02 | 自定义固件仓库在独立包和新装 wheel 上一致 | 节点：`tests/unit/test_m1_netlist_and_tools.py::test_r1_p1_02_doctor_firmware_sources`、`tests/integration/test_m1_readonly_packaging.py::test_core_bundle_outside_checkout`。修前：`doctor` 缺 `source` 且漏扫 `STM32CUBE_FW_DIR`/`STM32CUBE_F4_DIR`。修后：统一扫描优先级（`explicit > env > repository > cubemx_dir`）、去重与 `has_drivers` 语义；仓库外中文空格目录对比独立 `check_env.py` 与新装 wheel `doctor --task build/all` 完全一致且零路径泄露。证据：`results.md` §5.1–§5.2。 |
| [x] | R1-P1-03 | 同一新增警告在 Windows、UNC、POSIX 下均识别一次 | 节点：`tests/integration/test_audit_project.py::test_r1_p1_03_diagnostic_paths_parametrized`（7 组参数化）、`tests/integration/test_audit_project.py::test_r1_p1_03_diagnostic_paths`。修前：盘符正反斜杠、UNC、POSIX、中文空格、无列号新增警告 7/8 失败漏计为 0。修后：8/8 全过，均计 `new_warning_count=1` 且 `FAIL`；换根目录新增 0，不同目录同名文件准确区分，重复 1→2 计新增 1，既有硬错误判 `FAIL` 且无绝对路径泄露。证据：`results.md` §5.2。 |
| [x] | R1-P1-04 | 失败 JSON 可解析，双输出流无路径或哨兵泄露 | 节点：`tests/integration/test_cubemx_validation_offline.py::test_r1_p1_04_failure_redaction`。修前：`check-resources` 缺失路径回显 `Z:\...`、`Mcu.CPN` 含路径泄漏、畸形 `--env-json` 抛出 Python traceback 致 stdout 为空。修后：跨 `check_env.py`/`check_ioc.py`/`audit_project.py`/`schfirm check-resources`/`doctor` 全边界递归脱敏键值与异常，所有畸形/截断/错类型/目录输入均输出单一可解析 JSON、stderr 为空、7 组哨兵与绝对路径命中为 **0**。证据：`results.md` §5.2。 |
| [x] | R1-P1-05 | 双端重复键与必要源码解码失败阻断，二进制快照正确 | 节点：`tests/integration/test_check_ioc.py::test_r1_p1_05_diff_both_inputs`、`tests/integration/test_audit_project.py::test_r1_p1_05_required_text`。修前：仅基线末尾重复键 `--diff` 仍报 `no_structural_issues`；必要源码不可解码仍条件通过，BOM 误报第 0 行差异。修后：`diff_ioc_files` 与 `check_mcu_resources_from_ioc` 同步拦截两端重复键与损坏索引（`reliable=False`）；`preflight` 与 `compare-projects` 对前后两端必要文本不可解码均 `rc=2 BLOCKED` 并保留原字节 SHA-256；已证实保护目录篡改仍优先判 `FAIL`；PNG 二进制与合法 BOM/CRLF 为正对照。证据：`results.md` §5.2。 |
| [x] | R1-P1-06 | 同条件哈希强校验、异条件语义核验、源缓存隔离 | 节点：`tests/integration/test_audit_project.py::test_r1_p1_06_measured_fingerprint`、`tests/integration/_cubemx_e2e_helpers.py`、`tests/integration/test_cubemx_balance_car_e2e.py`。修前：手填 `same_functional_input=True` 掩盖真实命令 `-O0→-O2` 变化，E2E 硬编码历史哈希/常量并直接 `mklink /J` 联接源缓存。修后：`_eval_hash_comparability` 交叉核验实测编译/链接标志、实际链接顺序、输入/链接脚本/启动文件 SHA-256，同条件翻 1 字节必 `FAIL`，异条件 `hash_comparable=False` 继续语义核验、缺 MAP 证据判 `BLOCKED`；合成缓存写入隔离与异常清理通过。证据：`results.md` §5.2–§5.3。 |

**离线收口状态（已完成 · 2026-12-24）**
- Ruff：`uv run --frozen ruff check --no-cache src tests skills/schfirm/scripts` → `All checks passed!`
- §5.1 无 `pid/`、`dist/` 干净临时副本：`@public` `63 passed, 2 skipped`（仅 2 项既有可选历史夹具跳过）；`-k "r1_p0_ or r1_p1_"` `21 passed, 194 deselected, 0 skipped`
- §5.2 冻结与双包：`test_frozen_public_inputs` + `test_core_bundle_outside_checkout` `2 passed`；`schfirm-core-0.1.0.zip` SHA-256 `4d1b373d8d9fdb80b63a2c758e9cd519fd43d93204032bdce285d04e8573dd74`，`schfirm-skill-0.1.0.zip` SHA-256 `391a667720c46ea7e8adb28248437fae0893c7d9bd5c40de4e5147c052306c07`
- §5.2 回归：`--require-full @phase1` `108 passed`；默认全量 `208 passed, 7 deselected`；`--require-full` 全量 `208 passed, 7 deselected`
- §5.3 历史材料只读回放：全部 4 项对照（IOC 1 键、预检原归档 L65/66 与修正副本 0 误报及 DMA/时钟破坏注入、3 份摘录日志、3 份构建日志）均已复核通过。

**真实平衡车工程复验状态（已完成 · 2026-12-24，单列记录）**
- 执行命令：`uv run --frozen pytest -ra -p no:cacheprovider --require-full --run-cubemx-e2e tests/integration/test_cubemx_balance_car_e2e.py`
- 执行结果：**`7 passed in 334.30s (0:05:34)`**（覆盖 control、C01–C05、C09–C12，含一次性独立拷贝隔离 `DB.6.0.150` 与 `STM32Cube_FW_F1_V1.8.6` 且源缓存前后完整性 100% 不变，详细指标见 `evals/cubemx-validation/results.md` §5.3）。
- 原件保护：`PID_Project_Balance_Car.zip` 大小 `8,944,119`、mtime `1763386926000000000` ns、SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`（100% 不变）；`skills/schfirm/` 无 `__pycache__`；未连接或烧录任何硬件，未推送远端。
- 剩余未执行项：硬件实板烧录与上电台架验证（`NOT_RUN`）；`CodeEngine:255` 维持 `CONDITIONAL_PASS`。

**R1.2 独立复核遗漏闭环状态（已完成 · 2026-12-24 21:41，单列记录）**
- 针对 Codex 独立复核新增反例完成全部三批闭环修复与回归测试（`test_r1_b1_p0_02_03_04_adversarial`、`test_r1_b2_p0_01_preflight_adversarial`、`test_r1_b2_p1_04_extra_paths_and_cli_errors`、`test_r1_b3_p1_01_empty_drivers_dir`、`test_r1_b3_p1_02_all_fw_env_vars_parity`、`test_r1_b3_p1_03_05_06_adversarial` 及 `test_r1_p0_05_identity_baseline_swd` 增补）：
  - Ruff `All checks passed!`，`git diff --check` 退出码 `0`，`skills/schfirm/` 无 `__pycache__`。
  - 冻结与双包：`test_frozen_public_inputs` + `test_core_bundle_outside_checkout` `2 passed`；`schfirm-core-0.1.0.zip` SHA-256 `3acb4fd3187987e313cf367b02977a7e23241aef65dbcc83218079daf390bb75`，`schfirm-skill-0.1.0.zip` SHA-256 `a71e16919c6f0ab5eed82f1556eb7bf605bd07bee7ea6190a5e0681e714c3d24`。
  - 无 `pid/` 与 `dist/` 干净临时副本：`@public` `68 passed, 2 skipped`；`-k "r1_p0_ or r1_p1_ or r1_b1_ or r1_b2_ or r1_b3_"` `27 passed, 194 deselected, 0 skipped`。
  - `@phase1` 严格组：`113 passed`；全量 `--require-full` 回归：`214 passed, 7 deselected`。
  - 真实平衡车工程隔离复验（`--require-full --run-cubemx-e2e`）：**`7 passed in 297.94s (0:04:57)`**（已验证构建指纹实录 `STM32CubeMX.6.18.0-RC3`、磁盘优先 `@objects.list`、真实 `objcopy` ELF↔BIN 互校与 `--pre-gen-dir` 输入快照核验；原归档与源 DB/FW 缓存 100% 不变；详细哈希见 `evals/cubemx-validation/results.md` §5.4）。

**R1.3 自主对抗自查与终验闭环（已完成 · 2026-12-24 22:06，单列记录）**
- 交接前在真实编译平衡车产物与合成边界上运行 25 项自主对抗探针，检出并收口 17 项细分边界（含 `evaluate_pre_generation_gate` 防篡改 `findings` 与必选 `issues`/`mcu_identity`、嵌套块与二次 `HAL_UART_Init` 覆写、日志终结符严格布尔与全模式快照绑定、残缺存根 `.map` 与 `objcopy` 失败及磁盘 BIN/MAP 互校、缺失 `-include subdir.mk` 与探活失败 `env-json`、`.ioc`/构建配置 NUL 字节阻断、仓库根目录 `Drivers/` 干扰、`schfirm` CLI 异常脱敏及 C02–C05 基准指纹对齐），二次对抗验证 `0 bypasses`。
  - Ruff `All checks passed!`，`git diff --check` 退出码 `0`，`skills/schfirm/` 无 `__pycache__`；`inputs.json` 校验 0 失配。
  - 双包摘要：`schfirm-core-0.1.0.zip` SHA-256 `4d2d6fae60a093cd817ddcbfa3f9ad5ef46c543b499ca465090a0d689c0481c1`，`schfirm-skill-0.1.0.zip` SHA-256 `156002bf2bce50ff293c23bd8d968b390be89cc049a7f1ad3f0a6c1574b0a21c`。
  - 干净临时副本（无 `pid/`、`dist/`）：`@public` `68 passed, 2 skipped`；R1 专项 `27 passed, 194 deselected, 0 skipped`。
  - `@phase1` 严格组：`113 passed`；全量 `--require-full` 回归：`214 passed, 7 deselected`；真实平衡车工程隔离复验（`--require-full --run-cubemx-e2e`）：**`7 passed in 331.75s (0:05:31)`**（详细哈希与条目见 `evals/cubemx-validation/results.md` §5.5）。

**离线收口**　11 项都有可复现的正反例与修复证据，§5.1 公共测试、§5.2 两包和适用回归通过，私有材料与严格组缺口已按项列出。任何 P0 未解，停止依赖该结果的实测或发布。任何 P1 缺证，保留对应待办。

**实测收口**　只有修复版本实际执行并留足证据的项目才能记为已复验。条件通过继续列出原因。交付复核时附变更文件清单、测试版本与命令、通过/失败/跳过/未选中数量、两包摘要、原件保护结果及未执行项。范围内证据齐全后结束本轮，不把新增功能或扩芯列为关闭这 11 项的前提。
