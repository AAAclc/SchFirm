# 在有无 CubeMX 的环境中核对、编辑与闭环验证 .ioc

先核实芯片确切料号、封装、板卡版本和原理图针脚。若输入只是片段，明确哪些结论依赖缺失的时钟、复用或中间件配置。**坚持“AI 主导、脚本辅助”：需求理解、约束核查、参数推导、最小修改和异常归因由 AI 完成；只读脚本仅负责确定性结构校验、快照、差异与日志/构建证据采集。**

## 1. 八步标准操作流程（V02）

默认保护原工程，禁止未经授权覆盖原始归档或原工作目录。无 Python 时按每步括号内的人工方式对照文本，并如实声明未运行脚本。

1. **分析需求与原工程配置**：核对原理图、芯片确切料号/封装、现有 `.ioc`、时钟树与外设占用。对原始工程保留只读快照（`python -I -B -S scripts/audit_project.py snapshot <原工程副本>`；无 Python 时记录关键文件大小与原件备份）。
2. **检查多维硬件与软件约束**：对照官方手册核查引脚复用、时钟分频与外设时钟上限（如未启用外设的潜伏越界时钟参数在启用前必须重算）、DMA 路由与中断关联、SWD 调试口保护、以及外设参数改动对业务层常量（如 PWM 满量程刻度、共享总线刷新周期）的联动影响。发现硬冲突立即停止并说明依据与替代方案。
3. **生成最小修改方案**：在动笔前列出目标键、前后值、必须同步更新的关联键（`Mcu.PinsNb`/`Mcu.Pin*`、`Mcu.IPNb`/`Mcu.IP*`、`Dma.RequestsNb`/`Dma.*`、`<IP>.IPParameters`、`SH.*`、`NVIC.*`）、允许变化范围与禁止变化目录。
4. **在独立隔离副本中修改 `.ioc`**：仅审查时不写文件。已获修改授权时在独立可弃副本实施最小文本修改，保留原注释、键序、编码、换行、转义和未知键；绝不跟随越界链接或外部输出路径。
5. **输出结构化修改差异**：运行 `python -I -B -S scripts/check_ioc.py <原.ioc> --diff <副本.ioc>`（无 Python 时逐行比对前后键值），确认只有计划内的键发生变化，路径类敏感字段不回显本机路径。
6. **运行静态结构与资源检查**：
   - 运行 `python -I -B -S scripts/check_ioc.py <副本.ioc>` 复核计数、重复键、物理脚别名、`DMA↔IP`、`SH.*`、`KeepUserCode`、`IPParameters`、同号 `EXTI` 与绝对路径提示。
   - 有完整 CLI 时运行 `schfirm check-resources --from-ioc <副本.ioc> --baseline-ioc <原.ioc>`，核查精确型号（`Mcu.CPN` → `Mcu.UserName` → `Mcu.Name` 交叉一致性）、复用、历史引脚用途替换及 DMA 错配和争用。未提供 `--baseline-ioc` 时不可宣称已排除历史用途替换。
   - 完整 CLI 0.1.1 起，保存第 5 步带 `--diff` 的输出到 `diff.json`，上条资源命令加 `--out resources.json`。分别核对两次进程退出码与报告字段。紧邻生成前执行 `schfirm gate-ioc <原.ioc> <副本.ioc> --structure diff.json --resources resources.json`。这一步按角色复读两份 IOC 的原始字节并核对报告摘要。必须同时满足退出 0 和 `data.allowed=true`，列出包括 BOOT0 在内的未决事项。有任何输入变化时重跑两项检查，禁止手改摘要。没有完整 CLI 时只能报告实际完成的检查，不能宣称已通过该门禁。
   - **硬冲突或与改动相关的必要约束未核实（`BLOCKED`）时，禁止进入代码生成。** 摘要用于识别误用的文件，不能证明报告来自可信程序。仅用本次可信工具产生的报告，保持副本独占，检查后再被改动时停止。
7. **获得相应授权后调用 CubeMX（V03）**：
   - 先运行 `python -I -B -S scripts/audit_project.py preflight <副本目录> [--env-json <env.json>]` 核查本机 CubeMX 实际文件版本与注册版本漂移、匹配 DB、匹配固件库、生成前后钩子（`UAScriptBeforePath`/`UAScriptAfterPath`）与迁移弹窗风险。
   - **版本保守策略**：默认保持原工程 `MxDb.Version` 与 `ProjectManager.FirmwarePackage`，禁止静默升级固件库、自动迁移配置或后台下载。凡涉及升级、迁移或下载，须先列明影响并取得明确二次授权。
   - **选定生成模式与弹窗边界**：在运行前显式锁定 `change` / `control` / `repeat` 模式与预期清单。设定有界超时并隔离用户配置；受控交互复测可在已授权前提下选择 `Continue` 保持原 DB；无人值守遇未知弹窗、组件索引刷新卡死或超时时立即终止本次进程并标 `BLOCKED`，禁止自动选 `Migrate` 或无限重试。
   - **核对实际生成目录**：保留 `ProjectManager.ProjectName`，用独立的上层目录隔离同名工程。CubeMX 可能按项目名另建子目录。生成后逐项确认目标源码确实在计划目录内更新，并从同一目录构建。若日志有 `OK` 而目标仍是旧源码，先标记目录不匹配并停止验收。
8. **生成后完整性、构建与产物核验（V04/V05）**：
   - 解析完整日志并绑定本轮身份与摘要：`python -I -B -S scripts/audit_project.py parse-cubemx-log <完整日志> --exit-code <rc> --mode <change|control|repeat> --run-id <唯一标识> --input-ioc-sha256 <真实输入IOC原字节SHA256> --input-snapshot-sha256 <输入树SHA256> --output-snapshot-sha256 <输出树SHA256> --project-dir <生成后副本> [--toolchain STM32CubeIDE] [--timed-out] [--excerpt]`（无运行证据或仅回放历史摘录时，仍可省略模式/快照字段做静态日志诊断，并明确列出未核实项）。
   - 按模式核对工程变化（多 `.ioc` 时用 `--ioc <相对路径>` 显式指定，不默认取第一个）：
     - `control`：`python -I -B -S scripts/audit_project.py compare-projects <原样只读目录> <对照生成副本> --mode control --log-report <control_log.json>`
     - `change`：`python -I -B -S scripts/audit_project.py compare-projects <基线副本> <修改生成副本> --mode change --expect <expect.json> --log-report <change_log.json> --pre-gen-dir <已改未生成副本>`（生成前在 `<expect.json>` 中锁定 `target_files`、`allowed_ioc_keys`、`expected_ioc_values`、`expected_snippets`、`forbidden_snippets`）
     - `repeat`：`python -I -B -S scripts/audit_project.py compare-projects <首次生成副本> <再次生成副本> --mode repeat --log-report <repeat_log.json> --prior-log-report <首次_log.json>`
   - 具备构建工具且获构建授权时，在构建前再次运行 `preflight` 核对最新源码与静态构建规则，执行干净构建并用 `compare-builds` 核验覆盖率、链接输入、警告增量、产物与符号反汇编。

### 芯片资源规则范围

- **STM32F103C8T6 / CBT6（LQFP48）** 按 AFIO 整组重映射和 DMA1 固定通道检查已登记的信号。
- **STM32F411CEU6（UFQFPN48）** 按每个引脚的 AF 检查 USART1/2/6 的 TX/RX、I²C1 的 SCL/SDA、SPI1 和 TIM3 CH1–4。DMA 校验 USART1/2/6、I²C1、SPI1 收发的物理 Stream 与通道选择号。两条同时启用的请求共用 Stream 即冲突，即使选择号不同。CubeMX 只写 `Instance` 时，可根据对应手册的已核验请求和 Stream 确定其唯一选择号。依据 [ST DS10314](https://www.st.com/resource/en/datasheet/stm32f411ce.pdf) 和 [ST RM0383](https://www.st.com/resource/en/reference_manual/rm0383-stm32f411xce-advanced-armbased-32bit-mcus-stmicroelectronics.pdf#page=171)。
- 两类规则都使用各自封装、SWD、EXTI 和基线证据。芯片身份不明、相近型号、表外信号或缺失 DMA 分配须另行核查。电气条件、时钟正确性和实板行为有各自的验收步骤。

完整验收还需满足以下条件。

- 用真实生成后目录作为 `--project-dir`，将日志、预期清单和报告保存在工程树外。解析器独立采集 `project_snapshot_sha256`，与输出树核对。缺少目录、旧报告缺少实测摘要时只能做静态诊断，重新解析完整原始日志后再验收。
- 每次只选一份 IOC。`--ioc`、清单的 `ioc_file` 与 `target_files` 中的 IOC 必须一致，其他 IOC 在生成前后均须保持原样。改动 IOC 时，预先声明非空的 `allowed_ioc_keys` 或所选文件的 `allowed_changes` 键列表，并给出对应的 `expected_ioc_values`。若生成器会等价重排，预先写明 `pre`、`post` 和 `reason`。
- `change` 至少列出一个生成源码或头文件目标。每个目标都要有非空的 `expected_snippets`，用于确认预期的有效赋值或调用。未改文件的保护断言只作补充。
- `repeat` 的两份报告分别核对工程快照、持久文件路径和实际落盘情况。日志摘要必须为 64 位十六进制，大小写不同的相同摘要仍视为复用。超时造成的记录和终结标志不全判为 `BLOCKED`，独立证实的损坏仍判为 `FAIL`。

### 版本选择与生成顺序

先从原件只读副本 ref 锁定 `MxCube.Version`、`MxDb.Version`、`ProjectManager.FirmwarePackage`。用 [工具页](tools.md) 查实际运行文件和隔离目录中可用的 DB、固件与 Drivers。分开读 `generation_preflight` 和 `build_existing_source_preflight`。旧电脑的构建路径不决定能否生成，须在生成前说明并安排独立构建副本。未审查的钩子、越界输出、未解决的必要资源或目标不明确时停下。

- 匹配资源缺失时阻止生成。仅 `migration_dialog_risk` 为真不代表必须升级。若确需迁移或下载，单独列影响并取得授权，另设基线，不能夹在参数调整中。普通修改禁止把三个版本键加入允许列表。
- 有版本差异时先核实本机实际程序版本与文件摘要、原三项版本、候选版本、提示完整内容及选项语义，匹配本机已实测的保留旧版记录。允许受控交互时仅选择明确保留原版本的 Continue。未知或未验证组合、只有标题、选项变化、超时均停止本轮并标 BLOCKED。禁止盲点坐标、默认回车和自动 Migrate。串行运行，每轮独立用户目录、临时目录和输出副本，禁止复用失败目录。
- 若本机已验证特定版本组合的 `popupwrapper` 应答，才可按记录在加载前设置。下例只展示已验证 `OK` 对应 Continue 的情况。**不得跨组合照抄**，无弹窗需求时去掉前两行。以实际工具支持的批处理入口 `-q <脚本文件>` 执行，替换占位符并按工具要求引用路径，设超时，保留完整输出。发现未预期提示即停。事后复查提示文本和磁盘结果，异常输出一律隔离。

```text
popupwrapper set
popupwrapper record_answer "New STM32Cube firmware version available" OK
config load <本轮可弃副本中的IOC>
project path <该副本工程根目录>
project generate
exit
```

先在 ref 的新副本生成 A 并运行 control。对照未通过时不得作为基线。保留只改预期参数的未生成副本 pre，复制 pre 生成 B。用 A 与 B 执行 change，同时对 ref、A、pre、B 逐项比对三个版本和受保护目录，防止两组共同漂移。输入树摘要来自实际生成前的目录，输出树摘要来自生成后且尚未构建的目录。每轮独立记录首次结果与重试结果。有重复生成要求时再从 B 的新副本执行 repeat。

日志解析和工程比较必须一起看。启动数据库允许与工程不同，`generation_dbs` 记录实际生成时最近加载的数据库。与 IOC 冲突时停止并核对，旧报告缺生成时段信息时重新解析。无切换记录时人工补查实际数据库来源。版本改写、头文件缺失或保护区受损均判 FAIL，即使生成结束标记齐全也不得构建。无 Python 时直接核查三项版本、日志时序、完整文件清单、逐块用户代码和实际赋值，任何必要证据缺失都标受阻。

## 2. 三种生成模式与严禁仅凭退出码判成功（V03）

| 生成模式 | 比较对象 | 通过条件 | 必须拒绝的反例 |
| --- | --- | --- | --- |
| `change`（参数/外设修改） | 生成前锁定预期清单（含 `expected_ioc_values`）与 `--pre-gen-dir`；生成后优先对比原配置再生成组 `A` 与修改组 `B` | 仅预期修改落地，真实输入 IOC 摘要、回写 IOC 目标值、本轮生成记录覆盖目标源码与有效代码片段全部命中，用户区与业务目录零损 | 仍生成旧值、IOC 回写漂移、日志未覆盖目标源码、输入摘要矛盾或缺少 `--pre-gen-dir`/预期清单 |
| `control`（原配置对照） | 原快照 `ref` 与未改再生成组 `A` | 源码与业务零变化；仅允许可解释的元数据规范化，且 `run_id`、`mode`、输入 IOC 摘要与双端快照齐全 | 未授权的外设初始化/用户代码改动、缺运行标识或输入摘要不符 |
| `repeat`（重复生成） | 已生成副本 `B` 与二次生成副本 | 须同时提供本轮 `--log-report` 与前次 `--prior-log-report`（两轮独立标识与日志且前次输出快照绑定 `B`）；构建前持久文件集合与内容差异为 0 | 缺前次报告、未运行、复用旧日志/标识、错组前次报告或第二轮持久文件漂移 |

**统一判定顺序（禁止仅看 `rc == 0` 判 `PASS`）**：
1. 已证实用户代码破坏、业务目录误改、目标配置未生效或致命错误 → `FAIL`。
2. 超时、交互弹窗受阻、缺退出码或缺少必需执行证据 → `BLOCKED`。
3. 进程非零退出、日志缺终结标记（`OK`、`Bye bye`，CubeIDE 工程另核 `End Cube IDE services`）或空生成 → `FAIL`。
4. 退出码 `0` 且生成完成，但含未解释 `[ERROR]`、`OptionalMessage_ERROR` 或仅有日志摘录 → 最高 **`CONDITIONAL_PASS`**（列出未决项，事实与待证假设分列）；若工程完整性通过且获授权可继续构建核验，但编译通过不抹去日志未明异常。
5. 完整日志无未解释错误且满足模式全部证据 → `PASS`。

## 3. 构建可移植性、干净构建与九维完整性（V04/V05）

- **构建前/后两次预检**：识别 `Debug/makefile`、`subdir.mk`、`.cproject` 中的本机绝对路径、缺失 `.ld` 链接脚本或 `-I` 头路径、以及静态 `Debug/objects.list` 与最新源码树失步（`STATIC_MAKEFILE_OUT_OF_SYNC`）。注意 `Debug/objects.list`、`subdir.mk` 是构建输入，不可按 `*.list` 或整删 `Debug/` 清除；旧 `.o/.d/.su/.cyclo/.elf/.bin/.map` 与反汇编列表才属过期产物。不要依赖 `RM := rm -rf` 做 Windows 清理。
- **干净构建与唯一实编覆盖率**：从零旧目标文件的隔离副本开始，核对预期源→目标映射集合 `E` 与本轮唯一实编映射集合 `U` 的交集 `|E ∩ U| / |E|`、`E − U`、`U − E` 与重复项（即使总数相等也要拒绝漏编和重复），再核对链接输入对象与 `.map` 中目标符号处于有效节而非仅位于 `Discarded input sections`。
- **四类缺陷归因**：同工具链下先比较 `ref → A` 再比较 `A → B`，区分 ① 原工程既有警告/错误、② 工具链版本严格度差异（仅在同源跨版本实测支持时断言）、③ 原机遗留可移植性缺陷（如链接脚本绝对路径）、④ 本次修改或再生成引入的新增问题。原有硬错误虽归因于原工程，本轮构建仍须判失败。
- **九维核验与哈希可比性**：核查 `USER CODE` 区块（按相对路径、标签与同名次序配对，区分原文一致与仅换行变化）、自定义源文件、业务目录、外设初始化、引脚复用/DMA、中断/时钟、构建选项、编译警告增量、以及 ELF/MAP/BIN 与目标符号反汇编。仅当输入、CubeMX/DB/FW、编译器/binutils 版本、编译链接选项、链接脚本、链接顺序与 BIN 导出选项全部一致时，才强制同输入 `.bin` SHA-256 一致；否则标 `hash_comparable=false` 并改核目标值、有效符号与节区。原始 `.elf`/`.map`/`.list` 可能含本机路径，仅供本地核验。

### 构建清单最小示例

先从静态规则、源文件和响应文件交叉确定预期集合，再从干净构建记录取得实际集合。对每组分别保存下列 JSON，路径相对构建目录规范化，`build_dir` 指向该组实际构建目录。示例只有一个源文件，必须替换为实测全集，不能反过来用编译日志生成预期集合。构建前记录旧目标，构建后读取退出码、响应文件与真实链接命令。

```json
{
  "build_dir": "build",
  "exit_code": 0,
  "preexisting_objects": [],
  "expected_mappings": {"src/task.c": "src/task.o"},
  "response_files": {"objects.list": ["src/task.o"]},
  "link_inputs": ["src/task.o"]
}
```

按实际构建提供 `toolchain_fingerprint`。字段包括 `cubemx_version`（运行日志的 app_version）、`db_version`、`fw_version`、`compiler_version`、`binutils_version`、`cflags`、`ldflags`、`linker_script_sha256`、`startup_files_sha256`、`input_snapshot_sha256`、`link_order`、`objcopy_flags`、`same_functional_input`。工具版本从运行记录取得，不能填注册值或照抄项目元数据。缺证据只做已支持的核验，禁止补造指纹。

```text
python -I -B -S scripts/audit_project.py compare-builds <对照日志> <本轮日志> --build-a <对照清单> --build-b <本轮清单> --bin-a <对照BIN> --bin-b <本轮BIN> --elf-a <对照ELF> --elf-b <本轮ELF> --map-a <对照MAP> --map-b <本轮MAP> --symbol <目标符号>
```

无 Python 时人工逐行对照源文件、唯一目标、响应文件、链接映射和反汇编。逐项列出缺失、重复和额外输入。不能从构建日志行数推断覆盖率，也不能从初始化赋值推断实板通信。按 [验证页](verification.md) 报告。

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
