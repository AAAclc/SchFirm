# 在有无 CubeMX 的环境中核对、编辑与闭环验证 .ioc

先核实芯片确切料号、封装、板卡版本和原理图针脚。若输入只是片段，明确哪些结论依赖缺失的时钟、复用或中间件配置。**坚持“AI 主导、脚本辅助”：需求理解、约束核查、参数推导、最小修改和异常归因由 AI 完成；只读脚本仅负责确定性结构校验、快照、差异与日志/构建证据采集。**

## 1. 八步标准操作流程（V02）

默认保护原工程，禁止未经授权覆盖原始归档或原工作目录。无 Python 时按每步括号内的人工方式对照文本，并如实声明未运行脚本。

1. **分析需求与原工程配置**：核对原理图、芯片确切料号/封装、现有 `.ioc`、时钟树与外设占用。对原始工程保留只读快照（`python -I -B -S scripts/audit_project.py snapshot <原工程副本>`；无 Python 时记录关键文件大小与原件备份）。
2. **检查多维硬件与软件约束**：对照官方手册核查引脚复用/整组重映射、时钟分频与外设时钟上限（如未启用外设的潜伏越界时钟参数在启用前必须重算）、DMA 固定通道与中断关联、SWD 调试口保护、以及外设参数改动对业务层常量（如 PWM 满量程刻度、共享总线刷新周期）的联动影响。发现硬冲突立即停止并说明依据与替代方案。
3. **生成最小修改方案**：在动笔前列出目标键、前后值、必须同步更新的关联键（`Mcu.PinsNb`/`Mcu.Pin*`、`Mcu.IPNb`/`Mcu.IP*`、`Dma.RequestsNb`/`Dma.*`、`<IP>.IPParameters`、`SH.*`、`NVIC.*`）、允许变化范围与禁止变化目录。
4. **在独立隔离副本中修改 `.ioc`**：仅审查时不写文件。已获修改授权时在独立可弃副本实施最小文本修改，保留原注释、键序、编码、换行、转义和未知键；绝不跟随越界链接或外部输出路径。
5. **输出结构化修改差异**：运行 `python -I -B -S scripts/check_ioc.py <原.ioc> --diff <副本.ioc>`（无 Python 时逐行比对前后键值），确认只有计划内的键发生变化，路径类敏感字段不回显本机路径。
6. **运行静态结构与资源检查**：
   - 运行 `python -I -B -S scripts/check_ioc.py <副本.ioc>` 复核计数、重复键、物理脚别名、`DMA↔IP`、`SH.*`、`KeepUserCode`、`IPParameters`、同号 `EXTI` 与绝对路径提示。
   - 有完整 CLI 时运行 `schfirm check-resources --from-ioc <副本.ioc> --baseline-ioc <原.ioc>` 核查精确型号（`Mcu.CPN` → `Mcu.UserName` → `Mcu.Name` 交叉一致性）、整组复用、未授权引脚用途替换（`protected_pin_reassigned`、`required_signal_removed`）与 DMA 单条映射错配（`dma_instance_mismatch`）及争用（`dma_channel_conflict`）。未提供 `--baseline-ioc` 时不可宣称已排除历史用途替换。
   - **硬冲突或与改动相关的必要约束未核实（`BLOCKED`）时，禁止进入代码生成。**
7. **获得相应授权后调用 CubeMX（V03）**：
   - 先运行 `python -I -B -S scripts/audit_project.py preflight <副本目录> [--env-json <env.json>]` 核查本机 CubeMX 实际文件版本与注册版本漂移、匹配 DB、匹配固件库、生成前后钩子（`UAScriptBeforePath`/`UAScriptAfterPath`）与迁移弹窗风险。
   - **版本保守策略**：默认保持原工程 `MxDb.Version` 与 `ProjectManager.FirmwarePackage`，禁止静默升级固件库、自动迁移配置或后台下载。凡涉及升级、迁移或下载，须先列明影响并取得明确二次授权。
   - **选定生成模式与弹窗边界**：在运行前显式锁定 `change` / `control` / `repeat` 模式与预期清单。设定有界超时并隔离用户配置；受控交互复测可在已授权前提下选择 `Continue` 保持原 DB；无人值守遇未知弹窗、组件索引刷新卡死或超时时立即终止本次进程并标 `BLOCKED`，禁止自动选 `Migrate` 或无限重试。
8. **生成后完整性、构建与产物核验（V04/V05）**：
   - 解析完整日志：`python -I -B -S scripts/audit_project.py parse-cubemx-log <完整日志> --exit-code <rc> [--timed-out] [--excerpt]`。
   - 核对工程变化：`python -I -B -S scripts/audit_project.py compare-projects <生成前副本> <生成后副本> --mode <change|control|repeat> [--expect <expect.json>] [--log-report <log.json>]`。
   - 具备构建工具且获构建授权时，在构建前再次运行 `preflight` 核对最新源码与静态构建规则，执行干净构建并用 `compare-builds` 核验覆盖率、链接输入、警告增量、产物与符号反汇编。

## 2. 三种生成模式与严禁仅凭退出码判成功（V03）

| 生成模式 | 比较对象 | 通过条件 | 必须拒绝的反例 |
| --- | --- | --- | --- |
| `change`（参数/外设修改） | 生成前锁定预期清单；生成后优先对比原配置再生成组 `A` 与修改组 `B` | 仅预期修改落地，目标文件与预期代码片段命中，用户区与业务目录零损 | 仍生成旧值、仅元数据变化或缺少预期清单 |
| `control`（原配置对照） | 原快照 `ref` 与未改再生成组 `A` | 源码与业务零变化；仅允许可解释的元数据规范化 | 未授权的外设初始化或用户代码改动 |
| `repeat`（重复生成） | 已生成副本 `B` 与二次生成副本 | 须附本次独立运行日志；构建前持久文件集合与内容差异为 0 | 未运行、复用旧日志或第二轮持久文件漂移 |

**统一判定顺序（禁止仅看 `rc == 0` 判 `PASS`）**：
1. 已证实用户代码破坏、业务目录误改、目标配置未生效或致命错误 → `FAIL`。
2. 超时、交互弹窗受阻、缺退出码或缺少必需执行证据 → `BLOCKED`。
3. 进程非零退出、日志缺终结标记（`OK`、`Bye bye`，CubeIDE 工程另核 `End Cube IDE services`）或空生成 → `FAIL`。
4. 退出码 `0` 且生成完成，但含未解释 `[ERROR]`、`OptionalMessage_ERROR` 或仅有日志摘录 → 最高 **`CONDITIONAL_PASS`**（列出未决项，事实与待证假设分列）；若工程完整性通过且获授权可继续构建核验，但编译通过不抹去日志未明异常。
5. 完整日志无未解释错误且满足模式全部证据 → `PASS`。

## 3. 构建可移植性、干净构建与九维完整性（V04/V05）

- **构建前/后两次预检**：识别 `Debug/makefile`、`subdir.mk`、`.cproject` 中的本机绝对路径、缺失 `.ld` 链接脚本或 `-I` 头路径、以及静态 `Debug/objects.list` 与最新源码树失步（`STATIC_MAKEFILE_OUT_OF_SYNC`）。注意 `Debug/objects.list`、`subdir.mk` 是构建输入，不可按 `*.list` 或整删 `Debug/` 清除；旧 `.o/.d/.su/.cyclo/.elf/.bin/.map` 与反汇编列表才属过期产物。不要依赖 `RM := rm -rf` 做 Windows 清理。
- **干净构建与唯一实编覆盖率**：从零旧目标文件的隔离副本开始，核对预期源→目标映射集合 `E` 与本轮唯一实编映射集合 `U` 的交集 `|E ∩ U| / |E|`、`E − U`、`U − E` 与重复项（如 35 条编译命令含 1 条重复与 1 条漏编，真实覆盖为 `34/35`，必须拒绝），再核对链接输入对象与 `.map` 中目标符号处于有效节而非仅位于 `Discarded input sections`。
- **四类缺陷归因**：同工具链下先比较 `ref → A` 再比较 `A → B`，区分 ① 原工程既有警告/错误、② 工具链版本严格度差异（仅在同源跨版本实测支持时断言）、③ 原机遗留可移植性缺陷（如链接脚本绝对路径）、④ 本次修改或再生成引入的新增问题。原有硬错误虽归因于原工程，本轮构建仍须判失败。
- **九维核验与哈希可比性**：核查 `USER CODE` 区块（按相对路径、标签与同名次序配对，区分原文一致与仅换行变化）、自定义源文件、业务目录、外设初始化、引脚复用/DMA、中断/时钟、构建选项、编译警告增量、以及 ELF/MAP/BIN 与目标符号反汇编。仅当输入、CubeMX/DB/FW、编译器/binutils 版本、编译链接选项、链接脚本、链接顺序与 BIN 导出选项全部一致时，才强制同输入 `.bin` SHA-256 一致；否则标 `hash_comparable=false` 并改核目标值、有效符号与节区。原始 `.elf`/`.map`/`.list` 可能含本机路径，仅供本地核验。

## 4. `.ioc` 关键结构与必查不变量

`.ioc` 为 `Key=Value` 文本格式（`#`/`!` 注释，值中冒号与反斜杠常转义为 `\:`、`\\`）。AI 修改或审阅 `.ioc` 时必须维护以下六组一致性：

1. **芯片与封装**：`Mcu.CPN`、`Mcu.UserName`、`Mcu.Name`、`Mcu.Family`、`Mcu.Package` 交叉一致；仅有通配名或字段冲突时禁止推断精确能力。
2. **引脚列表与计数**：每个已配置 `<PIN>.Signal` 必须登记在 `Mcu.Pin0 .. Mcu.Pin<N-1>`，序号连续且 `Mcu.PinsNb=<N>` 一致；同一物理脚不可用别名重复配置（如 `PD0` 与 `PD0-OSC_IN` 并存）；虚拟脚（`VP_*`）与物理脚分列。
3. **外设 IP 列表、共享信号与参数列表**：已启用外设登记在 `Mcu.IP0 .. Mcu.IP<M-1>` 且与 `Mcu.IPNb` 一致；共享信号 `SH.<Sig>.ConfNb` 与条目及 `<Pin>.Signal` 对应；修改或新增外设参数时核对 `<IP>.IPParameters` 同步更新。
4. **外设整组复用与信号合法性**：同一外设各引脚须落入官方参考手册同一合法复用组，严禁跨组混搭。
5. **DMA 登记与通道互斥**：开启任一 DMA 请求时，`Mcu.IP*` 须含 `DMA`，`Dma.RequestsNb` 与 `Dma.Request0..K-1` 及 `Dma.<REQ>.<i>.Instance` 匹配，同时校验单条固定映射正确性与多请求通道互斥。
6. **EXTI、调试口与工程保护**：不同端口同号脚不可共享启用同一 `EXTIx`；未获明确释放授权严禁挪用已核验 SWD 调试脚；确认 `ProjectManager.KeepUserCode=true`。物理 `BOOT0` 与外部上拉须结合原理图核实。

## 5. 在 Skill 根目录试用

以下自编片段不含可编译工程，未经 CubeMX 回读。前两份应退出 0，第三份故意包含重复键、计数不符、同号 EXTI、SWD 占用与 DMA 通道争用，应退出 1；读取或语法错误退出 2。

```text
python -I -B -S scripts/check_env.py
python -I -B -S scripts/check_ioc.py examples/f103_minimal_base.ioc --diff examples/f103_minimal_modified.ioc
python -I -B -S scripts/check_ioc.py examples/f103_bad_conflicts.ioc
python -I -B -S scripts/audit_project.py snapshot .
```
