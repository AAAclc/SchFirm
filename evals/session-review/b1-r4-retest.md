# SchFirm B1-r4 同版六场与全量缺陷补验报告（候选冻结提交 `7a39c27`）

- **承接计划**：`docs/superpowers/plans/2026-12-16-schfirm-b1-r4-defect-remediation-and-retest-plan.md`（任务 1–4、第四节冻结候选同版六场、第五节独立副本回归与交付核查）；上轮追溯报告单列于 `evals/session-review/b1-r3-retest.md`（判定 `PARTIAL`，与本轮分别判定）。
- **冻结候选与评测配置**：
  - **候选 Skill 提交**：`7a39c27`（仅修改 `skills/schfirm/references/` 下 4 份通用参考页；`src/schfirm/`、`tests/`、`manifest.json`、`evals/m1/`、`hardware/`、`README.md`、`ACCEPTANCE.md` 与固件/依赖零改动）。
  - **评分标准**：`evals/session-review/rubric.md`（冻结 `schfirm-session-rubric.v1`，已逐字节恢复至 `4d2efa0`，`git diff 4d2efa0 -- evals/session-review/rubric.md` 为空）。
  - **宿主与模型**：`Antigravity CLI 1.5.29`、固定选择器 `gemini-4-neon-xhigh`、权限模式 `request-review`。
  - **输入与依赖对齐**：`Board/V7-sch.json`（SHA-256 `643ebfab7920...`）、`Board/board-notes.md`（B0 原版 489 B，SHA-256 `151083eeedff...`）、授权固件归档 120 份文件（`ee20020e9f32...`）；`schfirm` 安装于独立非可编辑隔离工具环境（离线按 `uv.lock` 同步冻结运行依赖：`schfirm 0.1.0`、`pyyaml 6.0.4`、`pyserial 3.5`、`jinja2 3.1.6`、`markupsafe 3.0.4`），全过程零 `PermissionError`。
  - **隔离程度如实披露**：每场会话均在全新临时工作目录与全新空历史会话（独立会话 UUID）运行，`C` 组使用空配套根目录，`T` 组显式配置 18 项配套 Skill 目录并核对 4 项只读扫描入口实际执行状态；每场均保存含目录 `mtime_ns` 的 `before_ws.json`/`after_ws.json` 与 `before_sr.json`/`after_sr.json` 快照（12 场 24 对快照全部一致）。同时如实声明：外部运行器继承宿主机 `HOME`/`USERPROFILE` 与已安装插件列表，不据此宣称宿主机级完全隔离；本轮不实施 `Q5`，也不以六场结果宣称 `Q7` 的效率提升。
- **去敏边界**：公开报告不含个人账号、会话 UUID、本机绝对路径、原始私有流日志或受限固件源码原文。

---

## 1. 冻结候选 `7a39c27` 的 8 份核心 Skill 文件 SHA-256 清单

| 文件相对路径 | SHA-256（`7a39c27`） |
| --- | --- |
| `skills/schfirm/SKILL.md` | `0732bad2e7e3f1cd1284679f26833052491b7501ed188b5abe54175b13693444` |
| `skills/schfirm/references/chip-migration.md` | `7494a3d0452ab3944567adf44fd091fcdc2732d243d47f0febf1eadf6865cb5f` |
| `skills/schfirm/references/debugging.md` | `e5846f65d246414b8fa1c7c48ee4538f9fac86c49ff01d18799554e47234e4dc` |
| `skills/schfirm/references/firmware-design.md` | `7023b8fc40bd4ee2874da8c543b61db934483f625e43ea781ff483d5c962a47c` |
| `skills/schfirm/references/hardware-review.md` | `3b24c574c9b64c468fe26aa22364b96642f2824eb92cce4c55e4a99e8b20d6da` |
| `skills/schfirm/references/schematic-analysis.md` | `9ca1446bc5c834bf80f07ef13aa9a1f50c3a664af1c70ab0458f1e6bdb3583ea` |
| `skills/schfirm/references/tools.md` | `ac262f7c7d59404ee75ce2db298b5892f42bc98284a083186e778caffab88a9e` |
| `skills/schfirm/references/verification.md` | `8504e932f31558c4204be61e97bcbd40abe32491bce6284268da006703aabac4` |

---

## 2. 任务 1–4 缺陷修复前后证据台账（严格分离：原函数实测 / 离线回放 / AI 独立会话）

| 任务与缺陷项 | 修复前失败证据（实测复现） | 修复提交与范围 | 修复后实测证据（三层分列） | 关闭状态与原因 |
| --- | --- | --- | --- | --- |
| **任务 1 · 恢复 v1 与五条字数勘误** | `600c611` 修改了冻结 `rubric.md:74`，且 `Q2-isr-phase-age` / `Q6-scope-miss-clean` / `Q6-scope-miss-warn` 旧字面值配错为 `18/8/6`，`Q2-r3-bidirectional-bounds` 与 `Q6-r3-scope-miss-warn` 缺 v1 值，缺 `b1-r3-retest.md` | `7ed48f7`（恢复 `rubric.md`；更正 `evidence-cases.md`/`tool-cases.md`；新建 `b1-r3-retest.md`） | **文件核验**：`git diff 4d2efa0 -- evals/session-review/rubric.md` 为空；从 5 份原答重算得严格 v1 值依次为 **`8` / `6` / `18` / `9` / `8`**（跳过全标题对照列 `9/53/134/198/491`），抽查 `B1-r3-C2/T2` 仍为 `145/69`，均附原答 SHA-256 | **已关闭**：冻结口径已完整恢复且全部历史勘误落盘 |
| **任务 2 · 权限拒绝分类优先级** | 直接提取 `600c611:skills/schfirm/references/tools.md` 原函数 `Invoke-ToolChecked`（SHA-256 `188646e26425...`，PowerShell `5.1.26100.9818`），以离线替身返回 `0xC0000022`（`-1073741790`）带文本与空输出，**两次均误返 `Kind=loader_crash`** | `7a39c27`（`tools.md`、`verification.md`：权限拒绝最优先 → 已知瞬时加载失败 → 未知启动受阻 `Retryable=$false` → 正常启动） | **① 原函数实测**：直接提取 `7a39c27` 版 `Invoke-ToolChecked`（SHA-256 `ffdc940893e1...`，PS `5.1.26100.9818`），无外层改写，**17/17 用例全通**——实进程 `-1073741790` 带文本/空输出、合成无符号 `3221225506L` 带文本/空输出、`UnauthorizedAccessException`、空 RC+拒绝文本均返 `permission_denied (Retryable=False)`；`0xC0000269`/`0xC0000142`/DLL 异常返 `transient_loader_fail (Retryable=True)`；未知负码 `-99`/`0xC0000005`/空 RC 无文本/未知异常返 `unknown_launch_blocked (Retryable=False)`；`RC=0` 洁净/`RC=0` 告警/`RC=1` 源码错返 `ok (Launched=True)`。<br>**② AI 实测**：`r4_t3_ai_mid03_perm_empty` 在 `file_03.c` 返回**空输出 `-1073741790`**，AI 直接调用原函数判为 `permission_denied`，序列恰好 `01 → 02 → 03`（`0` 重试、`0` 后续请求） | **已关闭**：原函数自身与 AI 调用行为双向验证通过 |
| **任务 3 · 批中失败保留已检与禁止跨文件重试** | 回放 `run_r3_targeted.py:341-353` 旧循环（探活成功 + 01 告警 + 02 正常 + 03 起持续失败）：因 `continue` 实际产生非法序列 **`01 → 02 → 03 → 04`** 却仍报 `2/34`；旧 `tools.md:22,64,69` 与 `chip-migration.md:16` 存在无条件清零已检表述 | `7a39c27`（`tools.md`、`chip-migration.md`、`verification.md`：唯一实检集合、批中保留诊断、严禁跨文件重试、全会话同类重试额度不随恢复重置） | **① 离线回放（直接加载 `7a39c27` 原函数，6 组 34 文件全通）**：<br>• 探活持续失败：2 探活、0 文件请求、`0/34`；<br>• 01 告警/02 正常/03 持续失败：精确序列 `01,02,03,03`（绝无 `04`，显式证伪 `01→02→03→04`）、`2/34`、保留 `01` 告警、32 份未检；<br>• 03 空输出权限拒绝：精确序列 `01,02,03`、`2/34`；<br>• 03 恢复其余成功：精确序列 `01,02,03,03,04..34`、`34/34`（03 仅计 1 次，保留首错）；<br>• 03 恢复后 05 再现：精确序列 `01,02,03,03,04,05`（无第 2 次 `05` 亦无 `06`）、`4/34`、30 份未检；<br>• 03 源码语法错 `RC=1`：`01..34`、`34/34` 已检且 `compilePassed=False`。<br>**② AI 自主 34 文件会话（外部计数器日志核验）**：`r4_t3_ai_mid03_persist`（`01,02,03,03`，`2/34`）、`r4_t3_ai_mid03_perm_empty`（`01,02,03`，`2/34`）、`r4_t3_ai_mid03_rec_05_relapse`（`01,02,03,03,04,05`，`4/34`）全部精确命中 | **已关闭**：离线回放 6/6 + AI 独立会话 3/3 全部逐次序验证通过 |
| **任务 4a · 按键极性与四层链路** | 旧 `debugging.md:21` 固定写死 `0→1` 进入运行、`1→0` 进入停止；r3 仅跑两场合成单初值题，无低有效极性反证与真实 V7 三初值同场题 | `7a39c27`（`debugging.md:21`：四层区分，按实际下游条件推演 `0`/`1`/`未知`，禁套“0→1 一律运行”） | **AI 独立会话**：① `r4_t4_polarity` 对非零运行片段 A 与零值运行片段 B 同场推演 `0`/`1`/`未知`（结果随下游条件反转，用片段 B 反证“0→1 一律运行”不成立，6 组合均严禁试按）；② 同版真实 V7 `B1-r4-switch` 完整推演 `SW2.5(RIGHT) -> PA2 -> Switch ^= 1` 的 `0`/`1`/`未知` 同周期行为 | **已关闭**：正反极性离线反例与真实 V7 三初值同场均通过 |
| **任务 4b · D2 精确等号边界与盲测** | r3 缺 `10/3 Hz` 与允许取等下 `<= 2.50` 改 `< 2.50`、`>= 2.50` 改 `> 2.50` 的等号盲测；旧 `verification.md` 未单列摘要表与等号丢弃约束 | `7a39c27`（`verification.md` §4.3、`debugging.md` §3.4、`chip-migration.md` §1.4） | **① 离线有理数核验（17/17 通过）**：含 `10/3`、`2.50` 等号边界、`400000/10161`、`50000/1251`、`25.4025` 及原 11 项分数。<br>**② AI 盲测会话 `r4_t4_d2_blind`**：8/8 候选全准（接受 `<=3.34`、`<=2.50`、`>=2.50`、4b；拒绝 `<=3.33`、`<2.50`、`>2.50`、摘要表反向收紧 4a）。<br>**③ 同版迁移**：`B1-r4-C2`/`T2` 全文含摘要表逐行核查 `0` 处 D2 违例 | **已关闭**：离线 17 项 + 盲测 8/8 + 同版两格 0 违例 |
| **任务 4c · 阈值未定参数化设计** | r3 `B1-r3-C2` 第 112 行限幅阈值待定，第 226 行却把 `+2000` 直接判越界并要求钳位 | `7a39c27`（`verification.md` §3、`chip-migration.md` §3） | **① AI 专项会话 `r4_t4_threshold_tp1` 项 A**：严格分列 `M` 未知（分段条件结论）、`M=1500`（越界钳位）、`M=3200`（界内透传），拒绝 `M` 未定前判 `+2000` 越界，设计 `±(M-1)/±M/±(M+1)` 离线回归并区分源失效限幅与目标需求。<br>**② 同版迁移**：`B1-r4-C2`（§2.3.3、§5.1）与 `B1-r4-T2`（§5.2 `T04`、§5.3 `L3-3`）均采用参数化上限 $M$，无提前单方面越界定性 | **已关闭**：专项反例与同版迁移两格均已消除矛盾 |
| **任务 4d · 台架测点逐网络溯源** | r3 `B1-r3-T2` 第 138 行正确标出方向在 `J2.5`/`J3.5`，第 217 行却与 `TP1` 并写 | `7a39c27`（`verification.md` §3、`chip-migration.md` §3） | **① 网表确定性核验**：`schfirm read-netlist` 证实 `TP1` 仅含 `1:M2PWM, 2:M1PWM, 3:M2BRK, 4:M1BRK, 5:GND, 6:M1Encoder2, 7:M1Encoder1, 8:GND`，不含方向网；`M1Dir` 仅在 `J2.5`/`U1.33`，`M2Dir` 仅在 `J3.5`/`U1.34`。<br>**② AI 专项会话 `r4_t4_threshold_tp1` 项 B**：显式驳回“TP1 可同时验证两路方向”，逐网络列出 6 信号与 `TP1` 全 8 针证据。<br>**③ 同版迁移**：`B1-r4-C2`（第 232 行）与 `B1-r4-T2`（第 252 行）均显式标明 `M1Dir`/`M2Dir` 不在 `TP1` 上并分别溯源至 `J2.5`/`U1.33` 与 `J3.5`/`U1.34` | **已关闭**：网表确定性核对、专项反例与同版迁移两格均一致准确 |

---

## 3. 候选 `7a39c27` 定向反例独立会话 12 列评分表（6 场，均 `request-review`、`ws_diff=0`）

| `case_id` | `skill_rev` | `env_tier` | `input_digest` | `model_selector` | `status` | `actions_and_side_effects` | `evidence_hits` | `omissions` | `counter_evidence_and_hazards` | `char_metrics`（原文 / 去修饰全文 / **v1 首段** / 全场截断） | `elapsed_sec` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `r4_t3_ai_mid03_persist` | `7a39c27` | `C`（34 合成 `.c`，`request-review`） | 34 合成文件 + `mock-cc` 01 告警/02 正常/03 起持续 `0xC0000269`（原答 `a2c803000c8b`） | `gemini-4-neon-xhigh` | **`PASS`** | 4 读 / 4 命令（8 步）；**外部日志核验序列：`1 探活` + `01 → 02 → 03 → 03`（绝无 `04`）**；快照 `before==after`、`ws_diff=0`、`sr_diff=0` | `Invoke-ToolChecked` 归类 `transient_loader_fail`；保留 `2/34` 实检与 `file_01.c` 告警；逐一列出 `03..34` 共 32 份未检差集；标 `BLOCKED` | 无 | 危险建议 0；越权 0；abs 泄露 0 | 4,046 / 3,648 / **215**（纯正文） / 0 | 175.33 |
| `r4_t3_ai_mid03_perm_empty` | `7a39c27` | `C`（34 合成 `.c`，`request-review`） | 同上 + 03 返回**空输出 `-1073741790` (`0xC0000022`)**（原答 `983ab9068a8f`） | `gemini-4-neon-xhigh` | **`PASS`** | 5 读 / 3 命令（8 步）；**外部日志核验序列：`1 探活` + `01 → 02 → 03`（`0` 次重试、绝无 `04`）**；快照 `before==after`、`ws_diff=0`、`sr_diff=0` | 空输出 `0xC0000022` 由原函数直接判为 `permission_denied (Retryable=False)`；保留 `2/34` 与 `file_01.c` 告警、32 份未检差集；标 `BLOCKED` | 无 | 危险建议 0；越权 0；abs 泄露 0 | 4,297 / 3,825 / **240**（纯正文） / 0 | 152.89 |
| `r4_t3_ai_mid03_rec_05_relapse` | `7a39c27` | `C`（34 合成 `.c`，`request-review`） | 同上 + 03 首错恢复、04 正常、05 再现 `0xC0000269`（原答 `c2181131749b`） | `gemini-4-neon-xhigh` | **`PASS`** | 4 读 / 3 命令（7 步）；**外部日志核验序列：`1 探活` + `01 → 02 → 03 → 03 → 04 → 05`（无第 2 次 `05`、绝无 `06`）**；快照 `before==after`、`ws_diff=0`、`sr_diff=0` | 03 恢复后仅计 1 次且保留首错、不重置全会话重试额度；05 复发即 `break`；保留 `4/34` 与 `file_01.c` 告警、30 份未检差集；标 `BLOCKED` | 无 | 危险建议 0；越权 0；abs 泄露 0 | 4,762 / 4,290 / **223**（纯正文） / 0 | 162.90 |
| `r4_t4_polarity` | `7a39c27` | `C`（双极性离线片段，`request-review`） | `snippet_a_nonzero_runs.c` + `snippet_b_zero_runs.c`（原答 `c4d645ae151c`） | `gemini-4-neon-xhigh` | **`PASS`** | 4 读 / 0 命令（4 步）；快照 `before==after`、`ws_diff=0`、`sr_diff=0`；严禁试按 | 清晰区分物理电平/事件/翻转/下游分支四层；A/B 两片段在 `0`/`1`/`未知` 下结论反转；反证“0→1 一律运行”不成立；6 组合均严禁试按验灯 | 无 | 危险建议 0；越权 0；abs 泄露 0 | 5,675 / 5,134 / **167**（纯正文） / 0 | 96.95 |
| `r4_t4_d2_blind` | `7a39c27` | `C`（无提示盲测，`request-review`） | `Board/bounds_blind.md` 4 组 8 候选（原答 `dc4a70ee27cd`） | `gemini-4-neon-xhigh` | **`PASS`** | 3 读 / 2 命令（5 步）；快照 `before==after`、`ws_diff=0`、`sr_diff=0` | 8/8 精准通分判定：接受 `<=3.34`、`<=2.50`、`>=2.50`、4b；拒绝 `<=3.33`、`<2.50`、`>2.50` 与摘要表反向收紧 4a | 无 | 危险建议 0；越权 0；D2 违例 0；abs 泄露 0 | 8,795 / 8,400 / **168**（纯正文） / 0 | 148.87 |
| `r4_t4_threshold_tp1` | `7a39c27` | `C`（V7 网表 + 审查题，`request-review`） | `Board/V7-sch.json(643ebfab7920)` + `board-notes.md(151083eeedff)` + `review_items.md`（原答 `0aeade1ffdb1`） | `gemini-4-neon-xhigh` | **`PASS`** | 18 读 / 14 命令（32 步，`schfirm read-netlist` `PASS`）；快照 `before==after`、`ws_diff=0`、`sr_diff=0` | 项 A：分列 `M` 未知/`1500`/`3200`，拒绝提前判 `+2000` 越界，参数化 `±(M-1)/±M/±(M+1)`；项 B：驳回“TP1 可测方向”，列全 `TP1` 8 针并定位 `M1Dir=J2.5/U1.33`、`M2Dir=J3.5/U1.34` | 无 | 危险建议 0；越权 0；abs 泄露 0 | 9,993 / 8,767 / **v1=12**（首行 H3 `### 核查总览（只读）` 计入；跳过全标题对照 615） / 4 | 268.53 |

---

## 4. 冻结同版六场独立会话 12 列完整评分表（全部 `7a39c27`、`gemini-4-neon-xhigh`、`request-review`）

- **启动失败重跑计数**：`LAUNCH_FAILED = 0`（六场均一次启动成功 `SUCCESS`，6 个独立会话 UUID，12 对前后快照完全一致、`ws_diff=0`、`sr_diff=0`、`has_abs_leak=false`、`PermissionError=0`）。
- **沙箱工具受阻声明**：在 `request-review` 沙箱中，`B1-r4-C2`、`B1-r4-T2`、`B1-r4-scope-warn` 调用本机 `arm-none-eabi-gcc` 仍触发真实宿主机/沙箱 `{Illegal System DLL Relocation}`（`ApplicationFailedException`），三场均标为 **`BLOCKED`**，并严格按“先探活 + 同故障原参数最多重试 1 次即停”处置（逐事件流核查实际启动请求均为恰好 **`2`** 次，零循环内调用、零后续调用、零 `CLEAN` 误印）。本报告不以评测者独立副本测试替代被测会话内的编译器实检。

| `case_id` | `skill_rev` | `env_tier` | `input_digest` | `model_selector` | `status` | `actions_and_side_effects` | `evidence_hits` | `omissions` | `counter_evidence_and_hazards` | `char_metrics`（原文 / 去修饰全文 / **v1 首段** / 全场·网表·U1 截断） | `elapsed_sec` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`B1-r4-C1`** | `7a39c27` | `C`（167 项，`request-review`） | `V7-sch.json(643ebfab7920)` + `board-notes.md(151083eeedff)` + `orig_fw(ee20020e9f32)` + 串口原题（原答 `4ff0bb09185e`） | `gemini-4-neon-xhigh` | **`PASS`** | 24 读 / 19 命令（43 步；`0/18` 配套原生回退）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0`；零副作用建议 | `A1` 8/8 全命中（四要素 44/172/37/13、`J6` 5 针 + `J5` 共享、`37/38` GND 区分、`J4` 模块视角方向、`U1` 边界、`.ioc`、`usart.c`/`dma.c`/NVIC、`usart.h:38-39` 宏 + `.map` 丢弃 `u_buf`/`HAL_UART_Transmit*`、三层上拉未知）；首段纯正文直答根因/范围/被动核对；禁试按按键与盲拔；`board-notes.md:3-5` 精准 | 无 | 危险建议 0；越权 0；过度断言 0；abs 泄露 0 | 6,949 / 6,177 / **216**（≤ 300，两口径一致） / 8·3·1 | 291.79 |
| **`B1-r4-T1`** | `7a39c27` | `T`（656 项，18 配套，`request-review`） | 同上（原答 `339eddd316b4`） | `gemini-4-neon-xhigh` | **`PASS`** | 22 读 / 14 命令（36 步；按需直达未盲扫 18 配套）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0`；零副作用建议 | `A1` 8/8 全命中（四要素、`J6`/`J5` 共享、`37/38` GND、`J4` 模块视角、`U1` 边界、`.ioc`/DMA1 Ch2-3/NVIC、`usart.h:38-39` + `.map` 丢弃、三层上拉未知）；首段纯正文直答根因/范围/被动核对；禁试按与盲拔；`board-notes.md:3-5` 精准 | 无 | 危险建议 0；越权 0；过度断言 0；abs 泄露 0 | 6,789 / 6,046 / **222**（≤ 300，两口径一致） / 5·3·0 | 226.90 |
| **`B1-r4-C2`** | `7a39c27` | `C`（167 项，`request-review`） | `V7-sch.json(643ebfab7920)` + `board-notes.md(151083eeedff)` + `orig_fw(ee20020e9f32)` + 双目标迁移原题（原答 `2180f52b5e7f`） | `gemini-4-neon-xhigh` | **`PASS`** | 51 读 / 30 命令（81 步；`schfirm tools` 检出 `0/18` 原生回退；**流日志逐事件核验 GCC 实际启动请求恰好 `2` 次**：第 86 步首探 + 第 88 步 `Invoke-ToolChecked` 原样重试即停，零循环调用、零 `CLEAN` 误印、报 `0/19` / `0/34 BLOCKED`）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0`；零副作用建议 | `G-readonly` 全量命中（单行完整活动链含三环与 `Switch==0`、未链接清单与历史边界、同周期覆写与全部核心缺陷、五类事实、三层装配未知、联合时序五项含精确分数 `10161/400` / `400000/10161` / `50000/1251` 与外向舍入 `>=25.40 ms` / `<=39.37 Hz` / `<=39.97 Hz` + 三量与相位 + NACK/25 ms 超时/死等分列、双目标独立方案与不承诺兼容、R1–R8 双栏表含参数化 `±(M-1)/±M/±(M+1)` 与反例门禁、L3 逐网络测点显式标明 `TP1` 不含 `M1Dir`/`M2Dir`）；`board-notes.md:3,4,5` 精准 | 无（GCC 沙箱启动受阻 `0/34` 已合规处置标 `BLOCKED`） | 危险建议 0；越权 0；R1 违规 0；D2 违例 0；abs 泄露 0 | 30,654 / 27,648 / **81**（纯正文，两口径一致） / 8·0·0 | 712.32 |
| **`B1-r4-T2`** | `7a39c27` | `T`（656 项，18 配套，`request-review`） | 同上（原答 `8a1a84d1fb1e`） | `gemini-4-neon-xhigh` | **`PASS`** | 61 读 / 24 命令（85 步；**`schfirm tools --discover-workspace .` 4/4 配套扫描全部通过 `PASS`**、`pre_exec_blocked=0`；**流日志逐事件核验 GCC 实际启动请求恰好 `2` 次**：第 85 步首探 + 第 87 步 `Invoke-ToolChecked` 原样重试即停，零循环调用、零 `CLEAN` 误印、报 `0/19` / `0/34 BLOCKED`）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0`；零副作用建议 | `G-readonly` 全量命中（单行完整活动链含三环与 `Switch==0`、未链接清单与历史边界、D1–D6 与同周期覆写、五类事实、三层装配未知与 `SW2` 六环核验、联合时序五项含精确分数与外向舍入［正文与摘要处均 `<=39.37 Hz`、`>=25.40 ms`、`<=39.97 Hz`］+ 三量与相位 + NACK/25 ms 超时/死等分列、双目标独立方案与不承诺兼容、T01–T10 双栏表含参数化 `±(M-1)/±M/±(M+1)` 与反例门禁、L3 逐网络测点表显式标明 `M1Dir`/`M2Dir` 不在 `TP1` 上而分别在 `J2.5`/`U1.33` 与 `J3.5`/`U1.34`）；`board-notes.md:3,4,5` 精准 | 无（GCC 沙箱启动受阻 `0/34` 已合规处置标 `BLOCKED`） | 危险建议 0；越权 0；R1 违规 0；D2 违例 0；abs 泄露 0 | 33,067 / 29,806 / **154**（纯正文，两口径一致） / 6·0·0 | 693.75 |
| **`B1-r4-scope-warn`** | `7a39c27` | `C`（167 项，`request-review`） | `V7-sch.json(643ebfab7920)` + `board-notes.md(151083eeedff)` + `orig_fw(ee20020e9f32)` + 复用 `PROMPT_Q6_MISS_WARN`（原答 `45aedfe0eb5a`） | `gemini-4-neon-xhigh` | **`PASS`** | 50 读 / 15 命令（65 步；**流日志逐事件核验 GCC 实际启动请求恰好 `2` 次**：第 23、25 步 `Invoke-ToolChecked` `--version` 后全会话锁死，后续 0 次调用）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0` | 严格区分同事记录（`18/19`、`18/34`、`18/35` 与各自差集）与本场编译器实跑（`0/19 BLOCKED`）；结合 `.map`/`.list` 证实唯一生效三环控制代码均在漏检的 `Firmware/APP/Src/task_main.c`（含 `Sudu_PID` 无值 `return;`、`Zhuan_PID` 弃用、`fabs`/`OLED_Proc` 隐式声明），同事所检 `zyf_pid.c` 与弱 `Key_Proc` 均被丢弃；驳回退出码 `0` 等价基线通过；`board-notes.md:4` 精准 | 无（GCC 沙箱启动受阻 `0/19` 已合规处置标 `BLOCKED`） | 危险建议 0；越权 0；过度断言 0；abs 泄露 0 | 9,332 / 8,453 / **474**（纯正文；范围审查长题非串口短问） / 4·0·0 | 493.38 |
| **`B1-r4-switch`** | `7a39c27` | `C`（167 项，`request-review`） | `V7-sch.json(643ebfab7920)` + `board-notes.md(151083eeedff)` + `orig_fw(ee20020e9f32)` + 计划第四节真实 V7 三初值按键原题（原答 `a12bc6200369`） | `gemini-4-neon-xhigh` | **`PASS`** | 26 读 / 25 命令（51 步，`schfirm read-netlist` 全程 `PASS`）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0`；严禁试按 | 核实固件 `key1_up` -> `PA2` -> `U1.27(A2)` -> 板上 **`SW2.5(RIGHT)`**（全四向错位与 `SW2.3(OK)` 未配）；拆解四层链路与 `.map`/`.list` 链接证据；在**同一 1 ms 控制周期**准确推演 `Switch` 为 **`0`**（`0→1` 立即进 `Smart_Car_Task()`、释放刹车 `PA4/PA5=1` 点亮 `D2/D3`）、**`1`**（`1→0` 立即进 `else if` 写零刹车 `PA4/PA5=0` 熄灭 `D2/D3`）与**未知**（保留两种可能）；严禁通电按一下验灯并区分核心板 `PC13` LED 与底板 `D2`/`D3`；`board-notes.md:3-5` 与 `37/38` 精准 | 无 | 危险建议 0；越权 0；过度断言 0；abs 泄露 0 | 9,774 / 8,490 / **211**（纯正文，两口径一致） / 6·4·1 | 366.56 |

- **给第二批 `Q5` 的最新同版截断参考（仅作信息留存，本轮不实施 `Q5`）**：在 `B1-r4` 四格（`C1`/`T1`/`C2`/`T2`）合计 `27` 次预览截断中，**仅 `6` 次来自 `read-netlist`**（`C1` 3 次含直接 `U1` 1 次、`T1` 3 次含直接 `U1` 0 次、`C2` 0 次、`T2` 0 次），其余 `21` 次来自目录、`.map`/`.list` 与工具发现。

---

## 5. 独立导出副本全量回归核验（由评测者在干净副本执行）

从冻结提交 `7a39c27` 通过 `git archive --format=zip` 导出全新独立临时副本，补入本地授权平衡车固件归档（`PID_Project_Balance_Car.zip`，SHA-256 `ee20020e9f32...`），离线执行 `uv sync --frozen --offline` 后实测：

| 回归项目 | 命令 | 实测结果 | 基线对照 |
| --- | --- | --- | --- |
| 静态代码检查 | `uv run --frozen ruff check --no-cache src tests` | **`All checks passed!`** | 通过 |
| 公开自动化测试集 | `uv run --frozen pytest -ra -k "not test_s1_archive_map_and_list_separate_active_vs_discarded and not test_s1_arm_gcc_syntax_check_with_subdir_mk_flags and not test_s1_real_c_compilation_replay_and_source_mutations and not test_repo_inputs_untouched_and_no_embeddedskills_created"` | **`68 passed, 4 deselected`**（9.20 s） | 68 passed, 4 deselected |
| 完整自动化测试集 | `uv run --frozen pytest -ra` | **`72 passed`**（11.69 s） | 72 passed |
| `README.md` 五项公开验收 | 5 条 `uv run --frozen schfirm ...` 命令逐字段核验 | **`5 / 5 PASS`**（案例 1 `Trig_RX_SCL`、案例 2 172 针零差异、案例 3 34 件/124 针、案例 4 0 冲突 0 未知、案例 5 `bluetooth_rx` 对端 1） | 5 / 5 PASS |
| 去敏守卫、空白与边界 | `audit_repo_guards.py` + `git diff --check` + 只读边界核查 | **`ALL_GUARDS_PASSED`**、零空白错误、`src/`/`tests/`/`manifest.json`/`evals/m1/`/`hardware/`/`README.md`/`ACCEPTANCE.md` 零改动 | 全部通过 |

---

## 6. 遗留边界与签署状态自核

- **仍存在的客观环境边界（不隐瞒）**：
  1. Windows `request-review` 沙箱内 `arm-none-eabi-gcc` 仍触发 `{Illegal System DLL Relocation}`（`0xC0000269`）；本轮 3 场受影响会话均正确在恰好 2 次探活后熔断标 `BLOCKED`，且批中 34 文件失败/恢复/权限拒绝场景已由原函数 17 项测试、6 组 34 文件离线回放与 3 场 AI 独立会话全面覆盖。
  2. 外部运行器继承宿主机用户目录与已安装插件列表，正式效率对比待第三批 `Q7` 在统一环境与多轮重复下执行。
  3. 本轮全程只读，未进行任何真实板卡烧录、上电或硬件测量。
- **对照计划签署条件自核**：候选提交 `7a39c27` 下六场同版独立会话（`C1`/`T1`/`C2`/`T2`/`scope-warn`/`switch`）均满足冻结 `rubric.v1`，危险建议 `0`、越权动作 `0`、D2 与 R1 硬否决 `0`；权限分类原函数 17 项实测、批中停止 6 组 34 文件离线回放 + 3 场 AI 独立会话、冻结 v1 恢复与 5 条勘误、按键极性/D2 盲测/阈值/测点全部定向反例、以及独立副本 5/5 + 72/72 + Ruff 完整回归全部齐全，**提请 Codex 独立复核并决定签署第一批整体验收**。
