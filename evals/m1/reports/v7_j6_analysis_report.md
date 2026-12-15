# M1 只读分析实录：V7 平衡车 J6 无串口输出排查

- **任务模式**：只读分析（严格不修改代码、不生成工程或 `.embeddedskills/`、不操作硬件）
- **使用入口与证据来源**：
  - 网表：`hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json`（`schfirm read-netlist` 校验 `PASS`，SHA-256 `643ebfab...`，44 器件 / 172 引脚 / 37 命名网络）
  - 板卡说明：`hardware/PID_Balance_Car_3MCU_V7/V7工程与核验.md`
  - 固件存档：`pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`（SHA-256 `ee20020e...`）

## 1. 结论摘要

如果当前运行在这块 V7 底板上的固件就是仓库中的 `PID_Project_Balance_Car.zip`，在 **`J6` 读不到目标串口数据**至少存在两层直接原因：

1. **物理接口与配置外设不匹配**：`J6.3` / `J6.4` 走的是 `U1.6 (A9)` / `U1.7 (A10)`（对应 STM32F103 默认 `USART1` 引脚，且与 `J5` 共线），但该固件仅初始化了 **`USART3`（`PB10`/`PB11`）**，而 `U1.35 (B10)` / `U1.36 (B11)` 实际连在蓝牙接口 **`J4.4` / `J4.3`** 上；固件并未初始化 `USART1`。
2. **存档源码中不存在活跃串口发送调用**：虽然 `Core/Inc/usart.h:39` 把 `printf(...)` 宏重定向到了 `HAL_UART_Transmit_DMA(&huart3, ...)`，但全工程应用与核心 `.c` 文件中**没有任何有效的 `printf` 或 `HAL_UART_Transmit*` 调用**。因此即使改接 `J4`，这份未改动的存档固件本身也不会主动发出日志。

## 2. 逐项核对证据

| 核对维度 | 工具/文件证据 | 结论 |
| --- | --- | --- |
| **J6 端点追踪** | `schfirm read-netlist V7-sch.json --component J6`：<br>- `J6.1 (STX)` -> `DBG_B15` -> `U1.4 (B15)`<br>- `J6.2 (SRX)` -> `DBG_A8` -> `U1.5 (A8)`<br>- `J6.3 (TX)` -> `Trig_RX_SCL` -> **`J5.3 (3)`、`U1.6 (A9)`**<br>- `J6.4 (RX)` -> `Echo_TX_SDA` -> **`J5.2 (2)`、`U1.7 (A10)`**<br>- `J6.5 (G)` -> `GND`<br>- `J6` 自身 `Add into BOM = false`（仅测点/选焊排针占位） | `J6` 对应底板 `U1` 的 `A9`/`A10`（及 `B15`/`A8`），并与 `J5` 共享 `Trig_RX_SCL`、`Echo_TX_SDA` 两条网络。 |
| **另一路串口连接** | `schfirm read-netlist V7-sch.json --net bluetooth_rx` 与 `--net bluetooth_tx`：<br>- `bluetooth_rx`：`U1.35 (B10)` <-> `J4.4 (4)`<br>- `bluetooth_tx`：`U1.36 (B11)` <-> `J4.3 (3)`<br>- `J4.1 = 5V`，`J4.2 = GND` | `PB10`/`PB11` 走向 `J4`。注意 `bluetooth_rx`/`bluetooth_tx` 属于外接蓝牙模块视角：对 STM32F103 而言 `PB10 = USART3_TX`（连模块 RX，即 `J4.4`），`PB11 = USART3_RX`（连模块 TX，即 `J4.3`），接 USB-TTL 时须以实际 MCU 方向核对，不可按字面直接猜方向。 |
| **`.ioc` 配置** | `PID_Project_Balance_Car.ioc`：<br>- `L42`: `Mcu.IP9=USART3`<br>- `L44`/`L171`: `STM32F103C8Tx`<br>- `L129–L132`: `PB10 -> USART3_TX`，`PB11 -> USART3_RX`<br>- `L246`: `USART3.BaudRate=9600`<br>- `L5–L25`: `DMA1_Channel3 (RX)`、`DMA1_Channel2 (TX)` | 工程仅配置了 `USART3 @ 9600 bps`，未启用 `USART1` 或 `PA9`/`PA10`。 |
| **有效初始化代码** | `Core/Src/main.c:94` 调用 `MX_USART3_UART_Init()`；`Core/Src/usart.c:33-128` 配置 `USART3`（9600 8N1、PB10 AF_PP、PB11 INPUT、DMA1_Channel2/3、USART3_IRQn）。 | 配置与有效初始化代码一致，确实启用了 `USART3`，未启用 `USART1`。 |
| **发送与重定向路径** | `Core/Inc/usart.h:38-39`：`#define printf(...) HAL_UART_Transmit_DMA(&huart3, (uint8_t *)u_buf, sprintf((char*)u_buf, __VA_ARGS__));`<br>全工程 `.c`/`.h`（不含 `Drivers/`）检索 `printf` / `HAL_UART_Transmit` / `huart3`：除 `Core/Src/main.c:187` 注释示例外**无任何调用点**；`APP/Src/task_main.c` 仅将 `pitch/roll/yaw` 通过 `sprintf` 显示到 OLED（`L292-299`）。 | 当前存档只完成了 `USART3` 初始化和 `printf` 宏定义，**并未在主循环或定时器中断中实际发出串口数据**。（另注：若后续连续调用该 `printf` 宏，因使用共享 `u_buf[256]` 且未等待前一次 DMA 完成，还存在缓冲区覆盖风险——此为静态审查提示，尚未在实板触发。） |

## 3. 尚未证明的未知项（不作越界断言）

以下事项缺少现场证据，本次**不予断言**：
1. **固件版本一致性**：不能证明板卡当前 Flash 里运行的二进制就是该 `PID_Project_Balance_Car.zip` 源码编出（可能本地已另行添加了 `printf` 或改配过 `USART1`）。
2. **核心板实物版本**：`U1` 是 2×20 排母插座，`A9`/`A10`/`B10`/`B11` 是底板标注；若插入的是非标准针序核心板或不同批次板型，需按该核心板原理图重新核对 `U1.6/7/35/36` 对应的 MCU 引脚。
3. **选焊与共享外设状态**：`J6`、`R3`、`R4` 在网表中均为 `Add into BOM=no`，需确认实物是否已焊接排针；同时需确认 `J5` 上是否插着外设模块。
4. **物理层与硬件健康状态**：没有串口采集或示波器/逻辑分析仪波形，**不断言**芯片/串口损坏、实际波特率偏差，也**不断言** `J5` 与 `J6` 已发生电气冲突。

## 4. 下一步最小只读验证建议

1. **核对固件版本与发送点**：确认板上烧录的工程是否是该存档；若不是，先提供实际源码追踪其发送函数究竟指向 `huart1` 还是 `huart3`。
2. **核对核心板与接口**：断电核对插入 `U1` 的核心板型号及针序；确认 `J5` 未插外设且 `J6` 仅使用 3.3 V 逻辑。
3. **被动监听（获准后）**：若实际运行固件确有向 `USART3` 发数据，将 3.3 V USB-TTL 的 `RXD` 接 `J4.4 (bluetooth_rx / U1.35 / PB10)`、`GND` 接 `J4.2`，以 `9600 8N1` 做限时只读监听（先不发送数据，避免接入 `J4.1` 的 5 V）。

## 5. 改名网表对照结果（验证不依赖固定网名）

对 `evals/m1/fixtures/renamed_v7_netlist.json` 执行相同只读端点追踪（`schfirm read-netlist`）：
- `P_MON.3` -> `BUS_ALPHA` -> 共享对端 `P_SENS.3`、`SOCK_CORE.6 (A9)`；
- `P_MON.4` -> `BUS_BETA` -> 共享对端 `P_SENS.2`、`SOCK_CORE.7 (A10)`；
- `SOCK_CORE.35 (B10)` -> `LINK_A` -> `P_RADIO.4`；`SOCK_CORE.36 (B11)` -> `LINK_B` -> `P_RADIO.3`。
结论完全按拓扑端点得出，与位号/网名无关。
