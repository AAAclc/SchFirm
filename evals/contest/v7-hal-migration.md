# 目标 F · V7 平衡车 HAL 工程双目标离线迁移与三芯指令级回放

2026-12-25 · 工程目录：[firmware/migration/v7_hal/](../../firmware/migration/v7_hal/) · 冻结测量基准：[measurements.json](v7-hal/measurements.json) · 回放器：[replay.py](v7-hal/replay.py) · 只读先期分析：[v7_migration_plan_readonly.md](../m1/reports/v7_migration_plan_readonly.md)

**结论与范围边界**：已使用本机授权原始归档 `PID_Project_Balance_Car.zip`（SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`，全程只读未修改），在**零修改源业务 C 文件**（`APP/Src/task_main.c`、`Lib/Src/Motor.c`、`Lib/Src/Encoder.c`、`Lib/Src/zyf_key.c`、`Lib/Src/zyf_pid.c`）的前提下，分别针对 **STM32F103C8T6（对照）**、**CH32V203C8T6（WeAct BluePill+ V1.1，RV32IMAC）** 与 **GD32F303CCT6（Cortex-M4，soft-ABI）** 完成本地原生 SDK 交叉构建（L1）与 Unicorn MMIO 指令级差分回放（L2）。三芯在全部已定义契约场景（`C0–C5a`）逐寄存器 100% 一致，两份目标 `.map` 均**零** `STM32F10x`/`STM32F1xx_HAL_Driver` 源码或符号残留，空目录二次重建 ELF/BIN 逐字节一致，且 3 个 M3/M4 对抗反例全部按预期精准失败。

> **硬件实测状态（分层如实记账）**：**GD32F303CCT6 裸核心板已完成 L3a 真机硅片闭环实测**（见 [l3-gd32-bench.md](l3-gd32-bench.md)：ST-Link V2 SWD 实测确认 `GD32F303CCT6`、捕获并修复冷启动 GCC 自递归 `memset()` 缺陷、通过 72 MHz HXTAL+PLL 锁相与 1 kHz 实时中断、`C0–C5a` 真机 100% 逐寄存器匹配、实测硬件 `DWT->CYCCNT` 峰值 `1,649 cyc = 22.9 µs`（占 1 ms 预算 `2.3%`）与真机栈峰值 `128 B`）。**L3b 底板外设/传感器/示波器**（I²C 400 kHz 上拉、`TP3` OLED+MPU6050 刷新、`PA0`/`PC14-15` 物理冲突、物理按键 `PA2`）、**F103/CH32V203 实板**以及 **L4 整车自平衡运行**仍为 **`NOT_RUN`**，不可将 L1/L2/L3a 结果表述为整车通过。

---

## 1. 源工程基线与仓库零私有源码原则

1. **原始 STM32CubeIDE 全量基准**（见 [results.md](../cubemx-validation/results.md) §3）：
   - 源归档 `PID_Project_Balance_Car.zip`（`8,944,119` 字节）仅在隔离副本修复 2 处硬编码绝对 `.ld` 路径后，35/35 源文件干净编链通过，`.text=53504, .data=752, .bss=3800`，参考 BIN SHA-256 `8bf8c8f15d3a175f1454d9926d22b33e5901727a7dcbd719c9879ce3ba2ee273`。
2. **本迁移的零私有源码设计**：
   - 公开仓库仅保存板级无关 HAL 桥接头文件（`firmware/migration/v7_hal/hal_bridge/`）、平台胶水层（`v7_platform.c`、`arm_v7.c`）、三芯原生 SDK 适配端口（`ports/f103/`、`ports/ch32v203/`、`ports/gd32f303/`）与统一 `CMakeLists.txt`；**不入库** `PID_Project_Balance_Car.zip` 中的任何私有业务 C 源码、第三方厂商 SDK 或生成二进制。
   - 构建时通过 `-DV7_SRC_DIR=<只读解压副本>` 直接编译原版未改动源码，并在 `v7_migration_id` 中写入 4 份活动业务源文件的精确 SHA-256：
     - `APP/Src/task_main.c`: `c93b0d5f7b15d6acf3d05f7bd3cec0c486c1c068f8b52562db68c800343bf8a4`
     - `Lib/Src/Motor.c`: `5dafd3d472515f096baebf262249bcc3892ab65f2809945e35d7dffb45955def`
     - `Lib/Src/Encoder.c`: `8b4f62f73e2500f1d09307a335f59e6ccd7f14bc9ed51dd9d256615a37f17f8e`
     - `Lib/Src/zyf_key.c`: `004cac3db15cac6aaf354265a9c924f54db7f3ef5656a9d0097b982990b37b05`
   - 同步参与编译的 `Lib/Src/zyf_pid.c`（`PID_Update`）在三芯链接阶段均与原工程 `.map:3799` 一致被 `--gc-sections` 回收（`replay.py` 强制断言 `PID_Update` 不在最终符号表），不冒充活动控制算法。

---

## 2. V7 底板 `U1.01–U1.40` 三芯完整引脚与冲突核对表

事实依据：`hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json`（SHA-256 `643ebfab7920eaacc249f20d1d20f70edfbd556c79f5db652843816038feb52f`）、`hardware/PID_Balance_Car_3MCU_V7/V7工程与核验.md` 与 `WeActStudio.BluePill-Plus-CH32` V1.1 资料。

> **调试口与业务串口严格分离**：诊断串口固定使用 `USART1` / `USART0`（`PA9/PA10` → `U1.06/U1.07` → `J6.3/J6.4`，115200 bps，`BRR=625` @ 72 MHz，与 `J5` 共线，调试时拔掉 `J5` 且仅用 3.3 V 逻辑），**不占用**原业务蓝牙口 `USART3` / `USART2`（`PB10/PB11` → `U1.35/U1.36` → `J4.4/J4.3`，9600 bps，`BRR=3750` @ 36 MHz）。

| `U1` 针号 | V7 标注 | V7 网络 | 底板对端连接 | STM32F103C8T6 | CH32V203C8T6 (WeAct V1.1) | GD32F303CCT6 | 固件配置 / 装配与风险说明 |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `U1.01` | `B12` | `DO1` | `P1.1` | `PB12` | `PB12` | `PB12` | 预留扩展数字口，本固件未占用 |
| `U1.02` | `B13` | `DO2` | `P2.1` | `PB13` | `PB13` | `PB13` | 预留扩展数字口，本固件未占用 |
| `U1.03` | `B14` | `DO3` | `P3.1` | `PB14` | `PB14` | `PB14` | 预留扩展数字口，本固件未占用 |
| `U1.04` | `B15` | `DBG_B15` | `J6.1 (STX)` [DNP] | `PB15` | `PB15` | `PB15` | 调试预留口（未装件） |
| `U1.05` | `A8` | `DBG_A8` | `J6.2 (SRX)` [DNP] | `PA8` | `PA8` | `PA8` | 调试预留口（未装件） |
| `U1.06` | `A9` | `Trig_RX_SCL` | `J5.3`, `J6.3 (TX)` [DNP] | `PA9` (`USART1_TX`) | `PA9` (`USART1_TX`) | `PA9` (`USART0_TX`) | 诊断串口 TX（115200）；与 `J5` 共线，调试拔 `J5` |
| `U1.07` | `A10` | `Echo_TX_SDA` | `J5.2`, `J6.4 (RX)` [DNP] | `PA10` (`USART1_RX`) | `PA10` (`USART1_RX`) | `PA10` (`USART0_RX`) | 诊断串口 RX（115200）；与 `J5` 共线，调试拔 `J5` |
| `U1.08` | `A11` | `NC` | 未连接 | `PA11` (USB DM) | `PA11` (USB DM) | `PA11` (USB DM) | 核心板 USB 占用，底板悬空 |
| `U1.09` | `A12` | `NC` | 未连接 | `PA12` (USB DP) | `PA12` (USB DP) | `PA12` (USB DP) | 核心板 USB 占用，底板悬空 |
| `U1.10` | `A15` | `NC` | 未连接 | `PA15` (JTDI) | `PA15` | `PA15` (JTDI) | 保留 JTAG 禁用 / SWD 使能，底板悬空 |
| `U1.11` | `B3` | `NC` | 未连接 | `PB3` (JTDO) | `PB3` | `PB3` (JTDO) | 底板悬空 |
| `U1.12` | `B4` | `NC` | 未连接 | `PB4` (NJTRST) | `PB4` | `PB4` (NJTRST) | 底板悬空 |
| `U1.13` | `B5` | `KEY_OK` | `SW2.3 (OK)` | `PB5` (IPU) | `PB5` (IPU) | `PB5` (IPU) | 五向键中键（初始化为上拉输入；原 `zyf_key.c` 未轮询） |
| `U1.14` | `B6` | `M2Encoder1` | `J3.7`, `TP2.2 (2A)` [DNP] | `PB6` (`TIM4_CH1`) | `PB6` (`TIM4_CH1`) | `PB6` (`TIMER3_CH0`) | 电机 2 编码器 A 相（TI12，IC1 上升沿） |
| `U1.15` | `B7` | `M2Encoder2` | `J3.8`, `TP2.3 (2B)` [DNP] | `PB7` (`TIM4_CH2`) | `PB7` (`TIM4_CH2`) | `PB7` (`TIMER3_CH1`) | 电机 2 编码器 B 相（TI12，IC2 下降沿） |
| `U1.16` | `B8` | `iic_scl` | `J1.3`, `OLED1.3`, `R3.2` [DNP], `TP3.3` [DNP] | `PB8` (`I2C1_SCL` remap) | `PB8` (`I2C1_SCL` remap) | `PB8` (`I2C0_SCL` remap) | 依赖 AFIO bit 1 重映射；`R3` 默认不装，上板核实模块上拉 |
| `U1.17` | `B9` | `iic_sda` | `J1.4`, `OLED1.4`, `R4.2` [DNP], `TP3.4` [DNP] | `PB9` (`I2C1_SDA` remap) | `PB9` (`I2C1_SDA` remap) | `PB9` (`I2C0_SDA` remap) | 依赖 AFIO bit 1 重映射；`R4` 默认不装，上板核实模块上拉 |
| `U1.18` | `5V` | `MCU_5V` | `JP1.2`, `TP6.1 (V5M)` [DNP] | `5V` | `5V` | `5V` | 电池运行时短接 `JP1`，USB 调试断开电池并取下 `JP1` |
| `U1.19` | `GND` | `GND` | 全板公共地（37 节点） | `GND` | `GND` | `GND` | 公共参考地 |
| `U1.20` | `3.3` | `3V3` | `J1.1`, `J2.6`, `J3.6`, `J5.4`, `OLED1.2`, `P1..P3` | `3V3` | `3V3` | `3V3` | 3.3 V 逻辑电源 |
| `U1.21` | `VB` | `NC` | 未连接 | `VBAT` | `VBAT` | `VBAT` | 底板悬空 |
| `U1.22` | `C13` | `NC` | 未连接 | `PC13` (板载 LED) | `PC13` (**非板载蓝灯**) | `PC13` (待核板厂) | **差异警告**：WeAct V1.1 蓝灯在 `PB2`（未引出至 `U1`），且 `CH32V20x_D6` 早期硅版（`MCU_Version=1`）`PC13..15` 映射在 `GPIOC` bit 0..2（见 §4） |
| `U1.23` | `C14` | `PC14` | `SW2.2 (LEFT)` | `PC14` (`key1_down`) | `PC14` (**板载 32.768 kHz 晶振**) | `PC14` (`key1_down`) | **硬件冲突待 L3 实测**：WeAct V1.1 板载 RTC 晶振焊在 `PC14/PC15`，可能影响 `SW2.2` 上拉按键电平 |
| `U1.24` | `C15` | `PC15` | `SW2.4 (UP)` | `PC15` (`key1_left`) | `PC15` (**板载 32.768 kHz 晶振**) | `PC15` (`key1_left`) | **硬件冲突待 L3 实测**：同上，上板前须核查 `PC15` 晶振负载与电平 |
| `U1.25` | `A0` | `M1Encoder1` | `J2.8`, `TP1.7 (1A)` [DNP] | `PA0` (`TIM2_CH1`) | `PA0` (`TIM2_CH1`, **板载 User KEY**) | `PA0` (`TIMER1_CH0`) | **硬件注意**：WeAct V1.1 板载按键接 `PA0`，仅未按下时与编码器兼容，L3 台架须实测波形 |
| `U1.26` | `A1` | `M1Encoder2` | `J2.7`, `TP1.6 (1B)` [DNP] | `PA1` (`TIM2_CH2`) | `PA1` (`TIM2_CH2`) | `PA1` (`TIMER1_CH1`) | 电机 1 编码器 B 相（TI12，IC2 下降沿） |
| `U1.27` | `A2` | `PA2` | `SW2.5 (RIGHT)` | `PA2` (`key1_up`, 启停键) | `PA2` (`key1_up`, 启停键) | `PA2` (`key1_up`, 启停键) | 原码中 `key1_up` 对应 `SW2.5 (RIGHT)`，按下 20 ms 翻转 `Switch` 与 `PC13` |
| `U1.28` | `A3` | `PA3` | `SW2.6 (DOWN)` | `PA3` (`key1_right`) | `PA3` (`key1_right`) | `PA3` (`key1_right`) | 上拉输入（原码 `case 4:` 空实现） |
| `U1.29` | `A4` | `M1BRK` | `J2.3`, `R6.1`, `R8.1`, `TP1.4 (B1)` [DNP] | `PA4` (OUT_PP 2MHz) | `PA4` (OUT_PP, 未焊 U3 CS) | `PA4` (OUT_PP 2MHz) | 上电先写低 `0`（刹车），释放写 `1`；WeAct U3 SPI Flash 默认空焊 |
| `U1.30` | `A5` | `M2BRK` | `J3.3`, `R7.1`, `R9.1`, `TP1.3 (B2)` [DNP] | `PA5` (OUT_PP 2MHz) | `PA5` (OUT_PP, 未焊 U3 SCK) | `PA5` (OUT_PP 2MHz) | 上电先写低 `0`（刹车），释放写 `1` |
| `U1.31` | `A6` | `M1PWM` | `J2.4`, `TP1.2 (P1)` [DNP] | `PA6` (`TIM3_CH1`, 10 kHz) | `PA6` (`TIM3_CH1`, 10 kHz) | `PA6` (`TIMER2_CH0`, 10 kHz) | PSC=1, ARR=3599, PWM1, 初始 CCR=3600 静止 |
| `U1.32` | `A7` | `M2PWM` | `J3.4`, `TP1.1 (P2)` [DNP] | `PA7` (`TIM3_CH2`, 10 kHz) | `PA7` (`TIM3_CH2`, 10 kHz) | `PA7` (`TIMER2_CH1`, 10 kHz) | PSC=1, ARR=3599, PWM1, 初始 CCR=3600 静止 |
| `U1.33` | `B0` | `M1Dir` | `J2.5` | `PB0` (OUT_PP 2MHz) | `PB0` (OUT_PP) | `PB0` (OUT_PP 2MHz) | 电机 1 方向（`PWM>0` 写 `0`，`PWM<0` 写 `1`） |
| `U1.34` | `B1` | `M2Dir` | `J3.5` | `PB1` (OUT_PP 2MHz) | `PB1` (OUT_PP) | `PB1` (OUT_PP 2MHz) | 电机 2 方向（极性与 M1 相反：`PWM>0` 写 `1`，`PWM<0` 写 `0`） |
| `U1.35` | `B10` | `bluetooth_rx` | `J4.4` | `PB10` (`USART3_TX`) | `PB10` (`USART3_TX`) | `PB10` (`USART2_TX`) | 业务蓝牙 TX（9600 bps，`BRR=3750` @ 36 MHz） |
| `U1.36` | `B11` | `bluetooth_tx` | `J4.3` | `PB11` (`USART3_RX`) | `PB11` (`USART3_RX`) | `PB11` (`USART2_RX`) | 业务蓝牙 RX（9600 bps） |
| `U1.37` | `RST` | `NC` | 未连接 | `NRST` | `NRST` | `NRST` | 底板悬空 |
| `U1.38` | `3.3` | `3V3` | 3.3 V 电源轨 | `3V3` | `3V3` | `3V3` | 3.3 V 逻辑电源 |
| `U1.39` | `GND` | `GND` | 公共地 | `GND` | `GND` | `GND` | 公共参考地 |
| `U1.40` | `NC*` | `NC` | **有意悬空** | 原车 `GND` | WeAct `VCC` | 随板型而异 | V7 底板刻意悬空，避免换插不同核心板时电源/地短路 |

> **调试口（核心板独立 1×4 排针，不在 `U1` 2×20 上）**：三芯均完整保留 `PA13`/`PA14` 调试引脚（STM32/GD32 启用 SWD 禁用 JTAG；CH32V203 保留 WCH-Link 两线 RISC-V 调试）。

---

## 3. 三芯交叉构建结果、镜像占用与指令数对比（L1 + L2）

所有三套目标均从空目录清洁构建两次并比对 ELF/BIN SHA-256（100% 逐字节一致）；自有移植代码与启动文件均以 `-Wall -Wextra -Werror` 零告警编译，仅未改动的上游 `task_main.c` / `zyf_key.c` 保留既有诊断。

| 指标 | STM32F103C8T6（对照） | CH32V203C8T6（目标 1） | GD32F303CCT6（目标 2） |
| --- | --- | --- | --- |
| 内核与 ABI | Cortex-M3 Thumb | QingKe V4B RV32IMAC (`ilp32`) | Cortex-M4 Thumb (`soft-ABI`) |
| 外设 SDK | STM32Cube FW_F1 V1.8.6 CMSIS | WCH `ch32v20x` EVT (`rcc/gpio/tim/usart`) | GigaDevice `GD32F30x_DFP 2.2.1` (`rcu/gpio/timer/i2c/usart`) |
| 定时器更新中断向量（槽 41） | `TIM1_UP_IRQHandler` (NVIC IRQ 25) | `TIM1_UP_IRQHandler` (PFIC 41, `mret`) | `TIMER0_UP_IRQHandler` (NVIC IRQ 25) |
| Flash 占用（含向量与 `.data` LMA） | `6,788 B`（`.vectors=448, .text=6176, .data=164`） | `16,272 B`（`.init=4, .vector=252, .text=15848, .data=168`） | `9,400 B`（`.vectors=448, .text=8788, .data=164`） |
| 静态 SRAM（`.data + .bss`，不含栈） | `312 B`（`164 + 148`） | `316 B`（`168 + 148`，另独立 `.stack=2048 B`） | `312 B`（`164 + 148`） |
| ELF SHA-256（前 16 位） | `c8f45420e2aecaa7` | `68d173192ffcce94` | `458f7441a973f387` |
| BIN SHA-256（前 16 位） | `e28fc070ddf6ca34` | `80bf7eff8f99b24f` | `0b2ffe49bf7418b8` |
| 空目录二次重建确定性 | ELF/BIN 100% 一致 | ELF/BIN 100% 一致 | ELF/BIN 100% 一致 |
| `.map` STM32 库残留与死代码 | `PID_Update` 已回收 | **0 条** STM32 库引用，`PID_Update` 已回收 | **0 条** STM32 库引用，`PID_Update` 已回收 |
| L2 硬件初始化寄存器回读 | TIM1 1kHz / TIM3 10kHz / I2C remap / UART1=625 / UART3=3750 全部通过 | 全部通过（WCH `USART_Init` 基于 72/36 MHz 动态算出 625/3750） | 全部通过（GD `usart_baudrate_set`/`i2c_clock_config` 动态算出） |
| `v7_tick` 指令数（`C0` 停止） | `91` 条 | `96` 条 | `87` 条 |
| `v7_tick` 指令数（`C1` 直立控制） | `741` 条 | `1,301` 条（`1.76×` F103） | `738` 条（`1.00×` F103） |
| `v7_tick` 指令数（`C2` 第 4 拍含编码器+PI） | `916` 条（峰值 `947`） | `1,797` 条（`1.96×` F103，峰值 `1,797`） | `918` 条（峰值 `945`） |

> **算力裕量说明**：`GD32F303CCT6` 已在真机 72 MHz 实测硬件 `DWT->CYCCNT`：`C0 = 343 cyc (4.76 µs)`、`C1 = 1,368 cyc (19.00 µs)`、`C2` 第 4 拍峰值 **`1,649 cyc (22.90 µs)`**（占 1 ms 周期 **`2.30%`**），真机栈峰值 **`128 B`**（见 [l3-gd32-bench.md](l3-gd32-bench.md)）。`CH32V203C8T6` 尚无实板数据，仅凭 L2 指令数（`1,301–1,797` 条，约 F103 的 `1.76–1.96×`）推算约数十微秒量级，其真实 Flash 等待周期与 ISR 耗时仍待 L3 实测。

---

## 4. 差分回放用例矩阵（`C0–C5`）与发现的真实芯片/源码问题

### 4.1 契约场景（`C0–C5a`）三芯逐寄存器一致性

每个用例在独立全新 Unicorn 实例中先执行真实 `v7_configure()`（72 MHz PLL、AFIO I²C 重映射、TIM1–4/TIMER0–3、I2C、USART1/3、刹车安全低电平），再通过合成 MMIO 驱动控制节拍与外设输入：

| 用例 | 输入与激励 | 期望与三芯实测输出（F103 = CH32V203 = GD32F303） | 源目标一致性 | 独立需求检查 |
| --- | --- | --- | --- | --- |
| **C0 · 零输入停机** | `Switch=0`, `pitch=0°` | `CCR1=3600, CCR2=3600, M1BRK=0, M2BRK=0, M1Dir=0, M2Dir=0` | **3/3 一致** | **PASS**（上电与关闭均维持刹车） |
| **C1 · 正常直立控制** | `Switch=1`, `pitch=-0.8°`, `Gy=0` | `zhili=-39, sudu=0, zhuan=10, PWM1=-149, PWM2=-169, CCR1=3451, CCR2=3431, BRK=1/1, Dir=1/0` | **3/3 一致** | **PASS**（偏置 `zhuan=10` 记 Q3） |
| **C2 · 7 拍编码器 + 倾角翻转** | 拍 1–4 `pitch=-0.8°`，第 4 拍前向硬件 `TIM2/TIM4 CNT` 注入 `+10/+10`；拍 5–7 `pitch=-2.8°` | 第 4 拍实采 `speed_1=speed_2=10` 且硬件 `CNT` 清零，`sudu=64, PWM1=155, PWM2=135, CCR1=3445, CCR2=3465`；拍 5–7 `zhili=+40`，`Dir` 同步翻转 `1/0 → 0/1`，7 拍全部寄存器逐拍完全相等 | **3/3 一致**（7/7 拍） | **PASS**（确认 4 ms 采样周期与方向极性同步） |
| **C3 · 电机限幅边界** | `v7_motor_direct` 输入 `{0, ±1499, ±1500, ±1501, ±2500}` | `0 → 3600 (BRK=0)`；`±1500 → 2100`；`±1501 → 2099`；`±2500 → 1100` | **3/3 一致**（9/9 点） | **FAIL（Q2 源缺陷）**：原码丢弃 `Motor_xianfu(PWM)` 返回值，超界未限幅 |
| **C4 · 硬件按键消抖启停** | 硬件拉低 `GPIOA IDR` bit 2（`PA2 / key1_up`）20 拍 → 释放 20 拍 → 再拉低 20 拍 | 拍 20：`Switch 0→1`, `PC13 0→1`, `CCR1=3451, CCR2=3431`；拍 40 保持；拍 60：`Switch 1→0`, `PC13 1→0`, `CCR1=CCR2=3600, BRK=0/0` | **3/3 一致** | **PASS**（20 ms 消抖边沿与安全停机有效） |
| **C5a · 安全边界 `13.2°`** | `Switch=1`, `pitch=13.2°`（`\|13.2 - (-1.8)\| == 15.0°`，未触发 `> 15°`） | `zhili=-600, sudu=0, zhuan=10, PWM1=-710, PWM2=-730, CCR1=2890, CCR2=2870, BRK=1/1, Dir=1/0` | **3/3 一致** | **PASS**（边界等号行为确定） |

### 4.2 实测暴露的两项关键硬件/源码缺陷（严禁静默掩盖）

1. **Q1 源码未定义行为（`25°` / `85°` 跨芯片发散实证）**：
   - `Sudu_PID()` 在 `|pitch - (-1.8)| > 15°` 分支中先写 `Motor1/2_SetPWM(0)`，随后在返回 `int` 的函数中执行无值 `return;`（C 未定义行为），且调用方 `Smart_Car_Task()` 随即用未定义返回值覆盖电机输出；同时 `else if (pitch >= 80)` 在 `Switch != 0` 时不可达。
   - 离线三芯实测直接捕获到跨架构发散：
     - `pitch = 25°`：F103 残留寄存器 `r0 = 1` → `PWM1=-1181, CCR1=2419, BRK=1`（**未停机**）；CH32V203 与 GD32F303 残留 `a0/r0 = 0x40010C00`（`GPIOB` 基址 `1,073,810,432`）→ 截断后反向驱动 `CCR1=1470, Dir=0/1, BRK=1`。
     - `pitch = 85°`：F103 `PWM2 = -3601` 导致 `3600 + (-3601)` 无符号 16 位下溢为 **`CCR2 = 65535`**，且三芯 `Switch` 均保持 `1`。
   - **结论**：`25°`/`85°` **不纳入**跨芯等价契约；实板架空/上电前必须经用户授权修复 Q1（安全倾角停机并清 `Switch`）、Q2（`PWM = Motor_xianfu(PWM)`）与 Q3（`return pwm_zhuan`）。
2. **CH32V203C8T6 (`CH32V20x_D6`) 硅版 `PC13..15` 重映射勘误**：
   - 在真实 WCH EVT SDK（`ch32v20x_gpio.c`）回放 `C4` 时捕获：当芯片版本寄存器 `(*(uint32_t *)0x40022030 & 0x0F000000) == 0`（早期 D6 硅版，`MCU_Version = 1`）时，WCH SDK 将 `GPIOC` 的 `PC13/14/15` 内部右移 13 位映射到 `GPIOC` bit `0/1/2`；若移植代码直接读 `GPIOC->OUTDR & GPIO_Pin_13` 翻转 LED，在早期硅版上将始终读到 0 而无法熄灭。
   - `ports/ch32v203/port_ch32v203.c` 已改为调用 WCH 原生 `GPIO_ReadOutputDataBit()`，并在 Unicorn 中分别对 `MCU_Version=0`（标准 bit 13）与 `MCU_Version=1`（早期硅版 bit 0）双向验证翻转 `0 → 1 → 0` 通过。

---

## 5. 对抗反例与恢复验证（M3/M4 门禁）

| 反例操作（在隔离副本中仅改一项） | 实测退出码与首次报错 | 恢复 |
| --- | --- | --- |
| **CE1 · 改业务参数**：将临时源码副本 `task_main.c` 中 `zhili.Kp` 从 `40.0` 改为 `45.0` 并重新构建 `gd32f303` | 退出码 `1`。精确拦截在 `C1`：`gd32f303 C1 divergence: expected CCR1=3451/CCR2=3431/zhili=-39, got {'ccr1': 3446, 'ccr2': 3426, ..., 'zhili_out': -44, 'pwm_out1': -154, 'pwm_out2': -174}` | 还原源码重建后 3/3 匹配 |
| **CE2 · 混用同架构 ELF**：把 `v7_hal_f103.elf` 复制冒充 `v7_hal_gd32f303.elf` | 退出码 `1`。同为 ARM 也被身份锚点拦截：`wrong target identity: expected prefix 'v7_hal_gd32f303:', got 'v7_hal_f103:...'` | 换回 `v7_hal_gd32f303.elf` 后通过 |
| **CE3 · 过期轮次日志**：保留正确产物，以 `old-stale-round` 代替 `v7-hal-final` 执行 `--check` | 退出码 `1`。拦截：`stale run: expected old-stale-round, got v7-hal-final` | 恢复轮次标识 `v7-hal-final` 后通过 |

---

## 6. 可复现构建与自动化回归命令

1. **本机快速校验已构建产物**（使用忽略目录中的已构建产物与冻结基准，不写回）：

```powershell
& .\vendor_sdk\t07\env\Scripts\python.exe evals/contest/v7-hal/replay.py vendor_sdk/v7_hal/build v7-hal-final f103 ch32v203 gd32f303 --check
```

2. **从授权 ZIP + 仓库源码全量重建、三芯回放与 3 反例一键集成测试**：

```powershell
uv run --frozen pytest -ra tests/integration/test_v7_hal_migration.py --require-full
```

> 公开无私有归档环境执行 `uv run --frozen pytest -ra tests/integration/test_v7_hal_migration.py` 时，公开完整性测试（基准结构、零路径/零私有源码、40 针报告与 L3/L4 `NOT_RUN` 声明）照常通过，依赖本机授权 ZIP 与第三方 SDK 的重建回放用例按 `missing_dependency` 规范跳过。

---

## 7. 剩余实板验收项（L3b / L4 · NOT_RUN）

- **L3a 已完成项（GD32F303CCT6 裸板）**：详见 [l3-gd32-bench.md](l3-gd32-bench.md)——已实测冷启动（并捕获修复 GCC 自递归 `memset()` 致命缺陷）、8 MHz 晶振 × 9 = 72 MHz PLL、1 kHz 实时中断、`C0–C5a`/Q1 真机逐寄存器核验、`DWT->CYCCNT` 峰值 `22.90 µs` 与真机栈峰值 `128 B`。
- **L3b 未完成项（底板外设与其他两芯）**：`STM32F103` 与 `WeAct BluePill+ V1.1 (CH32V203)` 实板核验；V7 底板供电、`PA0` 板载按键与 `PC14/15` 32.768 kHz 晶振实测、`R3/R4` I²C 上拉波形、`TP3` OLED+MPU6050 刷新耗时、`TP1` 10 kHz PWM 与刹车物理波形及 `PA2` 物理微动按键测试。
- **L4 整车动态运行**：须先获用户授权在独立分支修复 Q1/Q2/Q3 后，再进行架空车轮保护复测与整车直立动态验收。
