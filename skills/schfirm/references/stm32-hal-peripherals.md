# STM32 HAL、常用外设配置与 F4 / CMake 适配提示

本页为按需加载的原创简明知识页，供 AI 在脱离外部配套 Skill 时进行 STM32 HAL 固件设计、审查、跨系列适配与 CMake 配置决策。**具体料号的引脚复用、时钟上限与勘误仍须以对应官方数据手册和参考手册为准，不从相似型号盲目外推。**

## 1. HAL 初始化顺序与用户代码边界

1. 从工程实际启动文件、向量表和入口追到 `SystemInit`、`HAL_Init`、系统时钟与各个 `MX_*_Init`。检查 DMA 控制器时钟是否在对应外设的 DMA 初始化前就绪。需要重新排序时同步核实 `ProjectManager.functionlistsort` 与实际生成的调用顺序。
2. **MSP 回调职责**：`HAL_<PERIPH>_MspInit()` 负责使能外设与 GPIO 时钟、配置复用/重映射、关联 `__HAL_LINKDMA()` 与配置 NVIC 中断。去初始化对称放 `MspDeInit()`。
3. 保留现有 `USER CODE BEGIN/END` 和自定义源文件。对比重新生成前后的差异，核对用户区之外的手工改动，避免意外覆盖。

## 2. 常用外设配置与审查要点

| 外设 | 必须核对的配置项 | 常见陷阱与防错要点 |
| --- | --- | --- |
| **UART / USART** | 所属总线时钟（如 F1 上 USART1 在 APB2、USART2/3 在 APB1）、波特率、字长/停止位/校验、TX/RX 方向 | 警惕外设/模块视角的 `TX`/`RX` 交叉命名。阻塞收发 `HAL_UART_Transmit` 必须带有限超时。中断/DMA 接收需处理溢出错误（ORE）与缓冲区静态生命周期。核对当前驱动有无 `HAL_UARTEx_ReceiveToIdle_DMA` 及对应 IRQ 和回调 |
| **SPI** | 主从模式、数据位宽、CPOL/CPHA 相位极性、预分频与最大从机速率、片选管理 | 主机通常选用普通推挽 GPIO 作软件 CS（默认拉高空闲，传输前拉低、结束后拉高），不与硬件 NSS 混淆。半双工/单向接收注意时钟触发与空字节发送 |
| **I²C** | 引脚复用、开漏、上拉、速率、地址格式和超时 | 按所用 HAL 版本核对 7 位地址的传参方式。总线持续低时先确定 SCL/SDA、电平和总线所有权。分析请求不发送时钟或写入外设。授权做恢复测试时设退出条件并核对恢复后的收发结果 |
| **TIM / PWM / 编码器** | 通过 RCC 配置核实定时器输入时钟、计数方向、`PSC`、`ARR`、`CCR` 和通道极性 | 边沿对齐、向上计数时按 `fTIM / ((PSC + 1) × (ARR + 1))` 检查周期频率。中心对齐、编码器或外部时钟另算。检查高级定时器的输出使能、刹车输入和计数器位宽 |
| **ADC + DMA** | 核实 ADC 分频上限、采样时间、扫描顺序与 DMA 宽度 | 核对具体 ADC 的校准流程。检查 DMA 缓冲区在整个传输期间有效、所在内存可达，长度单位与数据宽度相符 |
| **CAN** | 查 CAN 时钟源、分频、位时序、滤波器和工作模式 | 核实 HAL 收发使能顺序和实际时钟。内部环回不能证明收发器、终端和真实总线通信正常 |
| **GPIO / EXTI / SWD / NVIC** | 推挽/开漏、上下拉、EXTI 同号互斥、SysTick 优先级、SWD 引脚保留 | 不同端口同编号引脚（如 `PA5`/`PB5`）共享 `EXTI5`，不可同时使能中断。避免在与 SysTick 同级或更高优先级的 ISR 中调用 `HAL_Delay()`。**保留 `PA13`/`PA14` SWD**（F1 上释放 JTAG 脚 `PA15/PB3/PB4` 用 `__HAL_AFIO_REMAP_SWJ_NOJTAG()`，切勿误关 SWD） |

## 3. STM32F1 与 STM32F4（HAL）关键适配差异

从 F1 迁移或并行维护 F4 HAL 工程时，重点检查以下六类架构差异（具体引脚 AF 编号与时钟上限以目标料号数据手册为准）：

| 维度 | STM32F1（如 F103，Cortex-M3） | STM32F4（如 F405/F407/F411，Cortex-M4F） | 适配注意事项 |
| --- | --- | --- | --- |
| **引脚复用机制** | `AFIO->MAPR` 整组重映射（默认/部分/完全），需使能 `__HAL_RCC_AFIO_CLK_ENABLE()` | 逐引脚 `GPIOx->AFR[0..1]`，在 `GPIO_InitTypeDef.Alternate` 显式填 `GPIO_AFx_*`（如常用 USART1/2 为 `AF7`、I2C1 为 `AF4`、SPI1 为 `AF5`、CAN1 为 `AF9`，须核对具体手册） | F4 无 `AFIO` 整组重映射宏。F1 不支持拆组混搭 |
| **GPIO 配置** | 输入/输出速度与复用输入分列，下拉/上拉在输入模式下通过 ODR 配置 | 统一 `MODER`/`OTYPER`/`OSPEEDR`/`PUPDR`，`Pull` 字段独立生效 | 移植 GPIO 初始化时逐项补齐 `Alternate` 与 `Pull` |
| **DMA 架构** | `DMA1_Channel1..7`（大容量型含 `DMA2`），请求到通道为**固定映射** | `DMA1`/`DMA2` 各含 `Stream0..7 × Channel0..7`（支持 FIFO/突发。注：`DMAMUX` 见于 G0/G4/H7，F4 仍按 Stream+Channel 固定表映射） | 重建 `hdma.Instance`（`DMAx_Streamy`）与 `Init.Channel`（`DMA_CHANNEL_n`），核对目标 RM 的 DMA 请求映射表 |
| **时钟与电源** | 复核 HSE/HSI、PLL 倍频、APB 分频 | 对照具体型号的 PLL 分频与调压档位 | 根据供电条件核实主频上限、外设时钟和 Flash 等待周期 |
| **ADC 差异** | 查项目是否执行 `HAL_ADCEx_Calibration_Start` 及其返回值 | 按该系列驱动核实公共分频和可用接口 | 不照搬 F1 的校准调用 |
| **浮点与编译器参数** | 典型 F103 用 Cortex-M3、软件浮点 | F407 可启用 Cortex-M4 单精度 FPU | 与启动文件、预编译库和链接参数核对 ABI。保留精度要求，测量热点代码耗时 |

## 4. CMake + Arm GCC 工程适配要点

1. **工具链文件独立**：使用 `CMAKE_SYSTEM_NAME Generic` 与 `CMAKE_TRY_COMPILE_TARGET_TYPE STATIC_LIBRARY`，显式指定 `arm-none-eabi-gcc` / `objcopy` / `size`，避免宿主编译器混入交叉编译。
2. **第三方 HAL/CMSIS 与自有代码分目标**：
   - 使用匹配芯片的 CMSIS 头、启动文件、链接脚本与 HAL 源码。启动对象直接加入固件目标，核实链接映射中保留向量表。分开维护第三方与自有代码的告警策略，不在分发包夹带 SDK。
   - 自有 `bsp/`、`drivers/`、`app/` 目标启用 `-Wall -Wextra -Werror -ffunction-sections -fdata-sections -fstack-usage`，链接使用 `-Wl,--gc-sections -Wl,-Map=... --specs=nano.specs`。
3. **预设与多平台一致**：通过 `CMakePresets.json` 声明 `Ninja` 生成器、工具链路径与 `CMAKE_EXPORT_COMPILE_COMMANDS=ON`，SDK 路径允许通过环境变量（如 `STM32CUBE_F1_DIR` / `STM32CUBE_F4_DIR`）或 `-D` 注入，不硬编码个人目录。
4. **F1 ↔ F4 CMake 切换清单**：同步替换 CPU/FPU 标志（编译与链接两侧均须更新）、芯片宏定义（如 `STM32F103xB` vs `STM32F407xx` / `STM32F411xE`）、启动文件、链接脚本（核对 Flash/SRAM/CCMRAM 起止地址与长度）、HAL 头/源文件及 `stm32*xx_hal_conf.h`。
5. **与 CubeMX 生成的 CMake 共存**：若使用 CubeMX 生成 CMake，优先将 CubeMX 输出隔离在子目录（如 `cmake/stm32cubemx/CMakeLists.txt`），由顶层 `CMakeLists.txt` 以目标依赖方式链接，防止重新生成覆盖用户自定义测试或编译选项。
