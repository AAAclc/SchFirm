# SchFirm STM32CubeMX 闭环验证结果汇总（脱敏版）

本文件记录 SchFirm V01–V06 及 C01–C12 的离线回归与本机授权工程隔离实测结果。所有本机实测均在临时隔离副本目录中完成，未修改原始归档，未包含未剥离 `.elf`/`.map` 与私有业务源码，未包含任何本机绝对路径，未执行任何硬件连接、烧录或驱动操作。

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
