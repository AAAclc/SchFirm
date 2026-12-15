# 本机工具与嵌入式 Skill 复用指南

本页说明如何发现本机已安装的嵌入式 Skill 与原生命令行工具、判断读写副作用、以及在工具缺失或权限受限时干净回退。完整清单见仓库根目录 `manifest.json`。

## 1. 协作三步法

1. **按任务识别现场**
   - 先用 `schfirm doctor --task <schematic|build|debug|all>` 检查当前子任务所需的二进制工具。
   - 用 `schfirm tools [--category <分类>]` 读取 `manifest.json` 并只读盘点本机已安装的配套 Skill。
   - 仅在需要识别目标工程目录时调用 `schfirm tools --discover-workspace <目录>`（严格零写入，优先复用已安装 Skill 的只读扫描脚本，缺失时自动回退原生扫描）。
   - 不在首次运行时扫描无关个人目录；存在多个工程、目标或探针时先用已有证据消歧，必要时再向用户确认。
2. **按权限选择单个动作**
   - 优先复用已匹配的本机 Skill 的**单个对应入口**；缺该 Skill 时改用等价原生命令，无需重复造轮子。
   - 若某 Skill 入口会写入 `.embeddedskills/state.json`、落盘日志或触碰硬件，且当前任务为只读，**禁止调用该入口**，改走下表中的只读入口或原生命令。
   - 严禁加载外部 Skill 的 `hooks/`、自动提交策略或多代理编排提示词，以免静默扩大权限。
3. **传递确切事实**
   - 保留执行动作、目标对象、原始退出码/状态、首个诊断信息、确切构建产物路径与日志位置。
   - 构建到烧录必须传递本次构建目标对应的确切 ELF/HEX/BIN 路径，不按修改时间猜测；烧录裸 `.bin` 前必须核实加载地址。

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
