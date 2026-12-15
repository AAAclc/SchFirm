# M2 §2.2 构建与验收报告：Carrier Dock V2 (STM32F103C8T6) 首个自检固件（含 P0-4、V2 与两轮独立复核 / S11 修复）

- **对应验收项**：主计划 M2 §2.2（验收编号 C）、整改计划 P0-4（4a–4e）、V2、第二轮独立复核项 C（真实 BSP 时钟回退与分频反算、自检 `executed/blocked/skipped` 统计分离）及第三轮独立复核 P1 / S11（时钟回退下 CAN1 位时序反算与 500 kbit/s 目标分离校验）
- **硬件输入**：`hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3`（原生解析核对 34 PCB 器件 / 124 焊盘，另含 3 个 `Convert to PCB=no` 核心板参考器件）及 `hardware/carrier_lqfp48_v2/README.md`
- **固件工程**：`firmware/dock_v2_f103/`（CMake + `CMakePresets.json` 预设 `f103-dock-v2-debug`）

## 1. 工具链、SDK 与告警策略

| 项目 | 实测版本 / 配置 |
| --- | --- |
| 交叉编译器 | `arm-none-eabi-gcc 13.3.1 20240614` (`GNU Tools for STM32 13.3.rel1.20240926-1715`) |
| 宿主机 C 编译器 | `clang 22.1.8` (`llvm-mingw`，用于 P0-4 真实驱动 C 源码与真实 `bsp_dock_v2.c` 的宿主机寄存器桩测试) |
| 构建系统 | `cmake 3.28.1` + `ninja 1.11.1`（预设 `f103-dock-v2-debug`） |
| 官方 SDK 来源 | 本地已安装 `STM32Cube_FW_F1_V1.8.7` CMSIS 头文件与 GCC 启动文件（外置引用，不拷入仓库） |
| 自有代码告警策略 | `-std=c11 -Wall -Wextra -Werror -Wshadow -Wstrict-prototypes -fstack-usage`（**编译 0 警告、链接 0 警告**） |
| 第三方 SDK 策略 | `stm32f1_cmsis` 独立静态库保留上游 `-Wall`，不通过全局关闭诊断换取通过 |
| 链接器告警治理（V2） | 移除了 `--specs=nosys.specs`，提供最小裸机桩 `src/syscalls_minimal.c`；在 `linker/STM32F103C8Tx_FLASH.ld` 为 `.preinit_array`/`.init_array`/`.fini_array` 显式标记 `(READONLY)`。**未使用任何全局屏蔽开关**（不含 `--no-warn-rwx-segments`）。 |
| 静态分析工具 | `cppcheck` 当前未安装，记作 **未执行 / 环境缺项**（M2 后补装） |

## 2. P0-4 固件失败路径加固与 V2 链接器告警根因修复

### 2.1 首次构建与 V2 链接器修复对比

1. **原初构建问题（首轮已修复）**：CMake 路径反斜杠转义（已用 `file(TO_CMAKE_PATH ...)` 修复）；4 个源文件缺少 `<stddef.h>`（已补齐）。
2. **V2 链接器 5 条告警根因与修复**：
   - **修复前**：`--specs=nosys.specs` 经 `libg_nano.a` 拉入 `libnosys.a` 发出 4 条 `_close/_lseek/_read/_write is not implemented` 告警；`.init_array`/`.fini_array` 带 `WA` 节属性与 `.text` 同属 Flash `LOAD` 段，导致 `LOAD` 段权限退化为 `RWE` 触发 `LOAD segment with RWX permissions` 告警。
   - **修复后**：
     - `firmware/dock_v2_f103/src/syscalls_minimal.c` 提供显式最小裸机桩并移除了 `--specs=nosys.specs`；`arm-none-eabi-nm` 与 `.map` 证实 `_close/_lseek/_read/_write/_exit/_sbrk` 均被 `--gc-sections` 丢弃且最终 ELF 不可达。
     - `firmware/dock_v2_f103/linker/STM32F103C8Tx_FLASH.ld` 将 `.preinit_array (READONLY)`、`.init_array (READONLY)`、`.fini_array (READONLY)` 显式设为只读，使 Flash `LOAD` 段恢复纯净 `R E` 权限，消除 `RWE`/`RWX` 段告警。
   - **干净重编一致性**：两次独立清空重编产出完全一致的 `.bin` / `.hex` 字节流：
     - `schfirm_dock_v2_f103.bin` SHA-256 = `BB5E5D6A0DAB8A2CA763EC2099093F477C96E39B1216949132997743DC190AC2`（9,156 B；较前次 `A8CA1BE4...` 8,548 B 增加了第三轮复核 P1 / S11 的 `CAN1->BTR` 实写速率反算、`500 kbit/s` 目标达标核查与 `CAN1_TIMING` 分项诊断行）
     - `schfirm_dock_v2_f103.hex` SHA-256 = `C4CC1C443C4F9F20D6B985BF09DC8E58DCF4DDAA618CD37CC5DE4D99BA3ACDCF`

### 2.2 P0-4（4a–4e）与第二轮复核项 C（真实 BSP 时钟与自检阻断统计）宿主机真实 C 验证

通过 `firmware/dock_v2_f103/tests/test_dock_v2_host.c`、`tests/test_dock_v2_bsp_host.c` 与 `tests/unit/test_m2_dock_v2_host_c.py`，直接编译并执行真实固件源码 `bsp_dock_v2.c`、`drv_uart1.c`、`drv_spi_w25q64.c`、`drv_i2c_sht30.c`、`drv_pwm_adc_dma.c`、`drv_can1.c`、`app_selftest.c`（`-std=c11 -Wall -Wextra -Werror -Wshadow -Wstrict-prototypes -DSCHFIRM_HOST_TEST`）：

| 子项 | 修复内容 | 宿主机 C 桩复测结果 |
| --- | --- | --- |
| **4a · Flash 写门控** | `w25q64_write_guard_t` 与 `app_selftest.c` 联合强制要求 `allow_flash_write && jedec_verified && sector_range_confirmed && sector_addr == 0x7FF000`，任一条件不满足即拒绝执行并记录 `SKIPPED`/`BLOCKED`。 | 未授权、JEDEC 错配、JEDEC 超时、扇区未确认、非法扇区地址均验证 `WREN/ERASE/PP == 0`；全条件满足时 CRC32 匹配 PASS，注入位翻转 FAIL。 |
| **4b · I²C 恢复判据与统一总时限** | 新增 `drv_sht30_validate_reading`（`-40..+125 °C`、`0..100 %RH`）与 `drv_i2c1_verify_recovery`，要求连续读出 3 帧有效帧；`remaining_budget_ms` 将剩余预算统一覆盖总线恢复、20 ms 测量等待、读写及返回前终检，消除超时仍返回 `I2C_OK` 漏洞。 | 故障保持有限退出返回 `I2C_ERR_BUS_STUCK`；释放后 NACK/CRC/越界/不足 3 帧均判 FAIL；60 ms/3 帧、300 ms+第 3 帧额外 240 ms、5 ms/1 帧均按期限返回 `I2C_ERR_TIMEOUT`；正常 300 ms/3 帧 PASS。 |
| **4c · F103 I²C 收尾时序** | 按 ST RM0008 §26.3.3 Method 2 及本地 `STM32Cube_FW_F1_V1.8.7` `HAL_I2C_Master_Receive` 重写 `i2c1_read_bytes`（区分 1/2/≥3 字节，末 3 字节严格执行 `BTF -> 清 ACK -> 关中断读 N-2 -> 等 BTF(带上限保护) -> 置 STOP -> 读 N-1 -> 开中断 -> 读 N`）。 | 6 字节事件序列逐项匹配 `START -> ADDR_R -> (WAIT_RXNE,DR_R)*3 -> WAIT_BTF_1 -> CLR_ACK -> IRQ_OFF -> DR_R_3 -> WAIT_BTF_2 -> STOP -> DR_R_4 -> IRQ_ON -> DR_R_5`；尾段 BTF 卡死超时后可靠恢复中断且后续重读成功。 |
| **4d · ADC 校准超时传播与逐档 PA0 校验** | `drv_pwm_adc_dma_init` 返回 `loopback_status_t`（`LOOPBACK_ERR_RSTCAL_TIMEOUT` / `LOOPBACK_ERR_CAL_TIMEOUT`）并维护 `g_adc_calibrated`，校准失败阻断 `run_steps`；`pwm_adc_report_t` 保留三档配对 `midref_pa0_steps[3]` 并逐档核对 `2048 ± 250` 窗口，防止 `PA0` 跟随 `PA1` 时均值巧合通过。 | 注入 `RSTCAL`/`CAL` 卡死均返回对应错误且 `dma_start_count == 0`；模拟 `PA0` 复制 `PA1`（1024/2048/3072，均值 2048）立即返回 `LOOPBACK_ERR_OUT_OF_RANGE` FAIL；独立 `PA0=2048` 正常三档 PASS。 |
| **4e · CAN1 `rx_valid` 保护与子集/阻断覆盖标注** | `drv_can1_loopback_selftest` 入口先清零结果并置 `rx_valid=false`，仅当 FIFO0 真实读出帧后置 `rx_valid=true`；`app_selftest.c` 无有效帧打印 `rx=N/A`，且汇总严格区分 `executed`、`blocked`、`skipped`（`Overall=<...> executed=<exec>/6 blocked=<blk> skipped=<skip>`），不把 `ST_BLOCKED` 计入 `executed`。 | 初始化/发送/接收超时均验证 `rx_valid == false`、清零旧缓冲、日志含 `rx=N/A` 无脏 `id=0x`；Flash 阻断时精确打印 `executed=5/6 blocked=1 skipped=0`；默认跳过 2 项打印 `executed=4/6 blocked=0 skipped=2`；全通打印 `executed=6/6 blocked=0 skipped=0`。 |
| **项 C · 真实 BSP 时钟回退与 `RCC->CFGR` 反算** | `src/bsp_dock_v2.c` 在 `PLLRDY` 与 `SWS_PLL` 任一超时回退路径调用 `restore_hsi_safe_defaults()` 恢复 `SW=HSI`、`PLLON=0`、`HPRE/PPRE1/PPRE2=DIV1` 与 `FLASH_ACR_LATENCY=0`；新增 `derive_actual_clocks_from_rcc()` 直接按 `RCC->CFGR` 寄存器位域反算 `sysclk_hz`/`hclk_hz`/`apb1_hz`/`apb2_hz` 并设置 `clock_verified`，下游 I²C1/CAN1 均基于反算后的真实 `apb1_hz` 配置。 | 宿主机直接编译运行真实 `src/bsp_dock_v2.c`（`tests/test_dock_v2_bsp_host.c`）：HSE 超时、PLL 超时、SWS 切换超时三路均干净恢复 `PPRE1=DIV1` 且反算 `APB1=8 MHz`；注入锁定 `PPRE1=DIV2` 寄存器异常时如实上报 `APB1=4 MHz` 而非硬编码 8 MHz；正常 72 MHz PLL 准确上报 `APB1=36 MHz` 且验证 `CAN1->BTR` `BRP=5`（500 kbps）。 |
| **S11 / 第三轮 P1 · CAN1 速率反算与降级分离** | `drv_can1.c` 由实写 `CAN1->BTR`（`BRP`、`TS1`、`TS2`）与 `apb1_hz` 独立反算 `configured_bps` 并比对 `500,000 bit/s` 目标，在 `can_loopback_result_t` 中分列 `loopback_payload_ok` 与 `target_bps_met`；`app_selftest.c` 输出 `CAN1_TIMING clk_verified=<1/0> loop_data=<...> cfg_bps=<...> target_bps=500000 actual_bus_bps=UNVERIFIED <...>`，速率不满足 500 kbit/s 时返回 `CAN_TEST_ERR_BITRATE_TARGET (5)` 并判该目标 `FAIL`，时钟未确认时判 `BLOCKED`（注意：配置速率仅为寄存器推算，不代表实板总线测量值）。 | 36 MHz 下 `cfg_bps=500000`、`TARGET_MET`、`Overall=PASS`；8 MHz 回退下 `loop_data=OK` 但 `cfg_bps=666666`、`DEGRADED_TARGET_UNMET`、`Overall=FAIL`；4 MHz 下 `cfg_bps=333333`、`DEGRADED_TARGET_UNMET`、`Overall=FAIL`；时钟未确认下 `CLOCK_UNVERIFIED`、`Overall=BLOCKED`。 |

## 3. 目标产物、ELF 段权限与静态内存 / 栈核算

- **构建产物**（`firmware/dock_v2_f103/build/f103-dock-v2-debug/`）：`schfirm_dock_v2_f103.elf`、`schfirm_dock_v2_f103.hex`、`schfirm_dock_v2_f103.bin`、`schfirm_dock_v2_f103.map`
- **ELF Program Headers（`arm-none-eabi-readelf -lW`）**：
  - Segment 00：`0x08000000` (`.isr_vector .text .rodata .init_array .fini_array`) -> 权限 **`R E`**（无 `RWE`/`RWX`）
  - Segment 01：`0x20000000` (`.data .bss`) -> 权限 **`RW`**
  - Segment 02：`0x2000006c` (`._user_heap_stack`) -> 权限 **`RW`**
- **向量表与地址边界核对**：
  - 初始栈指针 `_estack = 0x20005000`（20 KB SRAM 顶部）；`Reset_Handler = 0x08001f08`（入口 Thumb 地址 `0x08001f09`）；`SysTick_Handler = 0x0800036c`（向量表 `0x0800036d`）。
- **静态 Flash / SRAM 占用**（`arm-none-eabi-size --format=berkeley`）：

| 存储区域 | 目标容量 | 实测静态占用 | 占用率 | 说明 |
| --- | ---: | ---: | ---: | --- |
| Flash (`text + data`) | 65,536 B (64 KB) | `9,148 + 8 = 9,156 B` | 13.97% | 含中断向量、BSP（含 `RCC->CFGR` 反算）、5 路加固驱动（含 S11 CAN 位时序反算）与自检应用 |
| SRAM (`data + bss`) | 20,480 B (20 KB) | `8 + 1,640 = 1,648 B` | 8.05% | 其中 `._user_heap_stack` 预留 512 B 堆 + 1,024 B 栈；静态全局与 DMA 缓冲仅 108 B |

- **栈、堆与中断时序覆盖说明**：
  - 由 GCC `-fstack-usage`（`.su`）静态上界汇总：时钟初始化链 `main (48 B)` + `bsp_init (32 B)` + `derive_actual_clocks_from_rcc (20 B)` = **100 B**；最深调用链为 `main (48 B)` + `app_selftest_run (128 B)` + `drv_i2c1_verify_recovery (72 B)` + `drv_sht30_read_single (48 B)` + `i2c1_read_bytes (32 B)` + `wait_sr1_flag (16 B)` + `SysTick_Handler (0 B)` + 异常压栈（32 B）= **376 B**（远低于 1,024 B 预留栈空间）。
  - 以上为**离线静态上界与宿主机寄存器桩测试结论**（真实 `src/bsp_dock_v2.c` 现已纳入宿主机寄存器桩测试，覆盖 HSE/PLL/SWS 超时回退与 `RCC->CFGR` 实际分频反算）；**实板未验证**（实际硬件晶体起振、实测时钟频率、运行期栈水印、物理上电波形与硬件回环均待实板连接后执行）。

## 4. 预设外设验证判据与分层状态（执行前锁定）

| 项目 | 验证层次与激励输入 | 预设通过条件 / 容差 / 窗口 | 当前状态 |
| --- | --- | --- | --- |
| **L1 · 干净目录构建与段权限** | `cmake --preset f103-dock-v2-debug && cmake --build` + `readelf -lW` + 双重干净重编 | 退出码 0、编译 0 警告、链接 0 警告、无 `RWX` 段、无 `libnosys` 不可实现桩、`.bin`/`.hex` 确定性一致 | **离线通过** |
| **L1 · 原理图引脚与资源无冲突** | `schfirm read-netlist` 原生提取 + `schfirm check-resources evals/m2/dock_v2_resources.json` | USART1/SPI1(SW CS)/I2C1/TIM3/CAN1(remap1)/ADC1+DMA1 零硬冲突 | **离线通过** |
| **L2 · 宿主机真实 C 驱动与 BSP 桩测试** | `tests/unit/test_m2_dock_v2_host_c.py` 编译执行真实 `bsp_dock_v2.c` 及 5 路驱动源码（4a–4e + 5 种时钟回退/反算情景） | 驱动失败注入、协议时序、5 种 BSP 时钟情景与 `executed/blocked/skipped` 汇总全部通过，零编译器警告 | **宿主机桩通过**（实际硬件频率待实板验证） |
| **L3 · W25Q64 身份读取** | `U2` (`PA4/5/6/7`), 发送 JEDEC `0x9F`, 超时 `50 ms` | 返回 `0xEF 0x40 0x17`（Winbond W25Q64JV） | **实板未验证**（待接 Dock V2 实物） |
| **L3 · W25Q64 授权扇区回读 CRC32** | 仅当用户显式开启授权 + JEDEC 已校验 + 确认末扇区 `0x7FF000` 时擦写 | 写回 16 B 样本 `CRC32` 精确相等，擦除超时 `500 ms` | **实板未验证**（默认关闭写入，待实物与授权） |
| **L3 · SHT30 测量与 CRC-8** | `J_SHT30` (`PB6/PB7`), `0x24 0x00`, 等待 `20 ms`, 超时 `50 ms` | 6 B 帧双 CRC-8 (`poly=0x31, init=0xFF`) 全通过且读数在 `-40..+125 °C` / `0..100 %RH` 量程内 | **实板未验证**（待实物与 SHT30 模块） |
| **L3 · I²C 总线卡死与 3 帧恢复** | 接 `JP_FAULT` 后拉低 `PB12` 保持故障 → 释放 `PB12` | 故障保持有限退出返回 `I2C_ERR_BUS_STUCK`；释放后恢复总线且总超时内连续读出 3 帧 CRC-8 + 量程均有效帧 | **实板未验证**（待实物与逻辑分析仪核对波形） |
| **L3 · TIM3 PWM → RC → ADC1+DMA1** | 接 `JP_PWM_ADC`，`PB0` 输出 25%/50%/75% 占空比，每档稳态等待 `20 ms`（>20τ） | ADC 校准成功且 `PA0` 落在 `2048 ± 250` LSB、`PA1` 三档单调且落在 `1024/2048/3072 ± 250` LSB | **实板未验证**（待实物） |
| **L3 · CAN1 内部环回** | `PB8/PB9` (`CAN_REMAP=0b10`), `LBKM+SILM`, `500 kbps`, StdID `0x321`, 8 B | `50 ms` 内 FIFO0 收到精确匹配 ID/DLC/8 字节负载且 `rx_valid=true`（总线组网另计） | **实板未验证**（待实物） |
