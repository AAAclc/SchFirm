# PinShift（芯迁）项目完整实施计划

- **关联规格书**：[2026-12-07-pinshift-design.md](../specs/2026-12-07-pinshift-design.md)
- **赛事周期**：2026-12-07 — 2027-02-12（共约 9.5 周，`#嘉立创EDA AI生态热身赛` AI Agent 赛道）
- **本机已探测环境基线**：
  - 操作系统：Windows（PowerShell 5.1）
  - 嘉立创EDA 专业版：`D:/嘉立创EDA/lceda-pro/lceda-pro.exe`（精确版本 `4.1.117.3627a1cf`，内置 `open` / `session close --destroy` / `invoke` / `doc` / `format validate` / `--mcp`）
  - Python 环境：`Python 3.13.12`
  - 待补工具链：`riscv-none-elf-gcc`（用于沁恒 `CH32V307RCT6` 最小 SPL 工程编译验证，本机目前仅有 `arm-none-eabi-gcc 13.3.1`）

---

## 1. 总体里程碑与赛程时间表（M0 ~ M6）

采用**「高风险前置验证 → 数据与几何底座 → 求解与回写闭环 → 案例精修与多厂商评测」**的推进节奏，留足最后 10 天做多模型厂商实测与视频打磨：

| 里程碑 | 建议周期 | 核心目标 | 准出判据（Exit Gate） |
| :--- | :--- | :--- | :--- |
| **M0：立项申报与编辑器换芯摸底（Spike）** | 第 1 周（12.07 – 12.13） | 提交官网立项审核；摸清 `lceda-pro 4.1.117` 换芯、`importChanges`、保存落盘与 `--destroy` 关窗重开回读全链路 | 旧板 `C8734` 焊盘 `42/43` 上的 `I²C` 网络经换芯同步与重开回读后，真实出现在新板 `C2988083` 的 `58/59` 或 `61/62` 焊盘上 |
| **M1：芯片规则库 `chip_kb` 与固件编译靶场** | 第 2 周（12.14 – 12.20） | 完成 `C8734` 与 `C2988083` 完整规则录入与双源核对；搭建最小 WCH SPL 编译工程；实现未核实规则门禁 | `STM32` `PB6+PB9` 非法混搭单测拦截通过；`CH32` 默认不触碰 `SW_CFG`；首版支持外设模式生成的 `pinmap.h` 全部编译零警告通过 |
| **M2：V3 工程解析与 `inspect` 双前置门禁** | 第 3~4 周（12.21 – 01.03） | 实现 `.eprj3` 目录 V3 日志归并解析；落地受影响网络全网无铜检查与 `C2988083`（约 `12×12 mm`）物理落位干涉预检 | 远端局部走线样板与紧凑碰撞样板均被 `inspect` 精准拦截并报出图元/器件 ID |
| **M3：证据分级消歧与欧氏 MST 求解器 `plan`** | 第 5~6 周（01.04 – 01.17） | 实现网络角色证据链与歧义拦截；实现 PinShift 欧氏 MST 飞线几何计算、精确穷举/`2-opt` 求解及 `layout_blind_baseline` 同板对照 | 相同输入多次运行评分 100% 一致；双上拉未决歧义样板与锁定引脚无解样板在 `plan` 阶段准确阻断 |
| **M4：单写者回写、重开对账与报告导出** | 第 7 周（01.18 – 01.25） | 跑通 `apply`（完整目录副本换芯 + `format validate` + `importChanges` + 落位保存关窗）与 `verify`（新会话重开逐焊盘对账 + HTML 报告） | 独立手册真值表、电源地完整性、共用上拉电阻连通性及意外 DRC 零违规四项核验全绿 |
| **M5：三大基准案例冻结与 `SKILL.md` 封装** | 第 8 周（01.26 – 02.02） | 制作并冻结案例 1/2/3 标准样板工程；编写跨平台 `SKILL.md` 与一键评测脚本 | 案例 2 仅移动连接器即可稳定触发外设重映射组与同侧焊盘顺序翻转，飞线交叉数优劣互换 |
| **M6：多厂商模型实测矩阵、视频与终稿交付** | 第 9~9.5 周（02.03 – 02.12） | 在 ≥3 家独立模型厂商上实测同一版本三案例并生成 `COMPATIBILITY.md`；录制演示视频；完成开源仓库合规自检与提交 | 满足连续真实 Commit、中文 README、目标验收表、3 个可运行案例、标签 `#嘉立创EDA AI生态热身赛` 全部硬指标 |

---

## 2. 仓库目录与工程结构规划

```text
pinshift/
├── .gitattributes                      # 强制 * text=auto eol=lf，严防 Windows CRLF 破坏 V3 日志行尾 |\n
├── pyproject.toml                      # Python 3.11+ 包配置、CLI 入口 `pinshift`、pytest/ruff 配置
├── README.md                           # 中文项目文档、目标验收表、安装与复现指南（含赛事统一话题标签）
├── COMPATIBILITY.md                    # 多模型厂商实测兼容矩阵（分列预期结果与实际结果）
├── docs/
│   └── superpowers/
│       ├── specs/2026-12-07-pinshift-design.md
│       └── plans/2026-12-07-pinshift-implementation-plan.md
├── skills/
│   └── pinshift/
│       └── SKILL.md                    # 面向 Claude Code / Codex / Antigravity 等宿主的标准化 Skill
├── data/
│   └── chip_kb/
│       ├── schema.json                 # 芯片规则 JSON Schema
│       ├── STM32F103C8T6_C8734.json    # 源芯片已核验规则（含手册版本/页码/表号与 SWJ_CFG 源端规则）
│       └── CH32V307RCT6_C2988083.json  # 目标芯片已核验规则（三元复用模型、SDI 保护、64 焊盘偏移）
├── src/
│   └── pinshift/
│       ├── cli.py                      # `inspect` / `plan` / `apply` / `verify` 四阶段 CLI 入口
│       ├── kb/
│       │   ├── models.py               # 规则库数据结构与 `verified` 门禁校验
│       │   ├── loader.py               # 规则加载与立创真实符号/封装焊盘一致性核对
│       │   └── pdf_candidate.py        # Datasheet PDF 候选提取器（仅产出 `candidate_unverified`）
│       ├── parser/
│       │   ├── v3_log.py               # V3 日志文档归并解析器（按 ticket 与字典序更大 client 判优）
│       │   └── project_graph.py        # 统一提取原理图网表、无源器件连接与 PCB 焊盘/板框/禁布区/铜图元
│       ├── preflight/
│       │   ├── copper_check.py         # 受影响信号网全网无铜扫描（LINE/ARC/POLY/VIA/FILL/POUR/POURED）
│       │   └── placement_check.py      # C2988083 封装焊盘与外廓对邻近器件/BOARD/REGION 干涉预检
│       ├── agent/
│       │   ├── evidence.py             # 网络角色证据分级模型与未消解歧义阻断器
│       │   └── llm_adapter.py          # 厂商中立的 LLM 调用适配层（记录精确 model id、命令与原始响应日志）
│       ├── solver/
│       │   ├── pad_transform.py        # 计入原点、逆时针旋转角与底面镜像的物理焊盘世界坐标变换
│       │   ├── ratline_mst.py          # 按电气网建树、稳定平局打破与异网真交叉/共线重叠精确计数器
│       │   ├── baseline.py             # 忽略布局坐标的字典序合法基线生成器 (`layout_blind_baseline`)
│       │   └── optimizer.py            # 整组原子复用精确穷举器 (`exact_enumeration`) 与保底 `2-opt` 搜索器
│       ├── bridge/
│       │   ├── lceda_cli.py            # Windows 管道安全的 `lceda-pro` 调用封装（强制 `--destroy` 会话清理）
│       │   ├── applier.py              # 完整目录副本单写者换芯、`format validate`、`importChanges` 与保存
│       │   └── verifier.py             # 新会话重开回读网表/焊盘网络/DRC 与独立手册真值对账引擎
│       └── exporter/
│           ├── pinmap_header.py        # `pinmap.h` 生成器（含 `AFIO_PCFR1`/`PCFR2` 与 WCH SPL 配置）
│           └── html_report.py          # 单页交互式 HTML 对账单与基线 vs PinShift 飞线 SVG 对比渲染器
├── fixtures/
│   ├── golden_truth/                   # 直接录入自 ST / WCH 官方手册的独立焊盘预期真值表
│   ├── cases/                          # 三大基准测试工程目录（case1_swap / case2_move_conn / case3_conflict）
│   └── firmware_wch_spl/               # 最小沁恒 CH32V30x SPL 编译验收靶场（Makefile/CMake + main_compile_test.c）
└── tests/
    ├── unit/                           # V3 日志归并、PB6+PB9 非法组合拦截、MST 平局打破、调试口保护单测
    └── integration/                    # 需要 `lceda-pro 4.1.117` 参与的保存重开端到端回归测试
```

---

## 3. 分阶段任务拆解与验收标准

### M0：立项申报与 `lceda-pro 4.1.117` 摸底实验（第 1 周）
本阶段先在本地发现并排除所有与嘉立创客户端强耦合的黑盒假设，**不写任何未验证的桥接抽象**。

1. **Task 0.1：工程底座防坑配置与官网立项提交**
   - 建立 `.gitattributes` 强制全仓文本（特别是 `.eprj3` / `.esch2` / `.epcb2`）使用 `LF` 换行符（V3 格式要求每行以 `|` + `LF` 结束，`CRLF` 会导致格式校验异常）。
   - 使用规格书第 5 节文案完成大赛官网立项审核提交，并同步建立公开 GitHub 仓库绑定远程分支。
2. **Task 0.2：`lceda-pro 4.1.117` 运行时接口实测探针**
   - 针对本机 `lceda-pro.exe` 在 Windows 下需通过标准管道捕获输出的特性，编写最小 Python `subprocess` 包装函数。
   - 实测 `lceda-pro config query`（确认 `APP_PROJECT_DIR` 文件访问白名单机制）、`mode query`（确认在线/半离线库拉取条件），并通过 `lceda-pro doc api` 精确导出 `4.1.117` 版本下原理图换器件、`PCB_Document.importChanges`、封装移动旋转、文档保存、`SCH_Drc.check` 与 `PCB_Drc.check` 的真实签名与返回值结构。
3. **Task 0.3：焊盘 `42/43 → 58/59` 最小样板换芯实验（Go/No-Go 核心决策点）**
   - 在嘉立创EDA 中手工创建一块极简测试工程（`C8734` 焊盘 `42/43` 接 `4.7k` 上拉电阻与 4Pin 排针，已布局待布线）。
   - 实测对比两种原理图写入策略：
     - **策略 A（文件级改写 + 原生校验）**：会话关闭状态下修改副本原理图日志 → 运行 `lceda-pro format validate` 校验通过 → `lceda-pro open` 打开副本执行 `PCB_Document.importChanges`；
     - **策略 B（单会话 API 改写）**：`lceda-pro open` 打开副本后全程通过 `invoke` 调用 `eda.*` 接口替换 `C8734 → C2988083` 并重连网络，紧接着执行 `PCB_Document.importChanges`。
   - **关键会话清理验证**：由于 `lceda-pro open` 对 `.eprj3` 目录保持双向自动同步，保存后必须使用 `lceda-pro session close <id> --destroy` 彻底销毁窗口进程，再用新会话重开副本读回物理焊盘网络，确认 `SCL/SDA` 准确落在 `C2988083` 的 `58/59`（或 `61/62`）而非 `42/43`。根据实验稳定性锁定最终原理图写入路径。

---

### M1：芯片规则库 `chip_kb` 与最小 WCH 编译靶场（第 2 周）

1. **Task 1.1：三元复用模型与门禁 Schema 实现**
   - 实现 `kb/models.py`：强制要求完整料号、封装、`C` 编号、符号脚↔物理焊盘坐标映射、`mode_id` / `enabled_signals` / `target_register_ops` 三元结构、页码表号溯源及 `verified` 门禁检查。
2. **Task 1.2：`C8734` 与 `C2988083` 全脚位核对入库**
   - 从 `lceda-pro` 导出 `C8734` 与 `C2988083` 真实库符号脚号与封装焊盘本地坐标，逐脚与 *ST DS5319 / RM0008* 及 *WCH CH32V303_305_307 Datasheet / RM* 交叉核对入库。
   - 编写单元测试：
     - 断言 `STM32F103C8T6` 无法选出 `SCL=PB6 + SDA=PB9`；
     - 断言 `CH32V307RCT6` 选用 `SPI1_RM1`（`PB3/PB4/PB5`）且软件片选时，既不占用 `PA15`，也不输出 `SW_CFG` 禁用 SDI 调试口的配置。
3. **Task 1.3：最小沁恒 `CH32V30x` SPL 编译验收工程**
   - 引入 `xpack-riscv-none-elf-gcc` 工具链与沁恒官方开源 `ch32v307` EVT 标准外设库最小头文件/源码集（`ch32v30x_rcc`、`ch32v30x_gpio` 等）至 `fixtures/firmware_wch_spl/`。
   - 编写自动化测试：遍历首版支持的全部外设模式（含涉及 `AFIO_PCFR2` 的 `USART1` 扩展重映射），逐一生成 `pinmap.h` 并调用 `riscv-none-elf-gcc -Wall -Wextra -Werror` 编译出 `.o/.elf`，确保无任何宏拼写或寄存器位错误。
4. **Task 1.4：Datasheet 候选提取器与状态拦截**
   - 实现 `pdf_candidate.py`，提取 PDF 表格生成带页码的 `candidate_unverified` 规则草稿，并编写单测验证 `apply` 对任何未升级为 `verified` 的规则 100% 拒绝执行。

---

### M2：V3 工程解析与双前置几何门禁 `inspect`（第 3~4 周）

1. **Task 2.1：V3 日志最终一致性归并器**
   - 严格按嘉立创 V3 一致性规范实现 `v3_log.py`：按 `(doc, normalized_id)` 归并，优先保留更大 `ticket`；`ticket` 相同时保留文档头 `client` 字典序更大的记录；准确识别原子级空串删除（`||` 后为空）与文档级 `DELETE_DOC`（`{"isDelete":true}`）。
2. **Task 2.2：受影响网络全网无铜扫描器（`copper_check.py`）**
   - 识别 `.epcb2` 中所有铜层 ID，全网扫描受影响信号网上的 `LINE`、`ARC`、`POLY`、`VIA`、`FILL`、`POUR`、`POURED`，同时检查旧 `U1` 焊盘及新 `U1` 落位区内的电源/地残留铜图元；命中即返回结构化错误码 `partially_routed_net_unsupported_in_v1`。
3. **Task 2.3：目标 64 脚封装落位干涉检查器（`placement_check.py`）**
   - 将 `C2988083`（`LQFP-64M`）按候选原点、板面镜像与旋转角变换至板级坐标（`mil`），对周边保留 `COMPONENT` 焊盘/外廓、`BOARD` 板框与 `REGION` 禁布区执行二维多边形/包围盒最小间距校验；放不下时返回 `target_footprint_collision` 及具体干涉对象清单。

---

### M3：证据分级消歧与欧氏 MST 飞线求解器 `plan`（第 5~6 周）

1. **Task 3.1：网络角色证据链与未决歧义阻断（`evidence.py`）**
   - 实现证据分级校验器：对端器件引脚仅可推导信号物理方向/电气类型，外设实例选择与硬件/软件模拟定性必须匹配原固件证据或 `constraints.yaml`；存在多解歧义时挂起 `plan` 并输出待确认问题列表，锁死 `apply`。
2. **Task 3.2：PinShift 欧氏 MST 飞线模型（`ratline_mst.py`）**
   - 实现焊盘世界坐标变换（含角度与底面镜像）。
   - 按电气网独立建树（串联电阻分属两网各自建树；上拉/下拉电阻仅信号侧焊盘入树；排除全局电源/地网）。
   - Kruskal 排序键固定为 `(round(length_mil, 4), min_pad_key, max_pad_key)`，实现异网线段严格内部相交（`proper_intersection`）与共线重叠确定性计数。
3. **Task 3.3：整组求解、基线保底与冲突溯源（`optimizer.py`）**
   - 实现 `layout_blind_baseline` 生成器。
   - 实现基于整组原子复用组合 + 空闲合法焊盘分配的**精确穷举求解器**（首版三案例默认启用）及大规模场景下包含 `layout_blind_baseline` 保底候选池的 `2-opt` 邻域搜索器。
   - 当硬约束无解时，输出结构化冲突诊断（指出每个候选复用组具体被哪条锁定/已分配规则卡死，附手册页码表号）。

---

### M4：单写者工程回写、重开对账与导出 `apply` + `verify`（第 7 周）

1. **Task 4.1：分阶段单写者回写引擎（`applier.py`）**
   - 复制完整源工程目录至目标路径 → 按 M0 选定最优路径完成换芯、64 脚去耦电容增补与 `BOOT0`（焊盘 60）连接 → 调用 `lceda-pro format validate` 预检磁盘文件 → 打开写入会话执行 `PCB_Document.importChanges` 与封装定位 → 显式保存并核验磁盘更新 → `session close --destroy` 销毁会话。
2. **Task 4.2：重开回读逐焊盘对账器（`verifier.py`）**
   - 全新会话打开目标工程目录，读回网表、`PAD_NET` 及 `SCH_Drc.check` / `PCB_Drc.check`。
   - 逐项执行：① 独立手册真值表断言与 `plan.json` 焊盘对账；② 全部电源/地焊盘连接核对；③ 共用上拉/串联阻容两端网络连通核对；④ 将预期待布飞线与零容忍意外断路/短路/间距违规严格分离判定。
3. **Task 4.3：`pinmap.h` 与单文件 HTML 可视化报告（`exporter/`）**
   - 导出 `pinmap.h` 并自动触发 `fixtures/firmware_wch_spl/` 编译校验。
   - 导出自包含 HTML 对账单：并排渲染 `layout_blind_baseline` 与 `PinShift` 优选方案的焊盘飞线 SVG 示意图、交叉数/总长改善幅度、最小系统变更明细与对账通过凭证。

---

### M5 & M6：三大基准案例冻结、多厂商实测与路演交付（第 8~9.5 周）

1. **构建并冻结三大标准测试案例（`fixtures/cases/`）**：
   - **案例 1（`case1_swap`）**：真实待布线控制板换芯 + 独立真值表逐焊盘对账 + WCH 最小工程编译通过。
   - **案例 2（`case2_move_conn`）**：保持案例 1 原理图网表与约束零改动，构造连接器位于底侧 vs 顶侧（含同侧上下脚位互换）两份 PCB 布局，自动复现映射组与脚序翻转及交叉数优劣互换。
   - **案例 3（`case3_conflict`）**：锁定 `PB6` 与 `PB8` 使 `I2C1` 两组原子映射均无解（含歧义未决、远端局部走线、64 脚封装放不下等异常子集），验证精准报冲突且目标目录零写入。
2. **跨平台 `SKILL.md` 与多模型厂商实测矩阵（`COMPATIBILITY.md`）**：
   - 固定同一 Git Tag，在至少 3 家不同模型厂商（如 DeepSeek、Anthropic、Google / OpenAI / 通义千问）上完整跑通案例 1~3，留存原始命令与日志，按“预期结果 vs 实测结果”分列填入 `COMPATIBILITY.md`。
3. **演示视频与赛规终检**：
   - 视频结构（3~5 分钟）：30 秒痛点引入 → **90 秒案例 2 核心高光演示（展示仅拖动 PCB 连接器后，PinShift 自动切换重映射组消除飞线交叉并在嘉立创EDA 打开实证）** → 45 秒案例 3 冲突/歧义安全拦截 → 30 秒焊盘级回读对账与 `pinmap.h` 编译通过收尾。
   - 检查 GitHub 公开库连续 Commit 历史、README 与视频简介中的 `#嘉立创EDA AI生态热身赛` 标签完整性。

---

## 4. 关键风险登记与预案（Risk Register）

| 风险项 | 触发后果 | 应对预案 |
| :--- | :--- | :--- |
| **`lceda-pro` 双向同步导致双写冲突** | `open` 状态下 `.eprj3` 目录处于双向自动同步，外部写文件或未彻底关窗会引发 `ticket` 竞争覆盖 | 已实测发现 `session close` 需加 `--destroy` 才会真正关闭窗口；所有离线文件读写前后强制校验 `session list` 中无指向该目录的活动会话 |
| **Windows Git 自动转换 CRLF** | V3 日志文件若被转为 `CRLF`，会破坏 `\|` + `LF` 行尾定界符导致加载失败 | 在 M0 首步写入 `.gitattributes`（`* text=auto eol=lf`），且 Python 所有文件写入显式指定 `newline="\n"` 并过 `lceda-pro format validate` |
| **原理图换大封装芯片时引脚连接丢失** | 直接删旧元件放新元件可能导致原导线端点悬空 | 在 M0 摸底实验中对比「重写网络标号/导线连接点」与「API 级网络重绑」，并用 `verify` 重开回读网表兜底 |
| **不同厂商大模型输出结构波动** | 多厂商兼容测试时部分模型漏填证据字段或格式偏移 | `llm_adapter.py` 采用严格 JSON Schema 校验；角色分类结果只作为带证据提案输入确定性门禁，格式不合规直接触发结构化重试或安全中止 |

---

## 5. 下一步待与你探讨确认的实施细节

在正式动手写代码前，我们可以重点敲定以下 **4 个具体实施决策**：

1. **M0 立项提交与仓库初始化节奏**：你是否打算这两天先用规格书附录文案去官网提交立项审核，同时我们先把本地 `.gitattributes`、`pyproject.toml` 和公开远程仓库建起来？
2. **样板工程的设计复杂度**：案例 1/2 共用的那块 `STM32F103C8T6` 待布线基准板，你倾向于设计成一块贴近真实应用的**紧凑型工业/飞控传感器小板**（如 `OLED(I2C1) + SPI Flash/TFT(SPI1) + 调试串口(USART1) + 2~4 路控制/中断 GPIO`，预留 `12×12 mm` 换芯空间），还是你有现成想脱敏复用的真实板子？
3. **M0 换芯写路径优先级**：在 M0 摸底实验里，你更倾向优先打通**「通过 `lceda-pro invoke` 调编辑器 API 改原理图 + `importChanges`」**，还是**「Python 离线编辑 `.esch2` 过 `format validate` 后再调 `importChanges`」**？（或者按计划用 1 小时做个最小 AB 对比实验，谁稳选谁？）
4. **本地编译工具链**：本机已有 `arm-none-eabi-gcc`，针对目标芯片 `CH32V307RCT6` 编译验收，你是习惯本机安装沁恒 **MounRiver Studio** 自带工具链，还是直接拉取免安装的绿色版 `xpack-riscv-none-elf-gcc` 放进开发环境？
