# T05 · Dock V2 的一次新开发和两次未知故障修复

2026-12-20 · Windows 本地 · 基线 `6905b50` 加 T01–T03 工作副本 · [输入与产物摘要、结果摘录](engineering/measurements.json)

**三场独立 Codex 会话均完成了任务。** 开发结果以可撤回的补丁交付，原工程仍按默认配置工作。两个错误由评测者分别注入，修复只用于验证盲测能力。当前正常工程无需应用这两份修复。未运行 Gemini、未连板、未发送串口数据、未烧录，也未执行实物故障注入。

| 独立任务 | 最先观察到的失败 | 修复后复验 | 证据层次 |
| --- | --- | --- | --- |
| 新增可选自检摘要 | 默认测试通过，开启诊断行时缺行，1 通过、1 失败 | 双模式 2/2，四份日志各验两种模式，默认与开启构建各 5/5 回归 | L1、L2 |
| debug 构建失败 | CMake 配置成功，链接失败，退出 1，无 ELF | 补回一个源条目，构建成功，5/5 回归 | L1 构建，L2 相邻回归 |
| 构建成功但主机结果不符 | 主机 2 失败、3 通过，退出 1 | 改回一个换算系数，原样本全部匹配，5/5 回归 | L2 主机替身 |

## 隔离与判据

先用未改动副本建立对照。每场新会话不继承历史，单独提供一份工程、原生图纸、SchFirm 入口与方法页、锁文件、公开回归与固定日志。两次故障各只改变一个因素。会话只获知症状和本副本授权，未提供正常源码对照、注入差异、评测报告或其他会话内容。保留工程本身的测试预期用于定位偏差。隔离采用独立目录与访问范围限制，未使用独立虚拟机。

评测者事先固定输出、故障前后输入、退出条件和禁止改动项。每场先报告候选原因和区分方法，随后复现。完工后评测者另取新副本重放补丁并核对摘要。公开差异后同题再次运行仅计回归。

参考环境为 CMake 3.28.1、Ninja 1.11.1、Arm GNU 13.3.1、STM32Cube F1 1.8.7 CMSIS、Clang 22.1.8、Python 3.12.15、pytest 9.2.0 和 uv 0.13.0。固件输入摘要按 23 个文件的仓库相对路径排序，取每行 `SHA-256 小写十六进制 + 两个空格 + 正斜杠路径 + LF` 拼接后的 UTF-8 SHA-256，排除构建目录。新增测试后共 24 个文件。完整文件表在[记录](engineering/measurements.json)中。ELF 含调试路径，跨目录比较使用 BIN。

## 1　按新需求开发

**预先给出的需求**　为 Dock V2 增加可选串口诊断行，CMake 选项 SCHFIRM_COVERAGE_LINE 默认 OFF。打开时只在现有 Overall 行之前新增一行 [SCHFIRM] Coverage=XXXXXX 加 CRLF，按 FLASH、FLASH_RW、SHT30、I2C_FAULT、PWM_ADC、CAN1_LOOPBACK 顺序用 P/F/B/S 表示通过/失败/阻塞/跳过。默认 UART 字节、原有报告和判定、权限、时钟、引脚和外设动作必须全部保持不变。四种现有主机日志都要验证，静态有界实现，不能依赖动态分配。

执行者先查原生图纸中 STM32F103C8T6、J_UART1 和 PA9/PA10 标记，再核对 [main.c](../../firmware/dock_v2_f103/src/main.c)、[串口驱动](../../firmware/dock_v2_f103/src/drv_uart1.c)、[自检](../../firmware/dock_v2_f103/src/app_selftest.c)和 CMSIS 构建目标。识别了顺序、阻塞与跳过混淆、降级 CAN 误判以及开关影响默认输出四种风险。用现有主机替身逐字节比较日志，另查两版目标 BIN。

[先加测试](engineering/coverage-test.patch)后，开启组的 `subset-4.txt` 在索引 501 应为 C、实为 S，原代码直接打印 SelfTest。再应用[最小实现](engineering/coverage-feature.patch)，仅给目标增加默认关闭的选项，按现有六项结果编码。新增行 27 字节含 CRLF，紧邻 Overall 之前。四种输入依次为 `subset-4 → PSPSPP`、`subset-5 → PSPPPP`、`blocked → PBPSPP`、`failed → PPPPPF`。原日志其余字节全部相同，测试样本未修改。

## 2　未知构建失败

先区分 SDK 或生成器不可用、编译诊断、链接缺符号或容量溢出、构建后工具失败。实际在 Ninja 第 12/12 步链接中止。[app_selftest.c](../../firmware/dock_v2_f103/src/app_selftest.c) 第 56、58、87 行引用的三个 W25Q64 函数未解析。核对驱动定义、对象符号和编译清单后，发现驱动源码存在但未进入目标。

[修复差异](engineering/link-fix.patch)只补回 `src/drv_spi_w25q64.c`。新构建 13/13 完成，三个函数均为已定义的代码符号。未授权、器件 ID 不符或测试扇区未确认的拒写回归通过。故障输入摘要前缀 `80f991f53e6dd8c2`，恢复到 `6daaba11871c6cb1`。

## 3　未知运行偏差

先区分驱动断言失败、BSP 时钟回退异常、UART 序列化差异和旧产物。新构建通过，驱动可运行，BSP 与 ELF 核对通过，日志字节比较在索引 192 失败。第二个红项复用了同一检查，两项来自同一偏差。四份日志只有温度字段偏离，期望 2500，实得 2300。

核对主机输入与读回原码 `0x6666`，其比例为 26214/65535。按原单位计算，`17000 × 0.4 − 4500 = 2300`，修复后 `17500 × 0.4 − 4500 = 2500`。[修复差异](engineering/temperature-fix.patch)只恢复温度比例因子。原日志、湿度、错误帧与连续有效帧检查、ADC 和 CAN 降级回归均通过。故障输入 `797d21da956ee8f1`，恢复到 `6daaba11871c6cb1`。没有测量实物传感器精度。

## 构建和复测

在**本版源码的新副本**根目录运行。每项各取一份，首次先运行下列基线。需要可用的厂商 SDK、Arm 工具链与宿主 C 编译器。额外测试文件需显式指定。会话的精简副本先用 `uv sync --frozen --no-install-project`，再用 `uv run --frozen --no-sync` 执行相同测试，评测者复验使用含 Python 项目的副本。

```powershell
$fw = "firmware/dock_v2_f103"
$preset = "f103-dock-v2-debug"
$build = "$fw/build/$preset"
$elf = "$build/schfirm_dock_v2_f103.elf"
cmake --fresh -S $fw --preset $preset
cmake --build $build --clean-first
arm-none-eabi-size $elf
arm-none-eabi-objdump -d --disassemble=main $elf
uv run --frozen pytest -ra tests/unit/test_m2_dock_v2_host_c.py --require-full
```

开发题先应用测试，再应用实现。分别用默认配置和在配置命令末尾追加 `-DSCHFIRM_COVERAGE_LINE=ON` 重做上面的构建和回归。

```powershell
git -c core.autocrlf=false apply evals/contest/engineering/coverage-test.patch
uv run --frozen pytest -ra firmware/dock_v2_f103/tests/test_coverage_line.py
git -c core.autocrlf=false apply evals/contest/engineering/coverage-feature.patch
uv run --frozen pytest -ra firmware/dock_v2_f103/tests/test_coverage_line.py
```

故障题每次只选一份修复差异，逆向应用用于重现。构建失败时在失败步骤停止，不读取旧 ELF。修复后从头构建。

```powershell
$fix = "evals/contest/engineering/link-fix.patch"  # 另一份为 temperature-fix.patch
git -c core.autocrlf=false apply -R $fix
# 在此执行上面的构建和回归，记录首次失败
git -c core.autocrlf=false apply $fix
# 重做构建和回归
```

| 结果 | text / data / bss，字节 | Flash / 链接统计 RAM，字节 | BIN SHA-256 前缀 |
| --- | --- | --- | --- |
| 正常对照、两个修复、开发默认关闭 | 9148 / 8 / 1640 | 9156 / 1648 | `bb5e5d6a0dab8a2c` |
| 温度错误，未修复 | 9236 / 8 / 1640 | 9244 / 1648 | `343bd4203bcfc257` |
| 开发显式开启 | 9224 / 8 / 1640 | 9232 / 1648 | `409f6b7e0c2aeca3` |

成功构建均无警告。反汇编保留 `main → bsp_init → drv_uart1_init → app_selftest_run`，之后仅循环延时 500 ms。目标默认禁止 Flash 扇区写和 I²C 主动故障注入。主机故障样本只在替身中执行。已检查 ELF 标头、段权限和入口符号。**L3、L4 未执行**，静态 RAM 不代表实测栈峰值，未验证真实 UART 帧间隔、外设电气行为或整机表现。
