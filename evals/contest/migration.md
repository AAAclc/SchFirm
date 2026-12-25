# T07 · 三份 STM32F103 SPL 工程的双目标离线迁移

2026-12-20 · 基于 `6905b50` 的工作副本 · [工程目录](../../firmware/migration/) · [逐帧结果、输入和产物摘要](migration/measurements.json) · [回放器](migration/replay.py)

**六个迁移组合均已完成交叉构建与离线逐帧对比。** 三份源工程各有独立业务、输入、预期和可执行文件。F103 先运行，各目标再分别运行。三种芯片各执行 30 帧，共 90 帧，源与目标比较 60 对，每帧 8 字节，差异 0。没有连接设备。L3、L4 和实际 ISR 时间未验，不能将这些结果计为六组实板通过。

## 工程和判据

这批是本项目新写的裸机 C 基准。F103 真正链接 Keil STM32F1xx_DFP 中的 ST 标准外设库。未使用私人教程作为可分发源码，未把 Dock CMSIS 或 V7 HAL 计入 SPL。三个业务各自拥有一份 `app.c` 和一份 `cases.csv`，同一业务的三种目标共享该源码。芯片差异收敛在 [ports](../../firmware/migration/ports/)、启动和链接文件。对照结果不证明任意外部工程都能自动迁移。

**活动调用链**　复位入口 → main → configure → 定时器更新轮询（S1、S2）或定时器更新中断（S3）→ cycle → app_step → flash_read / adc_sample → 组帧与异或校验 → tx_ready → send_byte → USART_SendData 或 usart_data_transmit → 串口数据寄存器。

| 基准 | 输入、初值与顺序 | 迁移前确定的独立要求 |
| --- | --- | --- |
| [S1 外设自检](../../firmware/migration/spl01/app.c) · [7 组输入](../../firmware/migration/spl01/cases.csv) | 100 ms 配置周期，SPI 模式 0、预分频 8。先发 9F 读 EF 40 17，匹配后发 03 读取地址 0 的两个字节 | 样本前提为首字节及其反码。状态 0 正常、1 身份错、2 数据错、3 超时。身份错不继续读，出错数据清零。第 2、10 字节分别模拟无应答，结束片选并重置 SPI，下一轮恢复。无写使能、擦除或编程命令 |
| [S2 采样记录](../../firmware/migration/spl02/app.c) · [10 组输入](../../firmware/migration/spl02/cases.csv) | 20 ms 配置周期，起始时间 0，先 PA0 后 PA1，12 位码各取高 8 位。容量 3，初始空，先插入再报告最老保留项 | 第四对覆盖最早一对。负值表示模拟 EOC 超时，不写半条，时间仍前进。状态低位是数量，0x80 表示覆盖，0x40 表示采样失败。错误帧携带已保存的历史记录。16 位时间为逻辑毫秒，未做物理标定 |
| [S3 定时控制](../../firmware/migration/spl03/app.c) · [13 组输入](../../firmware/migration/spl03/cases.csv) | 10 ms 配置周期。PA0 原码以 2048 为中点，滤波初值 0。每次将上次滤波值和本次偏差相加后除 2，整数向零截断 | 指令限幅 ±500，刚好等于边界不置饱和标记。状态 0 正常、1 饱和、2 采样超时。超时清零滤波和指令，后续由零重新起算。只上报有符号指令，不接电机、不输出驱动 PWM |

帧从字节 0 开始依次为业务标识 A1/A2/A3、从 0 递增的序号、状态、4 字节载荷、前 7 字节的 XOR。S1 载荷为三个身份字节和有效数据。S2 为时间低、高字节及两通道码。S3 为两个小端有符号 16 位数，依次是滤波值和指令。逐字节精确相等，无浮点计算。外设等待有 512 次条件检查上限，串口等待耗尽则终止本帧并增加错误计数，线上可能有残帧。轮询次数不代表毫秒。

## 六格结果与资源

每项运行同一输入序列，先与预先写定的预期比较，再与 F103 输出逐帧比较。每个映像从空目录重新编译后，ELF 和 BIN 摘要都与首轮最终候选相同。以下字节数为 Flash / 静态数据 RAM。RAM 按 data + bss 计算，未计栈。

| 工程 | F103C8T6 对照 | CH32V203C8T6 | GD32F303CCT6 | 源目标一致性 | 独立需求检查 |
| --- | ---: | ---: | ---: | --- | --- |
| S1 | 1908 / 8 | 3544 / 12 | 1876 / 8 | CH 7/7，GD 7/7 | 识别、坏数据拒绝、超时和下一次读成功 |
| S2 | 1888 / 36 | 3492 / 40 | 1892 / 36 | CH 10/10，GD 10/10 | 通道顺序、缺样不入队、时间推进和覆盖边界 |
| S3 | 1824 / 16 | 3484 / 20 | 1828 / 16 | CH 13/13，GD 13/13 | 正负饱和、边界等号、滤波和故障后恢复 |

两种 Arm 链接脚本为栈保留至少 2048 B。WCH 链接脚本单列 2048 B 的 `.stack`，GNU size 会把它并入 bss，上表已扣除这一项。静态占用不能证明栈峰值。9 份编译数据库每份各 7 个翻译单元，全部构建，无诊断警告。核对 map 和反汇编的活动调用，S1 只链接读 Flash 路径，S2、S3 只链接 ADC 路径。六份目标编译清单和 map 均未引入 STM32F10x 源库。

## 芯片适配与待验差异

| 项目 | [STM32F103](../../firmware/migration/ports/f103/) | [CH32V203](../../firmware/migration/ports/ch32v203/) | [GD32F303](../../firmware/migration/ports/gd32f303/) |
| --- | --- | --- | --- |
| 目标、容量 | STM32F10X_MD，M3，64 / 20 KiB | CH32V20x_D6，青稞 RISC-V，64 / 20 KiB | GD32F30X_HD，M4，256 / 48 KiB |
| 启动与链接 | [项目 Arm 启动](../../firmware/migration/arm.c)，Flash 0x08000000，SRAM 0x20000000 | EVT D6 启动、Link.ld，Flash 0，SRAM 0x20000000。启动设置 gp、SP、mtvec，SystemInit 调用 RCC_DeInit | 同一份最小 Arm 冷启动，独立容量、GD 头文件及 TIMER1 向量。未启用硬浮点 |
| 时钟与外设 | 冷复位 HSI 8 MHz，USART1 / SPI1 / ADC1 / TIM2 | HSI 8 MHz，USART1 / SPI1 / ADC1 / TIM2，使用本芯片寄存器定义 | 冷复位 IRC8M，USART0 / SPI0 / ADC0 / TIMER1，使用 RCU 与 GD 标准库 |
| 更新中断 | NVIC 外部 IRQ 28，向量槽 44 | PFIC 编号 44，D6 的 TIM2_IRQHandler，标准 machine 中断返回 mret | NVIC 外部 IRQ 28，向量槽 44，TIMER1_IRQHandler |
| 调试和复用 | SWD，PA13/14 保留 | WCH-Link 的 RISC-V 调试路径，保留 PA13/14 | SWD，PA13/14 保留 |

所有目标按内部 8 MHz、APB 无分频的冷启动条件设计，不依赖外部晶振。PSC 7999，重装值分别 99、19、9。只启用 S3 的更新中断。无 DMA、无 RTOS、无跨任务共享浮点状态，未验证 DMA 迁移。各端都显式核对默认引脚复用，保留调试引脚。PA9 为单向 TX，配置 115200、8N1，分频读回 69。S1 使用 PA4 片选、PA5 时钟、PA6 输入、PA7 输出。S2 使用 PA0/PA1，S3 只用 PA0。

[WeAct BluePill+ V1.1 图纸](https://github.com/WeActStudio/WeActStudio.BluePill-Plus-CH32/blob/0e4cadd52224f5e540a9932484eee93c8cd555b5/HDK/BluePillPlus_V11_SchDoc.pdf)标出 P2.6 为 PA9，P1.12、11、10、9 分别为 PA4、5、6、7，P1.16、15 为 PA0、1。图纸摘要前缀 `0ad32c505ae5a820`。未核本机实物版本。GD32 只核到芯片定义和厂商包，板厂与批次未知。F103 的 [Dock V2 对照](bench.md)只适用于对应底板。三份样例是独立工程，不推定 V7 底板上这些信号可空闲复用。

## 可复现构建

本机使用 CMake 3.28.1、Ninja 1.11.1、Arm GNU 13.3.1、[xPack RISC-V GCC 15.2.0-1](https://github.com/xpack-dev-tools/riscv-none-elf-gcc-xpack/releases/tag/v15.2.0-1)。编译选项在 [compiler.cmake](../../firmware/migration/compiler.cmake) 和 [image.cmake](../../firmware/migration/image.cmake)，均为 GNU C11、`-Os` 和分段回收。F103 用 Cortex-M3 Thumb，GD 用 Cortex-M4 Thumb、soft ABI，CH 用 RV32IMAC_Zicsr、ILP32，链接时选择兼容的 RV32IMC 整数运行库。仅下载并在本机使用以下外部依赖，仓库不包含厂商代码、工具链或生成固件。

- F103 使用 [Keil STM32F1xx_DFP](https://www.keil.arm.com/packs/stm32f1xx_dfp-keil/) 2.4.1 的 `Device`，含 SPL 3.6.2。两个 Arm 工程使用 STM32Cube FW F1 1.8.7 的 `Drivers/CMSIS/Include`。
- CH 使用 [openwch/ch32v20x 固定版本](https://github.com/openwch/ch32v20x/tree/b375bbbc7dfe8642d6fb7c17e6d3207ee1c3c9c1/EVT/EXAM)，保留 `SRC` 与 `USART/USART_Polling/User`。按 SDK 轮询示例核对 GPIO 和串口初始化，业务改用 USART1。D6 启动文件与 C8 链接布局直接取自 SDK。
- GD 使用 [GigaDevice GD32F30x_DFP](https://www.keil.arm.com/packs/gd32f30x_dfp-gigadevice/) [2.2.1 包](https://www.gd32mcu.com/data/documents/pack/GigaDevice.GD32F30x_DFP.2.2.1.pack) 解压后的 `Device`。包 SHA-256 为 `640b4867d3c6e7e799c89cb78935ec1412021e00b210e5ed73d0a030ace7f9d5`。核对包内 GD32F303CC 的存储定义、HD 启动向量与外设源码。

**本机复跑**　完整构建和记录保存在本机忽略目录。执行以下命令会核对现有结果并重新模拟，不更新日志。首次使用新环境请按下一段构建。

```powershell
& .\vendor_sdk\t07\env\Scripts\python.exe evals/contest/migration/replay.py vendor_sdk/t07/build t07-final f103 ch32v203 gd32f303 --check
```

**从干净源码重建**　在仓库根目录运行 PowerShell。先把两种 GCC 的 bin、CMake、Ninja 加入当前终端 PATH。示例约定把四个依赖根目录放到 `$kitRoot` 下相应位置，可改成已有安装的实际路径。xPack 和构建目录均使用纯英文路径。本机首次在中文路径下遇到汇编器无法创建对象文件，移至英文目录后解决。

```powershell
$kitRoot = Join-Path $env:LOCALAPPDATA 'SchFirmSDK'
$env:MIG_CORE = "$kitRoot/CMSIS/Include"
$kit = @{
    f103 = "$kitRoot/STM32F1xx_DFP/2.4.1/Device"
    ch32v203 = "$kitRoot/ch32v20x/EVT/EXAM"
    gd32f303 = "$kitRoot/GD32F30x_DFP/2.2.1/Device"
}
$work = Join-Path $env:TEMP ("sf-" + [guid]::NewGuid().ToString("N"))
New-Item -Type Directory -Path $work | Out-Null
Copy-Item -Recurse -LiteralPath firmware/migration -Destination "$work/src"
uv venv --python 3.12 "$work/env"
$py = "$work/env/Scripts/python.exe"
uv pip install --python $py unicorn==2.1.4 pyelftools==0.32
foreach ($chip in 'f103','ch32v203','gd32f303') {
    $env:MIG_SDK = $kit[$chip]
    foreach ($app in 'spl01','spl02','spl03') {
        $key = "${app}_$chip"
        $dir = "$work/build/$key"
        cmake -S "$work/src/$app/$chip" -B $dir -G Ninja
        if ($LASTEXITCODE) { throw "$key configure" }
        cmake --build $dir
        if ($LASTEXITCODE) { throw "$key build" }
    }
}
& $py evals/contest/migration/replay.py "$work/build" t07-final f103 ch32v203 gd32f303
if ($LASTEXITCODE) { throw "replay" }
& $py evals/contest/migration/replay.py "$work/build" t07-final f103 ch32v203 gd32f303 --check
if ($LASTEXITCODE) { throw "check" }
```

新一轮用新的构建目录和轮次标识，单组可在回放命令末尾追加 `--app 1`。首次安装需要包源或缓存。编译和回放均不需要调试器。

## 反例与恢复

| 在可弃副本中仅改变一项 | 首次失败 | 恢复 |
| --- | --- | --- |
| GD S3 把 `filtered > 500` 改为 `>= 500`，重新构建 | 退出 1。序号 1，输入 3048，滤波值恰为 500。字节 2 从 00 变为 01。期望 `a30100f401f401a2`，实得 `a30101f401f401a3` | 还原、清洁重建，13/13 通过，BIN 逐字节恢复 |
| 用 F103 的 S3 ELF 替换 GD 的 S3 ELF | 同为 Arm 也被拦截。已有记录核验报 wrong artifact，新建回放报 wrong target identity，均退出 1 | 放回正确产物和记录，13/13 通过 |
| 保留正确文件，用 old-round 代替 t07-final 执行 --check | stale run，退出 1 | 恢复轮次，13/13 通过 |

回放器加载实际 ELF 段、核对启动入口、S3 定时器向量、工程标识和业务摘要，调用目标指令中的 `configure` 和 `cycle`。输入为合成寄存器读写，检查引脚模式、分频、SPI 命令、ADC 通道顺序和 UART 数据寄存器写入。日志绑定轮次、芯片、工程、ELF、业务源码和输入摘要，复核时重新执行并比较完整记录。未模拟从上电开始的全部启动过程、中断到达、模拟信号、时钟漂移或线路故障。

## 剩余验收

- **E**　6/6 组合有 L1 构建和 L2 对照；**GD32F303CCT6 侧（3/6）已补充裸核心板 L3a 真机硅片实测**（见 [l3-gd32-bench.md](l3-gd32-bench.md)：`S3` `TIMER1` ISR 含 8 字节串口发送实测硬件 WCET `4,977 cyc = 623.7 µs` / `10 ms` 预算 `6.24%`、`S2` 环缓覆盖实证 WCET `700.3 µs`、`S1` 裸板无 Flash 如实拒识 `status=1`、三项 `tx_faults=0`、实测栈峰值均为 `112 B`）。`CH32V203C8T6`（3/6）尚无实板数据，且 Dock V2 外部 W25Q64 实测与 USB-TTL 物理线端波形仍为 `NOT_RUN`。
- **F**　已由 [目标 F 三芯迁移报告](v7-hal-migration.md) 与 [GD32F303 L3a 裸板实测](l3-gd32-bench.md) 补齐三芯 L1/L2 与 GD32F303 裸板 L3a；F103/CH32V203 实板、底板外设与 L4 整车仍为 `NOT_RUN`。
