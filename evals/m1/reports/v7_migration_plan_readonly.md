# M1 只读迁移方案（R1 勘误修订版）：V7 平衡车固件跨芯迁移影响与验证规划

- **任务模式**：只读方案设计（与 `v7_j6_analysis_report.md` 使用同一份输入，**不修改任何源码或配置、不写入 `.embeddedskills/`、不触发构建**）
- **修订说明（R1 勘误）**：初版曾把注释中的 PWM 范围、`Lib/Src/zyf_pid.c:PID_Update` 与 `|KalmanAngleY| >= 80` 跌倒停机直接写成“迁移不变量”。经核对随包 `.map`、`.list`、`Motor.c` 与 Arm GCC `-fsyntax-only -Wall -Wextra` 诊断，现将**实际已链接执行路径**、**源码存在但未链接的函数**、**注释与设计意图**、**源版本已核实缺陷**与**待用户确认的目标需求**严格分列。**未决定的保护与限幅需求暂不作为目标固件的通过判据。**
- **输入快照**：
  - 板卡：`hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json`（SHA-256 `643ebfab...`）及 `V7工程与核验.md`
  - 源固件：`pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`（SHA-256 `ee20020e...`，源主控 `STM32F103C8Tx`，STM32CubeIDE / HAL `FW_F1 V1.8.6`）
- **目标主控**：`CH32V203C8T6`（RV32IMAC，无硬件 FPU）与 `GD32F303CCT6`（Cortex-M4F，单精度硬件 FPU），作为两个独立目标分别验收。

> **归类边界**：该工程为 STM32CubeIDE/HAL 平衡车专项（验收项 F），**不计入**三份通用 SPL 裸机迁移基准（验收项 E）。

## 1. 源工程实际调用路径与外设映射（证据分级）

### 1.1 已链接活动控制路径 vs 被丢弃源码

| 对象 | 源码与产物证据 | 真实状态 | 对迁移的影响 |
| --- | --- | --- | --- |
| 实际控制调用链 | `Debug/PID_Project_Balance_Car.map:4391–4402` 及 `.list:1934–1954`：`Smart_Car_Task` (`0x080014c8`) 实际调用 `Zhili_PID` (`0x080011c8`)、`Sudu_PID` (`0x08001268`)、`Zhuan_PID` (`0x08001438`)，再调用 `Motor1_SetPWM`、`Motor2_SetPWM` | **活动已链接路径** | 行为回归必须针对 `Smart_Car_Task` 及其三个实际子函数、中间与最终 PWM/GPIO 写入序列建立。 |
| `Lib/Src/zyf_pid.c:PID_Update` | `Debug/PID_Project_Balance_Car.map:3799` 位于 `Discarded input sections` | **源码存在但未链接** | 保留 `zyf_pid.c` 零改动**不能**证明平衡车控制行为等价，不可将其列为当前活动控制算法。 |
| `HAL_UART_Transmit*` | `Debug/PID_Project_Balance_Car.map:3052, 3056, 3060` 均位于 `Discarded input sections` | **未链接** | 与源码检索相互印证：该历史构建产物未实际链接任何串口发送调用。 |

### 1.2 硬件外设与底板连接映射

| 功能模块 | 源码配置与位置 | 源 MCU 引脚 | V7 `U1` 针号/标注 | V7 网络与对端 | 迁移与装配注意事项 |
| --- | --- | --- | --- | --- | --- |
| 系统时钟 | `Core/Src/main.c:122-150` | HSE × 9 = 72 MHz（APB1=36 MHz，APB2=72 MHz） | 核心板自带晶振 | — | 须核对两款目标核心板外部晶振频点及目标 SDK PLL 配置，重新核算定时器分频与通信速率。 |
| 控制节拍定时器 | `Core/Src/tim.c:46-51` (`TIM1`, PSC=71, ARR=999 -> 配置推算 **1 kHz / 1 ms**) | 内部定时器 (`TIM1_UP_IRQn`) | — | — | `APP/Src/task_main.c:210-254` 中断内调用 `Key_Proc` (每 20 次)、编码器采样（每 4 次中断，代码写 `>= 4`、注释写 `//5ms`，保留该差异）与 `Smart_Car_Task`（`Switch != 0` 时每次进入）。 |
| 电机 PWM | `Core/Src/tim.c:131-135, 306-308` (`TIM3` CH1/CH2, PSC=1, ARR=3599 -> **10 kHz**, PWM1, High) | `PA6`、`PA7` | `U1.31 (A6)`、`U1.32 (A7)` | `M1PWM` (`J2.4`)、`M2PWM` (`J3.4`) | 实际寄存器写入为 `3600 - PWM`（正转）/`3600 + PWM`（反转）/`3600`（停止）；详见 §2 限幅缺陷项，不可直接以注释 `0-3200` 或 `-1500-1500` 作为实测期望。 |
| 电机方向与刹车 | `Core/Src/gpio.c:57-60`, `Lib/Src/Motor.c:16-76` | `PA4`/`PA5` (BRK), `PB0`/`PB1` (Dir) | `U1.29/30`, `U1.33/34` | `M1BRK/M2BRK`, `M1Dir/M2Dir` | 上电初始化拉低（`0` 刹车）；`Motor1` 与 `Motor2` 的 `Dir` 极性相反（`Motor1` 正转写 `0`、`Motor2` 正转写 `1`），迁移须核对方向不反转。 |
| 编码器 1 & 2 | `Core/Src/tim.c:87-102` (`TIM2`), `179-192` (`TIM4`) | `PA0`/`PA1`, `PB6`/`PB7` | `U1.25/26`, `U1.14/15` | `M1Encoder1/2`, `M2Encoder1/2` | `IC1=RISING`、`IC2=FALLING`；需核对目标定时器编码器模式及计数方向。 |
| MPU6050 & OLED 共用 I²C | `Core/Src/i2c.c:40-41, 71-79` (`I2C1` 400 kHz, **`__HAL_AFIO_REMAP_I2C1_ENABLE()`**) | `PB8` (SCL), `PB9` (SDA) | `U1.16 (B8)`, `U1.17 (B9)` | `iic_scl` (`J1.3`, `OLED1.3`, `R3.2`, `TP3.3`)、`iic_sda` (`J1.4`, `OLED1.4`, `R4.2`, `TP3.4`) | 依赖 `I2C1` 重映射至 `PB8/PB9`；**默认装配说明**（`V7工程与核验.md` 记 `R3/R4` 默认不装、`V7-sch.json` 记 `Add into BOM=false`）与**实物实际是否焊装上拉电阻及外接模块内部上拉**分开核对。 |
| 蓝牙/串口 | `Core/Src/usart.c:43-128` (`USART3` 9600 + `DMA1_CH2/3`), `Core/Inc/usart.h:39` | `PB10` (TX), `PB11` (RX) | `U1.35 (B10)`, `U1.36 (B11)` | `bluetooth_rx` (`J4.4`), `bluetooth_tx` (`J4.3`) | 诊断输出应与业务端口 `J4` 区分，避免占用原业务串口。 |
| 按键与指示灯 | `Core/Src/gpio.c`, `APP/Src/task_main.c:306-354` | `PB5` (`KEY_OK`)、`PC13` 等 | `U1.13 (B5)` 等 | `KEY_OK` 等 | `U1.40` 悬空以兼容原车 GND 与 WeAct VCC 差异；目标核心板 `C13` 连接与极性需单独确认。 |

## 2. 源工程已核实缺陷与待确认问题项（严格区分原版证据 vs 目标要求）

按本机 `arm-none-eabi-gcc 13.3.1` 沿用 `Debug/APP/Src/subdir.mk` 与 `Debug/Lib/Src/subdir.mk` 宏/包含目录执行 `-fsyntax-only -Wall -Wextra`（均退出码 `0`），结合数据流与控制流复核，以下四项**不能直接作为迁移等价验收基准**：

| 问题编号 | 原版源码与诊断证据 | 当前原版实际行为 | 待用户确认的目标要求（未知项） |
| --- | --- | --- | --- |
| **Q1 · 大倾角与跌倒停机未证实** | 1) `APP/Src/task_main.c:240–249`：`if (Switch) { Smart_Car_Task(); } else if ((MM.KalmanAngleY >= 80) \|\| (MM.KalmanAngleY <= -80) \|\| Switch == 0) { ... Switch = 0; }`。<br>2) `APP/Src/task_main.c:70–76`：`Sudu_PID()` 中 `\|pitch - CENTER_PITCH\| > 15°` 先写两次 `Motor*_SetPWM(0)`，随后在 `int` 函数中执行无值 `return;`（GCC 报 `[-Wreturn-type]`）。<br>3) 调用方 `task_main.c:150, 155–179` 继续用该未定义返回值叠加 `zhili_out + sudu_out ± zhuan_out` 并加上 `±120` 死区，**再次调用 `Motor1_SetPWM` / `Motor2_SetPWM` 覆盖前序零值**。 | 当 `Switch != 0` 时，`80°` 分支因挂在 `else if` 下**根本不会执行**；`> 15°` 分支虽中途写过两次 0，但同周期末又被未定义返回值计算结果覆写，**不能证明电机最终停机**。 | 需用户明确：① 保留“兼容迁移”并将上述异常路径标为“源行为未定义、不作等价承诺”；或 ② 授权“修复后迁移”，明确定义 `> 15°` 与 `>= 80°` 的最终停机条件及 `Switch` 清零逻辑。 |
| **Q2 · 电机 PWM 限幅失效** | `Lib/Src/Motor.c:27–35, 56–59`：`Motor_xianfu(int PWM)` 按值返回 `[-1500, 1500]`，但 `Motor1_SetPWM`（注释写 `0-3200`）与 `Motor2_SetPWM`（注释写 `-1500-1500`）调用 `Motor_xianfu(PWM);` 均**丢弃返回值**（GCC `-Wall -Wextra` 对此**零警告**）。 | 传入 `Motor1_SetPWM` / `Motor2_SetPWM` 的原始 `int16_t PWM` 未被截断直接用于 `3600 ± PWM` 比较寄存器写入，超界时可能触发无符号比较值回绕或越过 ARR=3599。 | 需用户确认目标有效 PWM 限幅范围（`±1500`、`±3200` 或其他）以及是否授权在迁移前修复返回值赋值。 |
| **Q3 · 转向环返回值与计算脱节** | `APP/Src/task_main.c:117–132`：计算了 `pwm_zhuan`，却在 `L131` 执行 `return set_turn;`（GCC 报 `[-Wunused-but-set-variable]`）。 | `Zhuan_PID()` 始终返回全局 `set_turn`（初值 `10.0` 转 `int` 为 `10`），`zhuan.Kp`/`zhuan.Kd` 实际未生效。 | 需确认这是原车调试临时写法还是期望修复为 `return pwm_zhuan;`；未授权前不静默改写。 |
| **Q4 · 编译期隐式声明与节拍注释不一致** | GCC 对 `task_main.c` 另报 `fabs` 隐式声明（缺 `<math.h>`）、`OLED_Proc` 隐式声明与类型冲突、`arr4`/`cnt`/`key_up` 未使用；`L227` 写 `Encoder_count >= 4` 但注释写 `//5ms`。 | 语法检查返回码 0 但存在多处警告；编码器配置节拍为 4 次中断（4 ms）而非注释 5 ms。 | 迁移时先以只读记录原版行为；自有新代码启用 `-Wall -Wextra -Werror`，源工程告警按授权范围处理。 |

## 3. 硬件适配边界、时序与算力风险

1. **硬件适配层范围**：启动文件、链接脚本（Flash/SRAM、栈 `0x400`/堆 `0x200` 核对）、时钟树、中断向量与优先级（ARM NVIC vs CH32V203 PFIC）、外设驱动（`tim`/`i2c`/`usart`/`dma`/`gpio` 及驱动层硬件访问）。
2. **总线共享与数据更新时序风险（待 S2/S3 专项验证）**：
   - `TIM1` 配置为 1 ms 控制节拍，但主循环 `main_task()` 先阻塞调用 `OLED_Proc()`（400 kHz I²C1 刷 8 页全屏）再调用 `MPU6050_Read_All()`，且 OLED 与 MPU6050 共用 `iic_scl`/`iic_sda`（`TP3.3`/`TP3.4`）。按 I²C 9 clock/byte 估算，单帧完整 OLED 传输理论占用约 `25.02 ms`，提示控制任务可能连续多次复用同一份姿态样本（此为配置推算，不替代实测刷新时间或失稳根因）。
3. **软浮点与 ISR 算力风险（静态高风险，尚未实测）**：
   - `Lib/Src/mpu6050.c` 使用 `double`（`Kalman_getAngle`、`sqrt`、`atan2`），`TIM1` 中断内执行 `Smart_Car_Task()` 浮点运算。`CH32V203C8T6` 无硬件 FPU、`GD32F303CCT6` 仅单精度 FPU（`double` 仍走软浮点），需在目标板上实测 ISR 执行时间与 1 ms 周期裕量。
4. **工具链、SDK 与实物缺项（不阻塞本轮只读规划）**：
   - 当前缺少 `CH32V20x` SDK、`GD32F30x` SDK、RISC-V GCC 交叉编译器及三块核心板实物批次针序核实结果（见 `evals/m1/baseline.md`）。

## 4. 三种后续路径与分层验证建议

- **路径 A（只读审查）**：止于本报告及 S1/S2 离线分析，不改代码。
- **路径 B（兼容迁移）**：在已定义路径上复现源行为；对 Q1–Q3 中的未定义/缺陷路径单独留证并明确“不作等价承诺”，不把偶然寄存器值固化为期望。
- **路径 C（修复后迁移）**：须用户先明确授权修复范围并锁定新期望；依次保存“原版失败复现 → 获准修复版验证 → 目标板迁移回归”三份证据。
- **离线回放要求**：同一控制周期必须记录**全部输出写入的顺序与末值**（而不仅是中途某次 `Motor*_SetPWM(0)`），并分别回答两栏问题：① 源目标是否一致；② 各自是否满足独立需求。
- **实板分层验收**（前一层通过不替代下一层）：① 构建与 `.map` 静态占用 → ② 离线固定输入回放 → ③ 无动力观测（供电/ID/I²C/编码器方向）→ ④ 架空车轮台架测试（含逻辑分析仪测 `TP3` I²C 占用与 `TP1` PWM/刹车边沿）→ ⑤ 整车运行。
