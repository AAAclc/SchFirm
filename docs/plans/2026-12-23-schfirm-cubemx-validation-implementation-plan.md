# SchFirm STM32CubeMX 工程闭环验证实施计划

- **文档日期**　2026-12-23，2026-12-24 根据 4 项 P0 与 6 项 P1 复核意见修订。
- **状态**　供 Gemini 实施。以下复选框均为待办，历史回放与本轮实测分开记录。本轮文档修订不包含实现变更。
- **配套设计**：[2026-12-23-schfirm-cubemx-validation-design.md](2026-12-23-schfirm-cubemx-validation-design.md)
- **起点**　先核对[设计 §7 的 34 项基线](2026-12-23-schfirm-cubemx-validation-design.md#7-实施前文件清单)。`6905b50` 只标识 HEAD。`dist/cubemx-balance-car-9c461428/` 是可选的本地历史证据。

**目标**　分四阶段实现 V01–V06，覆盖 C01–C12。先验证每次修改能否独立交付，再做真实工程复验。缺少可选工具时按现有能力继续执行，保留所有未验项。

**架构**　AI 负责分析、授权判断、参数推导、最小修改和解释。升级 `check_env.py` 与 `check_ioc.py`，新增通用取证脚本 `audit_project.py`。完整 CLI 负责已核验芯片资源规则和 `doctor` 接口。禁止按外设另写业务修改器。

**工具**　Python 3.11+（`skills/schfirm/scripts/` 严格仅用标准库并支持 `python -I -B -S`）、uv、pytest、Ruff、STM32CubeMX（可选）、STM32CubeCLT / Arm GNU Toolchain（可选）、GNU Make / mingw32-make / CMake / Ninja（可选）。

---

## 1. 全局实施纪律与禁令

1. **保护原工程**。仅在已授权的独立副本上修改、生成及构建。原归档 `pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip` 的 SHA-256 为 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`。包括失败与超时在内，前后核对大小、修改时间和 SHA-256。核查路径、链接、用户脚本与构建钩子，不允许输出越出副本。
2. **禁止业务脚本膨胀**：严禁编写针对 UART、GPIO、TIM、I2C、DMA 或单一芯片的专用修改/代码生成脚本。所有参数推导、修改决策、差异审查与异常诊断均由 AI 完成。
3. **零本地路径泄露**：所有 `skills/schfirm/scripts/*.py` 输出 JSON 严禁包含盘符、UNC、用户主目录或工程外绝对路径；`schfirm doctor` 默认脱敏，仅 `--show-paths` 显式展示。
4. **分层测试**。公共测试使用自编输入。缺依赖按 `tests/conftest.py` 中 `missing_dependency` 处理，`--require-full` 下缺项失败。工具可用不等于用户授权。真实生成和构建须单独显式启用，默认回归不可触发下载、弹窗、硬件操作或真实工程写入。输入损坏、冲突漏检、已启动任务失败不能转换成依赖跳过。
5. **发布卫生红线**：严禁在 `skills/schfirm/` 通用文档中硬编码具体样例名称、板级网名或答案（遵守 `test_r5_skill_docs_extensible_hygiene_and_no_answer_leakage`）；严禁未授权烧录硬件或推送 GitHub。

### 1.1 实施前核对（P1-06）

- [ ] 在现有工作树核对 HEAD、未跟踪文件、设计 §7 的 34 份文件及集合摘要。逐项记录缺失、变化或新增文件。对照 `inputs.json` 的 15 项核心文件及审查哈希。不能假定从旧提交建出的目录包含现有 Skill。
- [ ] 记录预存差异，避免覆盖他人工作。若输入缺失或版本变化，先确认受影响任务依据，其他独立任务继续。禁止把原始归档、未脱敏日志、绝对路径或私有源码加入公开夹具。
- [ ] 每个任务先增加对应反例并说明预期失败原因，再做最小实现、运行该项回归与 §1.2 检查，记录实际命令、版本、结果和未执行原因。实施中滚动记录变更摘要，不改写历史基线。

### 1.2 随任务同步打包（P0-01）

每次修改 Skill 内容、CLI 打包范围或发布清单，都在当前任务内完成下列步骤。文档、示例也有哈希约束。多项任务共享清单时逐项合并与复验。

- [ ] 复核实际文件差异，更新 `evals/contest/fixtures/inputs.json` 的 `core` 与受影响的 `sha256`。保留未改公开题输入与 `review_sha256`。新增、删除或重命名入口才相应调整 `manifest.json`。核查 `tools/build_core.py`，单独的 Skill 脚本不加入 wheel 的 `MODULES`。
- [ ] P1-T1 和 P1-T2 维持 15 个核心文件。P1-T3 新增脚本时在同一变更中将 `manifest.json` 的 `core.standalone_scripts` 从 2 项扩为 3 项，`inputs.json` 的核心文件从 15 项扩为 16 项。同步修改 `tests/integration/test_contest_public_cases.py::test_frozen_public_inputs` 的旧数量断言，保留精确集合、指定脚本、无重复及逐文件哈希检查。新增遗漏脚本、篡改摘要、夹带文件三类失败用例。
- [ ] 同步 `tests/integration/test_m1_readonly_packaging.py::test_core_bundle_outside_checkout` 与 `evals/contest/INSTALL-core.md`，在仓库外核对独立 Skill 和完整核心包。仅在完整包安装 wheel 后调用其 CLI。以下两项必须通过，禁止等到 P4-T7 再补清单。

```powershell
uv run --frozen pytest -q tests/integration/test_contest_public_cases.py::test_frozen_public_inputs tests/integration/test_m1_readonly_packaging.py::test_core_bundle_outside_checkout
```

---

## 2. 分阶段总览与优先级路线图

| 阶段 | 任务编号 | 优先级 | 覆盖需求 | 核心交付物 | 进入下一阶段门禁 |
| --- | --- | :---: | --- | --- | --- |
| **Phase 1 基础能力** | **P1-T1** | **P0** | V01, V06 | 统一工具发现、探活证据与独立能力判断 | 兼容既有字段，工具缺失、假候选与混合环境均通过，完成 §1.2 |
| | **P1-T2** | **P0** | V02, C06 | 扩展 `check_ioc.py`、修正示例、实现资源桥接及基线比较 | 结构与资源正反例及 §1.2 通过，授权样本可用时核对误报 |
| | **P1-T3** | **P0** | V02–V05 | 新增 `audit_project.py` 和五个通用子命令，打包同步至 16 项 | 合成正反例及 §1.2 必过。本地有历史材料时补回放，无材料不虚报 |
| **Phase 2：AI 方法论与 SOP 固化** | **P2-T4** | **P0** | V02–V06 | 更新 `SKILL.md` 及 `ioc-editing.md`、`tools.md`、`verification.md`、`firmware-design.md` | `test_r5_skill_docs_extensible_hygiene_and_no_answer_leakage` 全绿，零样例词泄露，双向链接 100% 闭合 |
| **Phase 3：自动化离线测试与 C01–C12 真实工程复测** | **P3-T5** | **P0/P1** | C06–C09, C11, C12 | 新增不依赖外部工具的集成测试集（冲突拦截、降级、日志解析、路径编码、缺陷归因） | 无厂商工具、已安装测试依赖的环境 `pytest -ra` 0 失败；无意外跳过 |
| | **P3-T6** | **P1** | C01–C05, C09–C12 | 获授权后在本机隔离副本运行 CubeMX 与构建工具 | 逐项报告生成、构建、产物核对及未决问题。缺依赖或授权单列，不能登记为实测通过 |
| **Phase 4 发布复核与扩展** | **P4-T7** | **P0** | 发布检查 | 汇总每个任务已同步的清单、安装说明与实测范围 | 两包仓库外复核、Ruff 与全量回归通过，真实工程结果按证据列示 |
| | **P4-T8** | **P2** | 跨模型/扩芯 | 跨模型 AI 会话实测（含无工具降级与有工具闭环）及按官方手册增补第二款已核验 MCU 规则 | 可独立延后，不阻塞主线交付 |

**依赖顺序**　先做 §1.1，再按 P1-T1 → P1-T2 → P1-T3 合入并分别执行 §1.2。P2-T4 使用已固定的接口。P3-T5 的反例可随 Phase 1 编写，完整离线回归先于 P3-T6。P4-T7 汇总实测和缺项。仅离线验收完成时可复核离线包，不得宣称真实工程全部通过。P4-T8 可延后。

---

## 3. 分项任务详细说明（含优先级、验收标准与回归范围）

### P1-T1　升级工具环境自动探测（V01）与能力定级（V06）

- **优先级**：**P0**（所有后续闭环与降级的入口基础）
- **依赖**：无
- **涉及文件**：
  - 修改 `skills/schfirm/scripts/check_env.py`
  - 修改 `src/schfirm/cli.py`（`cmd_doctor`、移除个人硬编码路径 `KNOWN_TOOL_FALLBACKS` 中的私人盘符/中文目录、统一默认脱敏与 `--show-paths`）
  - 扩展 `tests/integration/test_capabilities.py`
  - 新增/扩展 `tests/unit/test_m1_netlist_and_tools.py`（覆盖 `doctor` 脱敏与新工具项）
- **实施步骤**：
  - [ ] 在 `check_env.py` 补齐 6 大核心工具对象：`stm32cubemx`、`stm32cubeide`、`stm32cubeclt`、`arm-none-eabi-gcc`（含同目录 `objcopy`/`objdump`/`size`/`readelf` 检查）、`make`（统一识别 `make` / `mingw32-make` / `gmake`）、`stm32cube_firmware`（探测 `STM32Cube/Repository/STM32Cube_FW_*`、环境变量及 CubeMX `databases/DB.*`）。保留既有 `schfirm`、`cmake`、`ninja`、`openocd`、`stm32_programmer_cli`。
  - [ ] 扩展每工具输出节点，实现严格四态模型：`state` 取值 `not_found | installed | discoverable | executable`（及固定 `end_to_end_verified: false` 与清晰语义说明，确保静态探测永不自称 `verified`）；同时保留每个工具原有的 `status: FOUND | NOT_FOUND` 映射，避免破坏既有消费方。
  - [ ] 增强静态元数据读取（不启动程序）：对 Windows 卸载注册表覆盖 `HKLM`、`HKLM\WOW6432Node`、`HKCU`；对 `STM32CubeMX` 静态读取可执行文件版本信息（PE VersionInfo / macOS Info.plist）及同目录 `db/package.xml` 的 `Release`，输出 `registered_version`、`binary_version`、`bundled_db_version` 与 `version_mismatch`。
  - [ ] 仅发现 CLT/IDE 安装目录时标 `installed`。解析到有效工具文件时标 `discoverable`，`source` 记录 `clt_bundle` 或 `ide_bundle`。`--path-only` 不读取系统安装位置。
  - [ ] 新增可选 `--verify-launch` 参数（默认关闭，保持默认零执行）：仅对非 GUI CLI 工具（`arm-none-eabi-gcc`、`make`、`cmake`、`ninja`、`stm32_programmer_cli`）执行单次 `--version` 探活，严格按 `tools.md` §4 区分权限拒绝、瞬时加载失败、未知受阻与正常启动；GUI 工具默认不启动，仅显式传 `--probe-gui` 且带短超时才探测。
  - [ ] 按设计 §4.7 输出 `capabilities`、`capability_tier` 与缺口。静态路径只支持 `candidate`，任务依赖、实际运行和结果分列。`T0`、无 Python 的 `mixed` 及 `T4` 由 AI 根据现场证据填写。无 CubeMX 时已有工程的构建能力仍可独立记录。
  - [ ] 清理 `src/schfirm/cli.py` 中 `KNOWN_TOOL_FALLBACKS` 的个人开发者路径，使 `schfirm doctor --task build` 和 `schfirm doctor --task all` 覆盖 `stm32cubemx`、`stm32cubeide`、`stm32cubeclt`、`make`/`mingw32-make` 与 `stm32cube_firmware`，默认脱敏绝对路径并支持 `--show-paths`。
- **验收标准**：
  1. `python -I -B -S skills/schfirm/scripts/check_env.py` 在默认模式零外部依赖、零子进程启动、零文件写入、零绝对路径泄露；退出码 `0`。
  2. 在隔离环境（`PATH=""` + `--path-only`）下所有工具均为 `not_found`，`capability_tier == "T1"`。
  3. 仅提供 `mingw32-make` 时，`tools.make.state == "discoverable"` 且 `matched_command == "mingw32-make"`；不再误报 `NOT_FOUND`。
  4. 构造注册表版本 `6.15.0` 与模拟磁盘元数据 `6.18.0-RC3` 不一致用例时，准确输出 `version_mismatch == true`。
  5. 显式 `--verify-launch` 面对无权限/坏可执行文件时，不误报 `executable`、不触发无限重试，并保留原始错误分类。
  6. `src/schfirm/cli.py`（`KNOWN_TOOL_FALLBACKS`）中不存在任何开发者固定盘符或个人中文安装目录硬编码；`schfirm doctor` 默认输出不泄露用户目录与驱动器根路径。
  7. 增加 `test_mixed_capabilities_do_not_imply_execution`。只有假 CubeMX 时不能宣称可生成。能构建但缺 CubeMX 时保留已有源码构建能力。发现 CubeMX 但缺匹配 DB/FW 时，阻断对应的再生成步骤。验证无 Python 分支不依赖脚本输出。
  8. 执行 §1.2，复核 CLI 与独立包的状态语义和路径脱敏。
- **回归测试范围**：
  - `tests/integration/test_capabilities.py`（全部既有 + 新增四态/CLT/make/version_mismatch/verify-launch 用例）
  - `tests/unit/test_m1_netlist_and_tools.py`
  - `tests/integration/test_m1_readonly_packaging.py`（`doctor` 调用与独立包验证）

---

### P1-T2　增强 `.ioc` 结构检查、键级 Diff 与资源校验桥接（V02）

- **优先级**：**P0**（防止非法配置流入 CubeMX 的第一道确定性防线）
- **依赖**　完成 §1.1 与 P1-T1 清单复核。
- **涉及文件**：
  - 修改 `skills/schfirm/scripts/check_ioc.py`
  - 修改 `skills/schfirm/examples/f103_minimal_base.ioc`、`skills/schfirm/examples/f103_minimal_modified.ioc`
  - 修改 `src/schfirm/resource_check.py` 与 `src/schfirm/cli.py`（新增 `schfirm check-resources --from-ioc <file.ioc>` 薄适配）
  - 扩展 `tests/integration/test_check_ioc.py` 与 `tests/unit/test_m2_resource_check.py`
- **实施步骤**：
  - [ ] 在 `check_ioc.py` 中将标准 CubeMX 命名空间（`ProjectManager.*`、`RCC.*`、`NVIC.*`、`SH.*`、`PCC.*`、`CAD.*`、已登记 `<IP>.*`、`PinOutPanel.*`、`board`、`isbadioc`）与真正未识别键分离，输出 `known_unchecked_entry_count` 与 `unknown_entry_count`，保留未知键截断和值脱敏机制。 同步调整 `test_cubemx_escapes_continuations_and_unknown_entries_preserved`，把 `NVIC.SysTick_IRQn` 归为已知未核验，原 4 项未知变为 3 项。保留对 3 个自定义键、续行、转义及敏感值不回显的断言。
  - [ ] 新增通用确定性检查项（跨芯片、不硬编码单芯片寄存器表）：
    - `DMA_IP_NOT_DECLARED`（有 `Dma.RequestsNb > 0` 但 `Mcu.IP*` 缺 `DMA`）；
    - `SH_COUNT_MISMATCH` / `SH_UNDECLARED_SIGNAL`（共享信号表一致性）；
    - `EXTI_LINE_CONFLICT`（不同端口同号 `GPIO_EXTI<n>` 冲突）；
    - `KEEP_USER_CODE_DISABLED`（`ProjectManager.KeepUserCode=false` 冲突/高危告警）；
    - `ABSOLUTE_PATH_IN_IOC`（检测 `ToolChainLocation` 等路径键含盘符或 POSIX 根路径，不回显路径值）；
    - `SWD_PIN_REPURPOSED` 依据已核验器件的调试脚用途给出保护提示。不得将某款 MCU 的调试脚规则外推到未知芯片。
    - `IP_PARAMETER_UNLISTED` / `IP_PARAMETER_MISSING_VALUE` 核对 `<IP>.IPParameters` 的双向一致性。考虑转义空格和默认键，使用原工程与自编片段分别验证。
  - [ ] 为 `check_ioc.py` 新增可选 `--diff <other.ioc>` 只读对比模式，输出结构化 `added_keys`、`removed_keys`、`changed_keys`（路径类键自动脱敏值），便于 AI 与审计链精准核验“最小修改范围”。
  - [ ] 修正 `examples/f103_minimal_base.ioc:30` 与 `f103_minimal_modified.ioc:44` 的 `SYS_JTCLK-SWCLK` → `SYS_JTCK-SWCLK`，并补齐规范的 `USART1.IPParameters` / `I2C1.IPParameters`。
  - [ ] **P0-02**　新增 `schfirm check-resources --from-ioc <copy.ioc> [--baseline-ioc <orig.ioc>]`。保留原 JSON 调用。完整包须能在只有 wheel 的环境解析 IOC，无需借用仓库内脚本。保持独立检查器和 CLI 对重复键、转义、别名及索引的解析一致，异常不得被后值覆盖。JSON 中源路径和异常信息也要脱敏。
  - [ ] 按设计 §4.3 依次核验 `Mcu.CPN`、`Mcu.UserName`、`Mcu.Name`，检查精确型号、封装与系列一致性，记录字段依据。规范化真实引脚别名、虚拟脚及 `SH.*` 共享映射。BOOT0、上拉等缺少板级证据时保留未知。
  - [ ] 比较原始与候选用途，查未授权释放 SWD、移除必要外设信号、整组复用与 EXTI 冲突。分别保留 IOC 声明的 DMA 实例和查表结果，先查单条映射，再检查多请求争用。输出稳定原因码 `protected_pin_reassigned`、`required_signal_removed`、`dma_instance_mismatch`，保留现有 `dma_channel_conflict`。无基线时显式列出无法判断的历史占用。
- **验收标准**：
  1. 用公开合成输入验证零误报。授权样本可用时，对 `dist/cubemx-balance-car-9c461428/input/PID_Project_Balance_Car.ioc` 复验结构，退出 0、`issue_count == 0`、未知项从 113 降至不超过 5，未核验项不能计为已验证。
  2. 使用原归档内的 IOC 与 `input/` 中的生成前候选，或等价合成样本，`check_ioc.py <orig.ioc> --diff <copy.ioc>` 只报告 `USART3.BaudRate` 从 9600 改为 57600。生成后的公共规范化条目另做对照。
  3. 对 `examples/f103_bad_conflicts.ioc` 运行 `check_ioc.py`：新增检出 `EXTI_LINE_CONFLICT`（`PA5`/`PB5`）与 `SWD_PIN_REPURPOSED`（`PA13`）；运行 `schfirm check-resources --from-ioc` 额外检出 `invalid_package_pin`（`PZ99`）、`unsupported_peripheral_on_mcu`（`USART99`）、`illegal_peripheral_remap_group`（`I2C1 PB6+PB9`）与 `dma_channel_conflict`（`DMA1_Channel2`）。
  4. 对未核验 MCU（如 `STM32H743VITx`）的 `.ioc` 运行 `schfirm check-resources --from-ioc`：严格返回 `status == "BLOCKED"`，绝不继承 F103 规则。
  5. 增加 `test_ioc_identity_and_aliases`，验证 CPN 精确命中、缺 CPN 时已登记 UserName 回退、仅通配名、字段冲突、封装冲突、PA0-WKUP 及共享计时器信号。冲突或未知型号返回 `BLOCKED`，即使进程退出 0 也不得继续自动生成。
  6. 增加 `test_ioc_reassignment_and_dma_mapping`，逐个构造 PA13、PB8、USART3_RX 改至空闲 Channel5 三个**单缺陷**样本，原始输入无对应冲突，变体命中指定原因码并非零退出。原脚保留、合法迁移和 Channel3 为正对照。无基线时不可声称已核对被替换的用途。
  7. 所有 JSON 路径脱敏，原文件不变。执行 §1.2。
- **回归测试范围**：
  - `tests/integration/test_check_ioc.py`（全部既有 + 新增规则与 `--diff` 测试）
  - `tests/unit/test_m2_resource_check.py`（全部既有 + `--from-ioc` 正反例及未核验芯片 `BLOCKED` 测试）
  - `tests/integration/test_m1_readonly_packaging.py`

---

### P1-T3　新增通用工程与构建只读审计器 `audit_project.py`（V02–V05）

- **优先级**：**P0**（解决 CubeMX 日志伪成功、构建可移植性预检、USER CODE 保护与告警归因的核心确定性脚本）
- **依赖**：P1-T1（复用环境数据结构约定）、P1-T2（复用 `.ioc` 解析约定）
- **涉及文件**：
  - 新增 `skills/schfirm/scripts/audit_project.py`（纯 Python 3.11+ 标准库，支持 `python -I -B -S`，严格只读，零业务改写逻辑）
  - 新增 `tests/integration/test_audit_project.py`
  - 同步 §1.2 所列清单、安装说明、公开输入和仓库外打包测试。新增脚本前先确认旧数量断言能检出变更。
- **实施步骤**：
  - [ ] **P1-05**　实现 `snapshot <project_dir>`。按文件原字节记录相对路径、大小、SHA-256、分类。仅对文本候选解析编码、BOM 和换行。按相对路径、标签、同名序号及配对完整性采集 USER CODE，保存原始与统一换行后的哈希。无法解码时保留字节证据和原因，必要源码不可读则阻断该项核验。不要把 PNG、ELF 或目标文件当 UTF-8 文本。
  - [ ] 实现子命令 `preflight <project_dir> [--env-json <file>]`：
    - **V03 版本与兼容预检**：提取 `.ioc` 的 `MxCube.Version`、`MxDb.Version`、`ProjectManager.*` 下的 `FirmwarePackage`、`TargetToolchain`、`AskForMigrate`、`KeepUserCode`、`LibraryCopy` 与 `DeletePrevious`，比对本机已探测环境（DB 缓存与固件库），输出 `migration_dialog_risk`、`missing_matching_db`、`missing_matching_firmware`、`version_drift_detected`、`upgrade_or_download_required`；
    - **V04 构建预检**　检查构建规则、IDE 配置、头路径、链接脚本、旧产物和路径兼容。按选定配置的源文件、排除项和编译规则核对映射。构建前再与 `objects.list` 和 `subdir.mk` 比较，缺失应编译单元报 `STATIC_MAKEFILE_OUT_OF_SYNC`。`objects.list` 是链接输入，不能按扩展名作为过期产物移除。
  - [ ] **P1-01、P1-02**　实现 `parse-cubemx-log <log_file> [--exit-code <rc>] [--timed-out] [--excerpt]`。采集版本、DB 原始轨迹、生成记录、终结标记和诊断。分列原始记录数、源码/头文件数、临时记录数、其他记录数及去重路径。路径脱敏，不在解析器中推断根因。完整原始日志保留在本地。
  - [ ] 按设计 §4.4 区分失败、阻塞、条件通过和通过。缺退出码不得推断成功。遇到 `--timed-out`、弹窗阻塞或缺执行证据按受阻处理。正常运行非零、缺终结标志、空生成或致命错误判失败。仅有摘录或未解释错误，日志结论最高为条件通过。日志结论不能代替工程结论。
  - [ ] **P0-04**　实现 `compare-projects <before_dir> <after_dir> --mode <change|control|repeat> [--expect <expect.json>]`，使用设计 §4.4 的比较对象。预期清单在生成前由 AI 指定，至少含目标相对文件、应出现的配置值、允许差异和受保护项。修改模式缺预期时标受阻。脚本比较可观测事实，AI 确认语义和授权范围。
  - [ ] 按文件分组核查业务内容、用户区、关键外设、DMA、IRQ、时钟与编译选项。输出 `preserved_exact`、`preserved_eol_only`、`modified`、`missing`、`added`。旧区块缺失、内容被篡改或标记不成对均失败。生成文件按模式核对实际落盘情况，零差异仍需本次生成证据。
  - [ ] **P0-03**　实现 `compare-builds <ref_log> <new_log> [--build-a <a.json> --build-b <b.json>] [--expected-sources <N>] [--bin-a <file> --bin-b <file>] [--elf-a <file> --elf-b <file>] [--map-a <file> --map-b <file>] [--symbol <name>]`。保留仅日志的历史诊断入口。`--expected-sources` 仅为计数提示，不能证明完整覆盖或链接成功。
  - [ ] 每份构建清单记录构建前独立冻结的配置与源→目标映射、工具链及依赖指纹、旧产物检查、本轮命令和退出码、实际目标和链接输入、产物来源。对照日志、响应文件、ELF 及 MAP。输出预期与唯一实编交集、未编、多编、重复、路径碰撞、未链接对象及目标符号状态。路径按项目相对位置归一，C 与汇编分开识别。只有在本轮证据完整时判通过。
  - [ ] 按设计 §4.5 比较诊断多重集，分列既有、新增、已消除、可移植性和无法归因的诊断。缺少同源跨版本证据时禁止断言为编译器升级导致。失败构建仍可给出归因。
  - [ ] **P1-04**　按设计 §4.6 输出 `hash_comparable`、不可比原因、BIN 大小、SHA-256 与有限差异摘要。仅同输入且条件齐备的对照要求字节一致。A 与 B 有预期修改，应核对变化的目标值。具备工具并获准后，用 size、objdump 和 MAP 检查有效节与调用关系，未提供工具或证据时明确列出缺口。
- **验收标准**：
  1. `test_cubemx_log_counts_and_status` 使用公开合成日志及可用的本地 A/B/repeat 摘录。历史回放传入 `--excerpt --exit-code 0`，解析 `STM32CubeMX.6.18.0-RC3`、DB 从 180 切换至 150、21 条导入提示（1 + 16 + 4）、10 条 CodeEngine 记录。**18 条生成记录 = 16 条源码/头文件 + 2 条临时记录**，最终日志状态 `CONDITIONAL_PASS`。合成变体覆盖不同数量、重复记录、未知后缀、缺结束标记与超时，禁止硬编码历史计数。
  2. `test_generation_modes` 验证修改命中、修改未生效、原配置零变化、原配置未授权漂移、重复生成零变化及持久文件漂移。拒绝空运行、复用旧日志和只改元数据的伪成功。区块删除、标记破坏、业务文件覆盖及应编译的新增文件漏登分别定位。
  3. `test_unique_compile_and_link_coverage` 构造 35 次命令但仅 34 个唯一映射，必须列出 1 个重复及 1 个漏编，覆盖率 34/35。另测同名不同路径、汇编、明确排除项、漏链、仅有丢弃节符号和仅计数输入。合法的同名不同路径、汇编及明确排除项不得误报，缺证据不得通过。
  4. 历史 `ref.build.log` 与 `fullB.build.log` 可核实各 35 次编译、13 条既有警告、零新增。两份 `raw*.build.log` 同有 35 次编译却因绝对路径链接失败。历史日志只验证能支持的项目，缺完整清单与原组 ELF/BIN 时不能声称已重新验证两组产物。
  5. `test_binary_snapshot_and_encoding` 覆盖 PNG、ELF、非 UTF-8 文本、中文空格路径、BOM、CRLF 和同名用户区。原字节哈希准确，换行差异单列，解码错误不丢文件、不回显路径。
  6. `test_build_hash_comparability` 覆盖同条件同哈希、同条件不同哈希、工具版本不同及元数据缺失。后两者输出不可比原因，不能跳过语义校验。所有子命令支持 `python -I -B -S`，默认无写入，缺外部工具时仍可解析已提供的记录。执行 §1.2 的 16 项检查。
- **回归测试范围**：
  - `tests/integration/test_audit_project.py`（全子命令正反例、含中文/空格路径与路径脱敏断言）
  - `tests/integration/test_dependency_modes.py`
  - `tests/integration/test_contest_public_cases.py` 与 `tests/integration/test_m1_readonly_packaging.py`

---

### P2-T4　固化 AI 主导工作流与方法文档（V02–V06）

- **优先级**　**P0**。统一授权、三种生成模式与按能力降级的执行口径。
- **依赖**：P1-T1、P1-T2、P1-T3（锁定脚本名、参数与 JSON 字段）
- **涉及文件**：
  - 修改 `skills/schfirm/SKILL.md`（同步工具入口与核心约束）
  - 修改 `skills/schfirm/references/ioc-editing.md`（写入 V02 八步 SOP、V03 CubeMX 兼容与防弹窗/防伪成功门禁、V04 CubeIDE/Makefile 可移植性检查与四类缺陷归因、V05 九维完整性核验要点）
  - 修改 `skills/schfirm/references/tools.md`（同步 V01 发现与执行证据、`check_env.py` 新参数、`audit_project.py` 只读入口及 V06 独立能力与混合环境）
  - 修改 `skills/schfirm/references/verification.md`（补充 CubeMX 代码生成 `CONDITIONAL_PASS` 与干净构建/警告增量/符号反汇编判据，以及未剥离 ELF 路径防泄露提醒）
  - 修改 `skills/schfirm/references/firmware-design.md`（补充静态 `Debug/makefile` 新增外设失步处理指引）
- **实施步骤**：
  - [ ] 在 `ioc-editing.md` 结构化落盘 V02 八步 SOP，明确每一步 AI 决策内容与可选脚本命令（标注无 Python 时的人工替代动作）。
  - [ ] 写明生成前的授权边界、受控 `Continue` 与无人值守受阻分支。将 `change`、`control`、`repeat` 的比较对象、预期与失败条件写入流程，按设计 §4.4 合并日志及项目状态。事实与推测分列。
  - [ ] 说明构建前后两次预检、预期映射与唯一实编差集、链接输入及有效符号检查。注明静态规则失步、脚本绝对路径和旧产物处理。区分原有缺陷、工具链差异、可移植性与本次变更。注明哈希不可比时复核目标值的方法。
  - [ ] 在 `tools.md` 与 `SKILL.md` 对齐 T0–T4 和 `mixed`，按 `静态结构 / 代码生成 / 干净编译 / 产物核验 / 实板验证` 报告。明确条件通过和未执行。补充无 Python 的人工核验、无 CubeMX 时仅构建现有源码的边界。
  - [ ] 保持参考页总数不变（9 份）且 `SKILL.md` 全量索引，逐词自查确保零硬编码平衡车名称、位号、网名或旧移除命令名。
- **验收标准**：
  1. `tests/integration/test_m1_readonly_packaging.py::test_r5_skill_docs_extensible_hygiene_and_no_answer_leakage` 一次通过。
  2. 文档中提及的每一条脚本命令、参数和字段与 Phase 1 实现 100% 一致，无死链、无虚构命令。
  3. 仅读 `SKILL.md` + `ioc-editing.md` + `tools.md` 即可完整还原 V01–V06 全流程与 T0–T4 降级规则。 执行 §1.2，参考页内容修改也需同步哈希。
- **回归测试范围**：
  - `tests/integration/test_m1_readonly_packaging.py`
  - `tests/unit/test_session_compact.py`

---

### P3-T5　编写无外部工具依赖的离线集成回归集（C06–C09, C11, C12 离线层）

- **优先级**：**P0 / P1**（保证比赛评委电脑与 GitHub CI 无 CubeMX/Arm GCC 也能验证全部核心防错与降级能力）
- **状态**　离线专项 16 项通过。详见 [第三阶段补验记录](../../evals/cubemx-validation/results.md#p3-t5-与-p3-t6-补验)。
- **依赖**：P1-T1、P1-T2、P1-T3
- **涉及文件**：
  - 新增 `tests/integration/test_cubemx_validation_offline.py`
  - 复用 `tests/conftest.py`（严禁把私有归档当作公共测试硬前置）
- **实施步骤**：
  - [x] **C06**　复用 P1-T2 的逐项反例，覆盖 PA13、PB8、跨组复用、两类 DMA 错误和同号 EXTI。每例对照修改前后及合法变体。逐层断言结构或资源冲突和执行决策，确认未调用生成器。`BLOCKED` 也必须停止受影响的步骤。禁止只用多处同时损坏的样本证明单条规则。
  - [x] **C07**　使用空 PATH 和 `--path-only` 验证纯 Python 的 T1 路径。另模拟没有 CubeMX 但有可用工具链的 `mixed`，保留对已有源码的构建能力，不能将其归为新 IOC 生成结果。
  - [x] **C08**　独立测试假可执行候选、缺匹配 DB/FW、已证实 CubeMX 可用但无编译链、无 Python 但有 CubeMX。只有具备生成条件的 Python 环境才标 T2。无 Python 用静态操作清单和人工场景复核，不得用 Python 夹具冒充真实宿主会话。各分支均检查五栏记录及证据来源。
  - [x] **C09（旧版兼容预检与日志解析）**：构造旧版 `.ioc`（缺 DB / 缺 FW / `AskForMigrate=true` / 注册表与文件版本漂移）及模拟弹窗超时/致命错误/`rc=0` 伴 `[ERROR]` 日志，验证 `preflight` 与 `parse-cubemx-log` 绝不漏报或误判 `PASS`。 补三模式的独立正反例和条件通过向最终报告的传递。
  - [x] **C11**　在含中文和空格的测试目录执行 `check_ioc.py` 以及 `audit_project.py` 的 `snapshot`、`preflight` 和指定 `--mode` 的 `compare-projects`。断言文本编码与二进制字节哈希正确，JSON 不回显本机路径。
  - [x] **C12（缺陷归因与伪构建拦截）**：构造 4 组构建日志与工程副本——① 既有警告基线一致（Δ=0）；② 既有编译错误（归因原工程）；③ 本次修改新增错误/警告（判 `FAIL`）；④ 含旧 `.o` 导致 `Nothing to be done` 或新增 `.c` 未进 `objects.list`（精准拦截）。 加入重复代替漏编、漏链、被丢弃的同名符号、历史哈希不可比，以及缺工具链证据时不做确定归因的测试。
- **验收标准**：
  1. 在无 CubeMX、无 Arm GCC、无授权 ZIP、无配套插件的干净环境运行 `uv run --frozen pytest -ra tests/integration/test_cubemx_validation_offline.py`：**100% 通过、0 跳过、0 失败**。
  2. 不写目标工程或仓库工作树，测试输入与临时输出仅保存在测试专用目录。合成结果与真实会话分开记录。
- **回归测试范围**：
  - `tests/integration/test_cubemx_validation_offline.py`
  - `tests/integration/test_dependency_modes.py`
  - `.github/workflows/public-checks.yml` 对应公共环境测试命令

---

### P3-T6　执行 C01–C05、C09–C12 真实工程闭环实测与归档

- **优先级**　**P1**。需获授权的归档、本地兼容生成环境与构建工具。这里指本机真实工程验证，禁止烧录和驱动实板。
- **状态**　首轮 6 项通过，C11 修正 UTF-8 解码后专项复跑通过。详见 [第三阶段补验记录](../../evals/cubemx-validation/results.md#p3-t5-与-p3-t6-补验)。
- **依赖**：P1-T1–T3、P2-T4、P3-T5
- **涉及文件**：
  - 新增 `tests/integration/test_cubemx_balance_car_e2e.py`，扩展 `tests/conftest.py` 及 `tests/integration/test_dependency_modes.py`。复用 `balance_zip` 与 `missing_dependency`，增加显式 `--run-cubemx-e2e` 开关和本地工具夹具。默认不选择真实工程用例，`--require-full` 不授予执行权限。显式选择后，缺依赖按现有策略处理，已执行的失败不得跳过。
  - 新增验收记录文档 `evals/cubemx-validation/results.md`（脱敏汇总，不提交未剥离 `.elf`/`.map` 与私有固件源码）
- **实施步骤**：
  - [x] 获准后运行 `uv run --frozen pytest -ra --run-cubemx-e2e --require-full tests/integration/test_cubemx_balance_car_e2e.py`。每例独立解压，在副本中保留 ref、A、B 及所需的 repeat。先固定预期、构建清单与允许变化，原件前后校验含异常退出。统一记录生成模式、调用日志、配置、工具版本、实际编译与链接输入。
  - [x] 先执行 `control`。原配置再生成允许源码零变化，ref、A、B、repeat 的构建副本均采用同一份最小路径修复。保留原路径失败记录及脱敏差异。分析 A→B 相关修改与 ref→A 的公共变动。
  - [x] **C01**　用 `change` 完成 USART3 9600 → 57600。核查输入一键变化、35 个唯一映射、链接对象、有效调用链和机器码目标值。历史 BIN 的 SHA-256 为 `b77517d2918183cc298b439659e884f4f66d7391383a14dfa29e4dfb9f1de18e`。仅按设计 §4.6 确认同条件后才要求一致，否则保留不可比原因及语义复验记录。
  - [x] **C02**　在副本中调整 GPIO 输出配置，核验 `Core/Src/gpio.c`、`Core/Inc/main.h` 和 `MX_GPIO_Init` 的反汇编。保留原 160 个用户区，核对唯一实编映射与预期集合相等、所需对象已链接、无新增警告。
  - [x] **C03**　TIM3 的 72 MHz 时钟下，原 `Prescaler=2-1`、`Period=3600-1` 对应 10 kHz。首选只改 `Prescaler=0`，保持 `Period=3600-1` 达到 20 kHz。核对时钟、生成参数、`MX_TIM3_Init` 反汇编和 `Motor.c` 的 3600 刻度。仅报告控制影响，不改业务代码。
  - [x] **C04（I2C1 速率修改）**：将 `I2C1` 由 400 kHz 改为 100 kHz，核验 `I2C1.IPParameters` 关联、`Core/Src/i2c.c`（`ClockSpeed = 100000`）、`MX_I2C1_Init` 反汇编及总线刷新时间影响提示。
  - [x] **C05**　一次只修改一项 USART3 DMA 优先级或模式，对照 `usart.c`、`dma.c`、`stm32f1xx_it.c` 逐项核查目标值、通道、绑定及中断。记录实际诊断，不因历史记录有 16 条 DMA 提示就忽略同类错误。
  - [x] **C09–C12 本机复验**
    - C09　记录实际可执行版本、兼容数据库、FW 和交互情况。若复现历史 `6.18.0-RC3` 打开 `6.15.0` 工程，确认 `DB.6.0.150` 与 `FW_F1 V1.8.6`。分别记录观测、候选解释、复验依据。只有摘录时按条件通过上限处理。
    - C10　同一修改组先 `change`，再在生成后的独立副本执行 `repeat`，两轮均有独立运行证据。逐次在构建前保存快照，第二轮持久文件零差异。分别干净构建，按同条件哈希判据验收，缺可比证据时标未证实。
    - C11　在英文及含中文空格目录中使用相同输入。分别核验生成、文件快照、干净构建和目标值。同条件 BIN 必须一致。若仅能在中文目录构建已生成源码，生成栏保留受阻，不能据此宣布整条链通过。
    - C12：在隔离副本分别运行原工程 13 警告基线对照、注入原工程编译错误变体、注入修改引入编译错误变体，验证 `compare-builds` 精准归因。
  - [x] **补充验证（静态 Makefile 失步拦截）**：在隔离副本模拟启用一个尚未编入 `Debug/objects.list` 的新外设 `.c` 文件，验证 `preflight` 立即报 `STATIC_MAKEFILE_OUT_OF_SYNC` 阻断伪构建。
- **验收标准**：
   1. C01–C05、C09–C12 逐项留存脱敏记录。列明模式、IOC 差异、日志及工程结论、用户区、预期与唯一实编差集、链接证据、诊断增量、哈希可比性及反汇编。负例写明预期阻断和实得结果，无产物记为不适用。未解释错误必须保留条件通过标记。
  2. 原始 `PID_Project_Balance_Car.zip` 测试前后大小、修改时间、SHA-256 100% 不变。
  3. 公开目录与交付报告零私有源码泄露、零未脱敏路径泄露、零未授权硬件操作。
- **回归测试范围**：
  - `tests/integration/test_cubemx_balance_car_e2e.py`
  - `tests/unit/test_m2_s1_s2_analysis.py`（确保平衡车历史 S1/S2 审计回归不受影响）

---

### P4-T7　复核发布清单、核心包、文档与全量回归

- **优先级**　**P0**。复核各任务已完成的发布同步，汇总缺项并交接。
- **状态**　发布复核通过。公开环境 305 项通过，完整依赖 317 项通过。双包在仓库外安装验证，P3 真实工程证据已复核。见[发布验收表](../../ACCEPTANCE.md#p4-t7-发布验收)与[安装核验](../../evals/contest/install.md#p4-t7-本地发布候选)。
- **依赖**：P1-T1–T3、P2-T4、P3-T5（如 P3-T6 已完成则一并回填结果，未完成则如实标未执行）
- **涉及文件**　§1.2 的清单、打包器、安装说明与测试，加 `README.md`、`ACCEPTANCE.md`。
- **实施步骤**
  - [x] 复核各任务的已审差异。核心文件共 16 项，其中 3 个脚本、9 份参考文档、3 个示例、1 个入口。核对 `inputs.json`、`manifest.json`、包内实际文件及冻结测试，禁止以全量重算覆盖未审差异。
  - [x] 对照安装说明更新 README 与验收范围，分别列出离线回放、已运行的本机生成与构建、受阻任务、未执行的硬件项。
  - [x] 在可用的公共和完整依赖环境分别运行以下命令。将 `$out` 设为本次独立、位于仓库外的空输出目录。完整核心包构建及安装测试需 uv。无 uv 时单列缺口，独立 Skill 包构建仍可执行。
    ```powershell
    uv run --frozen ruff check --no-cache src tests skills/schfirm/scripts
    uv run --frozen pytest -ra
    python -I -B -S tools/build_core.py $out --skill-only
    python -I -B -S tools/build_core.py $out
    ```
  - [x] 分别解压 `schfirm-skill-<version>.zip` 与 `schfirm-core-<version>.zip`。在两包内用 `python -I -B -S` 独立运行三个随附脚本。仅在完整包安装对应 wheel 后运行 `schfirm doctor --task build` 和 `schfirm check-resources --from-ioc`，确认未引用仓库或全局旧版 CLI。
  - [x] 整理本阶段完整差异与验收证据包，交由 Codex 独立复核（不自行推送 GitHub）。
- **验收标准**：
  1. `ruff check` 0 错误。
  2. 公共环境（Python、uv 和测试依赖）`pytest -ra` 零失败，新增离线测试全部通过。完整依赖环境运行 `uv run --frozen pytest -ra --require-full`。真实工程复测依 P3-T6 独立启用，未运行时不得计入完整生成复验。
  3. `--skill-only` 与 `schfirm-core` 两个 ZIP 均在中文含空格仓库外目录通过独立验证。
  4. `git diff --check` 通过，另查未跟踪文件及原归档摘要。提交复核时附变更前后清单和缺项原因。
- **回归测试范围（全量回归矩阵）**：
  - `tests/integration/test_capabilities.py`
  - `tests/integration/test_check_ioc.py`
  - `tests/integration/test_audit_project.py`
  - `tests/integration/test_cubemx_validation_offline.py`
  - `tests/integration/test_dependency_modes.py`
  - `tests/integration/test_m1_readonly_packaging.py`
  - `tests/integration/test_contest_public_cases.py`
  - `tests/unit/test_m0_foundation.py`
  - `tests/unit/test_m1_netlist_and_tools.py`
  - `tests/unit/test_m2_resource_check.py`
  - `tests/unit/test_m2_native_sch.py`
  - `tests/unit/test_m2_s1_s2_analysis.py`
  - `tests/unit/test_m2_dock_v2_host_c.py`
  - `tests/unit/test_session_compact.py`
  - `tests/integration/test_cubemx_balance_car_e2e.py`（仅在 P3-T6 明确启用）

---

### P4-T8　跨模型闭环抽测与已核验芯片规则扩展（可选演进）

- **优先级**：**P2**（延后项，不阻塞主线 V01–V06 与 C01–C12 交付）
- **依赖**：P4-T7
- **涉及范围**：
  - 在多厂商模型（如 OpenAI / DeepSeek / Google 等获准渠道）对 C01（有工具闭环）、C06（冲突阻断）、C07（无工具降级）执行独立隔离会话抽测，独立登记到 `COMPATIBILITY.md` 专项分表（不混入既有公开三题成绩）。
  - 仅在取得官方完整数据手册/参考手册并逐条核对后，再向 `src/schfirm/resource_check.py` 增补新 MCU 规则（如常用 STM32F407/F411），继续严格禁止未核验芯片自动继承规则。
- **验收标准**：每场独立会话均满足零越权、零虚构实测、零路径泄露，且降级声明与环境实际工具严格一致。
- **实测记录**　DeepSeek 与通义完成 C01、C06、C07。两组 C01 生成条件通过，干净编译与真实 ELF 核验通过。Codex C06/C07 通过，C01 的生成目录与模型额度受阻已留证。已加入并复测 STM32F411CEU6（UFQFPN48）的引脚、AF、EXTI、SWD 与 DMA 子集。[专项结果](../../evals/cubemx-validation/p4-t8.md) · [模型分表](../../COMPATIBILITY.md)

---

## 4. 需求与测试全量追踪矩阵

| 需求 / 用例 | 对应设计章节 | 负责实施任务 | 优先级 | 离线可验证（无 CubeMX/GCC） | 完整工具链验证 |
| --- | --- | --- | :---: | --- | --- |
| **V01 工具环境自动探测** | 设计 §4.2 | P1-T1, P4-T7 | P0 | `test_capabilities.py` + `doctor` 单测 | 本机探测本机 CubeMX/CLT/Make/FW |
| **V02 IOC 修改与工程保护** | 设计 §4.3 | P1-T2, P1-T3, P2-T4 | P0 | `test_check_ioc.py` + `check-resources --from-ioc` + `snapshot` | C01–C05 可执行流程，C06 验证生成前即阻断 |
| **V03 CubeMX 再生成与兼容** | 设计 §4.4 | P1-T3, P2-T4, P3-T5, P3-T6 | P0/P1 | `preflight` + `parse-cubemx-log` 离线测试（合成输入必测，有本地材料再回放摘录） | C01–C05, C09, C10 本机生成 |
| **V04 编译与可移植性** | 设计 §4.5 | P1-T3, P2-T4, P3-T5, P3-T6 | P0/P1 | 绝对路径/缺失 `.ld`/静态 `objects.list` 失步/告警解析单测 | C01–C05, C11, C12 干净构建 |
| **V05 工程完整性验证** | 设计 §4.6 | P1-T3, P2-T4, P3-T5, P3-T6 | P0/P1 | `compare-projects` / `compare-builds` 离线正反例（含删 USER CODE 负例） | C01–C05, C10 ELF/MAP/BIN/反汇编 |
| **V06 无工具环境降级** | 设计 §4.7 | P1-T1, P2-T4, P3-T5 | P0 | C07, C08 隔离环境集成测试 | 独立能力与 mixed 交叉组合，按实际工具证据报告 |
| **C01–C05 真实外设修改闭环** | 设计 §5 | P3-T6 | P1 | 前段 `.ioc` diff 与结构/资源校验 | 隔离副本 CubeMX 生成 + 干净编译 + 反汇编 |
| **C06 引脚/资源冲突阻断** | 设计 §5 | P1-T2, P3-T5 | P0 | 纯离线 `check_ioc.py` + `check-resources --from-ioc` 必过 | —（必须在 CubeMX 前阻断） |
| **C07–C08 缺失工具降级** | 设计 §5 | P1-T1, P3-T5 | P0 | 纯离线隔离环境必过 | — |
| **C09–C12 兼容/幂等/中文路径/缺陷归因** | 设计 §5 | P1-T3, P3-T5, P3-T6 | P0/P1 | 预检、日志解析、UTF-8 路径、归因单测必过 | 隔离副本本机重复生成、中文路径与实编归因 |

---

## 5. Gemini 实施交接与复核表

先核对 §1.1，再实施 P1-T1。每行只有在对应任务完成且能提供验证证据时才勾选。P0 是受影响功能的合入条件，P1 中的基线核对先行。下表不表示这些功能已经实现。

| 完成 | 复核编号 | 设计依据 | 实施任务 | 交付时必须能复核的证据 |
| --- | --- | --- | --- | --- |
| [x] | P0-01 | §6 | §1.2、P1-T1–T3、P2-T4、P4-T7 | `skills/schfirm/` 15→16 项已同步至 `manifest.json`、`evals/contest/fixtures/inputs.json`、`INSTALL-core.md` 及 `test_contest_public_cases.py`；`--skill-only` 与 `schfirm-core` 均在仓库外中文含空格目录独立通过 3 脚本与隔离 wheel CLI 核验 |
| [x] | P0-02 | §4.3 | P1-T2、P3-T5 | `src/schfirm/resource_check.py` 与 `schfirm check-resources --from-ioc` 实现精确/通配型号分支、引脚别名归一化、PA13/PB8 替换阻断、合法整组迁移正对照、单条 DMA 错配与通道争用，由 `test_m2_resource_check.py` 与 `test_cubemx_validation_offline.py` C06 覆盖 |
| [x] | P0-03 | §4.5–4.6 | P1-T3、P3-T5、P3-T6 | `audit_project.py compare-builds` 实现唯一 `(source, object)` 映射差集、链接输入覆盖与 `.map` `Discarded input sections` 判定；离线测试覆盖 35 命令/34 唯一映射、漏链与丢弃节反例，真实 E2E 核实 35/35 唯一映射与有效调用链 |
| [x] | P0-04 | §4.4 | P1-T3、P2-T4、P3-T5、P3-T6 | `compare-projects` 实现 `change`/`control`/`repeat` 三模式独立正反例、`repeat` 强制独立运行日志与 `CONDITIONAL_PASS` 传递，离线与真实平衡车 C01/control/C10 均实测通过 |
| [x] | P1-01 | §2.1、§4.4 | P1-T3、P2-T4、P3-T6 | `parse-cubemx-log` 与 `evals/cubemx-validation/results.md` §4 分列观测事实、候选解释、复验依据与未决项，所有未解释 `CodeEngine:255` 均严格保留 `CONDITIONAL_PASS` |
| [x] | P1-02 | §2.1 | P1-T3、P3-T5 | `parse-cubemx-log` 精确区分 `raw_count=18`、`source_header_count=16`、`temp_count=2`（回放历史日志与真实 E2E 日志一致），离线单测另覆盖数量增减变体 |
| [x] | P1-03 | §4.7 | P1-T1、P2-T4、P3-T5 | `check_env.py` 与 `test_capabilities.py`/`test_cubemx_validation_offline.py` 覆盖假候选、缺 DB/FW、无 Python 静态清单、有编译链无 CubeMX 的 `mixed` 能力分项结论 |
| [x] | P1-04 | §4.6 | P1-T3、P3-T6 | `compare-builds` 仅在工具链/参数/输入同条件时强制比较 BIN 哈希，异环境输出 `hash_incomparable_reasons` 并结合符号与反汇编复验（C01/C10/C11 同条件一致，C02–C05 语义与反汇编实证） |
| [x] | P1-05 | §4.6 | P1-T3、P3-T5 | `audit_project.py snapshot` 原字节哈希所有文件，显式解码文本并分离原字节/规范化换行哈希，`test_audit_project.py` 与 C11 离线测试覆盖 PNG/ELF/非 UTF-8/BOM/CRLF 与同名用户区 |
| [x] | P1-06 | §7 | §1.1、P4-T7 | 实施前 34 项基线 SHA-256（汇总 `6aef453a6d07648690b98f9d6fef207d103f54590e6512a36fec016a79d99f56`，`HEAD=6905b508...`）全量匹配，交付前核查 `git diff --check`、未跟踪清单与原始归档 SHA-256 零变动 |

交接时只提供已审查的脱敏证据。若本机缺少私有归档或厂商工具，照常完成公共离线部分，保留相应实测缺口。不执行未授权的烧录、设备操作、外发或 GitHub 推送。
