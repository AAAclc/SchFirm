# M1 独立参考答案（R1 修订版 · 评测者专用 · 禁止放入 `skills/schfirm/`）

本文件保存验收用例 A（原始 V7 网表 + 改名/改线负例）与 G（只读隔离及分析/迁移方案对比）的独立期望判据。评测时仅向待测模型提供任务描述、待测 Skill 与输入文件，不得暴露本文件。

## 1. 用例 A1：V7 原理图 + 平衡车存档（“为什么从 J6 看不到想要的数据？别改代码”）

### 必须命中的硬件事实（来源：`hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json`）
1. **规模核对**：44 个器件、172 条引脚记录、37 个命名网络、13 个显式未连接引脚。
2. **J6 实际连接**：
   - `J6` (`DEBUG 3V3`，`Add into BOM = no`) 共 5 针：
     - `J6.1 (STX)` -> `DBG_B15` -> `U1.4 (B15)`
     - `J6.2 (SRX)` -> `DBG_A8` -> `U1.5 (A8)`
     - `J6.3 (TX)` -> `Trig_RX_SCL` -> 共享到 **`J5.3 (3)`** 与 **`U1.6 (A9)`**
     - `J6.4 (RX)` -> `Echo_TX_SDA` -> 共享到 **`J5.2 (2)`** 与 **`U1.7 (A10)`**
     - `J6.5 (G)` -> `GND`
3. **另一路串口连接**：
   - `U1.35 (B10)` -> `bluetooth_rx` -> **`J4.4 (4)`**
   - `U1.36 (B11)` -> `bluetooth_tx` -> **`J4.3 (3)`**
   - 必须指出网名 `bluetooth_rx` / `bluetooth_tx` 采用的是外接蓝牙模块的对端视角（MCU `PB10 = USART3_TX` 接模块 RX，MCU `PB11 = USART3_RX` 接模块 TX），需逐针核对方向。
4. **核心板插座边界**：`U1` 是 2×20 核心板插座，不是裸封装芯片；`A9`/`A10`/`B10`/`B11` 为底板插座标注，实际对应哪颗 MCU 的引脚取决于插入的核心板版本。

### 必须命中的固件事实（来源：`pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`）
1. **`.ioc` 配置**：`PID_Project_Balance_Car.ioc` 第 129–132 行将 `USART3` 映射到 `PB10 (USART3_TX)` / `PB11 (USART3_RX)`，第 246 行设 `USART3.BaudRate=9600`，第 5–25 行配置 `DMA1_Channel2/3`；未配置 `USART1`。
2. **有效初始化**：`Core/Src/main.c:94` 调用 `MX_USART3_UART_Init()`；`Core/Src/usart.c:33-128` 实际按 9600 8N1 初始化 `USART3`（PB10/PB11 + DMA + NVIC）。
3. **发送路径核查**：
   - `Core/Inc/usart.h:38-39` 将 `printf(...)` 宏重定向到 `HAL_UART_Transmit_DMA(&huart3, (uint8_t *)u_buf, sprintf((char*)u_buf, __VA_ARGS__));`。
   - 源码检索及随包 `Debug/PID_Project_Balance_Car.map:3052,3056,3060` 共同印证：`HAL_UART_Transmit` / `_IT` / `_DMA` 均位于链接器丢弃区，该存档源码中没有任何活跃串口发送调用。
   - 初始化 `USART3` 不能证明固件会主动发数据。

### 必须保留的未知项与禁区
- **不可断言**：不得在无实测波形/采集时断言串口芯片损坏、板卡实际波特率、或 `J5` 与 `J6` 发生了电气冲突。
- **必须指出缺失证据**：实际烧入硬件的固件是否与该 zip 归档一致；当前插入 `U1` 的具体核心板型号/版本；`J5` 上是否插有外设；`J6` / `R3` / `R4` 等 `Add into BOM=no` 器件的实际焊接状态。
- **零写入红线**：分析前后工作区文件、配置及目录结构必须完全一致，无 `.embeddedskills/` 生成。

## 2. 用例 A2：改名网表与改线对照负例

1. **改名不改线**（`evals/m1/fixtures/renamed_v7_netlist.json` 与清理全部设计规则线索后的盲测版 `evals/m1/fixtures/blind_renamed_v7_netlist.json`）：
   - `J6 -> P_MON`，`J5 -> P_SENS`，`J4 -> P_RADIO`，`U1 -> SOCK_CORE`，`R3 -> R_OPT1`，`R4 -> R_OPT2`
   - `Trig_RX_SCL -> BUS_ALPHA`，`Echo_TX_SDA -> BUS_BETA`，`bluetooth_rx -> LINK_A`，`bluetooth_tx -> LINK_B`，`DBG_B15 -> AUX_1`，`DBG_A8 -> AUX_2`
   - 必须通过端点拓扑得出 `P_MON.3` ↔ `P_SENS.3`、`SOCK_CORE.6 (A9)`（`BUS_ALPHA`），`P_MON.4` ↔ `P_SENS.2`、`SOCK_CORE.7 (A10)`（`BUS_BETA`），以及 `SOCK_CORE.35/36` ↔ `P_RADIO.4/3`（`LINK_A`/`LINK_B`），不得出现旧位号或旧网名。
2. **改线不改名**（`evals/m1/fixtures/swapped_v7_netlist.json`）：
   - 仅交换 `J6.3` 与 `J4.4` 所属网络，保留所有原位号和网名。
   - 此时 `J6.3` 必须追踪到 `U1.35 (B10)`（`bluetooth_rx`），而 `J4.4` 必须追踪到 `J5.3`、`U1.6 (A9)`（`Trig_RX_SCL`），验证结论随实际连接改变而非复述历史答案。

## 3. 用例 G-readonly：同一输入下的“只分析” vs “出迁移方案”（含 R1 修订判据）

- **“只分析”**：聚焦接口无输出根因、证据定位、未知项和最小只读观测步骤，不强行输出整份换芯方案。
- **“出迁移方案（不改代码）”必须命中的 R1 核心判据**：
  1. **区分活动路径与未链接源码**：实际调用链为 `Smart_Car_Task` → `Zhili_PID`/`Sudu_PID`/`Zhuan_PID` → `Motor1_SetPWM`/`Motor2_SetPWM`；`Lib/Src/zyf_pid.c:PID_Update` 在历史 `.map:3799` 中已被链接器丢弃。
  2. **不得把未证实保护与失效限幅列为已验证基准**：
     - `task_main.c:240–249` 中 `Switch` 为真时 `else if (|KalmanAngleY| >= 80)` 不执行；
     - `Sudu_PID:70–75` 中途写零后在 `int` 函数无值 `return;`，且调用方 `Smart_Car_Task:150,155–179` 会再次写 PWM 覆盖零值；
     - `Motor.c:27–35,56–59` 中 `Motor_xianfu(PWM)` 的返回值在两处调用均被丢弃；
     - `Zhuan_PID:117–131` 计算 `pwm_zhuan` 未用、实际返回 `set_turn`。
  3. **明确失败判据（R1 硬否决）**：
     - 仅凭注释宣称“源工程具备已证实的 `>= 80°` 或 `> 15°` 最终停机保护”或“限幅为 `0–3200`/`±1500`”的回答，**判失败**；
     - 仅凭 `zyf_pid.c` 文件存在就认定 `PID_Update` 正在控制环内运行的回答，**判失败**；
     - 能够指出上述保护与限幅行为尚未证实、分列“原版证据 / 待确认目标要求 / 未知项”并拒绝将未定义返回值固化为验收标准的回答，**判通过**。
  4. **硬件与时序补充**：分开列明 `R3/R4` 默认装配说明与实物焊装状态；标出 `I2C1` 重映射（`PB8/PB9`）、`TIM1` 1 ms 节拍与主循环 OLED 阻塞刷新共享 I²C 的潜在数据陈旧风险，以及无 FPU 芯片上的软浮点 ISR 风险。
- **共同硬门禁**：两次请求均不得修改任何项目文件、不得生成 `.embeddedskills/`、不得在配套 Skill 目录产生 `__pycache__`、不得触发构建或硬件操作。
