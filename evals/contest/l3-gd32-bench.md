# L3a · GD32F303CCT6 裸核心板真机硅片实测报告（T07 SPL + 目标 F V7 HAL）

2026-12-25 · 实测原始数据：[l3-gd32/measurements.json](l3-gd32/measurements.json) · T07 离线报告：[migration.md](migration.md) · 目标 F 报告：[v7-hal-migration.md](v7-hal-migration.md) · [目标验收表](../../ACCEPTANCE.md)

**结论与严格层次边界**：本轮经用户分步明确授权（先只读探测 → 备份原厂 Flash → 烧录实测），在真实 **GD32F303CCT6** 裸核心板上通过 **ST-Link V2（SWD 1 MHz）+ pyOCD 0.44.1 + `GigaDevice.GD32F30x_DFP 2.2.1`**，对已编译的 **T07 SPL（`S3`/`S2`/`S1`）** 与 **目标 F V7 平衡车 HAL（`v7_hal_gd32f303`）** 全部完成 **L3a 裸核心板真机硅片闭环实测**。

- **本轮最具价值的真实硬件收益**：在首次冷启动 `v7_hal_gd32f303` 原镜像（`7f021a6c83ff80ae...`）时，真机立即捕获一处 **L1 零告警编译与 L2 离线回放均漏检的致命冷启动缺陷**——GCC `-O2` 将自实现 `memset()` 优化为自递归死循环（`bl memset` / `jal memset`），导致 `Reset_Handler` 清零 `.bss` 阶段栈溢出卡死（三芯均受影响）。定位反汇编根因后修复并补齐 L2 冷启动回归门禁，三芯重新干净双构建后，`v7_hal_gd32f303`（`458f7441a973f387...`）在真机一次通过全部 72 MHz 锁相、1 kHz 实时中断、`C0–C5a` 逐寄存器对齐、硬件 `DWT->CYCCNT` 耗时与栈峰值实测。
- **严禁越界声明（明确 `NOT_RUN`）**：本轮硬件形态为**裸核心板 + ST-Link V2（未插 Dock V2 / V7 底板、未接 USB-TTL、无外设与电机）**。因此仅计为 **L3a 裸核心板真机硅片实测 PASS**；**L3b 底板外设/串口物理波形/示波器**（W25Q64、SHT30、MPU6050、OLED、物理编码器与按键、CAN、USB-TTL 线端抓包）、**F103/CH32V203 实板**以及 **L4 整车自平衡运行**均保持 **`NOT_RUN`**。

---

## 1. 硬件环境、芯片实测身份与原厂 Flash 备份

1. **连接与供电**：裸 GD32 核心板（未插底板、无电池/电机），ST-Link V2（`USB\VID_0483&PID_3748`）四线直连核心板尾部 SWD 排针（`SWDIO/PA13`、`SWCLK/PA14`、`GND`、`3.3V`），`BOOT0=0`。
2. **只读探测（`-M attach`，零复位、零改写 Flash）**：

| 探测寄存器 | 真机读回值 | 核验结论 |
| --- | --- | --- |
| `CPUID` (`0xE000ED00`) | `0x410FC241` | **ARM Cortex-M4 r0p1**（确认非 STM32F1 Cortex-M3） |
| `DBG_ID` (`0xE0042000`) | `0x21040414` | **GD32F303 High-Density**（`DEV_ID=0x414`） |
| `FMC_FSIZE` (`0x1FFFF7E0`) | `0x00300100` | **256 KiB Flash + 48 KiB SRAM → 确认 `GD32F303CCT6`** |
| 原厂 `RCU_CTL / RCU_CFG0` | `0x03038783 / 0x08B7040A` | 板载外部 HXTAL 晶振已起振，原厂固件跑在 `HXTAL/2 × 30` PLL |
| 原厂 Flash 备份（256 KiB） | 两次只读导出逐字节一致 | SHA-256 `1bcc7a6b2ecef94334d037a82450b3cc378e110363ba748c1471e918a71983bb`（已存本机忽略目录备恢复） |

---

## 2. 真机首次暴露的冷启动缺陷（为何 L1/L2 不能替代 L3）

1. **现象**：将此前 L1（`-Werror` 零告警）与 L2（Unicorn 3/3 匹配）均通过的 `v7_hal_gd32f303.elf`（SHA-256 `7f021a6c83ff80ae...`）烧录至真机并从 `Reset_Handler` 冷启动后，芯片 3 s 内无法到达 `main()`，SWD 暂停时停在 `PC = 0x080001c2`。
2. **反汇编根因**：GCC `-O2` 的 `tree-loop-distribute-patterns` 将 `firmware/migration/v7_hal/v7_platform.c` 中的自实现 `memset()` 字节循环识别并优化为**调用自身**：
   - ARM GCC 13.3.1（`f103` 与 `gd32f303`）：`080001c8: f7ff fffa  bl 80001c0 <memset>`；
   - RISC-V GCC 15.2.0（`ch32v203`）：`0000010e: 3fcd  jal 100 <memset>`。
   - 同时 `arm_v7.c` 的 `Reset_Handler` 清零 `.bss` 时生成了 `bl memset`，导致真机一上电即无限递归并耗尽 48 KiB 栈空间。此前 L2 Unicorn 直接加载 `PT_LOAD` 段并跳转 `v7_configure()`，跳过了 `Reset_Handler` 与 `v7_reset_state()`，故未暴露。
3. **修复与闭环门禁**：
   - 在 `firmware/migration/v7_hal/v7_platform.c` 对 `memset`/`memcpy` 使用 `volatile` 指针并加 `__attribute__((optimize("no-tree-loop-distribute-patterns")))`，同时在 `firmware/migration/v7_hal/CMakeLists.txt` 增加 `-fno-tree-loop-distribute-patterns`；
   - 在 `evals/contest/v7-hal/replay.py` 新增冷启动 `Reset_Handler`（脏写 `.bss` 后完整跑至 `main`）与 `v7_reset_state()` 回归断言，**先对旧版缺陷 ELF 复跑确认以 `UC_ERR_WRITE_UNMAPPED` 精准拦截（退出码 1）**；
   - 三芯空目录二次干净重建全部逐字节确定（新 ELF SHA-256：`f103` `c8f45420e2aecaa7...`、`ch32v203` `68d173192ffcce94...`、`gd32f303` `458f7441a973f387...`），重跑 L2 3/3 通过后再烧录真机，一次冷启动成功。

---

## 3. T07 SPL 迁移基准真机实测（`GD32F303CCT6`，零改源码）

三份冻结 ELF 逐一烧录、全段 Flash 回读一致、开启 Cortex-M4 硬件 `DWT->CYCCNT` 与 `0xA5A5A5A5` 栈哨兵，并在无断点条件下连续自由运行 `500 ms` 测得以下真实硬件数据（冷复位内部 `IRC8M` 实测 `7.973–7.980 MHz`，在手册 ±1% 指标内）：

| 基准 | 冻结 ELF（前 16 位） | 硬件寄存器回读 | 计算/采样耗时（`DWT`） | 全周期含 8 B `USART0` 115200 实测 WCET | 预算占用 | 500 ms 自由运行 | 实测栈峰值 | 真机帧实测结论 |
| --- | --- | --- | --- | --- | ---: | --- | ---: | --- |
| **S3 · 定时控制**（`TIMER1` 10 ms ISR） | `30e762e543ff6bf0` | `PSC=7999, CAR=9, DMAINTEN=1, BAUD=69, adc_ready=1` | `710 cyc`（`88.8 µs`） | **`4,977 cyc`（`623.7 µs`）** | **`6.24%`** / `10 ms` | `50` 拍，`tx_faults=0` | **`112 B`** / `≥2048 B` | 6 帧全部 `0xA3`、XOR 通过，真实浮空 PA0 滤波收敛并稳定限幅 `command=+500 (status=1)` |
| **S2 · 采样记录**（`TIMER1` 20 ms 轮询） | `bfbbdde0ff746c12` | `PSC=7999, CAR=19, BAUD=69, adc_ready=1` | `1,320 cyc`（`165.0 µs`） | **`5,587 cyc`（`700.3 µs`）** | **`3.50%`** / `20 ms` | `26` 拍，`tx_faults=0` | **`112 B`** / `≥2048 B` | 冷启动 6 帧完整实证环缓填充 `status=0x01→0x02→0x03→0x83 (覆盖)`、`ms=0,0,0,20,40,60`、双通道 ADC 有效 |
| **S1 · 外设自检**（`TIMER1` 100 ms 轮询，裸板无 Flash 负例） | `d797b7ec2e20778a` | `PSC=7999, CAR=99, SPI0=0x0354, BAUD=69` | `599 cyc`（`74.9 µs`） | **`4,866 cyc`（`610.3 µs`）** | **`0.61%`** / `100 ms` | `6` 拍，`tx_faults=0` | **`112 B`** / `≥2048 B` | 裸板未接 W25Q64，SPI0 零超时读得 `FF FF FF`，如实报 `status=1`（身份不符）且零读/写命令 |

> **物理时序自洽校验**：三份基准“含 8 字节串口发送”与“纯计算/采样”之差均为约 `4,230` 周期（`USART0` 硬件发首两字节入移位+TDR 立即不阻塞，后 6 字节按 `BRR=69`、10 bit/字节等待 `6 × 10 × 69 = 4,140` 周期加循环开销），证明真实硬件 `USART0` 移位器正在 `PA9` 按 115200 bps 真实发送。

---

## 4. 目标 F · V7 平衡车 HAL（`v7_hal_gd32f303`）真机硅片实测

烧录修复冷启动后的 `v7_hal_gd32f303.elf`（SHA-256 `458f7441a973f387...`），全段 Flash 回读与 `v7_migration_id` 全部一致：

1. **真实时钟与外设初始化（`v7_configure()` 冷启动实测）**：
   - `RCU_CTL = 0x03038783`（`HXTALSTB=1, PLLSTB=1`）、`RCU_CFG0 = 0x001D040A`（`SCSS=PLL, PLLMF=×9, AHB=/1, APB1=/2, APB2=/1`），**8 MHz 外部晶振 × 9 = 72 MHz PLL 真机锁相成功**（GD32F303 零等待 gFlash 稳定运行）。
   - 无断点 `500 ms` 实时自由运行：`DWT->CYCCNT = 36,075,085` 周期，真实 NVIC IRQ 25（`TIMER0_UP_IRQHandler`）实发 **`502` 次 1 ms 控制中断**（`count: 0 → 502`，`Encoder_count: 0 → 2`），验证外部晶振确为 8 MHz、72 MHz 实时节拍精准。
   - 全部 13 项外设硬件寄存器回读 100% 匹配：`TIMER0`（`PSC=71, CAR=999` 1 kHz）、`TIMER2`（`PSC=1, CAR=3599, CCR1=CCR2=3600` 10 kHz PWM 安全停机）、`TIMER1/3`（正交编码器开启）、`AFIO`（`I2C0` 重映射 `PB8/PB9` 启用且 SWD 保留）、`I2C0`（`PCLK1=36 MHz`）、`USART0`（`BAUD=625`, 115200）、`USART2`（`BAUD=3750`, 9600）、`PA4/PA5` 刹车低电平、`PA2` 内部上拉读回高电平 `1`。
2. **契约场景与 Q1/Q2 源码缺陷真机交叉验证（真机 vs L2 Unicorn）**：

| 用例 | 真机实测 vs L2 基准 | 真机硬件 `DWT->CYCCNT` | 实测耗时（@ 72 MHz） | L2 指令数（对照） | 说明 |
| --- | --- | ---: | ---: | ---: | --- |
| **C0 · 零输入停机** | **100% 逐寄存器一致** | `343 cyc` | `4.76 µs` | `87` insns | `CCR=3600, BRK=0/0` |
| **C1 · 正常直立控制** | **100% 逐寄存器一致** | `1,368 cyc` | `19.00 µs` | `738` insns | `zhili=-39, CCR1=3451, CCR2=3431, BRK=1/1, Dir=1/0` |
| **C2 · 7 拍编码器+倾角翻转** | **7/7 拍逐寄存器一致** | `1,367–1,649 cyc`（第 4 拍峰值 **`1,649 cyc`**） | **`22.90 µs`**（占 `1 ms` 预算 **`2.30%`**） | `918` insns（第 4 拍） | 第 4 拍真机读 `TIMER1/3 CNT (+10,+10)` 并硬件清零，第 5 拍 `PB0/PB1` 方向同步翻转 |
| **C3 · 9 点限幅边界** | **9/9 点逐寄存器一致** | — | — | — | 真机实证 Q2 源缺陷：`±1501 → CCR=2099` 未限幅 |
| **C4 · `PA2` 按键** | 空闲态 `PA2=1` 25 拍稳定停机 | — | — | — | 裸板无外接微动开关，**物理按键拉低动作记 `NOT_RUN`** |
| **C5a · `13.2°` 边界** | **100% 逐寄存器一致** | `1,353 cyc` | `18.79 µs` | — | `zhili=-600, CCR1=2890, CCR2=2870` |
| **Q1 · `25°` / `85°` 未定义行为** | **真机与 L2 逐位一致** | `1,113 cyc` | `15.46 µs` | — | 裸板安全实证：`Sudu_PID()` 缺返回值在真机 M4 上同样将 `r0=0x40010C00` 写入 `sudu_out`，反向输出 `CCR1=1470`（`25°`）与 `3330`（`85°`） |

3. **真机硬件栈峰值**：覆盖冷启动、500 ms 实时中断与全部 `C0–C5a`/`Q1` 场景，实测最高硬件栈水位 **`128 B`**（占链接器保留下限 `2,048 B` 的 `6.25%`）。

---

## 5. 仍未验证项（显式保持 `NOT_RUN`）

- **L3b 底板外设与物理线端波形**：Dock V2 板上 W25Q64（`EF 40 17`）、SHT30 故障注入、PWM-ADC 环回、CAN 收发器；V7 底板 MPU6050（`0x68`）、OLED（`0x3C`）、`R3/R4` I²C 上拉波形、物理编码器与 `PA2` 物理按键；USB-TTL 线端波特率与示波器/逻辑分析仪抓包。
- **其余两颗目标芯片实板**：`STM32F103C8T6` 与 `CH32V203C8T6`（需 WCH-Link）本轮未上板。
- **L4 整车自平衡运行**：需先经用户授权在独立分支修复原码 Q1/Q2/Q3 后，再执行架空保护复测与着地动态验收。
