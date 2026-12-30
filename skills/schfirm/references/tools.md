# 本机工具与嵌入式 Skill 复用指南

本页说明如何发现本机已安装的嵌入式 Skill 与原生命令行工具、判断读写副作用、以及在工具缺失或权限受限时干净回退。完整清单见仓库根目录 `manifest.json`。

## 1. 协作三步法

1. **按证据需求识别现场（不盲目遍历全清单）**
   - 仅当用户要求工具诊断或当前动作依赖尚未核实的工具时，用 `schfirm doctor --task <schematic|build|debug|all>` 检查相关项。只解读已有记录时直接核对原文，缺同轮明细不能靠发现本机工具补齐。
   - **按缺口使用配套 Skill**。先说清哪条判断缺证据，选能补齐它的最小只读入口。短问优先看对应端点或已有日志。确需多工程扫描、构建大小分析或专项参考时才调用分类盘点或限定目录发现。缺配套时用等价原生命令。结论已有足够证据时结束。
   - 不在首次运行时扫描无关个人目录；存在多个工程、目标或探针时先用已有证据消歧，必要时再向用户确认。
2. **按权限选择单个动作并记录实际入口**
   - 优先复用已匹配的本机 Skill 的**单个对应入口**；缺该 Skill 时改用等价原生命令，无需重复造轮子。
   - 若某 Skill 入口会写入 `.embeddedskills/state.json`、落盘日志或触碰硬件，且当前任务为只读，**禁止调用该入口**，改走下表中的只读入口或原生命令。
   - 严禁加载外部 Skill 的 `hooks/`、自动提交策略或多代理编排提示词，以免静默扩大权限。
   - **配套使用情况**。区分无配套、可见但未使用、已读取参考文档、实际执行入口四种情形。记录所用入口补齐的证据和返回结果。纯核心环境交代原生回退路径。
3. **工具四态分离、检查范围核对与确切事实传递**
   - 严格区分四个独立状态，**禁止跳步等价**：
     1. **可发现**：`schfirm tools` / `doctor` 在本机检测到对应 Skill 清单或可执行文件（不代表已运行）；
     2. **执行过**：实际发起了该次命令/脚本调用并取得原始退出码与输出（不代表成功）；
     3. **执行成功**：进程正常启动并按预期完成（不自动代表诊断零告警或查询有命中）；
     4. **结论受支持**：结合原始退出码、完整 `stderr`/`stdout`、解析器状态字段（`status` / `resolved` / `ambiguous` / `coverage_gaps` / `connection_status`）以及**检查范围（Scope）**确认证据真正支撑当前结论。
   - **批量检查先探活、批中保留已检与范围（Scope）强制核对**：对多文件静态检查、语法检查或目录扫描，进入任何批量循环前必须先对同一可执行文件做**单次探活**并核验子进程真实启动；同时先列出**预期文件集合**（对照源码目录与构建规则/工程文件），再按取得**有效检查结果的唯一目标文件**计算**实检集合**（包括正常启动后的无告警结果及有效源码告警/错误；版本探活、未成功启动与同一文件的重复检查均不增加实检文件数），最后显式计算并报告**未检差集（`预期集合 - 实检集合`）与覆盖比例（`实检数 / 预期总数`）**。**只要差集非空（无论漏检的是无告警文件还是含告警文件），严禁宣称“全部文件已检”或“全覆盖无告警”**；若在批处理中途因权限拒绝或启动故障停止，**必须完整保留此前已检文件集合及已获告警、错误与位置**，仅将未完成检查的剩余目标计入差集（只有探活阶段即受阻且未检任何目标时，实检为 `0 / N`、有效诊断数为 `0`、全部目标在差集中）。
   - 保留执行动作、目标对象、检查范围、原始退出码/状态、首个诊断信息、确切构建产物路径与日志位置；构建到烧录必须传递本次构建目标对应的确切 ELF/HEX/BIN 路径，不按修改时间猜测；烧录裸 `.bin` 前必须核实加载地址。

## 2. 本机 18 项配套 Skill 的只读与副作用边界

> 打包原则：`easyeda-agent` 与 `embedded-review`（本地含 MIT 许可证）在 M5 逐文件复核后列为随包候选；其余 16 项本机未见独立许可证文件，仅作本机复用，不随核心包再分发。

| 能力分类 | Skill ID | 允许在只读任务调用的入口（零写入） | 有写入 / 设备 / 网络副作用的入口（须核对授权） | 原生替代路径 |
| --- | --- | --- | --- | --- |
| 方法论 | `embedded-dev` | `refs/*`、`modes/*`、`tools/include-graph.py` | `hooks/*`（**禁止加载**）、`tools/export_gains_to_c.py` | 直接按 `skills/schfirm/references/` 执行 |
| 方法论 | `embedded-development` | `references/*` | 无（纯文档） | 直接阅读项目 `.ioc`、SDK 头文件与手册 |
| 代码审查 | `embedded-code-review` | `references/*` | 无（纯检查清单） | 本地 `git diff` + 编译器 `-Wall -Wextra` |
| 代码审查 | `embedded-review` | `references/*`、`scripts/prepare-diff.sh` | 外部模型交叉审查（**外发源码须单独授权**） | 本地 `git diff` + 静态检查 |
| 编排发现 | `workflow` | `scripts/workflow_plan.py --workspace <dir> --json` | `scripts/workflow_run.py`（写 `.embeddedskills/state.json` 并串联构建/烧录） | 直接扫描 `.uvprojx` / `CMakePresets.json` / `.eide/eide.yml` / `.ioc` |
| 构建 | `keil` | `scripts/keil_project.py scan --root <dir> --json`、`targets --project <f> --json` | `scripts/keil_build.py`（调用 UV4 并写 `.embeddedskills/state.json`） | 解析 `.uvprojx` XML；授权后调用 `UV4 -b` |
| 构建 | `eide` | `scripts/eide_project.py scan/configs`、`scripts/eide_size.py` | `scripts/eide_build.py`（构建并写 `.embeddedskills/state.json`） | 解析 `.eide/eide.yml`；`arm-none-eabi-size` |
| 构建 | `gcc` | `scripts/gcc_project.py scan/presets`、`scripts/gcc_size.py analyze/compare` | `scripts/gcc_build.py`（仅面向 CMakePresets，写 `.embeddedskills/state.json`） | `cmake --preset` / `make` / `mingw32-make` / `arm-none-eabi-size`；CubeIDE 与 WCH RISC-V 走原生命令 |
| 烧录调试 | `jlink` | 无（均触碰探针/写状态） | `jlink_exec.py` / `jlink_gdb.py` / `jlink_rtt.py` / `jlink_swo.py` | `JLink.exe` / `STM32_Programmer_CLI` / `pyocd` |
| 烧录调试 | `openocd` | 无 | `openocd_run.py` / `openocd_gdb.py` / `openocd_itm.py` / `openocd_semihosting.py` | `openocd` / `STM32_Programmer_CLI` / `pyocd`（CH32 须单独核对 WCH 工具，不由 RISC-V 架构推定） |
| 烧录调试 | `probe-rs` | 无 | `probe_rs_exec.py` / `probe_rs_gdb.py` / `probe_rs_rtt.py` | `probe-rs list` / `STM32_Programmer_CLI` / `pyocd` |
| 烧录调试 | `stm32-debug` | `scripts/read_svd.py` | `stm32_debug.py` / `stm32_monitor.py` / `flash.sh` / `monitor_swo.sh`（写会话状态并占用探针） | 直接读取 CMSIS `.svd`；授权后用 `ST-LINK_gdbserver` + `arm-none-eabi-gdb` |
| 烧录调试 | `embedded-debugger` | 无 | `embedded-debugger-mcp`（占用调试探针，与其他探针后端互斥） | 同上探针原生命令 |
| 串口观测 | `serial` | `scripts/serial_scan.py --json` | `serial_monitor.py` / `serial_log.py` / `serial_hex.py`（打开串口、写 `.embeddedskills/`；监听与发送须区分，结束释放串口） | `python -m serial.tools.list_ports -v` |
| 总线观测 | `can` | `scripts/can_scan.py --json`（需 `python-can`）、`scripts/can_decode.py` | `can_monitor.py` / `can_log.py`（写状态）、`can_send.py`（**发帧须授权**） | 离线解析 `.asc`/`.blf`/CSV 日志 |
| 交互终端 | `terminal` | `scripts/terminal_session.py list` | `start` / `send` / `stop`（建后台会话并写 `.embeddedskills/`，发送命令须授权） | 单次限时串口抓包或读既有日志 |
| RTOS | `stm32-freertos-developer` | `scripts/freertos_config_check.py <FreeRTOSConfig.h> --json`（不带 `-o`） | 带 `-o/--output` 写文件；**仅当目标工程已使用 FreeRTOS 时加载，绝不自动引入 RTOS** | 直接核对 `FreeRTOSConfig.h` 与 NVIC 优先级分组 |
| EDA 连接 | `easyeda-agent` | `easyeda health`、`project info/doc`、`sch pages/list/read/status/connectivity/nets`（确认当前打开的是同一工程且无落盘） | `easyeda sch netlist`（会写 `.easyeda/artifacts/`）、所有 `place/wire/modify/delete/save/apply`（**SchFirm 永久禁止改写原理图与 PCB**） | `schfirm read-netlist <exported-sch.json>`、`schfirm inspect-v3 <page.esch2>` |

## 3. 独立使用与无工具环境降级（V01 / V06）

从 IOC 读取目标版本，用 `python -I -B -S scripts/check_env.py --cubemx <实际程序> --fw-dir <固件仓库> --target-db <原数据库> --target-fw "<原固件包>"`。保存 UTF-8 无 BOM JSON，传给 `audit_project.py preflight` 的 `--env-json`。发现安装、程序能启动、实际生成成功分开记录。核对隔离用户目录中的副本，不能依赖全局缓存恰好存在。`missing_matching_db` 或 `missing_matching_firmware` 为真时先停生成，`upgrade_or_download_required` 不构成授权。只有 `migration_dialog_risk` 时按[版本选择流程](ioc-editing.md)复核。无 Python 时从实际程序、IOC 和本地安装目录人工获取同样信息，未知项不得填为已验证。

- 宿主可以直接打开本 Skill 目录中的 `SKILL.md`。没有 Python 时，由 AI 直接核对用户提供的文本、网表、配置与日志，按 [配置编辑与离线核对](ioc-editing.md) 人工逐键核查，并在报告中明示未执行随附脚本。不在后台下载安装，也不依赖其他 Skill。
- 多目标构建按用户本次显式指定的工具、已核实的项目配置、当前进程 PATH 的顺序解析。每目标记录实际选中的程序、架构、版本和 SDK 及运行库来源。显式路径存在但目标不符时指出冲突，等范围内的选择得到解决后再构建。只有工具缺失的目标列受阻。可继续运行其余目标和检查。环境变量限当前进程，构建配置以可复建的相对路径或外部参数表达。
- 无模拟器时继续执行构建、反汇编和产物绑定检查，机器码回放单列受阻。无 Python 时保留已具备的原生构建命令和文本核对。无配套时使用核心方法及原生工具。缺工具不触发后台安装。
- 有 Python 3.11+ 时，从本 Skill 目录运行三项零依赖只读脚本（输出脱敏 JSON，不修改工程，不枚举端口）：
  - `python -I -B -S scripts/check_env.py [--cubemx <路径>] [--path-only] [--verify-launch] [--probe-gui] [--target-db <DB>] [--target-fw <FW>]`：探测六大 STM32 工具（`stm32cubemx`、`stm32cubeide`、`stm32cubeclt`、`arm-none-eabi-gcc` 及其 binutils、`make`/`mingw32-make`/`gmake`、`stm32cube_firmware` 与 DB 缓存）及辅助工具。严格区分四态：**`not_found`**（未发现）、**`installed`**（仅有安装记录/目录/静态固件包）、**`discoverable`**（已定位可执行文件，未探活）、**`executable`**（仅在显式 `--verify-launch` 下探活通过预期输出；GUI 工具默认不启动，仅显式 `--probe-gui` 限时探测）；`end_to_end_verified` 恒为 `false`，端到端验证只能由具体任务的闭环证据签出。同时检出安装登记版本与二进制静态版本不一致（`version_mismatch`）。
  - `python -I -B -S scripts/check_ioc.py <文件.ioc> [--diff <副本.ioc>]`：离线检查 `.ioc` 结构、跨段不变量与键级差异。
  - `python -I -B -S scripts/audit_project.py <snapshot|preflight|parse-cubemx-log|compare-projects|compare-builds> ...`：执行字节级工程快照与 `USER CODE` 核验、版本/DB/FW 与构建可移植性预检、CubeMX 日志门禁、三模式工程对比与构建覆盖/归因核验。
- **独立能力与混合环境降级（V06）**：逐项记录静态检查、代码生成、构建已有源码、产物分析与硬件授权（`candidate / ready / missing / blocked / unknown`），不得以单一档位阻止其余可独立完成的工作：

| 环境组合 | 仍能完成的工作 | 强制声明的限制与未验证项 |
| --- | --- | --- |
| **T0 · 仅有 AI 与文件** | 分析原理图/工程、人工逐键核对、获准后输出副本草稿与差异说明 | 脚本核对、生成、编译、产物与实板均标 `NOT_RUN` |
| **T1 · 有 Python（无外部工具）** | `check_env.py`、`check_ioc.py --diff`、`audit_project.py snapshot/preflight`（有完整 CLI 时补 `read-netlist` 与 `check-resources --from-ioc`） | 代码生成、编译、产物与实板标 `NOT_RUN`（缺可选工具） |
| **T2 · Python + 可用 CubeMX（缺编译链）** | 获授权后在独立副本生成代码，执行 `parse-cubemx-log` 与 `compare-projects` 核验用户区与源码差异 | 干净编译、链接、告警增量、产物与实板标 `NOT_RUN` |
| **T3 · 完整工具链** | 完成生成、干净编译、唯一覆盖率、链接与有效符号/反汇编核验 | 烧录、电气波形、外接模块与整机工况标 `NOT_RUN`（L3/L4 待测） |
| **T4 · 有实物及逐项授权** | 在安全前提下执行已授权烧录与台架/整板观测 | 仅对实测板卡、镜像与工况下结论，不从工具发现推断硬件授权 |
| **`mixed` · 有编译器、无 CubeMX** | 可独立验证既有源码的干净构建与产物 | 须注明源码来源，禁止宣称最新 `.ioc` 修改已生成生效 |
| **`mixed` · 有 CubeMX、无 Python** | AI 按兼容预检清单操作，获授权调用 CubeMX 并人工比对差异 | 不得声称运行了随附 Python 脚本 |
| **`mixed` · 仅发现候选、缺 DB/FW 或启动失败** | 保留候选与受阻原因，继续其他独立检查 | 严禁标为 T2 就绪，不得把假候选或未启动工具当作已验证 |

- 最终结果统一按 **`静态结构 / 代码生成 / 干净编译 / 产物核验 / 实板验证`** 五栏分别报告 `PASS / CONDITIONAL_PASS / FAIL / BLOCKED / NOT_RUN`，并保留证据来源与缺口。
- 需要 CLI 解析原生工程或运行芯片级资源检查时，源码用户可在仓库根目录用 `uv sync --frozen` 准备独立环境，核心 ZIP 用户按 `INSTALL.md` 安装 wheel；仅在获准准备环境时运行，不修改系统 PATH 或全局 Python。

## 4. 工具异常恢复、分类优先级、重试上限与停止条件

**替代证据与调用记录**。宿主无法读取图片时，在已有权限内核对帧缓冲数据、描述或驱动记录，并说明看图动作的失败状态。多动作命令按外层调用 ID 关联结果，必要时逐段核对目标与副作用。区分菜单可见、实际尝试、成功返回和结果支持结论。复核模型试验时，以实际请求中的工具菜单、模型、附加提示与目录权限为准，留存调用及返回摘要。

面对工具报错或可疑输出时，必须区分**权限拒绝（`permission_denied`）**、**已知无副作用瞬时加载失败（`transient_loader_fail`）**、**未知启动受阻（`unknown_launch_blocked`）**与**子进程正常启动后的源码/电路诊断（`ok`）**，按下列统一判定顺序与边界处理：

- **统一分类判定顺序（严禁把权限码或未知负码笼统归成可重试加载崩溃）**：
  1. **最优先判定权限拒绝（`permission_denied`，`Launched=$false`，`Retryable=$false`）**：优先匹配访问拒绝异常类型（`UnauthorizedAccessException`、`SecurityException`）、明确系统访问拒绝状态码（Windows `0xC0000022`：有符号 `-1073741790` / 无符号 `3221225506`；`0x80070005`：有符号 `-2147024891` / 无符号 `2147942405`）以及未正常启动时的明确拒绝访问文本（`Access is denied` / `STATUS_ACCESS_DENIED` / `Unauthorized` / `Permission denied` / `拒绝访问`，含空退出码带拒绝文本、或上述权限码无输出文本）。**零重试**：探活拒绝时无任何文件请求；批中拒绝时立即停止，保留此前已检文件与诊断，无后续文件请求；严禁提权或换入口绕过。
  2. **其次判定已知瞬时加载/启动失败（`transient_loader_fail`，`Launched=$false`，`Retryable=$true`）**：仅当不属于权限拒绝、且命中已知加载器/DLL 故障码（`0xC0000269` / `-1073741207` / `3221226089`、`0xC0000142` / `-1073741502` / `3221225794`、`0xC0000135` / `-1073741515` / `3221225781`）或启动异常明确指出 DLL/加载器启动失败时，才可归为此类。
  3. **其余未启动/未知异常统一判为未知启动受阻（`unknown_launch_blocked`，`Launched=$false`，`Retryable=$false`）**：未知负退出码、空 `$LASTEXITCODE` 且无已知可重试加载器依据、外层异常类型未知等，**均不足以证明可自动重试或检查成功**；一律标为 `BLOCKED`（受阻待查），**禁止自动重试，禁止报告 `CLEAN`**，保留原始返回码、异常类型与输出。
  4. **子进程正常启动（`ok`，`Launched=$true`，`Retryable=$false`）**：正常退出码（如 `0` 无告警、`0` 含告警或 `1` 含源码编译错误）保留完整有效诊断，与启动重试预算严格分开计数；**不消耗启动重试次数**，且覆盖完整（`N/N`）绝不等同于编译通过。
- **计数口径、同文件重试与批中保留规则（跨步骤、跨文件全会话生效）**：
  - 按 **`(同一会话, 同一可执行文件, 同一运行环境, 同一故障类型)`** 记录失败与重试，正常调用单列。
  - **先探活再进批量循环**：进入多文件检查循环前，先执行单次轻量探活（如 `--version`）并确认子进程真实启动（不把外层 Shell 退出码 `0` 误当子进程成功）。
  - **批中遇瞬时启动失败严禁跨文件重试**：可立即停止；若选择重试，**只能对原文件、原参数重试 1 次**，**严禁用 `continue` 跳往下一文件代替原文件重试**。
  - **全会话同类重试额度不随恢复重置**：第 2 次出现同类启动故障时——无论发生在原文件立即重试，还是发生在某文件恢复后于后续另一文件再次出现——**均不得重新获得重试额度**，必须立即停止本批及本会话后续一切同类调用（不重试当前文件、不请求下一文件）。
  - **批中停止必须保留已检覆盖与诊断**：实检集合按取得有效结果的唯一目标文件计算（版本探活、未启动和重复重试均不计入文件数）；未检差集为 `预期集合 - 实检集合`，完整保留此前已检文件的全部告警、错误及位置。

| 异常类型 | 是否允许自动重试（按实际子进程启动请求计） | 停止条件与结论边界 |
| --- | --- | --- |
| **权限拒绝 / 访问受限 / 校验或哈希不通过**（含 `0xC0000022` 有/无符号、有/无文本、权限异常或无返回码但明确拒绝） | **严禁重试（`0` 次重试）、严禁提权或绕过校验** | 首次收到即立即停止：探活阶段拒绝则无任何文件请求（`0/N`）；批中拒绝则立即中止并保留此前已检文件与诊断，无第二次同文件请求亦无下一文件请求；回退当前权限内只读替代路径或上报 `BLOCKED` |
| **已确认无副作用的已知瞬时加载失败**（如 `0xC0000269` DLL 重定位等） | 可立即停止；若重试，同一 `(会话, 可执行文件, 环境, 故障类型)` 全会话**最多原文件原参数重试 1 次**（严禁跨文件重试） | 第 2 次原样重试成功恢复时，保留首错与恢复记录后继续剩余文件（该文件仅计入实检 1 次，且**同类故障后续再现时不得再重试**）；若第 2 次仍失败或后续再现同类故障，立即停止本批与后续一切同类调用，保留此前已检文件与诊断，剩余全部目标计入差集并标 `BLOCKED` |
| **未知启动异常 / 未知负退出码 / 缺失子进程返回码** | **严禁自动重试（`0` 次重试）** | 立即停止本批并标 `BLOCKED`（受阻待查），保留原始返回码、异常类型与输出；外层 Shell 退出码 `0` 严禁解释为 `CLEAN` 或检查通过；保留此前已检文件与诊断 |
| **有写入 / 设备 / 网络副作用的动作**（构建、烧录、开串口、发帧） | **严禁静默自动重试** | 首次失败即停止并保存原始状态与日志，核实设备/文件状态后再由用户决定下一步 |
| **子进程正常启动后的源码编译告警/错误**（退出码 `0` 含警告，或退出码 `1` 含源码错误） | **不消耗启动重试额度**（属有效诊断而非启动故障）；若缺真实工程宏/包含路径或丢弃了 `stderr`，仅按真实参数只读补测 1 次 | 按唯一文件计入实检集合并保留全部有效诊断；退出码 `0` 含警告严禁记作“无告警/`CLEAN`”，退出码 `1` 含源码错误严禁把“覆盖完整（`N/N`）”写成“编译通过”；须结合 `.map` 判断告警是否落在活动路径 |
| **部分文件检查 / 检查范围（Scope）存在差集** | 若需宣称全覆盖，须补齐未检文件并按唯一实检目标重算差集；否则严禁掩盖缺口 | 必须按 `唯一实检数 / 预期总数` 如实报告并**逐一列出差集中的未检文件**；差集非空时（无论未检文件是否含告警）**严禁宣称“全部文件已检”或“全覆盖通过”** |
| **自写过滤/查询命令退出码 `0` 但输出为空或仅表头** | **禁止原样重试或据此断言“无对端/悬空”** | 立即废弃自写过滤结论，改用确定性解析器（如 `schfirm read-netlist`）复核；查询未解出、状态非 `PASS`、`ambiguous=true`、缺字段或仅表头时，绝不可宣称已追到对端或引脚悬空 |

**通用探活分类与批中熔断参考函数（PowerShell，判定顺序：权限拒绝 → 已知瞬时加载失败 → 未知启动受阻 → 正常启动）**：
```powershell
function Invoke-ToolChecked([string]$Exe, [string[]]$ToolArgs) {
  $permRegex = '(?i)Access is denied|STATUS_ACCESS_DENIED|E_ACCESSDENIED|Unauthorized|Permission denied|拒绝访问'
  $loaderRegex = '(?i)Illegal System DLL Relocation|STATUS_ILLEGAL_DLL_RELOCATION|STATUS_DLL_INIT_FAILED|STATUS_DLL_NOT_FOUND|0xC0000269|0xC0000142|0xC0000135'
  $permCodes = @(-1073741790L, 3221225506L, -2147024891L, 2147942405L)
  $loaderCodes = @(-1073741207L, 3221226089L, -1073741502L, 3221225794L, -1073741515L, 3221225781L)
  $global:LASTEXITCODE = $null
  try {
    $out = & $Exe @ToolArgs 2>&1
    $rc = $LASTEXITCODE
    $failedRec = @($out | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] -and $_.FullyQualifiedErrorId -match 'NativeCommandFailed' })
    $text = ($out | ForEach-Object { "$_" }) -join "`n"
    $rc64 = if ($null -ne $rc) { [int64]$rc } else { $null }
    $isAbnormal = ($failedRec.Count -gt 0 -or $null -eq $rc64 -or $rc64 -lt 0 -or $rc64 -ge 3221225472L)
    if (($null -ne $rc64 -and ($permCodes -contains $rc64)) -or ($isAbnormal -and $text -match $permRegex)) {
      return [pscustomobject]@{ Launched = $false; Kind = 'permission_denied'; Retryable = $false; RC = $rc; ExceptionType = ''; Out = $text }
    }
    if (($null -ne $rc64 -and ($loaderCodes -contains $rc64)) -or ($isAbnormal -and $text -match $loaderRegex)) {
      return [pscustomobject]@{ Launched = $false; Kind = 'transient_loader_fail'; Retryable = $true; RC = $rc; ExceptionType = ''; Out = $text }
    }
    if ($isAbnormal) {
      return [pscustomobject]@{ Launched = $false; Kind = 'unknown_launch_blocked'; Retryable = $false; RC = $rc; ExceptionType = ''; Out = $text }
    }
    return [pscustomobject]@{ Launched = $true; Kind = 'ok'; Retryable = $false; RC = $rc; ExceptionType = ''; Out = $text }
  } catch {
    $exType = $_.Exception.GetType().FullName
    $msg = $_.Exception.Message
    if ($_.Exception -is [System.UnauthorizedAccessException] -or $_.Exception -is [System.Security.SecurityException] -or $msg -match $permRegex) {
      return [pscustomobject]@{ Launched = $false; Kind = 'permission_denied'; Retryable = $false; RC = $null; ExceptionType = $exType; Out = $msg }
    }
    if ($msg -match $loaderRegex) {
      return [pscustomobject]@{ Launched = $false; Kind = 'transient_loader_fail'; Retryable = $true; RC = $null; ExceptionType = $exType; Out = $msg }
    }
    return [pscustomobject]@{ Launched = $false; Kind = 'unknown_launch_blocked'; Retryable = $false; RC = $null; ExceptionType = $exType; Out = $msg }
  }
}

# 批处理调用约定（全会话按 "$Exe|$Kind" 共享 1 次瞬时重试额度，恢复后不清零）：
# - 探活及每个目标文件均使用“原目标原参数”内层尝试：
#   1) $r.Launched -eq $true  -> 加入唯一实检集合 $checkedSet 并保留全部有效诊断（正常调用不消耗启动重试额度）；
#   2) $r.Retryable -eq $false -> 立即 break 退出整批（permission_denied / unknown_launch_blocked 零重试，保留已检集合与诊断）；
#   3) $r.Retryable -eq $true  -> 累加 $failCount["$Exe|$($r.Kind)"]：仅当等于 1 时对【同一目标、同一参数】重试 1 次；
#      若计数 >= 2（立即重试失败，或恢复后在后续文件再现同类故障），立即 break 退出整批并全会话锁死，保留已检集合与诊断，严禁 continue 跳往下一文件。
```

<a id="compact"></a>

## 5. 读取紧凑网表与校验完整 JSON

看整件可用 `schfirm read-netlist <输入> --component <位号> --compact`，只查一针可用 `--endpoint <位号.针号> --compact`（保留原字段，单行显示）。先核对退出码、`status`、警告、覆盖缺口与 `data.query_result` 的 `resolved`、`ambiguous`。只有唯一解析成功才按下列方式使用。

- 若 `data.compact.layout` 为 `component.v1`，按 `pin_columns` 读 `data.query_result.matches[0].pin_rows`，逐行核对 `peer_count` 等于末列对端条数。每条对端按 `peer_columns` 直接读位号、针号、针名，通过 `components_by_ref[位号]` 和 `component_columns` 核对唯一 ID、BOM 与页码。公共来源见 `peer_net_source`，否则读对端行的来源列。
- 出现 `compact_fallback` 时保留原结构和诊断。依赖 `pins` 的脚本、旧版本或未知布局均使用不带 `--compact` 的命令。若宿主预览截断，按针核对或完整解析后分段查看，列明仍未核实的部分。

Windows PowerShell 读取 JSON 时用下方兼容写法，不依赖新版 `ConvertFrom-Json` 的 `-Depth` 或 `-AsHashtable` 参数。先保存管道结果再筛选。解析报错不能当作空结果，异常处置沿用第 4 节。

调用 `schfirm read-netlist` 时，先对完整 JSON 信封核验退出码、顶层状态、消歧状态与对端计数，再展示最少必要字段（若 `schfirm` 未直接加入 `PATH`，在受管工程中前置 `uv run --frozen`）：

```powershell
$r = schfirm read-netlist <exported-sch.json> --endpoint <REF.PIN> | Out-String | ConvertFrom-Json
$q = $r.data.query_result
if ($LASTEXITCODE -ne 0 -or $r.status -ne 'PASS' -or -not $q.resolved -or $q.ambiguous -or $null -eq $q.pin -or $q.pin.peer_count -ne @($q.pin.peers).Count) { throw '核对查询状态和覆盖范围' }
$q.pin | Select-Object pin_number,net,connection_status,peer_count
$q.pin.peers | Select-Object designator,pin_number,pin_name
```

- **严格区分三类非连接状态**：
  1. `status == "PASS"` 且 `resolved == true` 且 `connection_status == "unconnected"`：网表中存在该引脚且显式无网络，可在原理图设计层判定未连接；
  2. `status == "BLOCKED"` 且 `resolved == false` 且 `connection_status == "missing_field"`：网表缺少 `net` 字段，属于**字段未知/受阻**，绝不可与合法未连接混同；
  3. `resolved == false`（如目标引脚不存在）或 `ambiguous == true`（存在重复位号/针号）或自写脚本输出为空/仅表头：均不得宣称已追到对端或判定悬空。
