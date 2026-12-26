# SchFirm STM32CubeMX 闭环验证结果汇总（脱敏版）

本文件记录 SchFirm V01–V06 及 C01–C12 的离线回归与本机授权工程隔离实测结果。所有本机实测均在临时隔离副本目录中完成，未修改原始归档，未包含未剥离 `.elf`/`.map` 与私有业务源码，未包含任何本机绝对路径，未执行任何硬件连接、烧录或驱动操作。

公开样例中完成的多厂商闭环与第二款芯片实测见 [P4-T8 专项报告](p4-t8.md)。

## 1. 测试环境与保护声明

| 项目 | 实测观测事实（已脱敏） |
| --- | --- |
| 授权原始归档 | `PID_Project_Balance_Car.zip`（大小 `8,944,119` 字节，mtime `1763386926000000000` ns，SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`），全部测试前后逐项核验 100% 不变 |
| STM32CubeMX 探测 | 安装登记 `6.15.0` vs 可执行 PE 版本 `6.18.0-RC3`（`version_mismatch: true`），内置数据库 `DB.6.0.180`，本地兼容数据库 `DB.6.0.150`，本地兼容固件库 `STM32Cube_FW_F1_V1.8.6` |
| 构建工具链 | STM32CubeCLT `1.18.0` 提供的 `arm-none-eabi-gcc 13.3.1` + `objcopy`/`objdump`/`size`、`mingw32-make 4.4.1`（命令行干净构建，不含旧 `.o`/`.d`/`.elf`） |
| CubeMX 兼容策略 | 默认在无人值守模式下如遇迁移弹窗记为 `BLOCKED`；本次获授权验证采用隔离临时 `user.home`（指向本地只读 `DB.6.0.150` 与 `FW_F1 V1.8.6`）配合 CubeMX 官方 CLI `popupwrapper record_answer "New STM32Cube firmware version available" OK` 显式选择 **Continue**，全程保留 `MxCube.Version=6.15.0`、`MxDb.Version=DB.6.0.150`、`ProjectManager.FirmwarePackage=STM32Cube FW_F1 V1.8.6` |
| 最小路径修复 | 原始归档 `Debug/makefile` 含旧电脑硬编码绝对 `.ld` 路径（`rawA` 复现链接失败 `rc=2`）。仅在隔离构建副本的 `ref`、`A`、`B`、`repeat` 及 C02–C05、C11 副本中施加完全一致的 2 处路径修复（改为 `../STM32F103C8TX_FLASH.ld`），不修改其他编译链接参数或 C 源码 |
| 硬件实测状态 | **未执行（NOT_RUN）** —— 未连接、烧录或驱动实板；所有通过/条件通过仅覆盖离线静态检查、代码生成、干净编译与 ELF/MAP/BIN/反汇编层 |

## 2. 离线回归矩阵（无 CubeMX / 无 Arm GCC / 无授权归档可独立复现）

入口：`uv run --frozen pytest -ra tests/integration/test_cubemx_validation_offline.py`（全部 0 跳过、0 失败）。

| 用例编号 | 验证范围 | 模式 / 场景 | 预期阻断或降级 | 实测结论 | 产物核验 |
| --- | --- | --- | --- | --- | --- |
| **C06** | 引脚/映射/DMA/EXTI 单缺陷冲突阻断 + 正对照 + `BLOCKED` 门禁 | 单缺陷反例：`PA13` SWD 改配、`PB8` 破坏 `I2C1_SCL`、I2C1 跨组混配 `PB6+PB9`、DMA 单请求通道错配（`USART3_RX -> DMA1_Channel5`）、DMA 同通道争用、跨口同号 `EXTI5`、通配型号/未核验芯片 `BLOCKED`；正对照：`PB8/PB9 -> PB6/PB7` 整组迁移与合法波特率修改 | 全部冲突与 `BLOCKED` 在调用生成器前阻断；合法正对照放行 | **PASS**（生成前拦截，未调用 CubeMX） | 不适用（未生成） |
| **C07** | 缺失 CubeMX 降级（T1 与 `mixed`） | 空 `PATH` + `--path-only`（纯 Python T1）；无 CubeMX 但具备 Arm GCC/Make 的 `mixed` | T1 仅 `static_check=ready`；`mixed` 保留 `build_existing_source` 能力且 `cubemx_generate=unavailable`，不将已有源码构建冒充新 IOC 生成 | **PASS**（五栏状态与能力降级一致） | 不适用 |
| **C08** | 缺失编译工具链 / 假候选 / 缺 DB/FW / 无 Python 分支 | 假 `STM32CubeMX` 候选、缺匹配 DB/FW、仅 CubeMX 可用无工具链（T2）、无 Python 静态操作清单与人工核验约束 | 假候选与缺 DB/FW 不升格为可用；无编译链明确声明编译/产物未验证；无 Python 仅保留人工步骤，不以 Python 夹具冒充宿主会话 | **PASS** | 不适用 |
| **C09（离线）** | 旧版兼容预检、日志解析与三模式状态传递 | 缺 DB/FW、`AskForMigrate=true`、版本漂移、弹窗超时、`rc=0` 伴 `[ERROR]`、历史摘录 `18 = 16 + 2` 与 `21 / 10` 诊断、`change`/`control`/`repeat` 三模式正反例 | `CONDITIONAL_PASS`/`BLOCKED`/`FAIL` 严格按优先级判定并传递至工程比较终态；缺独立运行日志时 `repeat` 报 `BLOCKED` | **PASS** | 不适用 |
| **C11（离线）** | 中文与空格目录只读工具链 | 含中文与空格路径运行 `check_ioc.py`、`audit_project.py snapshot/preflight/compare-projects`（含 UTF-8 BOM、CRLF、PNG 二进制与不可解码文件） | 文本/二进制原字节哈希准确、输出零绝对路径泄露 | **PASS** | 不适用 |
| **C12（离线）** | 缺陷归因与伪构建拦截 | 13 警告基线 `Δ=0`、既有编译错误归因、新增错误/警告判 `FAIL`、旧 `.o` `Nothing to be done`、重复编译掩盖漏编（35 命令 / 34 唯一映射）、漏链对象、`Discarded input sections` 丢弃符号、历史哈希不可比、缺工具链证据不强行归因 | 全部反例精准拦截并归因，伪构建全部判 `FAIL` | **PASS** | 合成日志/MAP/BIN 校验通过 |

## 3. 真实平衡车工程隔离副本闭环实测（P3-T6）

入口：`uv run --frozen pytest -ra --run-cubemx-e2e --require-full tests/integration/test_cubemx_balance_car_e2e.py`（显式开关启用；默认 `pytest` 与 `--require-full` 均不选中执行）。

| 用例 | 模式 | IOC 差异 | 日志结论（原始计数） | 工程结论与变更范围 | USER CODE | 预期 vs 唯一实编差集 | 链接与符号证据 | 警告/错误增量 | BIN SHA-256 / 差异 / 哈希可比性 | 反汇编验证 |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **ref（基准源码）** | 无生成 | 无 | 不适用 | 归档原源码 + 仅最小 `.ld` 路径修复 | 160/160 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`.text=53504, .data=752, .bss=3800` | 既有 13 / 新增 0 | `8bf8c8f15d3a175f1454d9926d22b33e5901727a7dcbd719c9879ce3ba2ee273`（与历史基准一致，同条件可比） | `MX_USART3_UART_Init` 加载 `#9600` |
| **rawA（负例：未修路径）** | `control` | 0 主动改动 | `CONDITIONAL_PASS`（同 A） | 保留原始绝对 `.ld` 路径 | 160/160 | 预期 35 / 实编 35，差集空 | **预期阻断并实得链接失败**（`rc=2`，`No rule to make target`，可移植性错误 1） | 既有 13 / 新增 0（+1 可移植性错误） | 不适用（无 ELF/BIN 产物） | 不适用 |
| **control（ref → A）** | `control` | 0 主动改动（CubeMX 公共元数据同步） | `CONDITIONAL_PASS`（`rc=0`，生成 18 = 16 源码/头 + 2 临时，21 `OptionalMessage_ERROR` [1+16+4]，10 `CodeEngine:255`，DB `180→150`） | `CONDITIONAL_PASS`（仅 `.cproject`、`.settings/language.settings.xml`、`PID_Project_Balance_Car.ioc` 变更，零业务源码变化） | 160/160 完整保留（0 缺失、0 修改） | 预期 35 / 实编 35，差集空 | 35/35 已链接，`MX_USART3_UART_Init` 有效链接 | 既有 13 / 新增 0 | `8bf8c8f15d3a175f1454d9926d22b33e5901727a7dcbd719c9879ce3ba2ee273`（与 `ref` 0 字节差异，同条件可比且一致） | 与 `ref` 一致 |
| **C01（USART3 9600→57600，A → B）** | `change` | 1 键（`USART3.BaudRate`） | `CONDITIONAL_PASS`（18=16+2，21/10 同上，未解释错误保留条件通过） | `CONDITIONAL_PASS`（相对 A 仅 `Core/Src/usart.c` 与 `.ioc` 变化；`APP/`、`Lib/`、`Drivers/` 零改动） | 160/160 完整保留 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`MX_USART3_UART_Init` 有效链接且由 `main` 调用 | 既有 13 / 新增 0 | `b77517d2918183cc298b439659e884f4f66d7391383a14dfa29e4dfb9f1de18e`（相对 `fullA` 仅 2 字节变化：`0x22aa: 0x16→0x61`, `0x22ab: 0x52→0x42`；同条件下与历史 C01 哈希完全一致） | `main → MX_USART3_UART_Init`，立即数 `#57600` (`0xe100`) |
| **C02（GPIO 输出配置）** | `change` | 3 键（`PC13-TAMPER-RTC` `PinState=GPIO_PIN_SET`、`GPIO_Speed=GPIO_SPEED_FREQ_MEDIUM`、`GPIOParameters`） | `CONDITIONAL_PASS`（保留 `DB.6.0.150`，未解释 `CodeEngine:255` 保留条件通过） | `CONDITIONAL_PASS`（`Core/Src/gpio.c` 更新，`Core/Inc/main.h` 完整保留 `LED_Pin`/`LED_GPIO_Port`，业务目录零改动） | 160/160 完整保留 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`MX_GPIO_Init` 有效链接且由 `main` 调用 | 既有 13 / 新增 0 | `7d6884c68af6670c0b29e4062d03c2e75e7fdafcdfae5be585516e6ae4b977bd`（相对 `ref` 变化 2 字节；功能输入不同不强制哈希相等） | `MX_GPIO_Init` 机器码变化已实证 |
| **C03（TIM3 PWM 10→20 kHz）** | `change` | 1 键（仅改 `TIM3.Prescaler=2-1 → 0`，保持 `Period=3600-1`） | `CONDITIONAL_PASS` | `CONDITIONAL_PASS`（仅 `Core/Src/tim.c` 更新 `Prescaler=0`；`Lib/Src/Motor.c` 零改动，3600 刻度兼容；实板电调/MOS 损耗影响留待台架实测） | 160/160 完整保留 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`MX_TIM3_Init` 有效链接且由 `main` 调用 | 既有 13 / 新增 0 | `d9349909635773877ec36028c46d8f691ebd8336c1216bb48ae1e8456037e0ea`（相对 `ref` 变化 1 字节） | `MX_TIM3_Init` 机器码变化且保留 `#3599` (`0xe0f`) |
| **C04（I2C1 400→100 kHz）** | `change` | 1 键（`I2C1.I2C_Mode=I2C_Fast → I2C_Standard`） | `CONDITIONAL_PASS` | `CONDITIONAL_PASS`（`Core/Src/i2c.c` 更新 `ClockSpeed = 100000`，保留 `PB8/PB9` 重映射；总线上 IMU/OLED 刷新周期变长需结合控制周期实测） | 160/160 完整保留 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`MX_I2C1_Init` 有效链接且由 `main` 调用 | 既有 13 / 新增 0 | `4adb49cb44b6ce3de5aef0ac198cfd93cec45abf48040b500aa6cb0dc41f3897`（相对 `ref` 变化 3 字节） | `MX_I2C1_Init` 加载 `0x186a0` (`100000`) |
| **C05（USART3_RX DMA 优先级）** | `change` | 1 键（`Dma.USART3_RX.0.Priority=LOW → MEDIUM`） | `CONDITIONAL_PASS`（实测记录 `OptionalMessage_ERROR=21` [含 16 条 DMA 导入提示]、`CodeEngine:255=10`，未做静默忽略） | `CONDITIONAL_PASS`（`Core/Src/usart.c` 更新 `DMA_PRIORITY_MEDIUM`，完整保留 `DMA1_Channel3`/`DMA1_Channel2`、`__HAL_LINKDMA`、`dma.c` 与 `stm32f1xx_it.c` 中断绑定） | 160/160 完整保留 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`HAL_UART_MspInit` 有效链接 | 既有 13 / 新增 0 | `95069abc963409de059c0446ac3f9c1633fd6424a5d38218b9b75b1d61b6b5cb`（相对 `ref` 变化 134 字节） | `HAL_UART_MspInit` 机器码变化已实证 |
| **C09（旧版 6.15.0 兼容复验）** | `control` + `change` | 保留 `6.15.0` / `DB.6.0.150` / `FW_F1 V1.8.6` | `CONDITIONAL_PASS`（见 §4 事实/假设分列） | 预检检出版本漂移与弹窗风险；Continue 后未发生隐式迁移升级 | 160/160 | 35/35 | 35/35 | 既有 13 / 新增 0 | 同 C01 / control | 同 C01 |
| **C10（repeat 重复生成）** | `repeat` | 对已生成的 B 独立副本再次运行 CubeMX（独立日志） | `CONDITIONAL_PASS`（独立运行日志，非复用旧日志） | `CONDITIONAL_PASS`（构建前快照对比 **0 个持久文件差异**） | 160/160 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`MX_USART3_UART_Init` 有效链接 | 既有 13 / 新增 0 | `b77517d2918183cc298b439659e884f4f66d7391383a14dfa29e4dfb9f1de18e`（`hash_comparable: true`，与 `fullB` 逐字节一致） | 与 `fullB` 一致 |
| **C11（中文与空格目录全链路）** | `change` | 同 C01（`USART3 9600→57600`），置于中文含空格临时目录 | `CONDITIONAL_PASS`（中文含空格目录内直接生成成功，无路径泄露） | `preflight` 准确标记 `has_non_ascii=true, has_spaces=true` 且 JSON 零路径回显 | 160/160 | 预期 35 / 实编 35，差集空 | 35/35 已链接，`MX_USART3_UART_Init` 有效链接 | 既有 13 / 新增 0 | `b77517d2918183cc298b439659e884f4f66d7391383a14dfa29e4dfb9f1de18e`（`hash_comparable: true`，与英文路径 C01 逐字节一致） | 同 C01 |
| **C12（缺陷归因 + 静态 Makefile 失步）** | 实编对照 + 负例 | 4 组隔离副本：① 原基线对照；② 双边注入既有语法错；③ 仅候选注入新语法错；④ 新增未入 `objects.list` 的 `Core/Src/adc.c` | 不适用（构建层专项） | ① `PASS`（13 既有 / 0 新增）；② 预期 `FAIL` 实得 `FAIL`（`preexisting_error=1, new_error=0`）；③ 预期 `FAIL` 实得 `FAIL`（`preexisting_error=0, new_error=1`，`new_compile_errors_introduced`）；④ 预期阻断实得 `preflight` 立即报 `STATIC_MAKEFILE_OUT_OF_SYNC` | 160/160 | ① 35/35；②③ 编译失败中断；④ 预检即阻断 | ②③④ 无有效新产物（按负例预期） | ① `13/0`；② `1/0` 错误；③ `0/1` 错误 | 不适用（负例无产物） | 不适用 |

## 4. C09 日志异常的事实、候选解释与复验依据（P1-01 分列）

1. **原始观测事实**：
   - 使用 STM32CubeMX `6.18.0-RC3` 选择 Continue 加载 `6.15.0` `.ioc` 与 `DB.6.0.150` / `FW_F1 V1.8.6` 时，每次完整运行均记录 `18` 条 `Generated code:`（`16` 个 `.c`/`.h` + `2` 个 `.tmp`）、`21` 条 `OptionalMessage_ERROR`（`1` 条 `VP_RIF_VS_RIF1` 虚拟引脚 + `16` 条 DMA 导入提示 + `4` 条 RCC 参数提示）、`10` 条 `[ERROR] CodeEngine:255`（仅输出 Java 堆栈数组对象标识）以及 `End Cube IDE services` / `OK` / `Bye bye` / `rc=0`。
   - 另在隔离诊断探测中，若允许迁移至 `6.18.0` / `DB.6.0.180` / `FW_F1 V1.8.7`，上述 `10` 条 `[ERROR] CodeEngine:255` 未再出现，但会改写 `.ioc` 版本与固件库引用（违背默认保持原工程兼容策略，未用于正式用例）。
2. **待证实候选解释（不作为既成结论）**：
   - `CodeEngine:255` 可能与 `6.18.0-RC3` 代码引擎模板调用旧版 `DB.6.0.150` 时的内部兼容异常有关；`16` 条 DMA `OptionalMessage_ERROR` 可能与 `.ioc` 导入阶段参数初始化顺序有关。
3. **本轮复验依据与剩余未决项**：
   - `control` 组 `fullA` 与原工程 `ref` 干净编译产物 BIN 逐字节一致（`0` 字节差异），`C01`–`C05` 变更仅落于预期外设文件与目标指令，且 C05 核实 `usart.c`/`dma.c`/`stm32f1xx_it.c` 通道与中断绑定完整。
   - 由于 `CodeEngine:255` 的根因未经官方源码/工单证实，且未进行实板验证，所有出现该日志的生成与工程比较结果**一律保留 `CONDITIONAL_PASS`（条件通过）**，不升级为无条件 `PASS`。

---

## 5. R1 第一阶段缺陷修复与补验结果（2026-12-24）

> 本节独立记录依据 `docs/superpowers/plans/2026-12-24-schfirm-cubemx-phase1-defect-remediation-and-retest-plan.md` 完成全部 11 项（`R1-P0-01`–`R1-P0-05`、`R1-P1-01`–`R1-P1-06`）修复后的复验结果；上方 §1–§4 保留为 2026-12-23 修复前原记录，二者严格区分，不混用历史结论。

### 5.1 修复后交付摘要与双包校验

- **基线提交**：`HEAD = 6905b50838a56b4d9e8f476e144a37f0f01d70c8`（叠加本轮工作树修复，不推送远端）。
- **核心文件最终 SHA-256**：
  - `skills/schfirm/scripts/check_env.py`: `f6fc07465c1b577b196abeea0c3e5b52ee471c1b3f5f002d84b6298d17dabf08`
  - `skills/schfirm/scripts/check_ioc.py`: `3a64115b8aa89302713c1e58885480fbb76dcbb8330aa0ab8eb2c815160bb4c8`
  - `skills/schfirm/scripts/audit_project.py`: `04302dfd2a691763729cee8b97d6afdacdef3a909022f2cab8b1d75ae7f05fbc`
  - `src/schfirm/resource_check.py`: `34b9903bc2dff4e4cb517c89a5d73d8d690fa03183323158c5115c5f3fc1ae03`
  - `src/schfirm/cli.py`: `b9424b687813d6bdeddbc495d64aa6849b755f91fe42f1dceaa3a811f790f560`
  - `tests/integration/_cubemx_e2e_helpers.py`: `5a0103a4d4007cc313cbb8e118d4a0a1ee3fa844dfaf9e14d1f0286f95c3c184`
  - `tests/integration/test_cubemx_balance_car_e2e.py`: `71adef53f3cf596ccfde4fa9aa4bac26550970b92087e2c2e3b274b0c59fdfb4`
  - `evals/contest/fixtures/inputs.json`: `106810f85d445893916b097cf8bbe22d7375410bce0531d7719d1f37f6fa070f`
- **双包外置构建（仓库外中文空格目录）**：
  - `schfirm-core-0.1.0.zip`: `4d1b373d8d9fdb80b63a2c758e9cd519fd43d93204032bdce285d04e8573dd74`（16 项核心文件、3 个独立脚本、含新装 wheel `doctor --task build/all` 与独立 `check_env.py` 一致性核验）
  - `schfirm-skill-0.1.0.zip`: `391a667720c46ea7e8adb28248437fae0893c7d9bd5c40de4e5147c052306c07`
- **原始归档与源缓存保护**：
  - `PID_Project_Balance_Car.zip` 终检大小 `8,944,119` 字节、mtime `1763386926000000000` ns、SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`（100% 不变）。
  - `DB.6.0.150` 与 `STM32Cube_FW_F1_V1.8.6` 经一次性独立临时副本拷贝隔离（零指向用户主目录的可写联接），测试前后源缓存完整性签名 100% 一致，临时副本在 `finally` 中完全清理。
  - `skills/schfirm/` 内零 `__pycache__` / `.pyc` 残留，`git diff --check` 退出码 `0`。

### 5.2 离线回归、无私有输入副本、冻结打包与历史回放

| 检查维度 | 执行命令 / 范围 | 实际结果 | 备注 |
| --- | --- | --- | --- |
| Ruff 代码检查 | `uv run --frozen ruff check --no-cache src tests skills/schfirm/scripts` | `All checks passed!`（0 告警） | 覆盖全部修改与新增模块 |
| §5.1 干净临时副本（排除 `pid/`、`dist/`） | 4 个公开测试文件 + `-k "r1_p0_ or r1_p1_"` | `@public`: `63 passed, 2 skipped`；R1: `21 passed, 194 deselected, 0 skipped` | 仅 2 项既有可选历史夹具跳过；11 项新增 R1 零跳过、零厂商调用 |
| §5.2 冻结清单与仓库外双包安装 | `test_frozen_public_inputs` + `test_core_bundle_outside_checkout` | `2 passed` | 覆盖 `python -I -S -B -X utf8`、自定义 `STM32CUBE_FW_DIR` 一致性与零路径泄露 |
| §5.2 Phase-1 8 文件严格组 | `pytest --require-full @phase1` | `108 passed, 0 failed, 0 skipped` | 全部 8 个文件全绿 |
| §5.2 默认集 / 全量严格集 | `pytest` 与 `pytest --require-full` | 均 `208 passed, 7 deselected` | 7 项未选中为 `@pytest.mark.cubemx_e2e`（需显式 `--run-cubemx-e2e`） |
| §5.3 历史材料只读回放 | `dist/cubemx-balance-car-9c461428/` 临时副本 | 原归档仅命中 `Debug/makefile` 第 65/66 行；修正副本 0 错误（`build_pf=PASS`，128 文件 / 160 用户区 / 26 非空）；单独注入 `dma.c` / `main.c` 破坏均判 `FAIL`；3 份摘录日志均为 `18=16+2, 21 opt, 10 CodeEngine, CONDITIONAL_PASS`；`ref` vs `fullB` 为 `35/35, 13/0, CONDITIONAL_PASS`，`rawB` 保留可移植性 `FAIL` | 严格区分历史回放与本轮实测，不互代 |

### 5.3 修复后真实平衡车工程隔离副本复验（2026-12-24，7/7 通过）

入口：`uv run --frozen pytest -ra -p no:cacheprovider --require-full --run-cubemx-e2e tests/integration/test_cubemx_balance_car_e2e.py`
结果：**`7 passed in 334.30s (0:05:34)`**（首次复验时在 C04 暴露 CubeMX 离线后台统计线程 `AdobePublisher:162` 偶发 `SocketTimeoutException: Read timed out` 被误判为 `BLOCKED`；已于 `audit_project.py` 将其保留在 `other_errors` 维持 `CONDITIONAL_PASS` 而不误报阻塞，同步 `inputs.json` 后于最终代码快照完整重跑 7/7 全绿）。

| 实测用例 | 前置门禁 | 生成结论与日志摘要 | 工程比较与 USER CODE | 编译/链接/符号与实测指纹 | BIN 差异与反汇编 |
| --- | --- | --- | --- | --- | --- |
| `control + C01 + C09 + C10` | 统一门禁放行（1 键 `USART3.BaudRate`） | `CONDITIONAL_PASS`（18=16+2，21 opt / 10 `CodeEngine:255`，保留 `6.15.0 / DB.6.0.150 / FW_F1 V1.8.6`） | control 仅 3 元数据文件变更；C01 相对 A 仅 `Core/Src/usart.c` 与 `.ioc`；repeat 0 持久变化；160/160 USER CODE | rawA `rc=2` 可移植性错误 1；ref/fullA/fullB/repeat 均 35/35 实编实链、`13/0` 警告、`MX_USART3_UART_Init` 有效链接 | `ref==fullA` (`8bf8c8f1...`)；C01 变化 2 字节 (`0x22aa/0x22ab`) -> `b77517d2...`；repeat `hash_comparable=true` 且逐字节一致；反汇编 `main -> MX_USART3_UART_Init` (`9600 -> 57600`) |
| `C02 (GPIO LED)` | 统一门禁放行（3 键） | `CONDITIONAL_PASS`（`DB.6.0.150`） | `Core/Src/gpio.c` 更新，160/160 USER CODE，业务目录 0 改 | 35/35 实编实链、`13/0` 警告、`MX_GPIO_Init` 有效链接 | BIN 变化 2 字节 (`7d6884c6...`)，`MX_GPIO_Init` 反汇编变化已实证 |
| `C03 (TIM3 PWM 20 kHz)` | 统一门禁放行（1 键 `Prescaler`） | `CONDITIONAL_PASS` | `Core/Src/tim.c` 更新，`Lib/Src/Motor.c` 零改动，160/160 USER CODE | 35/35 实编实链、`13/0` 警告、`MX_TIM3_Init` 有效链接 | BIN 变化 1 字节 (`d9349909...`)，`MX_TIM3_Init` 反汇编变化且保留 `#3599` |
| `C04 (I2C1 100 kHz)` | 统一门禁放行（1 键 `I2C_Mode`） | `CONDITIONAL_PASS` | `Core/Src/i2c.c` 更新并保留 PB8/PB9 重映射，160/160 USER CODE | 35/35 实编实链、`13/0` 警告、`MX_I2C1_Init` 有效链接 | BIN 变化 3 字节 (`4adb49cb...`)，`MX_I2C1_Init` 加载 `0x186a0` (`100000`) |
| `C05 (USART3_RX DMA)` | 统一门禁放行（1 键 `Priority`） | `CONDITIONAL_PASS`（21 opt / 10 `CodeEngine:255`） | `Core/Src/usart.c` 更新，完整保留通道与 `dma.c`/`stm32f1xx_it.c`，160/160 USER CODE | 35/35 实编实链、`13/0` 警告、`HAL_UART_MspInit` 有效链接 | BIN 变化 134 字节 (`95069abc...`)，`HAL_UART_MspInit` 反汇编变化已实证 |
| `C11 (中文空格目录)` | `preflight` 准确标 `has_non_ascii=true, has_spaces=true` 且零路径泄露 | 英文生成 `CONDITIONAL_PASS`；中文空格目录直接生成 `CONDITIONAL_PASS`（成功，分列记录） | 生成与构建状态分列，160/160 USER CODE | 35/35 实编实链、`13/0` 警告、中文构建 `PASS` | `hash_comparable=true`，与同轮英文 C01 产物 `b77517d2...` 逐字节一致 |
| `C12 (缺陷归因与失步)` | 独立副本 4 组 | 不适用（构建层专项） | 新增未入 `objects.list` 的 `Core/Src/adc.c` 在 `preflight` 立即报 `STATIC_MAKEFILE_OUT_OF_SYNC` | 基线 `13/0` 警告；双边注入错误 `1/0` 归因；单边新增错误 `0/1` 判 `FAIL` | 负例无产物，归因准确 |

- **剩余边界声明**：硬件实板烧录与上电台架测试仍为 **`NOT_RUN`**；CubeMX `CodeEngine:255` 仍保留 **`CONDITIONAL_PASS`** 不升格。

### 5.4 R1.2 独立复核遗漏闭环补修与复验（2026-12-24 21:41）

> 针对 Codex 对 R1 首轮交付新增独立对抗反例暴露的 3 批遗漏，完成定向收口并在最终代码快照上重跑全部离线回归、双包构建与 7/7 真实平衡车工程隔离复验。

- **三批定向修复要点**：
  1. **第一批（P0-02 / P0-03 / P0-04）**：
     - `P0-02`：收紧 `audit_project.py` 目标文件语句级白名单与提交窗口覆盖检测（`after` 新增语句必须逐条精确命中预期或允许项，拒收同行夹带 `HAL_DMA_DeInit(&hdma);` 与提交调用 `&<root_var>` / 块尾 `}` 前的二次覆写 `BaudRate = 115200`，同时兼容 `MX_GPIO_Init()` 内 `HAL_GPIO_Init(..., &GPIO_InitStruct)` 提交后的多引脚复用）。
     - `P0-03`：统一 `_validate_log_report_dict` 并用哨兵区分 JSON `null` 与解析错误；拒收 `null`、`NOT_RUN` 等未知状态；`change` 模式校核 `input_snapshot_sha256`（支持 `--pre-gen-dir`）；`repeat` 模式对 `--prior-log-report` 做同级结构/类型校验并强制核对 `prior.output_snapshot_sha256 == snap_a.tree_sha256`（拦截 A 组报告充当 B 组前次证据及畸形字段抛异常）。
     - `P0-04`：存在 `build_dir` 时磁盘 `@objects.list` 绝对优先于清单 `response_files` 并交叉比对矛盾；校验磁盘 `.o` 非空且具 `\x7fELF` 魔数；双端 `.map` 校验非空且含有效 GNU ld 段头；真实 ELF 经 `arm-none-eabi-objcopy -O binary` 实算摘要与 BIN 互校，并在功能变更（`same_functional_input=false` 且输入快照已变）下拦截替换为旧 ELF 或旧 BIN。
  2. **第二批（P0-01 / P0-05 / P1-04）**：
     - `P0-01`：`Debug/makefile` 引用 `objects.list` 但文件缺失时报 `MISSING_OBJECTS_LIST`（`FAIL`）；`--env-json` 为 `null` 或 `stm32cubemx` 缺失时报 `generation_preflight=BLOCKED`。
     - `P0-05`：拒绝缺少 `Mcu.PinsNb`/`Mcu.IPNb`/有效引脚或缺少 SWD 的残缺基线；`evaluate_pre_generation_gate` 强制校验 `exit_code`、`issues`、`diff.reliable`、`conflict_count`、`coverage_gaps`、`findings` 显式存在且类型正确。
     - `P1-04`：脱敏正则扩展至 `/data/`、`/work/` 等目录与正斜杠网络路径 `//server/share/...`；`audit_project.py` 与 `check_env.py` 改用 `_JsonArgumentParser` 并扩展异常兜底，命令行或畸形输入均输出单一脱敏 JSON 且 stderr 为空。
  3. **第三批（P1-01 / P1-02 / P1-03 / P1-05 / P1-06）**：
     - `P1-01/02`：`check_env.py` 与 `cli.py` 统一 `_FW_ENV_VARS`（完整覆盖 `STM32CUBE_FW_DIR`、`STM32CUBE_REPOSITORY` 与 `F1/F4/F7/G0/G4/H7/L4/U5`），`has_drivers` 要求 `Drivers/` 下实际存在非空 `.h`/`.c` 文件（空 `Drivers/` 目录不得报 `installed`/`ready`）。
     - `P1-03`：诊断路径归一支持基于 `build_dir.parent` 剥离工程根目录，并移除通用子目录 `Src/`/`Inc/` 锚点，确保 `ModuleA/Src/common.c` 与 `ModuleB/Src/common.c` 不合并。
     - `P1-05`：预检与比较将 `Drivers/`、`Middlewares/` 纳入必要源码 UTF-8 校验，文本后缀文件含 NUL 字节（`\x00`）按 `contains_nul_byte` 阻断而不误判为二进制。
     - `P1-06`：修正 `test_cubemx_balance_car_e2e.py` 读取日志 `app_version`（实测指纹准确记录 `STM32CubeMX.6.18.0-RC3` 而非 IOC 的 `6.15.0`），并扩展 `_parse_build_log` 与 `_cubemx_e2e_helpers.py` 捕获 `-g*`/`-U*`/`-W*`/`--specs=`/`-nostd*` 与汇编 `.s` 标志。
- **最终代码快照 SHA-256 与双包摘要**：
  - `skills/schfirm/scripts/check_env.py`: `8fd3298ab408ba7e66ff074931757b4e30e4cc453fc8040c70e5d66e905baee4`
  - `skills/schfirm/scripts/check_ioc.py`: `4201553cf6f0ea670a437f4d095543b91c1f4313977b44d35a81c2f0895aa787`
  - `skills/schfirm/scripts/audit_project.py`: `6f5684ddac3774d4ae2256777bcf88e5fdeb5af4e8d2bbe16522ae9aeb703982`
  - `src/schfirm/resource_check.py`: `e2f02d47a2e8aab5dedf4171a9926bcead22291cae915b6e6ed4cfaf2bb26b9a`
  - `src/schfirm/cli.py`: `f3be6264ed4489f2abe6f8939d8582e33df8cfa1423a5c77988ee167a7a1d4b3`
  - `tests/integration/_cubemx_e2e_helpers.py`: `a0969c7f8eb005e9e0d6858de1380f998d71bc12c50c4ae45bbb64fb452b3f6f`
  - `tests/integration/test_cubemx_balance_car_e2e.py`: `de7ebc65c59758c7f6b13f7f262dab53fc8fa6fe95341bc9949e6a88e1e48417`
  - `evals/contest/fixtures/inputs.json`: `fb2de33a9a09c5491f957ba8b541db06703d54db1657b43ce8aa9f46f7565ea8`
  - `schfirm-core-0.1.0.zip`: `3acb4fd3187987e313cf367b02977a7e23241aef65dbcc83218079daf390bb75`
  - `schfirm-skill-0.1.0.zip`: `a71e16919c6f0ab5eed82f1556eb7bf605bd07bee7ea6190a5e0681e714c3d24`
- **最终快照全量实测结论**：
  - Ruff：`All checks passed!`；`git diff --check` 退出码 `0`；`skills/schfirm/` 无 `__pycache__`。
  - 冻结与仓库外双包：`2 passed`（6.75s）。
  - 无 `pid/` 与 `dist/` 干净临时副本：`@public` **`68 passed, 2 skipped`**（仅 2 项既有可选历史夹具）；R1 + 三批对抗测试 **`27 passed, 194 deselected, 0 skipped`**。
  - `@phase1` 严格组：**`113 passed`**；全量 `--require-full` 回归：**`214 passed, 7 deselected`**。
  - 真实平衡车工程隔离 E2E 复验（`--require-full --run-cubemx-e2e`）：**`7 passed in 297.94s (0:04:57)`**（实测指纹记录 `STM32CubeMX.6.18.0-RC3`，原归档 `PID_Project_Balance_Car.zip` 大小 `8,944,119` / mtime `1763386926000000000` / SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48` 与源 DB/FW 缓存 100% 不变；实板验证仍为 `NOT_RUN`，`CodeEngine:255` 维持 `CONDITIONAL_PASS`）。

### 5.5 R1.3 自主对抗自查与终验闭环（2026-12-24 22:06）

> 面向交接前的独立自查：在真实编译平衡车产物与合成边界样本上主动构造 25 项对抗探针（涵盖 Codex 全部 6 项真实产物破坏及 17 项新增边界反例），检出并修复 17 项细分绕过点，重跑全量回归、干净副本、双包与 7/7 真实 E2E 终验。

- **自查发现并收口的 17 项细分边界**：
  - `P0-01`（`audit_project.py`）：`preflight --env-json` 新增拦截 `stm32cubemx.launch_probe` 失败与 `capabilities.cubemx_generate` 不可用；新增检查 `Debug/makefile` 中 `-include .../subdir.mk` 缺失时报 `MISSING_SUBDIR_MK`。
  - `P0-02`（`audit_project.py`）：`_check_effective_assignment_overwrites` 改为花括号深度追踪（不再在 `if (1) { ... }` 左括号提前截断），并仅对多参结构体提交调用（如 `HAL_GPIO_Init(port, &GPIO_InitStruct)`）分段，拦截同函数内既有嵌套块覆写与第二次 `HAL_UART_Init(&huart3)` 覆写。
  - `P0-03`（`audit_project.py`）：`_validate_log_report_dict` 强制校验 `terminators`、`timed_out`、`is_excerpt` 为严格布尔类型（阻断字符串 `"false"` 误判为真）；三模式均要求非空 `input_snapshot_sha256` 与 `output_snapshot_sha256` 绑定；`repeat` 对 `--prior-log-report` 同步校验 `process_exit_code == 0`、非超时、非摘录且终结标志齐全。
  - `P0-04`（`audit_project.py`）：拒绝仅含段头而无十六进制地址的残缺 `.map` 存根；真实 ELF 调用 `arm-none-eabi-objcopy` 非零退出时报 `elf_objcopy_failed`（不再静默跳过）；缺少 `objcopy` 时记 `elf_bin_cross_check_unverified_no_objcopy`（不静默 `PASS`）；增补 `bin_contradicts_build_dir` 与 `map_contradicts_build_dir` 磁盘互校。
  - `P0-05` & `P1-05`（`resource_check.py` / `audit_project.py`）：`evaluate_pre_generation_gate` 强制要求 `ioc_report.issues` 为空列表、`data.mcu_identity.canonical_mcu` 非空，并逐条扫描 `findings`（即使 `conflict_count` 被篡改为 `0`，含 `severity="conflict"` 仍强制 `FAIL`）；`check_mcu_resources_from_ioc`、`_parse_simple_ioc` 及 `preflight` 扫描构建文件全面拦截 NUL 字节（`\x00`）。
  - `P1-02` / `P1-04` / `P1-06`（`check_env.py` / `cli.py` / `test_cubemx_balance_car_e2e.py`）：修复 `STM32CUBE_FW_DIR`/`STM32CUBE_REPOSITORY` 根目录含 `Drivers/` 时漏扫子包目录的问题；`schfirm` CLI 顶层捕获 `OSError`/`ValueError` 等并输出脱敏 JSON 信封（阻断 `inspect-v3` 等缺失路径堆栈泄露 UNC）；修正 E2E C02–C05 未经重新生成的基准 `ref_b` 保持 `6.15.0` 指纹并在证据 JSON 中显式记录 `c09_cubemx_app_version="STM32CubeMX.6.18.0-RC3"`。
- **终验快照 SHA-256 与双包摘要**：
  - `skills/schfirm/scripts/check_env.py`: `6e378eff02523c9e4552ad200308a5cbdcbeec19a571b87583c2108e6120cb4d`
  - `skills/schfirm/scripts/check_ioc.py`: `4201553cf6f0ea670a437f4d095543b91c1f4313977b44d35a81c2f0895aa787`
  - `skills/schfirm/scripts/audit_project.py`: `f6ad465278f31934b6f4654e580abf318d4914dbfeb1f0fcfd898feee48e9186`
  - `src/schfirm/resource_check.py`: `521b7e02a19b4bf2129d0c5a7ed671a7b730253b9923cb65d9b5182f15064652`
  - `src/schfirm/cli.py`: `dd8f9dc5b3553f54e91f38baf9a99330599f60c96d5420ad10c3c63fe5f0a1b0`
  - `tests/integration/_cubemx_e2e_helpers.py`: `a0969c7f8eb005e9e0d6858de1380f998d71bc12c50c4ae45bbb64fb452b3f6f`
  - `tests/integration/test_cubemx_balance_car_e2e.py`: `00defa0e312a16e380396dc2cb042074794c84af200f7f8be14a6cfcf0d09b84`
  - `evals/contest/fixtures/inputs.json`: `f65aeb34122efe4bb597d5d65fca2b85f380a71e5e041ae15068d15e5220c4db`
  - `schfirm-core-0.1.0.zip`: `4d2d6fae60a093cd817ddcbfa3f9ad5ef46c543b499ca465090a0d689c0481c1`
  - `schfirm-skill-0.1.0.zip`: `156002bf2bce50ff293c23bd8d968b390be89cc049a7f1ad3f0a6c1574b0a21c`
- **终验实测结果**：
  - 25 项自主对抗探针（含全部 6 项真实编译平衡车产物攻击 + 17 项新增边界）：**`0 bypasses`（25/25 拦截准确，基线正例 `PASS`）**。
  - Ruff：`All checks passed!`；`git diff --check` 退出码 `0`；`skills/schfirm/` 无 `__pycache__` / `.pyc`；`inputs.json` 校验 0 失配。
  - 干净临时副本（无 `pid/`、`dist/`）：`@public` **`68 passed, 2 skipped`**；R1 专项 **`27 passed, 194 deselected, 0 skipped`**。
  - `@phase1` 严格组：**`113 passed`**；全量 `--require-full` 回归：**`214 passed, 7 deselected`**。
  - 真实平衡车工程隔离 E2E 复验（`--require-full --run-cubemx-e2e`）：**`7 passed in 331.75s (0:05:31)`**（`c09_cubemx_app_version="STM32CubeMX.6.18.0-RC3"`，原归档 `PID_Project_Balance_Car.zip` 大小 `8,944,119` / mtime `1763386926000000000` / SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48` 与源 DB/FW 缓存 100% 不变；实板验证仍为 `NOT_RUN`，`CodeEngine:255` 维持 `CONDITIONAL_PASS`）。

---

## R1.4 定向修复与补验（P0-02 / P0-03：D1–D5 误放行闭环）

- **基线与范围**：
  - 实施基线：`fc3c100402a00cc84398c8eb5ed67ad51ff261e8`，修复前 `skills/schfirm/scripts/audit_project.py` SHA-256 为 `f6ad465278f31934b6f4654e580abf318d4914dbfeb1f0fcfd898feee48e9186`。
  - 依据 `docs/superpowers/plans/2026-12-26-schfirm-cubemx-p0-02-p0-03-targeted-remediation-and-retest-plan.md`，仅关闭 R1-P0-02 / R1-P0-03 下的 D1–D5 五项独立合成反例误放行，不扩展构建审计、芯片规则、外设改写、硬件测试或多模型评测；保持 `python -I -B -S` 纯标准库、只读、默认脱敏、16 项 Skill 核心与 3 个独立脚本、`review_sha256` 及无关冻结哈希不变。

### D1–D5 修复前后判定对照与证据映射

| 编号 | 实际测试节点 | 修复前（`f6ad4652...`） | 修复后单缺陷反例（离线合成） | 相对文件或键名 / 合法对照 | 真实工程 C01/C10 副本回放（**`fault_injection`**） |
| --- | --- | --- | --- | --- | --- |
| D1 | `tests/integration/test_audit_project.py::test_r14_d1_input_ioc_digest` | `rc=0` / `PASS`（误放行） | `rc=1` / `FAIL`：`input_ioc_digest_mismatch:x.ioc`（另覆盖 BOM/CRLF 合法正例、缺 `--pre-gen-dir` 与多 IOC 歧义 `BLOCKED`、越界 `--ioc` `FAIL`） | `x.ioc` / `PID_Project_Balance_Car.ioc`；三模式正例 `rc=0 PASS` | `rc=1` / `FAIL`：`input_ioc_digest_mismatch:PID_Project_Balance_Car.ioc`（`fault_injection`） |
| D2 | `tests/integration/test_audit_project.py::test_r14_d2_run_identity`（40 参数化子项） | `rc=0` / `PASS`（误放行） | `rc=2` / `BLOCKED`：`missing_run_id`、`invalid_run_mode`（4 角色 × 10 畸形变体）；模式矛盾 `rc=1` / `FAIL`：`log_mode_mismatch:control!=change` | `provenance.run_id`、`provenance.mode`（主报告及 `prior`）；正例 `rc=0 PASS` | `rc=2` / `BLOCKED`：`missing_run_id`、`invalid_run_mode:missing`（`fault_injection`） |
| D3 | `tests/integration/test_audit_project.py::test_r14_d3_required_generated_paths` | `rc=0` / `PASS`（误放行） | `rc=1` / `FAIL`：`required_generated_file_missing:Core/Src/usart.c`（另拦工程外同尾路径、异模块同名、重复 `dma.c`；双目标与中文空格正例 `PASS`） | `Core/Src/usart.c`（`generated_target_coverage.missing_in_log`）；保护片段 `main.h`/`dma.c` 不误入 `T` | `rc=1` / `FAIL`：`required_generated_file_missing:Core/Src/usart.c`（`fault_injection`） |
| D4 | `tests/integration/test_audit_project.py::test_r14_d4_ioc_source_agreement` | `rc=0` / `PASS`（误放行） | `rc=1` / `FAIL`：`output_ioc_value_mismatch:USART3.BaudRate:expected=57600:actual=38400`（无 `log_output_snapshot_mismatch`）；反向输入错 `input_ioc_value_mismatch`、重复键 `duplicate_ioc_keys_in_output`、缺预期 `BLOCKED`；合法 I2C 非字面映射与显式 `pre/post/reason` 规范化 `PASS` | `USART3.BaudRate`、`I2C1.I2C_Mode`、`TIM3.Prescaler`、`PC13-TAMPER-RTC.GPIOParameters` | `rc=1` / `FAIL`：`output_ioc_value_mismatch:USART3.BaudRate:expected=57600:actual=38400`（`fault_injection`，已同步重算变体输出树摘要） |
| D5 | `tests/integration/test_audit_project.py::test_r14_d5_repeat_prior_required` | `rc=0` / `PASS`（误放行） | `rc=2` / `BLOCKED`：`missing_prior_log_report`；恢复有效前次报告 `rc=0` / `PASS`；A 组前次错配 `rc=1` / `FAIL`：`prior_log_output_snapshot_mismatch`；自比/复用 `run_id`/复制日志受阻；前次 `CONDITIONAL_PASS` 联合封顶 `CONDITIONAL_PASS` | `--prior-log-report`（`repeat` 模式强制）；CLI 三模式脱敏与目录不变性见 `test_r14_cli_three_modes_and_redaction_chain` | `rc=2` / `BLOCKED`：`missing_prior_log_report`（`fault_injection`） |

### R1.4 文件与双包 SHA-256

- `skills/schfirm/scripts/audit_project.py`: `424caf7ff715d49815a663313d3e3b0736d3e6bf389431131e3ddb04e2250b48`
- `skills/schfirm/references/ioc-editing.md`: `c62006bff46313fba123b519d1b9c8e1526c89f49167efa79b31e8c4d777d8df`
- `evals/contest/fixtures/inputs.json`: `fdab84851ef4a24b923d305342bee247c058b5567dc8c0d8d6d36429c541b7f1`（仅同步上述 2 项 Skill 文件哈希，16 项核心与 3 个独立脚本不变，`review_sha256` 未改动）
- `tests/integration/test_audit_project.py`: `3800120bbd4fb5a37009b316579ff04891c568383b22c392984c53adc6aae254`
- `tests/integration/test_cubemx_validation_offline.py`: `fc592c042733fdf118b7512a3cfc387e1b904ad73ab3d3bf4ad0ee942df1ce97`
- `tests/integration/test_cubemx_balance_car_e2e.py`: `3c78dfb5908203ea00ea914a92c5dfaa31338cda1c2545a661d7bba853f614c8`
- `dist/schfirm-skill-0.1.0.zip`: `b5a37bf0245b69085f5f665d6d58b2217ea9827c97af2e3dfd78c9e8decbe4cb`（18 条目，0 个 `__pycache__` / `.pyc`）
- `dist/schfirm-core-0.1.0.zip`: `eb7eb16c52edac4405664d1d2d6e1b8658e92796dae170d4bc2189b619254c45`

### R1.4 分组回归统计（各组独立报告，不跨组相加）

1. **干净临时副本（无 `pid/`、`dist/`、`vendor_sdk/`）离线必跑（§5.2）**：
   - `uv run --frozen pytest -ra -p no:cacheprovider -k "test_r14_"`：`rc=0`，**`45 passed, 223 deselected`**（全部 5 项 `test_r14_` 及 40 参数化子项 + CLI 端到端链零漏跑）
   - `uv run --frozen pytest -ra -p no:cacheprovider -k "test_r1_ or test_r14_"`：`rc=0`，**`72 passed, 196 deselected`**
   - `uv run --frozen pytest -ra -p no:cacheprovider tests/integration/test_audit_project.py tests/integration/test_cubemx_validation_offline.py tests/integration/test_check_ioc.py`：`rc=0`，**`98 passed, 2 skipped`**（2 项跳过均为缺本地历史日志/IOC 可选夹具）
   - `uv run --frozen pytest -ra -p no:cacheprovider tests/integration/test_contest_public_cases.py::test_frozen_public_inputs tests/integration/test_m1_readonly_packaging.py::test_core_bundle_outside_checkout`：`rc=0`，**`2 passed`**
   - `uv run --frozen ruff check --no-cache src tests skills/schfirm/scripts`：`rc=0`，**`All checks passed!`**
   - `uv run --frozen pytest -ra -p no:cacheprovider`：`rc=0`，**`254 passed, 7 skipped, 7 deselected`**（7 项跳过均为私有固件/历史归档可选项）
2. **仓库外中文含空格目录独立 Skill 包复验（§5.2）**：
   - 从重建的 `dist/schfirm-skill-0.1.0.zip` 解压到仓库外中文含空格临时目录，纯 `python -I -B -S <extracted>/schfirm/scripts/audit_project.py` 运行（未引用仓库脚本）。
   - 三模式正例（`control` / `change` / `repeat`）均 `rc=0 PASS`；D1–D5 主反例及畸形 JSON（`null` / 截断）全部命中预期退出码与原因码；所有输出零盘符/UNC/本机路径泄漏；6 个被审工程目录前后树哈希 100% 不变；临时目录已清理。
3. **本机全依赖严格回归（§5.2）**：
   - `uv run --frozen pytest -ra -p no:cacheprovider --require-full`：`rc=0`，**`261 passed, 7 deselected`**；`git diff --check` 退出码 `0`；`skills/schfirm/` 下无 `__pycache__`。
4. **真实平衡车工程隔离 E2E 复验（§5.3，`--require-full --run-cubemx-e2e`）**：
   - 7 场真实隔离运行全部通过：**`7 passed in 332.11s (0:05:32)`**（`rc=0`）。
   - 真实生成/编译实测摘要（均来自本轮当前修复版本真实执行）：
     - `control`（组 A）与 `C01`（`USART3.BaudRate`: `9600 → 57600`）：`c09_cubemx_app_version="STM32CubeMX.6.18.0-RC3"`，`MxCube.Version=6.15.0` / `MxDb.Version=DB.6.0.150` / `STM32Cube FW_F1 V1.8.6` 完整保留；160 个 USER CODE 区块保留；35/35 源文件重新编译，13 条既有警告 / 新增 0 条；BIN 差 2 字节（`0x22aa`/`0x22ab`，`b77517d2...` 与历史对照逐字节一致）。
     - `C10` 重复生成：两次独立运行（`c01-B` + `c10-repeat`），持久文件变化 `0`，`hash_comparable=True`，`identical=True`，BIN `b77517d2...` 逐字节一致。
     - `C02`（PC13 LED 输出）：D4 实测暴露出 CubeMX 6.18.0 回写时将 `PC13-TAMPER-RTC.GPIOParameters` 从 `PinState,GPIO_Speed,GPIO_PuPd,GPIO_Label` 规范化为 `GPIO_Speed,PinState,GPIO_PuPd,GPIO_Label`（4 个相同参数重排）；在生成前 `expect_c02.json` 中显式声明 `pre`/`post`/`reason` 后重新全量跑通（`bin_diff_bytes=2`，`7d6884c6...`，`active_linked` + 反汇编变更）。
     - `C03`（TIM3 `Prescaler` `2-1 → 0`，BIN 差 1 字节 `d9349909...`）、`C04`（I2C1 `I2C_Fast → I2C_Standard` 非字面映射到 `ClockSpeed = 100000`，BIN 差 3 字节 `4adb49cb...`）、`C05`（USART3_RX DMA `LOW → MEDIUM`，BIN 差 134 字节 `95069abc...`）、`C11`（中文含空格目录直接生成编译与英文目录 BIN 逐字节一致）、`C12`（既有/新增编译错误与静态 Makefile 漏编归因）全部通过。
   - **基于本轮真实 C01/C10 产物的离线副本故障注入回放（`fault_injection`，不计为额外真实生成）**：分别在独立副本上注入 D1–D5，5/5 精确命中预期退出码与原因码（见上表右列）。
   - **原件与源缓存完整性**：执行前后复核 `PID_Project_Balance_Car.zip` 大小 `8,944,119` B、mtime `1763386926000000000` ns、SHA-256 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`，`STM32Cube_FW_F1_V1.8.6`（10,776 文件 / `309,064,659` B）与 `~/.stm32cubemx/databases`（28,532 文件 / `1,864,437,767` B）100% 不变；本轮隔离临时目录已清理。
   - **剩余条件与未执行项**：CubeMX 日志中仍存在 10 条未解释 `[ERROR] CodeEngine:255`，真实生成与联合验收结论继续受限于 `CONDITIONAL_PASS`；平衡车实板烧录与通电联调保持 `NOT_RUN`；本轮未执行固件迁移、包下载、烧录或 GitHub 推送。

<a id="r15"></a>

## R1.5 定向修复和独立补验

2026-12-26，Codex 在 `fc3c100` 的本地 R1.4 工作区继续实施。修复前 `audit_project.py` 的 SHA-256 为 `424caf7ff715d49815a663313d3e3b0736d3e6bf389431131e3ddb04e2250b48`。本节记录当前文件版本，保留 R1.4 原始结果。逐项测试入口见[定向计划第 7 节](../../docs/superpowers/plans/2026-12-26-schfirm-cubemx-p0-02-p0-03-targeted-remediation-and-retest-plan.md#7-r15-独立复核与补验)。

### 六处误放行的复验

旧版首批新增用例出现 28 项断言失败，合法多 IOC 对照通过。后续单测还复现了只声明 IOC 而未声明源码目标的误放行。修复后在仓库外含中文和空格的路径解压独立 Skill 包，使用 `python -I -B -S` 直接运行包内脚本。下表采用本轮真实 C01、C10 的副本做离线故障注入，均为 `fault_injection`，不计入真实生成次数。

| 变体 | 修复前 | 修复后 | 证据 |
| --- | --- | --- | --- |
| 将日志的目标路径指向对照组，省略工程根或指定不存在的目录 | 放行 | 2 / BLOCKED | `generated_path_ownership_unverified`。提供真实 B 目录后确认缺少 `Core/Src/usart.c`，返回 1 / FAIL |
| 加入未声明的 `TIM3.Prescaler=123`，删除或清空允许键清单 | 放行 | 2 / BLOCKED | `invalid_or_missing_ioc_scope`。恢复串口允许清单后仍拒绝，定位到额外的定时器键 |
| 目标 IOC 回写 38400，指定另一份 57600 的 IOC | 放行 | 1 / FAIL | 同时报告 `conflicting_ioc_selection` 与 `output_ioc_value_mismatch`。单独改动第二份 IOC 也得到 `unauthorized_ioc_change:y.ioc` |
| 删除有效波特率赋值，断言留空或只核对 DMA | 放行 | 2 / BLOCKED | `missing_target_assertion:Core/Src/usart.c`。恢复完整断言后得到 `expected_active_code_missing` |
| 复用同一份日志，改运行标识并将摘要转成大写 | 放行 | 2 / BLOCKED | `repeat_reused_prior_log_content`。非法短摘要单独触发 `invalid_log_sha256` |
| 前次报告列出未落盘文件或上跳路径 | 放行 | 1 / FAIL 或 2 / BLOCKED | 缺文件触发 `prior_generated_file_missing_on_disk:Core/Src/absent.c`，上跳路径触发 `prior_invalid_generated_path_in_log:path_traversal_forbidden` |

主报告和前次报告的中断用例均覆盖进程退出码 0、1。因超时或弹窗中断而缺少生成记录和结束标志时保留 `BLOCKED`。工程本身出现明确损坏时仍以 `FAIL` 为先。静态日志解析仍可独立使用。旧报告若缺少解析时实测的 `project_snapshot_sha256`，严格验收要求带同轮输出目录重新解析原始日志。快照和日志的一致性检查无法单独证明材料来源。

### 复测分组

各组相互重叠，分开统计。所有测试都在工作区之外的临时副本执行。定向回归使用 `uv run --frozen pytest -ra -p no:cacheprovider`，按下表选择运行范围。

| 选择范围 | 结果 |
| --- | --- |
| `-k "test_r15_"` | 39 通过，268 未选中 |
| `-k "test_r14_"` | 45 通过，262 未选中 |
| `-k "test_r1_ or test_r14_"` | 72 通过，235 未选中 |
| `test_audit_project.py`、`test_cubemx_validation_offline.py`、`test_check_ioc.py` | 136 通过，2 项缺少本地历史构建日志及 IOC 跳过 |
| 冻结输入与仓库外安装 | 2 通过 |
| 默认组，带已有 Dock V2 ELF，无私有固件、历史归档与迁移 SDK | 293 通过，7 项缺少本地材料跳过，7 项真实工程测试未选中 |
| 全依赖 `--require-full` | 300 通过，7 项真实工程测试未选中 |
| 单独启用 `--require-full --run-cubemx-e2e` 的真实平衡车测试 | 7 通过，耗时 442.90 秒 |
| Ruff 检查 `src`、`tests`、`skills/schfirm/scripts`、`tools/build_core.py` 与 `git diff --check` | 通过 |

### 工程与产物

- 本轮使用 STM32CubeMX `6.18.0-RC3` 和 Arm GCC，在隔离副本中保留工程 `MxCube.Version=6.15.0`、`DB.6.0.150`、`STM32Cube FW_F1 V1.8.6`。原始生成组的 Makefile 仍有既有链接脚本路径问题，测试按预期捕获失败，在构建副本修正路径后完成干净构建。
- C01 至 C05 均编译 35 个源文件、保留 160 个用户代码区，原有 13 条警告，新增 0 条。串口、GPIO、TIM3、I²C 和 DMA 的 BIN 差异依次为 2、2、1、3、134 字节。C01 的 USART3 从 9600 改为 57600，变化位于 `0x22aa` 和 `0x22ab`。
- C10 的两次独立运行在持久文件上没有差异，BIN 可比且逐字节一致。C11 中文含空格目录直接生成并编译，与英文目录 BIN 一致，SHA-256 为 `b77517d2918183cc298b439659e884f4f66d7391383a14dfa29e4dfb9f1de18e`。C12 正确区分已有错误、新引入的错误和静态 Makefile 漏编。
- 7 个测试节点共留下 9 份生成日志供当轮检查。每份均有 10 条未解释的 `CodeEngine:255`、21 条可选消息错误和 6 条其他错误行，统一保留 `CONDITIONAL_PASS`。实板烧录与联调为 `NOT_RUN`。
- 平衡车原归档前后均为 8,944,119 字节，mtime 为 `1763386926000000000` ns，SHA-256 为 `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48`。数据库目录 28,532 个文件、固件库 10,776 个文件的相对路径、大小和修改时间清单前后一致。临时副本已清理，未迁移或下载固件。

独立 Skill 安装包中三模式合成正例均为 `0 / PASS`。D1 至 D5 的五个原始反例依次得到 `1 / FAIL`、`2 / BLOCKED`、`1 / FAIL`、`1 / FAIL`、`2 / BLOCKED`。截断 JSON 与 `null` 均被阻断。三模式测试同时核对路径脱敏和输入不变性。真实 C01/C10 产物的原五项故障注入得到相同退出码与原因。D4 的副本同步刷新输出快照和解析时目录快照，排除旧快照失配造成的干扰。

仅归档的 `inputs.json` 统一 LF 换行。LF 和 CRLF 索引的构建结果逐字节一致，保留源索引。两个独立副本重建的核心包和 Skill 包各自一致，分别为 37 和 18 个条目。包内校验和通过，无 Python 缓存，16 项核心文件中含 3 个独立脚本，`review_sha256` 未变化。

| 交付项 | SHA-256 |
| --- | --- |
| `skills/schfirm/scripts/audit_project.py` | `5f267f64e8cfdac949fcf89f820220e77b676c30df9d5dbe3119f8e762a1a621` |
| `tests/integration/test_audit_project.py` | `8c3a4afcd3fe97941e655e406fc93f707a6bb98866c703e016f569ca9e1ae505` |
| `tests/integration/test_cubemx_balance_car_e2e.py` | `ef20a7107036f888b0ecfe7adae10cdeca1bf9cf2abb2741281dcae183ff5fbd` |
| `tests/integration/test_m1_readonly_packaging.py` | `a6371d85fbe7fbacafd295ca7aa5416247fc67c2a79ecd03f6b1c1470efe0487` |
| `tools/build_core.py` | `ce85c70f65f0d66eb0805b2a88e1e03475781f49ee3297174a8bb82499c57331` |
| `skills/schfirm/references/ioc-editing.md` | `1d4a9b95a542303b843563af1e5b8a457b55d0ebcfdbf9cbc412acf93013c11b` |
| `evals/contest/fixtures/inputs.json` | `bf9fe35fdbc97c58b49f0b25de4902985307a97b8966851d2c52102d631c3386` |
| `dist/schfirm-core-0.1.0.zip` | `d0a74acedfff513bcbbed69a12789e2d4e7892a19038446d6bc36195c6d4a818` |
| `dist/schfirm-skill-0.1.0.zip` | `135ab2fff53bd88bd1e04fbbe7fe9d2db30d35de701b98c05d9778f9309117bd` |

## P2-T4 · AI 主导的 IOC 生成与构建复验

- 从已冻结的 R1.5 工作区实施。拆分匹配资源缺失与迁移弹窗风险。工程比较对照真实输入的 CubeMX/DB/FW，拒绝版本漂移。生成时段数据库证据与 IOC 矛盾时停止核验。补齐版控、构建清单、链接路径与无工具指引。
- 全量离线 `--require-full` 共 310 通过。版本漂移、丢头文件、双组同步迁移、日志冲突、交互等待与启动数据库切换反例均符合预期。真实工程回归 7 项通过。Ruff 和打包验证通过。
- 两场独立 Codex 会话的原样对照、串口修改与 PWM 修改共生成 4 次，全部首次完成并保留原版本。生成日志存在未解释错误，判为 `CONDITIONAL_PASS`。两份改动均保留 160 个用户代码区，直接编译链接各 35 个目标，原有警告 13 条，新增 0 条。BIN 分别变化 2 和 1 字节。实板 `NOT_RUN`。
- Dock V2 在两个路径分别从零编译 11 个目标，BIN 逐字节一致。11 条命令中的一个重复和一个漏编可识别。原工程和 R1.5 快照完整性通过校验。原始固件工程与私有日志留在本地验收包中。

| 部署包 | SHA-256 |
| --- | --- |
| `schfirm-skill-0.1.0.zip` | `02cd4d4d78d410dcd5cc641b8018b83637cf9b2abb1a83fb4a55107c28946348` |
| `schfirm-core-0.1.0.zip` | `ea872d109638814292c5aadd1be042254241475d97469051a5c497a57e519d73` |

## P3-T5 与 P3-T6 补验

### 已有证据与本轮补齐

先复核 P2-T4 留存的 310 项离线回归、7 项真实工程和 9 份生成日志。C01–C12 的基本流程已有测试。本轮保留原有用例，补上真实门禁、结果归因和产物断言。C11 首轮发现审计按 Windows 默认编码解读 GNU 工具的 UTF-8 输出。修正为显式读取 UTF-8 后，同一份 ELF、MAP 和 BIN 复审通过。已重新打包，上一轮的部署包与验收证据完整保留。

| 离线用例 | 本轮验收 |
| --- | --- |
| C06 | 六类单缺陷均通过生产用的生成前门禁判断。冲突和未核验型号不触发替身生成器。合法波特率、合法整组重映射及不同号 EXTI 对照放行。 |
| C07–C08 | 空 PATH 下执行 IOC 副本结构检查、键级差异及预检。模拟仅有编译链、仅有 CubeMX、未探活候选、假候选启动失败和缺匹配资源。探活就绪仍不等于已生成或已编译。 |
| C09 | 补齐致命日志伴退出码 0 和结束标记的反例，仍判 FAIL。迁移对话超时判 BLOCKED。保留旧 DB/FW、三模式及条件通过传递的原有回归。 |
| C11 | 中文含空格目录中的 UTF-8 BOM、CRLF IOC 和二进制文件按原字节核对 SHA-256，脱敏输出验证通过。 |
| C12 | 单独验证编译器退出 0 但新增一条警告时的拒绝。原有漏编、重复、漏链、被丢弃符号和哈希不可比用例在公开回归中保留。 |

无厂商工具的公开副本包含 246 个跟踪文件，隔离 PATH，关闭 pytest 插件自动发现，且无私有工程归档和 SDK。最终专项 **16 通过、0 跳过**，其中离线 11 项、依赖模式 5 项。公开全套 **300 通过、12 跳过、7 未选**。12 项是缺少本地历史材料、插件、宿主 C 编译器或可选产物的既有跳过，7 项真实工程由显式开关单独运行。S1/S2 历史回归 **8 通过**，Ruff 与差异检查通过。

C08 另按无 Python 的流程对公开配置片段作文本核对。只改副本的一项 USART1 波特率，确认引脚、SWD、参数登记和用户代码保留设置一致。输入是草稿片段，因此静态层为有条件通过，生成、编译、产物和实板均为 NOT_RUN。这一演练没有调用 Python，当前宿主的安装状态未作变更。

### 真实工程结果

同一运行先生成并审计只读对照 A。各修改用例仍独立解压 ref 与 B，锁定生成前快照。使用已验的 A 识别公共元数据变化，构建和路径修复另用独立副本。真实工程首轮 6 项通过，C11 在产物审核阶段失败。修复后 C11 独立复跑通过（120.17 秒），用最终审计器复核首轮其余产物，**7 项均有通过证据**。首轮 9 次、C11 补验 3 次，共 12 次 CubeMX 调用。原工具、数据库和固件版本组合沿用前序验证，实测工具为 6.18.0-RC3。12 次生成均使用 DB.6.0.150，保留项目 6.15.0 和 FW_F1 V1.8.6。每份日志有 10 条 CodeEngine、21 条可选导入错误和 6 条离线相关错误，原因未尽确认，生成保留有条件通过。

| 用例 | 实测新增证据 |
| --- | --- |
| A 与 C01 | 原样生成仅含已验的元数据变化，干净构建 BIN 与原始源码一致。使用旧机绝对链接路径时真实链接失败，在构建副本改相对路径后通过。USART3 的 57600 经活跃初始化及 HAL 调用核验，BIN 变化 2 字节。与 P2-T4 的 C01 构建输入、工具链指纹和 BIN 一致。 |
| C02 | 仅 GPIO 源码和 IOC 与 A 不同，main.h 原字节不变。实际机器指令对 LED 引脚的写入参数从 0 改成 1，生成速度字段符合预期。 |
| C03 | PSC 写入值 1 → 0，两组 ARR 写入值均为 3599。按 72 MHz 计算，10 kHz → 20 kHz。Motor.c 原字节不变。 |
| C04 | IOC 保留 I2C_Mode 参数登记，活跃 I2C1 初始化目标从 400000 改为 100000。PB8/PB9 重映射保持。相同总线位数的传输时间约为原来 4 倍，未实测刷新周期。 |
| C05 | USART3 RX DMA 优先级字段写入值从 0 改为 4096。TX 配置及 dma.c、stm32f1xx_it.c 原字节不变，按实测记录 DMA 导入诊断。 |
| C09 | 保留生成输入、输出及日志摘要，区分启动加载的捆绑数据库和实际生成所用旧 DB。 |
| C10 | 两轮独立日志，第二次生成持久文件差异为 0。160/160 用户区和 26/26 个非空用户区保留，两份可比 BIN 相同。 |
| C11 | 英文与中文含空格目录各直接生成、独立核验并干净构建，生成前后对应快照及 BIN 一致。所选真实生成失败时，测试保留失败并停止该用例构建。 |
| C12 | 原始 13 条警告准确归为既有。既有语法错和新增语法错分别归因。仅新增警告的真实构建退出 0，审计仍判 FAIL。静态构建漏纳入新源文件时，预检直接拦截。 |

A、C01–C05、C10–C11 均核对 35 个唯一编译映射与 35 个实际链接对象，原有警告 13，新增 0。C12 的语法错和失步用例没有可验收产物。警告负例生成了文件，审计拒绝交付。实板栏为 NOT_RUN。

本轮平衡车原包的大小、修改时间及 SHA-256 与入场记录逐项一致。源 DB 和 FW 缓存清单、第 1 阶段冻结包及 P2-T4 已归档材料保持完整。`dist/p3-t5-t6/validation.json` 保存脱敏逐项证据，原始日志仅保存在本地归档。Gemini 调用数为 0。

| 本地 P3 部署包 | SHA-256 |
| --- | --- |
| `schfirm-skill-0.1.0.zip` | `035d97f370bb32d4dd7bfad6e5dc37dd7b169c51dffe0301fffdda894689fd75` |
| `schfirm-core-0.1.0.zip` | `6169a2c1657d89888f8a7e879043abc41b61e97f05f6c33c930e6c50782f6db9` |
