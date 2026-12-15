# M1 可重复基线与软硬件盘点（2026-12-15）

本文件记录 M1 启动时刻的初始仓库状态、基线命令真实输出、样例来源与版本摘要、以及两块底板、三颗目标核心板、SDK、工具链、调试探针与观测通道的完整盘点。

> **权限说明**：本基线采集全程严格只读，未触发打样、采购、接线、烧录或串口打开操作。

## 1. 初始仓库状态与已有用户改动

- **Git HEAD**：`13ed3ef` (`docs: integrate dual simulation verification, JLC basic BOM, and pre-CNY schedule`)
- **M1 启动前 `git status --short`**：
  - `M docs/superpowers/plans/2026-12-07-pinshift-implementation-plan.md`
  - `M docs/superpowers/specs/2026-12-07-pinshift-design.md`
  - 未跟踪目录/文件：`.easyeda/`、`.gitattributes`、`.gitignore`、`README.md`、`docs/superpowers/plans/2026-12-08-schfirm-implementation-plan.md`、`docs/superpowers/specs/2026-12-08-schfirm-design.md`、`hardware/`、`pid/`、`pid.zip`、`pyproject.toml`、`skills/`、`src/`、`tests/`、`uv.lock`

## 2. M0 基线命令真实输出记录（改动代码前采集）

### 2.1 `uv run pytest`
- **结果**：`PASS`（`5 passed in 0.04s`，覆盖 `tests/unit/test_m0_foundation.py` 中的 V3 归并规则与信封 SHA-256 校验）。

### 2.2 `uv run schfirm doctor`（初始 M0 版本）
- **结果**：`status = "PASS"`，`python_version = "3.12.15"`
- **检出工具**：`lceda-pro`、`arm-none-eabi-gcc`、`cmake`、`ninja`、`STM32_Programmer_CLI`
- **未检出工具（环境缺项）**：`riscv-none-embed-gcc`、`riscv-none-elf-gcc`、`cppcheck`、`openocd`、`probe-rs`
- **本机补充实测版本**：
  - `arm-none-eabi-gcc`: `13.3.1 20240614` (`GNU Tools for STM32 13.3.rel1.20240926-1715`)
  - `cmake`: `3.28.1`；`ninja`: `1.11.1`
  - `STM32_Programmer_CLI`: `v2.19.0`；`ST-LINK_gdbserver` 与 `arm-none-eabi-gdb` 随 STM32CubeCLT 1.18.0 同目录就绪
  - `pyocd`: `0.44.1`；`easyeda` CLI: `v1.22.0`；`lceda-pro`: `v41.2.1-jlc-sa-win-x64.6`
  - `Keil UV4`: 已安装（含 `Keil.STM32F1xx_DFP.2.4.1`、`Keil.STM32F4xx_DFP.3.0.0`、`ARM.CMSIS.6.1.0`）
  - `WCHISPTool` 与 `embedded-debugger-mcp`: 已安装
  - `uv`: `0.13.0`；`pytest`: `9.2.0`；`ruff`: `0.17.6`

### 2.3 `uv run schfirm inspect-v3 hardware/PID_Balance_Car_3MCU_V7/sch/Schematic1/P1.esch2`
- **结果**：`status = "PASS"`，`doc_type = "SCH_PAGE"`，`header_client = "chameleon-client"`，`is_deleted = false`
- **统计**：`total_lines = 5552`，`active_record_count = 1607`
- **关键图元计数**：`COMPONENT = 44`，`ATTR = 816`，`WIRE = 159`，`PIN = 60`，`BLOB = 1`，`PART = 2`
- **环境缺项 vs 解析器差距区分**：
  - **环境缺项**：缺少 RISC-V GCC、CH32V20x/GD32F30x SDK、`cppcheck`、`openocd`、`probe-rs` CLI、`JLink`、`unify_builder`、`python-can`，以及当前未接入实板/探针（系统串口枚举数 `0`）。
  - **解析器差距**：`inspect-v3` 对 `P1.esch2` 的 V3 最终一致性归并无报错且准确得到 44 个 `COMPONENT`，但单独图元 `PIN` 仅 60 条（未展开符号库/内嵌 `BLOB` 中的全部 172 个器件引脚与几何导线连通关系）。因此 **M1 使用已验证的导出网表 `V7-sch.json`（44 器件 / 172 引脚 / 37 命名网络）完成只读追踪闭环**，原生 `.eprj3` 全量引脚-网络重建留在 M2 §2.1 并以 `V7-sch.json` 逐针零差异作为验收基准。

## 3. 核心样例版本与来源索引

| 样例对象 | 路径 | 大小 (B) | SHA-256 | 来源与用途说明 |
| --- | --- | ---: | --- | --- |
| V7 原始工程 | `hardware/PID_Balance_Car_3MCU_V7/PID_Balance_Car_3MCU_V7.eprj3` | 2,380 | `e3b510324f8349ec356f54661f9473c144b374f7e4a1a4a4fe18cec5b9a2c281` | 嘉立创EDA Pro 4.1.128 文件夹工程（2026-12-13 复核）；M2 原生解析对照源 |
| V7 原理图页 | `hardware/PID_Balance_Car_3MCU_V7/sch/Schematic1/P1.esch2` | 1,632,289 | `1949d32b204451ecc0a51aa09e3978144db339a442d17aee3b5cad3e5db49584` | V7 Schematic1/P1 原始 V3 日志 |
| V7 导出网表 | `hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json` | 112,773 | `643ebfab7920eaacc249f20d1d20f70edfbd556c79f5db652843816038feb52f` | EasyEDA Pro `version=2.0.0`，44 器件、172 引脚、37 命名网络；M1 验收用例 A 主输入 |
| V7 核验说明 | `hardware/PID_Balance_Car_3MCU_V7/V7工程与核验.md` | 3,515 | `b7df5bb662c30b422d92f682446ca82e7164f2549461a076e3c5a26076699454` | 记载 U1 排母针序约束、JP1、J5/J6 共线、R3/R4 选焊与仅完成 CAD 复核的边界 |
| Carrier Dock V2 工程 | `hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3` | 2,663 | `a21193b668adaeaebbb9844d0534f8c14f29f234a1c314480e8b6703602ef8ba` | M2 验收用例 C 新板外设自检底板工程（34 器件、124 焊盘，严格 DRC 双零） |
| Carrier Dock V2 说明 | `hardware/carrier_lqfp48_v2/README.md` | 2,094 | `9279b4be63071bfd5ab70b06b557b5ee696e9d329d0ccd8b11a2568a7949616b` | 记载 PB4 绝缘防反插键位、J_UART1 针序、D1 故障注入与待实物验证项 |
| 平衡车 HAL 源码归档 | `pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip` | 8,944,119 | `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48` | STM32CubeIDE + HAL (`STM32Cube FW_F1 V1.8.6`) 平衡车专项工程（306 项），**不计入三份 SPL 通用基准** |
| PID 教程 SPL/Keil 样例 | `pid/Hal复现江协PID教程/2、标准库PID例子代码(17个)/` | — | 见目录 `.uvprojx` | 含 17+ 份 Keil MDK 工程，需在 M3/M4 逐份核实所用库与公开分发权，不可未经核验直接打包 |

## 4. 两板、三芯、SDK、工具链与探针盘点

| 类别 | 项目 | 当前状态 | 缺失时的替代验证 | 最晚需要阶段 |
| --- | --- | --- | --- | --- |
| 底板 | `PID_Balance_Car_3MCU_V7` | CAD 与 Gerber 复核完成；**实物待打样/装配** | M1–M3 用 `V7-sch.json`、源码分析与固定输入回放 | M4 整车/台架实测 |
| 底板 | `SchFirm Carrier Dock V2` | CAD 与严格 DRC 复核完成；**实物与防反插绝缘塞待装配** | M2 先完成原生网表核对与 F103 干净目录交叉编译 | M2/M3 实板外设自检 |
| 核心板 | STM32F103C8T6（Blue Pill） | 待确认实物批次与排针缺针/针序匹配 | 离线编译 + 静态链接映射 + 主机端逻辑回放 | M2 实板自检 |
| 核心板 | WeAct BluePill+ V1.1 CH32V203C8T6 | 待核实实物与官方原理图针序表 | 离线交叉编译 + 符号/差异审查 + 固定输入回放 | M3/M4 跨芯实板对比 |
| 核心板 | GD32F303CCT6（Blue Pill 版型） | 待核实实物与具体板型针序表 | 离线交叉编译 + 链接容量核对 + 固定输入回放 | M4 跨芯实板对比 |
| SDK | STM32Cube FW_F1 (`V1.8.6` / `V1.8.7`) & Keil `STM32F1xx_DFP 2.4.1` | **已就绪** | — | M2 |
| SDK | STM32F10x SPL / CH32V20x EVT SDK / GD32F30x Firmware Library | **缺失（待下载官方包并记录版本）** | M1 仅做只读分析，不阻塞 M1 | M2（F103）/ M3（CH32）/ M4（GD32） |
| 编译器 | `arm-none-eabi-gcc 13.3.1`、`cmake 3.28.1`、`ninja 1.11.1`、`Keil UV4` | **已就绪** | — | M2 |
| 编译器 | 沁恒 RISC-V GCC (`riscv-none-elf-gcc` / `riscv-none-embed-gcc`) | **缺失** | M1–M2 不阻塞；M3 前安装 MounRiver Studio 2 或 xPack RISC-V GCC | M3 首组 CH32 迁移 |
| 静态检查 | `cppcheck` | **缺失** | 先用 GCC `-Wall -Wextra -Werror` | M2 固件自检 |
| 烧录调试 | `STM32_Programmer_CLI v2.19.0`、`ST-LINK_gdbserver`、`arm-none-eabi-gdb`、`pyocd 0.44.1`、`WCHISPTool`、`embedded-debugger-mcp` | **软件已就绪；当前未接入物理探针** | 离线编译与回放验证；探针接入后优先用只读连接核实目标 ID | M2/M3 实板调试 |
| 烧录调试 | `openocd`、`probe-rs` CLI、`JLink`、`WCH-Link` 工具链 | **缺失** | STM32/GD32 可先用 `STM32_Programmer_CLI` / `pyocd`；CH32 须单独确认 WCH-Link + OpenOCD/WCHISPTool | M3 CH32 烧录 |
| 观测通道 | `serial` (`pyserial` 已就绪，当前 0 个 COM 口)；`can`（缺 `python-can`） | 串口软件就绪、无连接设备；CAN 缺依赖 | M1 只读分析与离线日志回放 | M2（串口）/ M2-C（CAN 环回） |

## 5. 需人工决策与授权的实物清单（本阶段绝不自动执行）

以下动作涉及费用、物理硬件或外部下载，仅登记供后续排期确认：
1. **制板与贴装**：下单打样或装配 `Carrier Dock V2`（含 PB4 绝缘防反插塞）与 `PID_Balance_Car_3MCU_V7` 裸板/料件。
2. **核心板与探针准备**：确认三块核心板具体批次针序（尤其 V7 `U1.40` 与 Dock V2 `PB4` 缺针匹配），准备 ST-Link / CMSIS-DAP、WCH-LinkE、3.3 V USB-TTL 串口线及逻辑分析仪。
3. **工具链与官方 SDK 安装**：在 M2/M3 窗口安装 RISC-V GCC（MounRiver 或 xPack）、`cppcheck`、以及官方 `STM32F10x SPL`、`CH32V20x` EVT 与 `GD32F30x` 固件库，并登记确切版本号与校验和。
