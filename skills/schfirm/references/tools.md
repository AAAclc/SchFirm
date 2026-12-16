# 本机工具与嵌入式 Skill 复用指南

本页说明如何发现本机已安装的嵌入式 Skill 与原生命令行工具、判断读写副作用、以及在工具缺失或权限受限时干净回退。完整清单见仓库根目录 `manifest.json`。

## 1. 协作三步法

1. **按证据需求识别现场（不盲目遍历全清单）**
   - 先用 `schfirm doctor --task <schematic|build|debug|all>` 检查当前子任务所需的二进制工具。
   - **按需选用配套 Skill**：短问或单点排障只需直达所需最小只读入口，**无需遍历或逐项试跑全部配套 Skill**；仅当任务确实需要多工程扫描、构建大小分析或专用只读参考时，再调用 `schfirm tools [--category <分类>]` 盘点可用入口或 `schfirm tools --discover-workspace <目录>`（严格零写入，缺失配套时自动回退原生只读扫描）。
   - 不在首次运行时扫描无关个人目录；存在多个工程、目标或探针时先用已有证据消歧，必要时再向用户确认。
2. **按权限选择单个动作并记录实际入口**
   - 优先复用已匹配的本机 Skill 的**单个对应入口**；缺该 Skill 时改用等价原生命令，无需重复造轮子。
   - 若某 Skill 入口会写入 `.embeddedskills/state.json`、落盘日志或触碰硬件，且当前任务为只读，**禁止调用该入口**，改走下表中的只读入口或原生命令。
   - 严禁加载外部 Skill 的 `hooks/`、自动提交策略或多代理编排提示词，以免静默扩大权限。
   - **配套组与纯核心组分别留痕**：配套环境实际调用了哪些只读 Skill 入口（及未调用/跳过的理由）应如实记录；纯核心环境（未安装配套 Skill）应直接回退至原生只读工具并明示回退路径。
3. **工具四态分离、检查范围核对与确切事实传递**
   - 严格区分四个独立状态，**禁止跳步等价**：
     1. **可发现**：`schfirm tools` / `doctor` 在本机检测到对应 Skill 清单或可执行文件（不代表已运行）；
     2. **执行过**：实际发起了该次命令/脚本调用并取得原始退出码与输出（不代表成功）；
     3. **执行成功**：进程正常启动并按预期完成（不自动代表诊断零告警或查询有命中）；
     4. **结论受支持**：结合原始退出码、完整 `stderr`/`stdout`、解析器状态字段（`status` / `resolved` / `ambiguous` / `coverage_gaps` / `connection_status`）以及**检查范围（Scope）**确认证据真正支撑当前结论。
   - **批量检查先探活与范围（Scope）强制核对**：对多文件静态检查、语法检查或目录扫描，进入任何批量循环前必须先对同一可执行文件做**单次探活**并核验子进程真实启动；同时先列出**预期文件集合**（对照源码目录与构建规则/工程文件），再逐文件记录**实际检查集合与原始结果**，最后显式计算并报告**差集（`预期集合 - 实检集合`）与覆盖比例（`实检数 / 预期总数`）**。**只要差集非空（无论漏检的是无告警文件还是含告警文件），严禁宣称“全部文件已检”或“全覆盖无告警”**；若因进程启动失败熔断，所有未成功检查的目标均须记入差集且有效诊断数为 `0`。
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

## 3. 隔离环境与缺失处理

- **纯核心包模式**：设置环境变量 `SCHFIRM_SKILL_ROOTS=""` 即可验证在未安装任何配套 Skill 时，SchFirm 仍可完成离线网表分析与原生工程发现，且零报错、零写入。
- **缺依赖时的正确行为**：例如缺少 `python-can`、`riscv-none-elf-gcc`、`cppcheck` 或硬件探针时，明确记录受阻项和缺失依赖，继续完成所有可独立完成的分析与构建核对，不静默跳过也不假装通过。
- **探针互斥规则**：同一目标板同一时刻只能启用一个调试后端（`jlink` / `openocd` / `probe-rs` / `stm32-debug` / `embedded-debugger` / `STM32_Programmer_CLI`），避免 USB 探针争抢导致误判硬件故障。

## 4. 工具异常恢复、重试上限与停止条件

面对工具报错或可疑输出时，必须区分**环境/启动受阻（`BLOCKED`）**、**权限/校验失败**与**子进程正常启动后的源码/电路诊断（`PASS`/`FAIL`）**，按下列边界处理：

- **启动失败计数口径（全会话跨步骤、跨文件生效，不按外层命令步数计数）**：
  - 按 **`(同一可执行文件, 同一运行环境, 启动/加载错误类型)`** 累计**实际子进程启动请求次数**，**严禁按外层 Shell 命令步数或不同源文件分别重新计次**。
  - **先探活再进批量循环**：在任何 `foreach` / 批量扫描循环开始前，必须先执行单次轻量探活（如 `--version` 或首个单文件）并校验子进程确实启动成功；绝不可直接把多文件列表放进未设熔断的循环里逐一触发加载器失败。
  - **严格区分外层命令退出码与子进程是否实际启动**：在 PowerShell 中调用原生外部命令时，必须在每次调用前重置 `$LASTEXITCODE` 并用 `try { & $exe ... } catch { ... }` 捕获 `NativeCommandFailed` / `ApplicationFailedException` / 权限拒绝异常；若发生启动异常、`$null -eq $LASTEXITCODE`、或子进程返回加载器崩溃码（如 Windows `NTSTATUS` DLL 重定位/初始化失败码）且无有效工具输出，**必须判为子进程启动失败（`LAUNCH_BLOCKED`），严禁将空 `$LASTEXITCODE` 或外层 Shell 退出码 `0` 误判为 `CLEAN` / 编译无告警**。
  - **循环内即时熔断与全会话锁死**：同一可执行文件在同一环境发生首次无副作用启动失败时，**最多允许原样再试 1 次（全会话累计最多 2 次子进程启动请求）**；若第 2 次仍无法启动，**立即跳出当前循环（`break`）并在本会话剩余所有步骤中禁止再次调用该可执行文件**（不再继续对其余源文件或后续步骤发起 `--version` 或单文件试跑），产出 `0` 份有效诊断并将全部目标记入未检差集。

| 异常类型 | 是否允许自动重试（按实际子进程启动请求计） | 停止条件与结论边界 |
| --- | --- | --- |
| **已确认无副作用的瞬时启动异常**（如只读语法检查偶发系统 DLL 重定位/加载器失败） | 同一 `(可执行文件, 环境, 错误类型)` 最多原样再试 **1 次**（全会话累计 **≤ 2 次启动请求**） | 第 2 次启动成功即停止重试并可继续批处理，**必须同时保留首次失败与二次恢复记录**（不得隐藏首错，也不得断言环境稳定无风险）；若第 2 次仍报同类启动错误，立即停止整批与后续一切同类调用 |
| **同类启动异常持续失败** | 累计达 **2 次启动请求（首试 + 1 次重试）** 后**禁止在循环内或后续步骤继续任何调用** | 立即 `break` 整批并全会话锁死该可执行文件，产出 `0` 份有效诊断、全部目标记入未检差集、标为 **工具链/宿主机环境受阻（`BLOCKED`）**，绝不可错判为源码编译错误或 `CLEAN`；改用已有源码、配置与历史链接产物继续完成可独立核对项 |
| **权限拒绝 / 访问受限 / 校验或哈希不通过** | **严禁重试（0 次重试，累计仅 1 次请求）、严禁提权或绕过校验** | 首次收到拒绝访问或校验失败即立即中止当前批处理与后续访问该路径；区分外层退出码与真实拒绝访问；按表 2 回退至当前权限内的原生只读替代路径，或直接上报 `BLOCKED` 待用户决定 |
| **有写入 / 设备 / 网络副作用的动作**（构建、烧录、开串口、发帧） | **严禁静默自动重试** | 首次失败即停止并保存原始状态与日志，核实设备/文件状态后再由用户决定下一步 |
| **子进程正常启动后的源码编译告警/错误**（含退出码 `0` 带 `-Wall -Wextra` 警告，或真实编译 `error` 退出码 `1`） | **不触发启动熔断**（属有效诊断而非启动故障）；若缺真实工程宏/包含路径或丢弃了 `stderr`，仅按真实参数只读补测 1 次 | 按文件逐条记录有效诊断与退出码；退出码 `0` 仅说明无硬 `error`，**严禁记作“告警无问题”**；必须完整审查 `stderr` 并逐条对照链接状态（`.map`）判断是否落在活动路径 |
| **部分文件检查 / 检查范围（Scope）存在差集** | 若需宣称全覆盖，须补齐未检文件并按实数重算差集；否则严禁掩盖范围缺口 | 必须按 `实检数 / 预期总数` 如实报告并**逐一列出差集中的未检文件**；差集非空时（无论未检文件是否含告警）**严禁宣称“全部文件已检”或“全覆盖通过”** |
| **自写过滤/查询命令退出码 `0` 但输出为空或仅表头** | **禁止原样重试或据此断言“无对端/悬空”** | 立即废弃自写过滤结论，改用确定性解析器（如 `schfirm read-netlist`）复核；查询未解出、状态非 `PASS`、`ambiguous=true`、缺字段或仅表头时，绝不可宣称已追到对端或引脚悬空 |

**通用批量探活与启动熔断模板（PowerShell）**：
```powershell
function Invoke-ToolChecked([string]$Exe, [string[]]$ToolArgs) {
  $global:LASTEXITCODE = $null
  try {
    $out = & $Exe @ToolArgs 2>&1
    $rc = $LASTEXITCODE
    $failedRec = @($out | Where-Object { $_ -is [System.Management.Automation.ErrorRecord] -and $_.FullyQualifiedErrorId -match 'NativeCommandFailed' })
    $text = ($out | ForEach-Object { "$_" }) -join "`n"
    if ($failedRec.Count -gt 0 -or $null -eq $rc) {
      $kind = if ($text -match 'Access is denied|Unauthorized|拒绝访问|Permission') { 'permission_denied' } else { 'launch_failed' }
      return [pscustomobject]@{ Launched = $false; Kind = $kind; RC = $rc; Out = $text }
    }
    if ($rc -lt 0 -or $rc -ge 3221225472L) { return [pscustomobject]@{ Launched = $false; Kind = 'loader_crash'; RC = $rc; Out = $text } }
    return [pscustomobject]@{ Launched = $true; Kind = 'ok'; RC = $rc; Out = $text }
  } catch {
    $msg = $_.Exception.Message
    $kind = if ($msg -match 'Access is denied|Unauthorized|拒绝访问|Permission') { 'permission_denied' } else { 'launch_exception' }
    return [pscustomobject]@{ Launched = $false; Kind = $kind; RC = $null; Out = $msg }
  }
}
# 1) 进循环前先探活：permission_denied 0 次重试即停；无副作用启动失败最多原样再试 1 次（全会话总计 <= 2 次启动请求）
# 2) 若探活仍未启动，直接标 BLOCKED（0/N 已检、全量差集），严禁进入 foreach 或在后续步骤再次调用 $Exe
# 3) 仅当探活 Launched=$true 时才进入 foreach；循环中一旦遇 Launched=$false 同样按累计上限立即 break
```

## 5. 确定性网表 JSON 校验通用示例（PowerShell）

在 Windows PowerShell 中调用 `schfirm read-netlist` 时，先对完整 JSON 信封核验退出码、顶层状态、消歧状态与对端计数，再展示最少必要字段（若 `schfirm` 未直接加入 `PATH`，在受管工程中前置 `uv run --frozen`）：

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
