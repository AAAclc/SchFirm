# SchFirm STM32CubeMX 工程闭环验证补充设计

- **文档日期**　2026-12-23，2026-12-24 按 Codex 独立复核结果修订。
- **状态**　设计已修订，交 Gemini 实施。第 1–3 节记录现有证据及缺口，第 4–6 节规定待实现能力。历史验收结果不能代替新功能验收。
- **复核基线**　Git HEAD `6905b50` 加[实施前文件清单](#7-实施前文件清单)所列工作树内容。历史验收包位于 `dist/cubemx-balance-car-9c461428/`。
- **配套计划**：[2026-12-23-schfirm-cubemx-validation-implementation-plan.md](2026-12-23-schfirm-cubemx-validation-implementation-plan.md)

**目标**　AI 负责需求分析、参数选择、最小修改和结论。通用脚本提供可复核的事实。以既有 STM32 工程为起点，逐项验证 `.ioc` 差异、CubeMX 生成、干净构建和固件行为证据。缺少任一工具时继续交付其余可做的工作。

---

## 1. 独立复核：Codex 真实平衡车工程验收记录

复核范围包括原始 ZIP、交付 ZIP、29 项校验和、7 份构建日志、3 份 CubeMX 日志摘录、4 份结构检查输出和保留的修改组 ELF、MAP、BIN。历史基准组的 BIN 哈希和差异偏移来自 `evidence/results.json`。现有材料只保留一份 BIN，无法重新执行两份 BIN 的逐字节比较。

### 1.1 已独立确认的事实

| 核验维度 | 报告宣称 | 独立复核方法与结果 | 结论 |
| --- | --- | --- | --- |
| 原始归档保护 | 大小 `8,944,119` B，SHA-256 `ee20020e...`，未修改 | 直接计算原归档大小、修改时间（`2025-11-17T13:42:06Z` = `1763386926000000000` ns）与 SHA-256，与 `results.json` 完全一致 | **确认通过** |
| 交付清单完整性 | `SHA256SUMS.txt` 可复核交付物 | 按 UTF-8 逐行校验全部 29 项，29/29 匹配，0 项偏差 | **确认通过**（发现编码细节见 §1.2） |
| 原包与交付包文件差异 | 剔除旧产物与 `.launch`，仅核心配置与 `usart.c` 等变更 | 内存只读对比原包（270 文件）与交付包（128 文件）：删去 142 项（35 `.o`、35 `.d`、34 `.su`、34 `.cyclo`、1 `.elf`、1 `.map`、1 `.list`、1 `.launch`），新增 0 项，仅 5 项变更（`.ioc`、`Core/Src/usart.c`、`.cproject`、`.settings/language.settings.xml`、`Debug/makefile`），其余 123 项（含全部 `APP/`、`Lib/`、`Drivers/` 及其他 `Core/` 文件）逐字节一致 | **确认通过** |
| USER CODE 保留 | `Core/` 内 160 个区块、26 个非空块完整保留 | 直接扫描交付包 `Core/` 全部 `.c/.h/.s`，精确统计 `160` 块、`26` 非空块；`usart.c` 仅 L44 变化（位于用户区外），其余 `Core/` 文件逐字节一致 | **确认通过** |
| 7 组构建与再生成一致性 | 35/35 编译通过；`ref == fullA`；`fullB == portable == repeat` | 逐日志统计全部 7 轮均为 35 次 `arm-none-eabi-gcc -c` 编译与 13 条告警；`rawA`/`rawB` 在链接阶段因原机绝对路径以 `rc=2` 失败；`ref` 与 `fullA` 的 BIN 同为 `8bf8c8f1...`（54,264 B）；`fullB`/`portable`/`repeat` 的 BIN 同为 `b77517d2...`（54,264 B）；`text=53504, data=752, bss=3800` | 日志与汇总一致，跨组哈希引用历史记录 |
| 二进制与反汇编对应 | 仅偏移 `0x22AA..0x22AB` 两字节变化，落于 `MX_USART3_UART_Init` | 重读修改组 ELF、MAP 和 BIN，对照历史两组反汇编与偏移记录：`main()` 在 `0x08001acc` 调用 `MX_USART3_UART_Init`；`0x080022a8` 处 32 位 Thumb-2 `mov.w r2, #imm` 指令由 `f44f 5216`（`ROR(0x96, 26) = 0x2580 = 9600`）变为 `f44f 4261`（`ROR(0xe1, 24) = 0xe100 = 57600`），小端序精确对应偏移 `0x22AA`（`0x16 → 0x61`）与 `0x22AB`（`0x52 → 0x42`），实读 BIN 字节为 `4f f4 61 42` | 修改组直接复核，原组依据历史记录 |

### 1.2 复核发现的盲区与重要工程启示

1. **以完整版本号记录运行环境**。三份摘录的 `AppUserModelID` 与本机 PE 版本均为 `6.18.0-RC3`，卸载注册表记录 `6.15.0`。现有材料不足以判定安装变更经过，也不能据此把生成异常归因于 RC 版本。
2. **固件差异的判断范围**。本例两个立即数可由同长度指令编码，只有 2 字节变化。其他参数可能改变指令长度、常量池或节区布局。优先核验已链接符号、实际调用链和目标值，历史哈希的适用条件见 §4.6。
3. **调试信息影响 ELF 可重复性**。`fullB`、`portable`、`repeat` 的 BIN 哈希一致，ELF 哈希各异。`-g3` 产生的构建目录等调试信息是可能原因，缺少三份 ELF 的逐节对比，不能锁定根因。跨路径复测核对 BIN 与加载节，原始 ELF、MAP、LIST 仅供本地核验。
4. **静态 `Debug/makefile` 方案在“新增外设”场景会失效**：原工程 `ProjectManager.TargetToolchain=STM32CubeIDE`，CubeMX 生成 `.cproject` 与 `Core/Src/*.c`，但不保证同步更新由 Eclipse CDT 预先生成的 `Debug/objects.list` 与 `Debug/*/subdir.mk`。本轮仅改写已有 `USART3` 参数，35 个源文件列表不变，因此修正链接脚本路径后即可构建；但只要后续任务（如 C02–C05 中启用新外设）新增 `.c` 文件或 HAL 驱动文件，静态 `Debug/makefile` 就会漏编新文件并导致链接失败或静默遗漏。此外 `Debug/makefile:8` 写死 `RM := rm -rf`，若环境中没有 `rm`，执行 `make clean` 可能失败，干净构建必须由跨平台文件清理而非依赖 `rm`。
5. **CLI 仍需手工处理版本兼容弹窗，且日志为摘录**：前两次试运行因组件索引刷新和版本选择弹窗超时；正式三轮依赖交互选择 `Continue` 才保持 `DB.6.0.150`。同时 `*.CubeMX-extract.log` 仅为日志摘录而非完整原始日志，无法独立排查 `CodeEngine:255` 隐藏的异常栈细节。
6. **区分文本、二进制与输出编码**。`SHA256SUMS.txt` 是含中文路径的无 BOM UTF-8，读取时需显式指定编码。原归档有 37 个文件不能按 UTF-8 解码，交付包仍含 `Lib/Src/` 下的 PNG。对所有文件先按字节哈希，仅对需解析的文本按已知编码解码。

---

## 2. CubeMX 异常日志与 13 条编译警告深度分析

### 2.1 CubeMX 日志事实、假设与复验方法（P1-01、P1-02）

三轮摘录的分类计数相同。每轮有 **18 条 `Generated code:` 记录**，其中 **16 条 `.c/.h`**，另有 `license.tmp`、`system.tmp` 两条临时记录。按原顺序保存记录，另列去重后的工程相对路径及实际落盘文件。临时记录不计入持久源码，也不要求临时文件留存。未知类型另列。以下数字仅用作历史样本断言。

| 现象 | 已观察事实 | 尚未证实的解释 | 如何复验与判定 |
| --- | --- | --- | --- |
| 版本与 DB | 运行标识为 `6.18.0-RC3`。日志中 `DB.6.0.180` 出现两次，随后切换到 `DB.6.0.150` | 注册信息落后可能与更新方式有关 | 保存原始轨迹，展示时可合并连续重复项。核对兼容选择、实际 DB 与生成后 FW 版本 |
| 虚拟脚 1 条 | 找不到 `Pin25 (VP_RIF_VS_RIF1)`，原文件登记 25 个引脚，索引 0–24 | 可能是导入器的兼容检查 | 对照导入前后真实和虚拟引脚清单。不能仅按芯片系列忽略 |
| DMA 16 条 | RX、TX 各 8 个参数出现 `currently not set`。交付源码保留通道 3/2、绑定和 IRQ | 导入顺序或后续重绑定是候选解释。键的排列和最终代码无法证明加载器执行顺序 | C05 核对每条请求的实例、方向、模式、优先级、绑定和 IRQ。丢失、串换或未按预期修改均失败 |
| RCC 4 条 | ADC、MCO、USB 的频率值和 `FamilyName` 触发导入提示。当前生成的系统时钟配置在两组间一致 | 可能涉及未启用外设的默认值或旧版键 | 核对实际启用项、时钟树和器件约束。启用相关外设前重新计算，不凭日志单独判断实际电气行为 |
| `[ERROR] CodeEngine:255` 10 条 | 仅显示 Java 数组标识，摘录未给出异常类型或完整堆栈 | 模板查找、版本兼容等均待证实 | 复测保存完整日志、退出码及对应文件清单。未解释则保留 `CONDITIONAL_PASS`，文件缺失、用户代码损坏或目标值不符则 `FAIL` |

每轮另有 21 条 `OptionalMessage_ERROR`，即表中虚拟脚、DMA、RCC 三项之和。不得与 10 条 CodeEngine 记录重复计数。缺少完整日志时只报告摘录能证明的事实，禁止按错误数量或固定字符串白名单放行。

此外，CubeMX 6.18.0-RC3 对 `A`/`B` 两组共同产生 13 行规范化差异（+11 `PCC.*`、+1 `ProjectManager.FreePinsContext=`、-1 `isbadioc=false`），并在 `.cproject`（Debug/Release `Defaults` 末尾追加 ` ||  || ::`）及 `.settings/language.settings.xml`（`provider` → `provider-reference`）做了 Eclipse CDT 元数据刷新；第 2 次生成（`repeat`）128 个文件零变化，本次重复生成内容一致。

### 2.2 原有 13 条编译警告分级剖析与跨工具链风险

独立读取交付包内 `Core/Src/main.c`、`APP/Inc/task_main.h`、`APP/Src/task_main.c`、`Lib/Src/zyf_key.c` 源码并与 `evidence/warnings.txt`、`fullB.build.log` 逐条交叉核对：

| 级别 | 条数 | 位置与编译器选项 | 源码根因 | 实际运行影响与工具链升级风险 |
| --- | ---: | --- | --- | --- |
| **高危：真实缺陷 / UB** | 4 | ① `APP/Src/task_main.c:70`（`-Wimplicit-function-declaration` + `-Wbuiltin-declaration-mismatch`：`fabs`）<br>② `APP/Src/task_main.c:75`（`-Wreturn-type`：非 `void` 函数无值 `return;`）<br>③ `APP/Src/task_main.c:120`（`-Wunused-but-set-variable`：`pwm_zhuan`） | ① `APP/Inc/task_main.h:16` 注释了 `//#include "math.h"`<br>② `int Sudu_PID()` 倾角保护分支写 `return;` 而非 `return 0;`<br>③ `Zhuan_PID()` 计算 `pwm_zhuan` 后在 L131 错误写为 `return set_turn;` | ② 属于**真实 C 未定义行为（UB）**，倾角超限时返回寄存器脏值并被上层覆写电机 PWM（与既有 S1 审计 C5 一致）；③ 属于**真实控制律缺陷**，转向输出恒退化为固定常数 `set_turn=10`（与 S1 审计 C1 一致）。编译器严格度差异须用目标版本和相同参数复核。 |
| **中危：缺原型 / 类型冲突** | 4 | ④ `Core/Src/main.c:101, 108`（`main_task_init`、`main_task` 隐式声明）<br>⑤ `APP/Src/task_main.c:200, 259`（`OLED_Proc` 隐式声明及与 `void()` 冲突） | `APP/Inc/task_main.h` 未声明 `main_task_init`/`main_task` 原型；`task_main.c` 在 L200 先调用 `OLED_Proc()`、L259 才定义 `void OLED_Proc()` | Arm GCC 13.3.1 `-std=gnu11` 仅报警告，切换工具链时需重跑未改基线，记录实际诊断。|
| **低危：未使用/模板冗余变量** | 5 | ⑥ `APP/Src/task_main.c:261, 265, 321`（`cnt`、`arr4`、`key_up`）<br>⑦ `Lib/Src/zyf_key.c:54, 55`（`key_down`、`key_up`） | `OLED_Proc` 注释掉绘图代码残留变量；`task_main.c:Key_Proc` 仅消费 `key_down`；`zyf_key.c:39` 为 `__weak void Key_Proc()` 模板（链接期被 `task_main.c` 强符号覆盖） | 无直接功能破坏，但需在告警基线比对中保留记录，避免掩盖后续新增告警 |

**归因结论**　7 轮日志中 13 条警告按文件、行号、类型和消息逐条一致，数量增量为 0。既有缺陷依然需要单独处置。缺少同源、同参数的跨版本构建证据时，不断言特定编译器版本一定失败。

---

## 3. 现有 SchFirm 覆盖度评估、缺口、重复能力与风险

### 3.1 V01–V06 现状覆盖矩阵

| 优化项 | 当前覆盖度 | 现有资产 | 暴露出的核心缺口 |
| --- | --- | --- | --- |
| **V01 工具环境自动探测** | **部分覆盖** | `skills/schfirm/scripts/check_env.py`、`src/schfirm/cli.py:cmd_doctor`、`tests/integration/test_capabilities.py` | ① `check_env.py` 仅查 `make` 漏掉 `mingw32-make`（本机实测报 `NOT_FOUND`）；② 均未探测 `STM32CubeIDE`、`STM32CubeCLT`、`STM32Cube FW 固件库` 与 `DB.*` 缓存；③ 仅有存在性 `FOUND/NOT_FOUND`，未落地 **已安装 / 可发现 / 可执行 / 实际验证成功** 四态；④ 无法发现卸载注册表版本 vs 实际二进制版本漂移；⑤ `cli.py` 硬编码个人盘符/目录路径（见 `KNOWN_TOOL_FALLBACKS`）且未脱敏 |
| **V02 IOC 修改与工程保护** | **部分覆盖** | `skills/schfirm/references/ioc-editing.md`、`skills/schfirm/scripts/check_ioc.py`、`src/schfirm/resource_check.py` | ① `check_ioc.py` 仅识别基础键，真实平衡车 `.ioc` 中 44.7%–47.0% 条目落入 `unknown_entries` 造成高噪音；② 未校验 `Dma↔Mcu.IP` 联动、`<IP>.IPParameters` 一致性、`SH.*` 索引、`ProjectManager.KeepUserCode=true`、绝对路径字段、`EXTI` 同号冲突与 SWD 保护；③ 不支持两份 `.ioc` 的结构化 diff（导致 `A.check.json == B.check.json`）；④ `schfirm check-resources` 无法直接读取 `.ioc`；⑤ 缺少原工程哈希快照与独立副本保护流程脚本；⑥ 自编样例 `f103_minimal_base.ioc:30` 存在 `SYS_JTCLK-SWCLK` 拼写失真且缺 `IPParameters` |
| **V03 CubeMX 再生成与版本兼容** | **基本未覆盖** | `ioc-editing.md` §2 原则性描述 | 缺少调用前版本/DB/FW 兼容预检、CLI 脚本生成规范与中文/空格路径转义、交互弹窗与索引刷新超时保护、CubeMX 日志结构化解析器、以及禁止仅凭 `rc==0` 判成功的综合门禁 |
| **V04 编译与可移植性** | **部分覆盖** | `firmware-design.md`、`stm32-hal-peripherals.md`、`tools.md` §4 熔断器 | 偏向自建 CMake 工程，缺少针对现有 STM32CubeIDE / Makefile 工程的可移植性预检（绝对路径、缺失 `.ld`/头路径、残留 `.o/.d/.elf`、新增 `.c` 与静态 `objects.list`/`subdir.mk` 失步、`RM := rm -rf` Windows 兼容、GCC 13→14 严格度差异）及干净构建采集器 |
| **V05 工程完整性验证** | **部分覆盖** | `verification.md` 四层模型、`test_m2_dock_v2_host_c.py` ELF 检查 | 缺少 CubeMX 闭环专用的确定性前后对比器：无 `USER CODE` 逐块哈希核验、无业务目录（`APP/`/`Lib/`）零破坏检查、无编译告警增量归因、无 ELF 节区/BIN/符号反汇编差异摘要采集 |
| **V06 无工具环境降级** | **部分覆盖** | `SKILL.md`、`README.md`、`tools.md`、`test_dependency_modes.py` | 现有分层未完整覆盖混合环境。需要逐项记录工具、输入、任务授权和实际验证结果 |

### 3.2 重复能力与架构冲突盘点

1. **环境探测双轨割裂（`check_env.py` vs `schfirm doctor`）**：
   - `check_env.py` 走纯标准库、严格路径脱敏、查 `make` 不查 `mingw32-make`、查 `stm32cubemx` 不查 `STM32CubeCLT`/`CubeIDE`/`FW`。
   - `cli.py:cmd_doctor` 走完整 CLI、输出原始绝对路径、查 `mingw32-make` 不查 `make`、完全不查 `STM32CubeMX`、且 `KNOWN_TOOL_FALLBACKS`（`src/schfirm/cli.py` L36–L61）内嵌开发者非标准盘符与中文个人目录。
   - **治理策略**：以纯标准库 `skills/schfirm/scripts/check_env.py` 作为 STM32/核心构建工具探测的**单一规范契约**（确保独立 Skill 包无 `uv` 可用），`schfirm doctor` 对齐同一工具清单、四态语义与默认路径脱敏规则（仅在用户显式传 `--show-paths` 时输出本机路径，并清除个人盘符硬编码），仅叠加 EDA 与配套 Skill 盘点能力。
2. **静态约束校验断层（`check_ioc.py` vs `schfirm check-resources`）**：
   - 两者不应合并为臃肿大脚本，而应**清晰分层**：`check_ioc.py` 坚持跨芯片通用、零依赖，负责 `.ioc` 文本结构、跨段一致性（`Mcu.IP`/`Mcu.Pin`/`Dma`/`SH`/`IPParameters`/`ProjectManager`）、通用规则（同号 EXTI、SWD 保护提示、绝对路径检查）与 `--diff`；`schfirm check-resources` 负责已核验官方手册的芯片级硅规则（整组复用、DMA 固定通道映射、封装合法性、BOOT0），通过新增 `--from-ioc` 薄适配消除手工转 JSON 断层，未核验芯片继续严格 `BLOCKED`。
3. **发布文件、打包器与测试之间的依赖**
   - `tools/build_core.py` 校验核心文件集合及哈希，`tests/integration/test_contest_public_cases.py::test_frozen_public_inputs` 还固定了 15 项。`test_m1_readonly_packaging.py` 校验仓库外安装、参考页和脚本。每次改动按 §6 同步对应清单和测试，不能等发布阶段再处理。

### 3.3 潜在风险登记表

| 编号 | 风险描述 | 触发场景 | 缓解措施 |
| --- | --- | --- | --- |
| **R1** | CubeMX CLI 弹出模态窗口或刷新组件索引导致进程挂死 | 跨版本打开旧 `.ioc`、首次运行无索引缓存、网络受限 | 执行前 `preflight` 预检 DB/FW 匹配；隔离临时用户配置或离线设置；强制有界超时，超时立即终止并标 `BLOCKED`（不静默重试） |
| **R2** | `STM32CubeIDE` 静态 `Debug/makefile` 与 `.cproject` 失步 | 在现有 CubeIDE 工程中新增外设（生成新 `.c` 与 HAL 文件） | `preflight` 对比当前配置应编译的源文件与 `objects.list`/`subdir.mk`；发现失步即明确告知限制，提示同步更新构建清单、改用 CubeIDE headless 或切换 CMake |
| **R3** | 工具链版本差异造成跨机伪回归 | 原工程在 GCC 13 仅警告（如 `fabs` 隐式声明、无值 `return`），换用更严格的工具链后可能报错 | 采集精确编译器版本；优先对未改副本执行基线构建 `ref`，按 §4.5 记录各组诊断及是否具备归因证据 |
| **R4** | 中文/空格路径与终端编码故障 | 路径含中文或空格传入 CubeMX CLI、Make 或 PowerShell 5.1 | 文件按字节取证，清单和 JSON 用 UTF-8；CubeMX CLI 脚本与构建命令统一引号与相对路径校验；纳入 C11 必测回归 |
| **R5** | CubeMX 退出码 `0` 掩盖日志报错或生成不完整 | `OptionalMessage_ERROR`、`[ERROR] CodeEngine:255`、缺失 FW 导致空生成 | 禁止仅凭 `rc==0` 判成功；按模式核对生成日志、文件与授权差异，有构建条件再补构建证据，缺项单列 |
| **R6** | 原工程被误改或调试/报告文件泄露本机绝对路径 | 未建副本直接操作、发布未剥离 `.elf`/`.map`、脚本回显路径 | 强制独立隔离副本工作流 + 前后 SHA-256 核验；所有 JSON 报告默认脱敏绝对路径并由集成测试断言拦截 |
| **R7** | 演变为按 MCU/外设硬编码的脚本集合（偏离架构初心） | 为每个外设（UART/TIM/I2C/DMA）编写专用修改器 | 严禁任何业务参数修改脚本；所有需求解析、参数计算、`.ioc` 最小改动与异常诊断均由 AI 完成，脚本严格限定于通用确定性采集与核验 |

---

## 4. 下一阶段补充设计方案（V01–V06）

### 4.1 总体分层架构（坚持 AI 主导、脚本辅助）

```mermaid
flowchart TD
    AI --> COPY["获准编辑时在隔离副本修改并比对，只读任务仅分析"]
    AI --> COPY["保留原始快照，在隔离副本上编辑并比对"]
    COPY --> CHECK{"存在硬冲突或必要约束未核实？"}
    CHECK -- 是 --> STOP["停止相关生成，报告冲突或缺口"]
    CHECK -- 否 --> READY{"有生成授权和兼容环境？"}
    READY -- 否 --> DRAFT["交付配置草稿和未验证项"]
    READY -- 是 --> GEN["按指定模式生成并核对日志、文件与用户代码"]
    GEN --> OUT{"生成结果可进入构建？"}
    OUT -- 否 --> STOP
    OUT -- 是 --> BLD["有构建条件则检查源文件、目标文件、链接与产物"]
    DRAFT --> OLD["若已有源码且获构建授权，可独立验证并标明来源"]
    BLD --> REPORT["AI 汇总各项证据、限制和风险"]
    OLD --> REPORT
    STOP --> REPORT
```

**工具边界约束（克制清单）**：全阶段仅在 `skills/schfirm/scripts/` 维护 **3 个纯标准库（Python 3.11+ `-I -B -S`）只读脚本**——升级既有 `check_env.py`、升级既有 `check_ioc.py`、新增 1 个通用只读审计采集器 `audit_project.py`——外加 `src/schfirm/` 侧的薄契约对齐（`doctor` 清理硬编码 + `check-resources --from-ioc`）。**不新增任何修改源码/修改 `.ioc`/驱动特定外设或芯片的业务脚本。**

无 Python 时按同一检查表人工核对，明确记录证据来源。脚本只提供通用事实和确定性检查结果。AI 在操作前给出目标键、允许变化、禁止变化与授权边界，解释未覆盖项。所有相对路径须限定在授权副本内，拒绝跟随越界链接、外部输出路径与未经核查的生成前后脚本或构建钩子。

---

### 4.2 V01：工具环境自动探测与四态模型

1. **完整探测对象（6 大核心工具 + 现有辅助项）**：
   - `stm32cubemx`：识别 `STM32CubeMX`（可执行文件、安装目录、`db/package.xml` 内置 DB 版本、PE/plist 静态文件版本、以及 `~/.stm32cubemx/databases/DB.*` 与 `olddb/` 缓存清单）。
   - `stm32cubeide`：识别 `stm32cubeide` / `stm32cubeidec`（PATH、标准安装目录、卸载注册表，以及内置 `plugins/*gnu-tools*` 伴生工具链线索）。
   - `stm32cubeclt`：识别 `STM32CubeCLT` 根目录（环境变量 `STM32CUBECLT_DIR`、标准安装目录、注册表 `STMicroelectronics STM32CubeCLT*`），并级联发现其内置 `GNU-tools-for-STM32`、`CMake`、`Ninja`、`STM32CubeProgrammer`、`STLink-gdb-server`。
   - `arm-none-eabi-gcc`：同时核对同目录配套工具 `arm-none-eabi-objcopy`、`arm-none-eabi-objdump`、`arm-none-eabi-size`、`arm-none-eabi-readelf` 的齐备性。
   - `make`：统一识别 `make`、`mingw32-make`、`gmake`（记录实际命中命令名 `matched_command`，彻底修复本机有 `mingw32-make` 却报 `make: NOT_FOUND` 的缺陷）。
   - `stm32cube_firmware`：探测本机 STM32Cube 固件库（环境变量 `STM32CUBE_FW_DIR` / `STM32CUBE_F1_DIR` 等、`~/STM32Cube/Repository/STM32Cube_FW_*`、CubeMX 同级固件包），按 `系列 + 版本号`（如 `STM32Cube_FW_F1_V1.8.6`）汇总清单，不泄露绝对路径。
2. **区分发现、探活和验证证据**。保留现有 `status: FOUND | NOT_FOUND`。`state` 描述最高已证实的环境状态，`verified` 由任务报告记录。`tools.md` 中“可发现、执行过、执行成功、结论受支持”继续逐项留证。
   - 每个工具节点输出显式 `state` 枚举与分项布尔标志，禁止跳步等价：
     - `not_found`：搜索范围内未发现。
     - `installed` 仅有安装记录、目录或静态包，尚未解析出可调用目标。固件库单列系列、版本和文件完整性，无需启动。
     - `discoverable` 已定位可执行文件，尚未实际探活。通过 CLT/IDE 根目录找到的可执行文件也属此类，`source` 记录来源。
     - `executable` 需要成功启动及符合预期的探活输出。CLI 探活须显式启用 `--verify-launch`。GUI 默认只看元数据，仅显式授权 `--probe-gui` 时限时探测。不得由安装记录、单次启动或单独的返回码推断完整工程可用。
     - `end_to_end_verified` 在 `check_env.py` 中始终为 `false`。仅对应任务的验证报告可根据实际执行与证据把具体环节记为已验证。探活失败保留原发现状态和失败原因。
3. **版本漂移显式告警**：
   - 对 Windows 卸载注册表同时记录 `registered_version` 与静态文件 `binary_version` / `bundled_db_version`；一旦 `registered_version != binary_version`（如本次实测 `6.15.0` vs `6.18.0-RC3`），自动输出 `version_mismatch: true` 与风险提示。
4. **跨电脑零硬编码**：
   - 清除 `cli.py:KNOWN_TOOL_FALLBACKS` 中的个人中文目录与私人盘符；发现优先级严格为：`显式 CLI 参数` > `环境变量` > `PATH` > `CLT/IDE 安装根关联` > `跨平台标准目录与注册表（覆盖 HKLM / HKLM WOW6432Node / HKCU）`。
   - 保持默认零本机绝对路径泄露，完整兼容 `test_capabilities.py` 的 `_assert_no_abs_paths` 断言。

---

### 4.3 V02：IOC 修改标准操作流程与工程保护

1. **标准化八步 SOP（固化进 `skills/schfirm/references/ioc-editing.md`）**：
   1. **分析需求与原工程**：核对原理图连接、芯片确切料号/封装、现有 `.ioc` 全貌、时钟树与外设占用；记录原工程只读快照（`audit_project.py snapshot`）。
   2. **多维约束核查**：AI 结合芯片手册/参考手册检查芯片能力、引脚复用/重映射、时钟分频与上限（含潜伏 RCC 越界项如 F103 ADC ≤ 14 MHz）、DMA 通道与请求映射、中断优先级与外设参数关联（如 TIM PWM 与业务层满量程常数）。发现硬件冲突（如 C06）立即阻断并解释冲突依据与替代方案。
   3. **生成最小修改方案**：明确列出拟修改键、前后值、必须同步更新的关联键（`Mcu.PinsNb`/`Mcu.Pin*`、`Mcu.IPNb`/`Mcu.IP*`、`Dma.RequestsNb`/`Dma.*`、`<IP>.IPParameters`、`SH.*`、`NVIC.*`）及未变动范围。
   4. **独立隔离副本修改**：严禁覆盖原始归档或原工作目录；仅在独立可弃副本（如临时目录或用户显式指定的新副本目录）实施最小文本修改，保持原注释、键序、编码、换行和转义。
   5. **输出结构化修改差异**：使用 `check_ioc.py <orig.ioc> --diff <copy.ioc>` 输出键级增删改明细，复核“只有计划中的键发生变化”。
   6. **静态结构与资源检查**。运行 `check_ioc.py <copy.ioc>`。完整 CLI 可用时运行 `schfirm check-resources --from-ioc <copy.ioc> --baseline-ioc <orig.ioc>`，按下文比对原有占用、复用和 DMA。缺 CLI 时由 AI 查原文件与已核验器件资料，列出未核实项。硬冲突或与改动有关的必要约束未核实，停止相关生成。
   7. **授权后调用 CubeMX**。先核对输出目录、版本、DB、FW、可执行钩子及弹窗风险。有 Python 时运行 `audit_project.py preflight <copy_dir>`。选择 §4.4 的生成模式与预期，再在独立副本执行。
   8. **生成后完整性与用户代码校验**。联合 `parse-cubemx-log` 和 `compare-projects` 检查模式、用户区、业务目录与目标参数。构建前再次检查最新源码与静态构建规则。
2. **`check_ioc.py` 增强规格（保持零依赖、通用跨芯片）**：
   - **命名空间分级降噪**：将已知标准前缀（`ProjectManager.*`、`RCC.*`、`NVIC.*`、`SH.*`、`PCC.*`、`CAD.*`、已登记 `<IP>.*`、`PinOutPanel.*`、`board`、`isbadioc`）归入 `known_unchecked_entry_count`，仅将真正未识别的自定义/异常键计入 `unknown_entry_count`，同时保留原有 `unknown_entries` 截断上限与值脱敏规则。
   - **新增通用确定性结构检查**：
     - `DMA_IP_NOT_DECLARED`：`Dma.RequestsNb > 0` 但 `Mcu.IP*` 未包含 `DMA`。
     - `IP_PARAMETER_UNLISTED` / `IP_PARAMETER_MISSING_VALUE`：修改或声明了 `<IP>.<Param>` 但 `<IP>.IPParameters` 未收录，或反向缺失（以 `advisory`/`warning` 或明确分类分级输出，避免误伤 CubeMX 某些只读默认键，在测试中用真实平衡车 `.ioc` 验证零误报！）。
     - `SH_COUNT_MISMATCH` / `SH_UNDECLARED_SIGNAL`：`SH.<Sig>.ConfNb` 与 `SH.<Sig>.<i>` 索引不匹配或与 `<Pin>.Signal` 脱节。
     - `KEEP_USER_CODE_DISABLED`：`ProjectManager.KeepUserCode` 显式为 `false`（高风险保护告警）。
     - `ABSOLUTE_PATH_IN_IOC`：`ProjectManager.ToolChainLocation`、`CustomerFirmwarePackage`、`UAScript*Path` 等含本机盘符或绝对路径（不回显路径值）。
     - `EXTI_LINE_CONFLICT`：不同端口同编号引脚同时配置 `GPIO_EXTI<n>`（如 `PA5` 与 `PB5` 同时配 `GPIO_EXTI5`）。
     - `SWD_PIN_REPURPOSED` 记录调试脚用途变更。PA13/PA14 按已核验 F103 配置处理，其他系列须有器件依据。通用结构层可提示，资源检查和 AI 在未明确授权释放调试接口时必须阻断。不能把任何非上述拼写的信号一概判为冲突。
   - **新增 `--diff <other.ioc>` 只读对比模式**：按解析后的逻辑键值对比较两份 `.ioc`，输出 `added_keys`、`removed_keys`、`changed_keys`（对路径类敏感键脱敏值，仅报 `changed: true`）。
   - **修正自编示例失真**：同步修正 `examples/f103_minimal_base.ioc` 与 `f103_minimal_modified.ioc` 中 `SYS_JTCLK-SWCLK` → `SYS_JTCK-SWCLK`，并补齐规范的 `IPParameters` 字段。
3. **资源桥接与变更保护（P0-02）**。单文件模式检查当前状态，`--baseline-ioc` 提供修改前的占用信息。没有基线时不得宣称已排除用途替换。

| 环节 | 约束 | 验收依据 |
| --- | --- | --- |
| 器件识别 | 按 `Mcu.CPN`、`Mcu.UserName`、`Mcu.Name` 的顺序选取可核验的精确料号或已登记别名，同时交叉核对其他非空字段、系列及封装。保留选用字段和依据 | 本例 `STM32F103C8T6` 与 `STM32F103C8Tx` 指向同一规则，`STM32F103C(8-B)Tx` 仅限定系列范围。仅有通配名、明确字段冲突、封装不符或无法核实精确型号均为 `BLOCKED`，不得利用较低优先级字段掩盖冲突 |
| 解析与映射 | 保留重复键及行号。按已核验规则规范化 `PA0-WKUP`、`PC13-TAMPER-RTC` 等物理脚别名，沿 `SH.*` 解析共享信号，分开记录虚拟脚和实体脚 | 以 `S_TIM2_CH1_ETR` 等真实键检查映射，避免把模式后缀当未知通道或静默丢弃。歧义记入覆盖缺口 |
| 用途替换 | 按规范化物理脚对比原用途、候选用途、仍启用的外设及明确授权的迁移。检查被移除的必要信号、SWD、同线 EXTI 和整组复用 | 未授权将 PA13 改 GPIO，或将 PB8 从仍需的 I2C1_SCL 改 GPIO，即使候选文件只保留一个新用途，也以 `FAIL` 阻断。合法整组迁移应通过冲突检查 |
| DMA | 逐请求核对 `Dma.Request<n>`、对应 `Instance` 和已核验映射，再查并用冲突。不得用推导值覆盖 IOC 声明 | F103 的 USART3_RX 应为 DMA1_Channel3，改成空闲的 Channel5 也必须检出。区分单条错配与多个请求争用，未知请求按未覆盖处理 |

结构检查器只保证结构范围。资源 CLI 检出明确冲突时输出 `FAIL`，以非零状态退出，未覆盖芯片按现有 CLI 返回 `BLOCKED`。调用方必须读状态与覆盖缺口，不能只看退出码。与改动无关的 BOOT0 或上拉状态保持未知，可给出 `CONDITIONAL_PASS`，不虚构板级事实。

---

### 4.4 V03：CubeMX 重新生成与版本兼容治理

1. **调用前兼容预检（`audit_project.py preflight`）**：
   - 解析 `.ioc` 的 `MxCube.Version`、`MxDb.Version`、`ProjectManager.FirmwarePackage`、`ProjectManager.AskForMigrate`、`ProjectManager.TargetToolchain`、`ProjectManager.LibraryCopy`、`ProjectManager.DeletePrevious`。
   - 对照本机探测到的 CubeMX 实际文件版本、已缓存 DB 目录（`~/.stm32cubemx/databases/` 与 `olddb/`）和固件包目录（`STM32Cube/Repository/`），输出五类明确风险标记：
     - `version_drift_detected`（安装登记版本 ≠ 实际二进制版本，或实际版本含 `-RC` 预发布标记）；
     - `migration_dialog_risk`（`.ioc` 的 `MxCube.Version` 低于本机 CubeMX 实际版本，且 `AskForMigrate=true` 或无对应兼容配置）；
     - `missing_matching_db`（`.ioc` 要求的 `MxDb.Version` 未在本地 DB 缓存中找到）；
     - `missing_matching_firmware`　找不到与工程匹配的可用固件包时报告缺口。工程自带 `Drivers/` 可能足以构建已有源码，不能由此推断支持 CubeMX 再生成。
     - `upgrade_or_download_required`　涉及升级、迁移或下载时列明影响并核对授权。未获相应授权不得自动执行。未提供有效环境信息时报告未知，不将缺证据解释为已满足。
2. **默认兼容策略与受控调用规范**：
   - **版本保守原则**：默认严格保持原工程 `MxDb.Version` 与 `ProjectManager.FirmwarePackage`；若必须升级固件库或迁移配置，AI 须提前列出影响范围（HAL API 差异、驱动文件替换、引脚/时钟行为变动）并获得明确授权。
   - **防弹窗与防索引刷新超时**：
     - 传递给 CubeMX `-q <script.txt>` 的路径含空格或中文时，优先在脚本中使用规范引号或验证路径可解析性；记录完整原始日志（而非仅截断摘录）。
      - 设定有界超时并隔离用户配置。预期版本对话框可在受控交互复测中选择已授权的 `Continue`，核对实际 DB 和 FW。无人值守且无可靠兼容选项、出现未知弹窗或超时时，仅结束本次测试启动的进程并标 `BLOCKED`，保留原因。不得自动选择 `Migrate` 或无限重试。
3. **按模式验收生成结果（P0-04）**。在生成前选定 `mode`，禁止看到差异后倒推模式。保留原始快照 `ref`、原配置再生成组 `A`、修改再生成组 `B` 及二次生成组 `repeat`，使用相同版本、依赖与配置。组间比较只对同源副本有效。

| 模式 | 比较对象 | 通过条件 | 必须拒绝的反例 |
| --- | --- | --- | --- |
| `change` 修改 | 输入比对原 IOC 与候选 IOC，生成后优先比对 A 与 B | 输入只含预期修改，生成源码按预先声明的目标文件、键值与语义变化落地。只有 ref 可用时列出生成器公共差异，无法分离则注明无法归因 | 要求改波特率却仍生成旧值，或仅有元数据变化 |
| `control` 原配置对照 | ref 与 A | 允许源码零变化。逐项记录可解释的元数据规范化，核实原配置与业务内容不变 | 无授权的外设或用户代码变化 |
| `repeat` 重复生成 | B 与它的再次生成副本 | 对同一输入再次执行生成。比较生成后、构建前的文件集与内容哈希，排除预先声明的外部日志和构建输出。C10 要求差异为 0 | 未实际运行、复制旧日志或第二轮出现持久文件漂移 |

4. **所有模式共用的证据**。保留本轮调用标识、输入快照、实际退出码、完整日志和输出路径。日志必须属于本次调用，含非空生成清单和终结标记。已验证的 CubeIDE 命令行样本要求 `OK`、`Bye bye` 和 `End Cube IDE services`。将持久文件记录与磁盘文件、必需输出和预期值逐项核对。零差异不能替代本轮执行证据。保留用户区与业务目录，验证生成后版本。

5. **统一判定顺序**。已证实损坏或错误输出判 `FAIL`。超时、交互受阻或缺少必要执行证据判 `BLOCKED`，不得把超时终止的返回码当普通生成失败。正常返回非零、日志缺终结标记、空生成、致命错误或目标未命中判 `FAIL`。未解释的错误提示、仅有摘录等情况最高为 `CONDITIONAL_PASS`，列明未决项。只有完整证据满足模式且无未解释错误才能 `PASS`。日志解析只评日志。若工程完整性通过且已获构建授权，可以继续对条件通过的结果做构建核验，编译成功不抹去未明异常。

---

### 4.5 V04：编译可移植性检查、干净构建与缺陷归因

1. **构建前可移植性静态预检（`audit_project.py preflight` 构建模块）**：
   - **绝对路径扫描**：检查 `Debug/makefile`、`Debug/*/subdir.mk`、`objects.list`、`.cproject`、`CMakeLists.txt`、`Makefile` 中残留的盘符/UNC/POSIX 绝对路径（按文件与行号上报，输出脱敏占位符如 `<abs-path>/STM32F103C8TX_FLASH.ld`）。
   - **链接脚本与头路径校验**：确认 `-T` 指向的 `.ld` 文件与所有 `-I` 头路径在当前副本下真实存在。
   - **区分输入与旧产物**。保留 `Debug/objects.list`、`subdir.mk`、链接脚本等构建输入。识别旧 `.o/.d/.su/.cyclo/.elf/.bin/.map` 和反汇编列表。`.launch` 单独审查调试路径，禁止按 `*.list` 或整个 `Debug/` 盲删。
   - **静态构建规则同步**。按当前配置的源目录、显式排除、构建宏及生成文件确定应编译集合，覆盖 C 与汇编。比对 `objects.list`、`subdir.mk` 与实际源树。新增应参与的文件、失效引用或映射歧义必须查明。确定失步报 `STATIC_MAKEFILE_OUT_OF_SYNC`，不得把无关示例或明确排除的文件算成漏编。
   - **Windows `clean` 与路径兼容性检查**：检出 `RM := rm -rf` 依赖（提示改用跨平台清理），检查路径是否含中文或空格并记录当前构建器类型（Make / Ninja / CMake）。
2. **从干净副本验证覆盖率与有效链接（P0-03）**。先复制源文件及构建输入到全新目录，证明构建前没有旧目标和旧固件。仅清理已确认可弃的副本产物。
   - 构建前独立冻结当前配置的源文件到目标文件映射，以工程相对路径区分同名文件。构建后从本轮命令、依赖文件和产物采集实际成功编译的唯一映射，区分 C、汇编与仅链接步骤。保留重复次数、缺失项、多余项及目标路径碰撞。不同编译配置分别比较。
   - 令 E 为预期映射集合、U 为本轮唯一实编映射集合。报告 `|E ∩ U| / |E|`、`E − U`、`U − E` 与重复项。35 次命令中若有 1 次重复且漏掉 1 个应编译文件，覆盖率为 34/35。清单不明或仅提供总数时覆盖率未核实。空构建、漏编、无依据的额外编译或旧对象复用不得通过。
   - 解析链接命令及响应文件，结合本次生成的目标、ELF 和 MAP 检查应链接对象与实际输入。再核对目标符号位于有效节且进入预期调用路径，排除仅出现在 `Discarded input sections` 的符号。区分编译、链接和有效行为三项结论，证据缺失标未核实。
   - 原机路径失效时，先记录原样失败及脱敏差异，仅在副本中做最小修复。对 ref、A、B、repeat 使用相同修复，注明 IDE 重建可能覆盖。将构建修复与 IOC 修改分开核对。
3. **四类缺陷精确归因（`audit_project.py compare-builds`）**：
   - 每次构建采集工具链版本、实际参数、配置、退出码、文件集合及按 `(相对路径, 诊断级别, 警告开关/错误类, 符号摘要)` 归一化的诊断多重集，保留原始位置及重复次数。
   - 同工具链下先比较 ref 与 A，再比较 A 与 B。仅有 ref 与 B 时，不能进一步断言差异来自参数修改还是生成器。区分以下四类。
     1. **原工程既有警告/错误**：在 `ref` 与 `B` 中完全一致存在（如平衡车 13 条警告）；
     2. **工具链差异**。仅当同源同配置的版本对照支持时归于工具链变化。仅有旧构建摘要时列为待复验假设。
     3. **原机遗留工程可移植性缺陷**：如 `rawA`/`rawB` 链接阶段 `No rule to make target '<abs-path>/*.ld'`；
     4. **修改或再生成引入**。新增错误和未解释的新警告均失败。已有警告保留原记录，已有硬错误仍需判构建失败，不把正确归因当作编译通过。

---

### 4.6 V05：工程完整性与产物闭环验证

每轮按实际可用证据核对以下九项。缺失证据时对应项标为未执行或受阻，列出待补材料。

| 核验维度 | 确定性采集指标 | 通过判据 |
| --- | --- | --- |
| **1. USER CODE 区块** | 按相对路径、标签和同名出现次序配对，覆盖 Core 及其他生成目录。记录原字节与统一换行后的哈希、非空块数 | 区块缺失、内容损坏或标记不成对均失败。仅换行变化单列提示，新增区块核对来源 |
| **2. 用户自定义源文件** | 未含 CubeMX 生成头部的用户 `.c/.h` 文件清单与 SHA-256 | 零意外覆盖、零删除 |
| **3. 业务目录完整** | `APP/`、`Lib/`、`User/`、`Bsp/` 等非生成目录文件树哈希 | 逐文件 100% 一致（除非任务明确授权改动业务层） |
| **4. 外设初始化代码** | 预期文件、目标参数、源码差异和不允许改变的配置 | 按 §4.4 的 `change`、`control`、`repeat` 判据执行 |
| **5. 引脚复用与 DMA** | 核对 `HAL_*_MspInit`、`MX_GPIO_Init`、`MX_DMA_Init`、`__HAL_LINKDMA` 的保留与预期变更 | 目标外设引脚与既有 DMA 通道（如平衡车 `DMA1_Channel2/3`）无非预期丢失 |
| **6. 中断与时钟配置** | 核对 `stm32*xx_it.c` IRQ 处理器与 `SystemClock_Config()` 差异 | 非目标中断与系统时钟树零非预期漂移 |
| **7. 工程构建选项** | 核对 `.cproject` / `Makefile` / `CMakeLists.txt` 中 MCU 宏（`-DSTM32...`）、FPU/CPU 标志、优化级别、头路径与链接选项 | 关键编译与链接标志无非预期丢失（元数据格式微调单独标注） |
| **8. 编译警告增量** | 按 ref→A、A→B 比较规范化诊断的种类和次数 | `新增错误 = 0`、`新增警告 = 0`（若确因合理改动产生新告警须显式解释），原工程既有警告单列归因 |
| **9. ELF/MAP/BIN 与反汇编** | 记录有效 ELF、节区、MAP 活跃符号、调用关系、目标值和 BIN 哈希 | 按 §4.5 区分已编译、已链接与实际可达。跨构建哈希按下述条件比较，不公开原始调试文件 |

**字节快照（P1-05）**。逐文件按原始字节计算 SHA-256，目录内 PNG、ELF、目标文件、未知编码文件都纳入。仅对文本候选解析内容。显式处理 UTF-8 BOM、换行及有证据的原编码。解码失败保留原文件哈希，输出相对路径和诊断，禁止用替换字符做等价比较。必要源码无法解析时阻断对应结论。JSON、清单及报告统一使用 UTF-8。

**哈希可比性（P1-04）**。比较源码及生成输入、CubeMX/DB/FW、编译器和 binutils 精确版本、依赖、启动文件、宏、优化级别、链接脚本、链接顺序及 BIN 导出选项。仅在这些条件相同且有完整证据时，要求同输入产物 SHA-256 一致。路径测试仅允许预先声明的目录差异。环境不同或记录不全时输出 `hash_comparable=false` 与原因，改核实际目标值、有效符号、节区与构建差异，哈希只作参考。条件相同却哈希不一致必须报告失败，不得事后放宽。
---

### 4.7 V06 独立能力与降级报告（P1-03）

按任务独立记录静态检查、生成、构建、产物分析和硬件授权。下列 T0–T4 是常见组合，不能用单一档位决定哪些工作可做。`check_env.py` 仅在 Python 可用时输出候选工具、`capabilities`、`capability_tier` 与缺口。每项能力区分 `candidate`、`ready`、`missing`、`blocked`、`unknown`。发现文件只能证明候选存在。就绪要求实际启动证据及任务所需依赖，授权与执行结果另记。

| 场景 | 仍能完成的工作 | 明确限制 |
| --- | --- | --- |
| T0 只有 AI 和文件 | 分析工程、人工逐键核对，获准后交付副本草稿 | 脚本、生成、构建和硬件均未执行 |
| T1 只有 Python | 结构检查、差异、快照与预检，有 CLI 时补资源核对 | 未运行生成器和编译器 |
| T2 具备 Python 与可用 CubeMX，缺编译链 | 授权生成并对比用户区、源码与日志 | 未编译、未链接 |
| T3 生成与构建条件齐备 | 依授权执行生成及项目所需构建器、编译、链接与产物分析 | 缺少个别分析工具只限制对应产物检查 |
| T4 有实物且单项操作获授权 | 由 AI 根据板型、镜像、接线及授权记录实际硬件观测 | 不通过工具发现推断硬件授权，未测工况不得外推 |
| `mixed` 有编译器和构建器、无 CubeMX | 可独立构建已有源码，核对现有固件 | 必须注明源码来源，禁止声称最新 IOC 已生效 |
| `mixed` 有 CubeMX、无 Python | AI 依兼容预检清单操作，获准后直接调用 CubeMX 并人工核对差异，具备构建条件时继续 | 无 Python 时由 AI 报告，不能声称执行了随附脚本 |
| `mixed` 仅发现 CubeMX 候选、缺 DB/FW 或工具启动失败 | 保留候选信息与受阻原因，继续其他独立检查 | 不得标 T2 就绪，不能把候选当作已验证 |

已具备 T1 且所有外部工具均缺失时显示 T1。其余无法套入典型组合的情况显示 `mixed`。五栏结果使用 `PASS / CONDITIONAL_PASS / FAIL / BLOCKED / NOT_RUN`，逐项附依据、缺口与来源。原始生成摘录中的未明错误必须可见。没有生成能力不得阻止独立构建，没有编译器也不阻止静态检查。

---

## 5. 建议补充的 12 项真实闭环测试蓝图（C01–C12）

真实复测使用授权归档的隔离副本，前后核对大小、修改时间和 SHA-256。公开离线测试使用自编夹具，不要求私有归档、`dist/` 或厂商工具。表内 T1/T3 表示典型测试环境，混合能力按 §4.7 执行。

| 编号 | 测试场景 | 隔离副本输入与动作 | 核心验证重点与通过判据 | 依赖环境 |
| --- | --- | --- | --- | --- |
| **C01** | USART 波特率 | 原工程 `USART3.BaudRate` 从 9600 改为 57600 | 输入仅一键变化，区分公共规范化。160/160 区块，35 个唯一编译映射、有效链接、无新增警告，反汇编证实 57600。历史 `b77517d2…` 仅在 §4.6 可比时要求一致 | T3，静态部分可独立测 |
| **C02** | GPIO 输出配置修改 | 平衡车副本修改已有输出脚（如 `PC13-TAMPER-RTC` 上拉/速率/初始电平）或新增未占用空闲脚（如 `PA8` 输出 `TEST_LED`） | 验证 `Mcu.PinsNb`/`Mcu.Pin*`/`GPIOParameters` 联动、`Core/Src/gpio.c` 与 `Core/Inc/main.h` 生成、`MX_GPIO_Init` 符号进入 ELF、既有 160+ USER CODE 零丢失 | T3（T1 测结构） |
| **C03** | TIM3 PWM | 原时钟 72 MHz，`Prescaler=2-1`、`Period=3600-1` 对应 10 kHz。优先只改 `Prescaler=0`，保留 `Period=3600-1` 得 20 kHz | 核对 `TIM3.IPParameters`、`tim.c` 和反汇编中的 PSC、ARR。检查 `Motor.c` 使用的 3600 比较刻度仍匹配。改变周期另需联动分析，禁止暗改业务层 | T3 |
| **C04** | I2C 通信速率修改 | 平衡车 `I2C1` 由 Fast 400 kHz（`I2C_Mode=I2C_Fast`）改为 Standard 100 kHz（`I2C_Mode=I2C_Standard` / `ClockSpeed=100000`） | 验证 `I2C1.IPParameters` 与关联速率参数一致性、`Core/Src/i2c.c:hi2c1.Init.ClockSpeed = 100000` 落地、编译与反汇编通过，且 AI 提示同总线 OLED+MPU6050 的时序风险。相同位数的理想传输时间变为 4 倍，整帧和控制周期影响需另测 | T3 |
| **C05** | DMA 配置修改 | 平衡车 `USART3_RX` 或 `USART3_TX` DMA 参数（如 `Priority` `LOW → MEDIUM` 或 `Mode` 调整），校验与 `Dma.*.RequestParameters`、`NVIC.DMA1_Channel*_IRQn` 关联 | 记录本轮实际日志类别和数量。生成后 `Core/Src/usart.c` 精确反映新 DMA 参数且 `DMA1_Channel2/3`、`__HAL_LINKDMA` 与 `stm32f1xx_it.c` IRQ 均完整保留 | T3 |
| **C06** | 资源冲突负例 | 分别构造 PB8 替换、PA13 占用、I2C1 跨组、DMA 争用和单条通道错配。另测同号 EXTI、合法迁移及未核验型号 | 按 §4.3 分层判断，断言具体冲突码及生成未启动。单文件结构检查不能代替基线比较或芯片核验 | T1 加完整 CLI，使用合成输入 |
| **C07** | 缺失 CubeMX 降级 | 隔离环境变量 `PATH=""` + `--path-only`（无 CubeMX） | `check_env.py` 报告 `tools.stm32cubemx.state=not_found`、`capability_tier: T1`；仍完成 `.ioc` 副本修改、`--diff`、结构校验与可移植预检；报告准确标明代码生成/编译/实板为 **未执行** | **T1（纯离线必过）** |
| **C08** | 缺编译链及交叉组合 | 分测可用 CubeMX、假候选、缺 DB/FW、有编译链无 CubeMX、有 CubeMX 无 Python | 按 §4.7 验证各项能力与实际执行证据，离线夹具只证明分支行为，不宣称真实工具执行 | 离线必测，外部工具按条件补验 |
| **C09** | 旧版 IOC 工程兼容 | ① 本机用 CubeMX `6.18.0-RC3` 打开 `6.15.0`/`DB.6.0.150` 工程；② 离线模拟更旧版本 + 缺失对应 DB/FW 场景 | `preflight` 准确识别版本错配、弹窗风险与缺 DB/FW 状态；默认保原版本不静默升级；缺 DB/FW 时明确标示需用户授权，不强行生成破坏工程 | T1（预检）+ T3（本机） |
| **C10** | 重复生成工程幂等性 | 同一修改先执行 `change`，再执行 `repeat`，每轮构建前留存快照并分别干净构建 | 第 2 轮生成后 `compare-projects` 文件变化为 `0`，160/160 USER CODE 区块与 26/26 非空块 100% 一致，同条件两轮 BIN 哈希一致，缺少可比条件时重复构建一致性未证实 | T3 |
| **C11** | 中文及空格目录可移植性 | 将工程副本解压至含中文与空格路径（如 `临时 验证/平衡车 副本 01/`）执行完整链路 | 覆盖 `check_ioc.py`、`audit_project.py`（UTF-8 零乱码）、CubeMX 生成（或引号边界检验）、干净构建、同条件下 BIN 与英文路径一致，JSON 不泄露路径。仅路径解析成功不能代替真实生成 | T1（脚本）+ T3（全链路） |
| **C12** | 原工程既有编译缺陷归因 | ① 基于平衡车 13 条既有警告做基线对照；② 构造“原工程既有硬编译错误”变体；③ 构造“本次修改引入新编译错误/新警告”变体 | `compare-builds` 准确分离四类归因：场景① `Δwarnings=0`；场景② 精确归因于原工程既有缺陷（不甩锅本次修改）；场景③ 精确归因于本次引入并判 `FAIL`；另附静态 `objects.list` 失步负例拦截 | **T1（解析单测）+ T3（实编）** |

---

## 6. 打包、卫生与验收边界

1. **清单随任务同步（P0-01）**。每次改变 `skills/schfirm/` 文件或内容，都在同一任务中核对实际文件集、`manifest.json`、`evals/contest/fixtures/inputs.json` 的 `core` 与对应 SHA-256、打包器及两个打包相关测试。新增 `audit_project.py` 时 15 项变为 16 项，调整 `test_contest_public_cases.py::test_frozen_public_inputs` 的固定数量并验证精确名单、关键脚本与哈希。禁止删除校验或自动接受未经审查的文件。`test_m1_readonly_packaging.py` 同步验证两包内容和独立脚本。P4-T7 只做最终复核。
2. **通用 Skill 零样例泄露**：更新 `skills/schfirm/SKILL.md` 与 `references/*.md` 时，严格遵守 `test_r5_skill_docs_extensible_hygiene_and_no_answer_leakage`（绝不把 `PID_Project_Balance_Car`、具体板级网名或测试答案写进通用 Skill 文档；所有参考页须由 `SKILL.md` 索引）。
3. **验证边界诚实声明**：本设计覆盖 L1（静态、代码生成、干净构建与产物核验）及与既有 L2（主机回放）的衔接；**不替代** L3 台架观测与 L4 实车验证，亦不自动执行任何烧录或硬件驱动动作。

## 7 实施前文件清单

**P1-06**　以下是 2026-12-24 本机实施前工作树快照。HEAD 为 `6905b50838a56b4d9e8f476e144a37f0f01d70c8`，当前 15 个核心文件中只有 8 个路径存在于该提交。实施以实际文件为准，不能只检出该提交。前 15 项为核心 Skill，后 19 项为本轮关联文件。清单不包含这两份规划文档、私有固件和构建产物。

SHA-256 按文件原始字节计算。将 34 项按仓库相对路径的 Unicode 码点排序，每项写为小写摘要、两个空格、使用正斜杠的路径和一个 LF，用无 BOM UTF-8 拼接后再求 SHA-256。集合摘要为 `6aef453a6d07648690b98f9d6fef207d103f54590e6512a36fec016a79d99f56`。实施前逐项比对并记录环境差异，禁止按旧清单覆盖现有文件。阶段内经审查的修改另留新记录，保留本表供追溯。

```text
ca65debfe3cab29784cfaf8fef96c484230c25c4fadae0223e0b40b2e78bd374  skills/schfirm/SKILL.md
7db606ab5ea4ff64cafb973694d872b5b5b8bce280a6fbc8834a67f2bb045233  skills/schfirm/examples/f103_bad_conflicts.ioc
e4c5eda0e46e32c7a594f6058e183e3496f6e12852c3d756df3fd259905353e2  skills/schfirm/examples/f103_minimal_base.ioc
0d47ae4536bb84462a5e76e99dac367e226127b2566ea22e46b1afc7aff745a3  skills/schfirm/examples/f103_minimal_modified.ioc
7494a3d0452ab3944567adf44fd091fcdc2732d243d47f0febf1eadf6865cb5f  skills/schfirm/references/chip-migration.md
e5846f65d246414b8fa1c7c48ee4538f9fac86c49ff01d18799554e47234e4dc  skills/schfirm/references/debugging.md
677b6d785c7e5f0ba32742b5d29c8e27a0f6e76530d1c77ef32c8b3a3aaa081e  skills/schfirm/references/firmware-design.md
3b24c574c9b64c468fe26aa22364b96642f2824eb92cce4c55e4a99e8b20d6da  skills/schfirm/references/hardware-review.md
d9d609875c8901095a2527f77f89d3aa0c63c12e66722033c57ab278d531d462  skills/schfirm/references/ioc-editing.md
33af8b6007dc039216bcb7449cad639519e967014e60f32afdb75c1899f65e34  skills/schfirm/references/schematic-analysis.md
0bfd18f6a7396d01c9deccb33cea0bbdb0d9c5c2888a53187ea42b6394a571f1  skills/schfirm/references/stm32-hal-peripherals.md
a857f03369c49846d5095b7a9d06a1a5abdb4df0da1b8a356e4ccf8ad7fdce2f  skills/schfirm/references/tools.md
2d00afeb733e59d6014fd839c5fafd10b4d389af70ca68f92482f234f5cee272  skills/schfirm/references/verification.md
51c5562b483805a22ffc380631bb10ba380858fb0615a700f6ee9934d1f29c09  skills/schfirm/scripts/check_env.py
442ccf12f3c01886d0bd97d90b555383c529c3834bb355ff8b5c85c99e9f832b  skills/schfirm/scripts/check_ioc.py
b8bdb6bcbbb639776e6060e35d7af8b27f9fa9e0d147b6002ba1a79cf55da03f  .github/workflows/public-checks.yml
0812336da315ec4780750305c7670c3109563d52459374952096e63a40daeeea  ACCEPTANCE.md
b03f3b22606386f95a2fd0d1c841b2c4ffdeb5f1691ef50e421a86fc51ebbc86  README.md
b15f9b9fe5280ab2a26075d57c5c447a9c70cc96a96f929c263ca19acf3b263b  evals/contest/INSTALL-core.md
f614d018e2c2854dec45215b3d27759dcaa6dd5c95c8132f397c94ab327b3ca1  evals/contest/fixtures/inputs.json
82340f12c49d27b281f43e41fd015095c6642ddb889cf31ab1a9c82485431035  manifest.json
325ad72dce92fef2c169101c45872999c492c0b0d9d399d54a5e69eae6cbb593  pyproject.toml
47f82f1c748a7cd7af86d1f237f48f8ce7b0ec5830c8766e6374e1aeea48d735  src/schfirm/cli.py
02e4bf50ed8d96cb27e903903e812e5030955748cd4ff2277c7fa1ccb6c4c676  src/schfirm/resource_check.py
35d15d4ef3551bc56cc371cc9228f1fe8b3c6d7b67ec6055f39af62faf8621eb  tests/conftest.py
329acc7e38210573b4d4ac464bf1ba9c090636ed1f3bc3af38c964b84c37dc3f  tests/integration/test_capabilities.py
52a5d7fc130d45093902cf6f47971e78b70e5ddeb1ebb08a0e03cf4645c5fbea  tests/integration/test_check_ioc.py
40ee9dc818b3c1829013be7e2d6372f0aa062366c81535733d5044ecff6cda3a  tests/integration/test_contest_public_cases.py
6d766e256774fd128fb5cea5def439ece142861b6c88de713d8db9241aa0ff57  tests/integration/test_dependency_modes.py
2e96b5afc9811a0c0fccb74d0a730718ed6b358009d457468da080f6a169e40c  tests/integration/test_m1_readonly_packaging.py
2c9bb8ca75b0119aa69fc069207999c28ebed1103b82ea0fd9577cc9c7217395  tests/unit/test_m1_netlist_and_tools.py
cd4e6c5491964c4cf23e64f6b4766dd4a7a446395b830235bff483b9b252f80a  tests/unit/test_m2_resource_check.py
5353da1fd1b63ae65b84ac5eb579921f287af793c94caa8a1f3e4b1209ff1ca9  tools/build_core.py
7c68c093e774e2440510a458f9e950d48b070346fc94e5cd8b191e5fd9250ddb  uv.lock
```
