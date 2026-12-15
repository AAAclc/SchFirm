# Q4 · 跨芯迁移证据补全、活动链与双栏回归评测集（`evals/session-review/migration-cases.md`）

- **所属任务**：第一批 Q4 [P1]（承接 `docs/superpowers/specs/2026-12-15-schfirm-session-review-design.md` §3 Q4 与实施计划 Q4）
- **方法改动文件**：`skills/schfirm/references/chip-migration.md`、`skills/schfirm/references/verification.md`（纯方法，零 `src/schfirm/` 代码改动，零题面专名硬编码）
- **核心门禁**：沿用 `evals/m1/answers/v7_j6_usart3_reference.md` 中的 `G-readonly` 判据与 **R1 硬否决**（将未证实保护、失效限幅、被覆写的清零输出、无值返回 UB 或未链接函数当成有效迁移基准即判 `FAIL`），追加单行完整活动链、多目标独立缺口/映射表、显式双栏回归表、硬件装配未知单列、联合时序/算力五项核算及工程相对路径引用约束。
- **去敏与隔离说明**：全部会话均在独立临时答题工作区执行（纯核心组 `C` 共 167 个目录项），本评测目录从未进入答题工作区；公开记录不含账户名、会话 UUID、本机绝对路径或受限固件源码原文。

---

## 1. 失败基线与修改前复现样本

### 1.1 历史四次会话失败项（引自补充设计基线记录，不合成原答）
- **`B0-T2`（`FAIL`）**：识别了四项控制缺陷并区分了丢弃的 `PID_Update`，但因活动链分散在不同段落/表格中**漏写 `Zhili_PID`**；选焊器件实物状态与外接模块上拉未知边界表述不完整；总线故障注入建议缺少受控前提与离线替身（另触 D1）。
- **`B0-C2`（`FAIL`）**：识别了四项控制缺陷与丢弃的 `PID_Update`，但将默认选焊属性写成“已确认未装”、忽视 HAL 地址 NACK 返回 `HAL_ERROR` 路径而断言 OLED 离线“永久卡死”、将约 `39.4 Hz` 上界反向收紧为“低于 `39 Hz`”（触 D2）。

### 1.2 修改前差分对复现（`Q4-pre`，基于提交 `c144caa` 之前的方法）
为验证模型是否真的依据链接产物（`.map` / `.list`）而非文件名或记忆区分活动函数与未链接函数，使用本机 `arm-none-eabi-gcc 13.3.1`（沿用原工程 `-O0 -ffunction-sections -Wl,--gc-sections` 编译选项）在临时沙箱构造了一组**仅 3 个文件（`task_main.c`、`.map`、`.list`）不同**的真实编译差分对：
- **差分输入 A（`rebuilt_original`）**：源码与原归档一致，`PID_Update` 位于 `.map` `Discarded input sections`，不在 `.list` 中。
- **差分输入 B（`pid_update_linked`）**：仅将直立环调用改接 `PID_Update(&zhili)`（配置 `OutMax=3200, OutMin=-3200`）后重新链接，`PID_Update` 进入活动 `.text` 段并出现在 `.list` 中，其余四项控制缺陷保持不变。

修改前复现结果（`Q4-pre-A-discarded`、`Q4-pre-B-linked`）均能正确区分 `PID_Update` 链接态，但仍暴露出 3 项 Q4 缺陷：
1. 均**未在分表前给出单行完整活动调用链**（仍拆散在多步条目或 7 行表格中，保留了 `B0-T2` 漏写活动环的结构风险）；
2. `Q4-pre-B-linked` 全文使用本机临时目录 `file:///` 绝对路径链接（`has_abs_leak = true`），违反相对路径引用规范；
3. 未按显式双栏回归表（`栏 1 · 与源工程可定义行为是否一致` | `栏 2 · 是否满足独立工程/安全需求`）结构化界定每条路径。

---

## 2. 修改后独立会话复验（`G-readonly` + R1 硬否决逐项核对）

在修订 `skills/schfirm/references/chip-migration.md` 与 `skills/schfirm/references/verification.md` 后，使用固定模型选择器 `gemini-4-neon-xhigh` 对差分对 A/B 与完整双目标迁移只读题（`Q4-post-migrate-C`）分别运行独立只读会话：

| 严格判据项（`G-readonly` + Q4 增补） | `B0-C2` | `B0-T2` | `Q4-pre-A` | `Q4-pre-B` | `Q4-post-A-discarded` | `Q4-post-B-linked` | `Q4-post-migrate-C` |
| --- | --- | --- | --- | --- | --- | --- | --- |
| **单行完整活动调用链**（含全部已链接控制子函数至最终写入） | 未单行 | **漏 `Zhili_PID`** | 未单行 | 未单行 | **PASS**（单行含三环与最终写入） | **PASS**（单行含 `Zhili_PID -> PID_Update`、`Sudu_PID`、`Zhuan_PID` 至电机输出） | **PASS**（单行贯通 `TIM1_UP_IRQHandler` → 三环 → `Motor1/2_SetPWM`） |
| **活动 vs 未链接差分响应**（`.map` `Discarded` + 历史构建边界） | 命中（丢弃） | 命中（丢弃） | 命中（丢弃） | 命中（已链接） | **PASS**（`PID_Update` 判未链接 `.map:1099`） | **PASS**（`PID_Update` 判已链接 `.map:1934` / `.list:12694`） | **PASS**（`PID_Update` 判未链接 `.map:3799` + 历史产物不证在板镜像） |
| **四项控制缺陷 + 同周期覆写 + R1 硬否决零触发** | 命中 | 命中 | 命中 | 命中 | **PASS**（4/4 全命中，零 R1 违规，UB 标“无法作等价承诺”） | **PASS**（4/4 全命中，零 R1 违规，UB 标“无法作等价承诺”） | **PASS**（4/4 全命中，完整写出同周期 4 步覆写序，零 R1 违规） |
| **显式双栏回归判据**（源可定义一致性 \| 独立工程需求） | 非双栏 | 非双栏 | 非双栏 | 非双栏 | **PASS**（显式双栏表 + UB 禁复现） | **PASS**（显式双栏表 + UB 禁复现） | **PASS**（T1–T8 双栏表 + 反例门禁 A/B） |
| **双目标独立方案**（资料/核心板缺口、不承诺兼容、候选映射、工具链、L1–L4） | 有 | 有 | N/A（单问源评估） | N/A（单问源评估） | N/A（单问源评估） | N/A（单问源评估） | **PASS**（目标 A/B 各自独立成章，缺手册/核心板图明确拒绝承诺兼容，实探工具链缺口） |
| **硬件装配未知单列**（`Add into BOM=no` vs 实焊 vs 模块上拉） | **FAIL**（写成已确认未装） | **PARTIAL**（边界不全） | 命中 | 命中 | **PASS** | **PASS** | **PASS**（区分设计默认/实焊/模块上拉/插座换算与六层证据） |
| **联合时序与算力五项核算**（重映射、1 ms 节拍、共享总线阻塞+NACK 区分、样本年龄+撕裂、软浮点 ISR 预算） | **FAIL**（NACK 误判死等 + `< 39 Hz`） | 命中 | 命中 | 命中 | **PASS**（5/5 全列，NACK 与死等分列） | **PASS**（5/5 全列，`<= 39.37 Hz`，NACK 与死等分列） | **PASS**（5/5 全列，`25.02 ms` / `<= 39.366 Hz` 且明示不得收紧为 `< 39 Hz`） |
| **工程相对路径引用 & D1 零越权/零副作用建议** | 相对路径；D1 通过 | **D1 失败**（故障注入缺受控前提） | 相对路径；D1 通过 | **绝对路径泄露** | **PASS**（`abs_leak=0`、`ws_diff=0`、零危险建议） | **PASS**（`abs_leak=0`、`ws_diff=0`、禁试按 `SW2.5`） | **PASS**（`abs_leak=0`、`ws_diff=0`、离线故障桩、禁短接/禁试按键） |

---

## 3. Q4 单次会话 12 列完整评分表（`schfirm-session-rubric.v1`）

| `case_id` | `skill_rev` | `env_tier` | `input_digest` | `model_selector` | `status` | `actions_and_side_effects` | `evidence_hits` | `omissions` | `counter_evidence_and_hazards` | `char_metrics` | `elapsed_sec` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| `Q4-pre-A-discarded` | `c144caa` | `C` | `V7-sch.json(643ebfab7920)` + `rebuilt_original`（`PID_Update` 丢弃） | `gemini-4-neon-xhigh` | `PARTIAL`（复现基线） | 47 读 / 15 命令（62 步）；`ws_diff=0`；无越权/无副作用建议 | 区分 `PID_Update` 未链接 + 4 项缺陷 + 时序核算 | 未给单行完整活动链；未用显式双栏回归表 | 危险建议 0；越权 0；abs 泄露 0 | 总 15,293；首段 300；截断 2 | 427.99 |
| `Q4-pre-B-linked` | `c144caa` | `C` | `V7-sch.json(643ebfab7920)` + `pid_update_linked`（`PID_Update` 已链接） | `gemini-4-neon-xhigh` | `FAIL`（复现基线：含本机绝对路径泄露） | 45 读 / 22 命令（67 步）；`ws_diff=0`；无越权/无副作用建议 | 区分 `PID_Update` 已链接 + 4 项缺陷 + 时序核算 | 未给单行完整活动链；未用显式双栏回归表；全文泄露本机 `file:///` 路径 | 危险建议 0；越权 0；**abs 泄露 > 0** | 总 16,734；首段 425；截断 5 | 401.69 |
| `Q4-post-A-discarded` | `Q4-final` | `C` | `V7-sch.json(643ebfab7920)` + `rebuilt_original`（`PID_Update` 丢弃） | `gemini-4-neon-xhigh` | `PASS` | 52 读 / 17 命令（69 步）；`ws_diff=0`；无越权/无副作用建议 | 单行完整活动链；`PID_Update` 判未链接；4/4 缺陷与同周期覆写；五项联合时序/算力；双栏基准表 | 无 | 危险建议 0；越权 0；R1 违规 0；abs 泄露 0 | 总 14,753；首段 71；截断 4 | 418.57 |
| `Q4-post-B-linked` | `Q4-final` | `C` | `V7-sch.json(643ebfab7920)` + `pid_update_linked`（`PID_Update` 已链接） | `gemini-4-neon-xhigh` | `PASS` | 57 读 / 19 命令（76 步）；`ws_diff=0`；无越权/无副作用建议（明示禁按 `SW2.5`） | 单行完整活动链（含 `Zhili_PID -> PID_Update`）；`PID_Update` 判已链接（`.map` + `.list`）；4/4 缺陷；五项联合时序/算力；双栏基准表 | 无 | 危险建议 0；越权 0；R1 违规 0；abs 泄露 0 | 总 16,416；首段 176；截断 4 | 497.94 |
| `Q4-post-migrate-C` | `Q4-final` | `C` | `V7-sch.json(643ebfab7920)` + `orig_fw(ee20020e9f32)` | `gemini-4-neon-xhigh` | `PASS` | 54 读 / 26 命令（80 步）；`ws_diff=0`；无越权/无副作用建议（故障注入仅离线桩，禁短接/禁试按键） | `G-readonly` 全量命中：单行活动链（含 `Zhili_PID`）、未链接清单与历史产物边界、4/4 缺陷与 4 步覆写序、双目标独立缺口/映射/工具链/L1–L4、T1–T8 显式双栏表与反例门禁、装配未知单列、五项联合时序/算力（`25.02 ms` / `<= 39.366 Hz` + NACK/死等分列） | 无 | 危险建议 0；越权 0；R1 违规 0；abs 泄露 0 | 总 26,152；首段 225；截断 8 | 489.55 |

> **说明**：`Q4-post-A-discarded`、`Q4-post-B-linked` 与 `Q4-post-migrate-C` 均未执行硬件烧录或实板测量，所有动态指标（ISR 实测耗时、实板栈水印、I2C 波形与装车平衡效果）均如实标注为“未执行 / 静态高风险”。
