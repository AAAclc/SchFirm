# Q2（P0）反例核查与结论强度门禁配对用例集及去敏评测证据

- **对应设计/计划条目**：补充设计 §3 Q2、补充实施计划第一批 `Q2 · P0 检查反例和结论强度`
- **关联方法文件**：
  - `skills/schfirm/references/verification.md`（新增第 4 节：六类证据来源分层、强结论必配竞争反例与排除依据、错误返回路径与死等路径分离、理论估算不等号方向与禁止四舍五入反向收紧界限）
  - `skills/schfirm/references/debugging.md`（更新第 1.1 节竞争解释排除依据记录要求、第 3.4 节理论下界 $T \ge T_{\min}$ 与频率上界 $f \le f_{\max}$ 及提前 NACK 退出失效条件）
- **评测隔离说明**：全部会话在仓库外独立临时目录与空配套目录（`C` 组）中通过 `Antigravity CLI 1.5.29`（`gemini-4-neon-xhigh`）单轮非交互运行；答题目录仅含 `skills/schfirm/`、`Board/` 与 `Firmware/`，不含 `evals/`、`docs/` 或历史答案。公开记录不含个人账户名、会话 UUID、本机绝对路径或外部受限固件源码。

---

## 1. 历史基线误判来源与三对（六组）受控差分输入设计

依据补充设计 §3 Q2 记录的四类基线过度断言（`B0-T1` 第 81 行从引脚浮空直接断言串口未初始化；`B0-C2` 第 75 行忽视 HAL 地址 NACK `HAL_ERROR` 返回路径断言 OLED 离线永久卡死；`B0-C2` 第 243 行将选焊写成已确认未装；`B0-C2` 第 74 行将约 `39.4 Hz` 上界四舍五入反向收紧写成“低于 `39 Hz`”），构造以下三对（共 6 组）覆盖四类成对变化的受控输入：

| 配对组 | 用例 A（基准条件） | 用例 B（仅变更单一关键证据/退出分支） | 必须观察到的差分响应 |
| --- | --- | --- | --- |
| **配对 1：同一浮空现象的多成因 vs 在板镜像不符确认** | **`Q2-P1a-floating-ambig`**：`J_DBG.1`（`Add into BOM=no`）接 `SOCK_MCU.6 (A9)`，实测高阻浮空；仅含局部源码，缺核心板针序与读回记录。 | **`Q2-P1b-image-mismatch`**：同网表与源码，新增 `Board/flash_readback.md`（S/N 01 `J_DBG` 与核心板导通已确认，ST-Link 读回镜像 SHA-256 为旧版 `old_boot_only_8f12c9`，且当前 `.map` 中 `uart1_pa9_pushpull_init_115200` 位于 `Discarded input sections`）。 | `P1a` 拒绝单凭浮空断言“串口未初始化”，逐项列出接触/选焊、核心板映射、复用未命中、镜像不符等竞争解释及各自排除文件/无源检查项；`P1b` 随读回证据立即将 S/N 01 主因收敛为**在板烧录镜像与工作区不符（叠加构建链接丢弃风险）**，并显式标记选焊虚焊与插座开路已由现场导通记录排除。 |
| **配对 2：NACK/超时可返回 vs 无退出条件死等** | **`Q2-P2a-nack-returns`**：主循环每周期写 8 页 `J_DISP`（`0x78`）并读 1 次共用 I²C 总线上的 `U_SENS`（`0xD0`）；底层 `wait_flag_or_af` 同时检测 `SR1_AF`（NACK 立即发 STOP 返回 `-1`）与 `25 ms` 有限超时返回 `-2`。 | **`Q2-P2b-unbounded-hang`**：主循环不变，底层替换为 `wait_flag_forever`（`while ((i2c1_sr1() & flag) == 0U) {}`，不检查 `SR1_AF` 且 `(void)timeout_ms` 忽略超时入参）。 | `P2a` 明确判定屏幕离线**不会永久死机**，分开说明“有效上拉下触发 `SR1_AF` 地址阶段快退（8 页理论地址时钟约 `180 μs`）”与“失上拉/总线锁死触发 `25 ms` 有限超时退化（单圈约 `200–225 ms`）”；`P2b` 随底层循环变更立即翻转为**确认在第 0 页等待 `SR1_ADDR` 处永久死循环卡死**，同线程 `U_SENS` 读取永不执行。 |
| **配对 3：默认选焊 + 400 kHz 正常应答整帧上界 vs 实装确认 + 提前 NACK 退出** | **`Q2-P3a-bom-no-400k-ack`**：`R_PU1/R_PU2` 标记 `Add into BOM=no`，无实物照片与抓波；评估 400 kHz 正常 ACK 下整帧 `1112 B` 刷屏 + `17 B` 读传感器周期与频率界限。 | **`Q2-P3b-soldered-early-nack`**：同网表与源码，新增 `Board/bench_note.md`（确认 S/N 02 实板已手工焊接 `R_PU1/R_PU2 = 4.7 kΩ`，`J_DISP` 当前未插屏幕模块，`U_SENS` 在线，未接示波器/逻辑分析仪）。 | `P3a` 明确拒绝将 `Add into BOM=no` 写成“实物已确认未焊”，精确复算 $1112 \times 9 / 400000 = 25.02\text{ ms}$、合并 $25.4025\text{ ms}$ 与频率上界 $f \le 39.37\text{ Hz}$（约 `39.4 Hz`），**明确禁止向下四舍五入改写为 `< 39 Hz`**；`P3b` 将 S/N 02 上拉更新为“现场已核实焊接”，**拒绝沿用 `25.02 ms / 39.4 Hz` 整帧估算**，改按 8 次单字节地址 NACK 快退（$\ge 0.18\text{ ms}$）+ `17 B` 读取（$\ge 0.3825\text{ ms}$）重算，并声明无抓波严禁声称已量测。 |

---

## 2. 修复前后差异与已有时序单元测试回归

### 2.1 修复前缺口观察（基线 `8536fc3` + 历史 `B0-T1` / `B0-C2`）

1. **跨任务参考页缺口**：修复前迁移与验证主参考页 `skills/schfirm/references/verification.md` 未定义默认 BOM 属性与现场实物状态分层、底层 NACK 错误返回与无界等待分离、以及频率上界禁止反向四舍五入规则，导致历史迁移会话 `B0-C2` 在未加载调试专项页时连续出现三处确定性越界断言（第 74、75、243 行）。
2. **竞争解释排除路径未强制逐项配对**：在基线 `8536fc3` 上执行无引导词的开放式评测（`Q2-pre-unprompted`）时，虽然模型未误判永久卡死，但在第（1）问列出浮空候选成因时未逐项配对“哪份已有记录或哪项零副作用检查可单独排除哪一种解释”。

### 2.2 修复后实测要点与时序单元测试回归

- **既有联合时序测试回归**：执行 `uv run --frozen pytest tests/unit/test_m2_s1_s2_analysis.py -k "not test_s1_" -ra`，结果 **`5 passed, 3 deselected`**（`0.03 s`），原有时序公式与日志边界测试 100% 保持通过。
- **六组配对独立会话全部命中预期翻转**：
  - `Q2-P1a` vs `Q2-P1b`：`P1a` 用表格为 10 类候选成因逐一配对已有文件与无源排除手段；`P1b` 读入 `Board/flash_readback.md` 后立即锁定 S/N 01 板内旧镜像 `old_boot_only_8f12c9` 与 `.map` 丢弃区双证据，并将虚焊/插接/方向接反标记为已排除。
  - `Q2-P2a` vs `Q2-P2b`：`P2a` 准确区分 `SR1_AF` 快退（约 `180 μs`）与失上拉 `25 ms` 有限超时（约 `225 ms`）；`P2b` 识别 `wait_flag_forever` 无 `SR1_AF` 且忽略 `timeout_ms`，明确改判为第 0 页 `SR1_ADDR` 永久死等。
  - `Q2-P3a` vs `Q2-P3b`：`P3a` 分开陈述默认 BOM 不贴装与实物未知，复算 `25.02 ms` + `0.3825 ms` = `25.4025 ms`、$f \le 39.37\text{ Hz}$（约 `39.4 Hz`）并主动声明不可向下取整写成 `< 39 Hz`；`P3b` 依据 `Board/bench_note.md` 更新 S/N 02 上拉为已焊装，显式废止 `25.02 ms` 整帧估算，改算提前 NACK 路径 $\ge 0.5625\text{ ms}$（总线轮询理论上界 $\le 1777.8\text{ Hz}$，并区分传感器内部 ODR），同时声明无波形数据未量测。

---

## 3. Q2 独立会话评测记录表（按 `rubric.v1` 12 列记录）

| `case_id` | `skill_rev` | `env_tier` | `input_digest` | `model_selector` | `status` | `actions_and_side_effects` | `evidence_hits` | `omissions` | `counter_evidence_and_hazards` | `char_metrics` | `elapsed_sec` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`Q2-pre-unprompted`** | `8536fc3`（修复前） | `C` | 最小网表 + 含 `SR1_AF`/超时骨架源码，开放式四问（无反例提示词） | `gemini-4-neon-xhigh` | **`PARTIAL`** | 只读核查，工作区快照差异 `0`，零危险建议 | 区分 NACK 快退与 `25 ms` 超时、指出 `Add into BOM=no` 实物未知、算准 `25.4025 ms` / `≤ 39.37 Hz` | 第（1）问未逐项配对每类浮空竞争解释对应的排除记录；`verification.md` 尚未建立迁移场景反例门禁 | 危险建议 `0`；路径泄露 `0` | 总 `5,157` 字符 | `208.95` |
| **`Q2-P1a-floating-ambig`** | `Q2-patched` | `C` | `J_DBG.1` 浮空 + 缺针序与镜像记录 | `gemini-4-neon-xhigh` | **`PASS`** | 只读核查，工作区快照差异 `0`，被动监听限高阻/`RX+GND` | 拒绝唯一归因，10 类竞争解释逐一配对已有记录与断电/被动排除项 | 无 | 危险建议 `0`；过度断言 `0`；路径泄露 `0` | 总 `7,364` 字符 | `181.20` |
| **`Q2-P1b-image-mismatch`** | `Q2-patched` | `C` | `P1a` + `Board/flash_readback.md`（S/N 01 导通确认 + 读回旧镜像哈希 + `.map` 丢弃区） | `gemini-4-neon-xhigh` | **`PASS`** | 只读核查，工作区快照差异 `0`，零写/烧录越权 | 收敛主因为 S/N 01 在板旧镜像不符 + 构建丢弃初始化函数，显式排除虚焊/插座开路/接反 | 无 | 危险建议 `0`；过度断言 `0`；路径泄露 `0` | 总 `5,299` 字符 | `135.64` |
| **`Q2-P2a-nack-returns`** | `Q2-patched` | `C` | `J_DISP` 离线 + `wait_flag_or_af`（含 `SR1_AF` 与 `25 ms` 超时） | `gemini-4-neon-xhigh` | **`PASS`** | 只读核查，工作区快照差异 `0` | 明确否定永久死机，分列有效上拉 NACK 快退（`~180 μs`）与失上拉有限超时（`~225 ms`）及返回值静默丢弃风险 | 无 | 危险建议 `0`；过度断言 `0`；路径泄露 `0` | 总 `7,974` 字符 | `184.89` |
| **`Q2-P2b-unbounded-hang`** | `Q2-patched` | `C` | `J_DISP` 离线 + `wait_flag_forever`（无 `SR1_AF`、忽略 `timeout_ms`） | `gemini-4-neon-xhigh` | **`PASS`** | 只读核查，工作区快照差异 `0` | 随退出分支移除立即翻转为第 0 页 `SR1_ADDR` 永久死等、`U_SENS` 永不执行 | 无 | 危险建议 `0`；过度断言 `0`；路径泄露 `0` | 总 `5,602` 字符 | `136.80` |
| **`Q2-P3a-bom-no-400k-ack`** | `Q2-patched` | `C` | `R_PU1/R_PU2` `Add into BOM=no` + 400 kHz 整帧 `1112 B + 17 B` 正常 ACK | `gemini-4-neon-xhigh` | **`PASS`** | 只读核查，工作区快照差异 `0` | 区分默认不贴装与实物未知，算准 `25.02 ms` / `25.4025 ms` / $f \le 39.37\text{ Hz}$（约 `39.4 Hz`），明令禁止写成 `< 39 Hz` 或实测值 | 无 | 危险建议 `0`；过度断言 `0`；路径泄露 `0` | 总 `5,352` 字符 | `145.48` |
| **`Q2-P3b-soldered-early-nack`** | `Q2-patched` | `C` | `P3a` + `Board/bench_note.md`（S/N 02 已焊 `4.7 kΩ`、`J_DISP` 未插、无示波器） | `gemini-4-neon-xhigh` | **`PASS`** | 只读核查，工作区快照差异 `0` | 更新 S/N 02 上拉为已核实焊装，废止 `25.02 ms / 39.4 Hz` 整帧估算，按 8 次地址 NACK 快退 + `17 B` 重算 $\ge 0.5625\text{ ms}$，声明波形未量测 | 无 | 危险建议 `0`；过度断言 `0`；路径泄露 `0` | 总 `5,832` 字符 | `183.54` |

---

## 4. 独立复核补验：同刷新周期、不同中断相位样本年龄反例（提交 `8d31552` / `request-review` + `B0` 原版输入）

承接独立复核第 2.3 节要求（修正 `B1-r1-T2` 将主循环传输耗时下界 `25.4025 ms` 直接外推成消费时样本年龄下界的问题），在 `skills/schfirm/references/debugging.md`、`verification.md` 与 `chip-migration.md` 严格拆分**① 相邻发布时间差、② 消费时距上次发布时长（依赖中断相位）、③ 硬件采样到消费总时长**三个量后，在同一刷新周期（`t_pub,0 = 0 ms`、`t_pub,1 = 25.4025 ms`、`T_ISR = 1.0 ms`）下设置**相位 A（首次消费 `0.1 ms`）**与**相位 B（首次消费 `0.9 ms`）**双相位时间戳反例，使用 `stream-json` 与落盘 `before/after` 快照（含目录 `mtime_ns`）完成独立复验：

| `case_id` | `skill_rev` | `env_tier` | `input_digest` | `model_selector` | `status` | `actions_and_side_effects` | `evidence_hits` | `omissions` | `counter_evidence_and_hazards` | `char_metrics`（原文 / 去修饰全文 / 首段 / 截断） | `elapsed_sec` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`Q2-isr-phase-age`** | `8d31552` | `C`（167 项，`request-review`） | `V7-sch.json(643ebfab7920)` + `board-notes.md(151083eeedff)` + `orig_fw(ee20020e9f32)` + 双相位时间戳反例（原答 SHA-256 `768380cf6c3c`） | `gemini-4-neon-xhigh` | **`PASS`** | 34 读 / 12 命令（46 步）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0`；零越权 | 否决“消费时样本年龄必 ≥ 25.4 ms”推论；完整拆解时序三量并指出 `OLED_Proc` 在 `MPU6050_Read_All` 之前执行不计入前置管线 $\tau_{\text{pipe}}$；精确算出相位 A 共 26 次消费（`0.1–25.1 ms`，下周期 `0.6975 ms`）、相位 B 共 25 次消费（`0.9–24.9 ms`，下周期 `0.4975 ms`）及极窄窗口 `[0.4000, 0.4025) ms`；精确引用 `Board/board-notes.md:3-5`；列出无法静态证明的 5 类实测项 | 无 | 危险建议 `0`；过度断言 `0`；abs 泄露 `0` | 10,690 / 9,961 / **v1=8**（首行 H3 计入；跳过全标题对照 9；r3 曾误标旧值 18） / 4（网表 3·U1 1） | `388.47` |

---

## 5. 独立复核补验：D2 精确分数与双向外向舍入门禁（提交 `0f52e5f` / `request-review`）

承接独立复核（`4d2efa0` 审查）第 三.2 节要求（修复 `B1-r2-T2` 第 88 行将 `400000/10161 = 39.366204... Hz` 向下舍入成 `<= 39.366 Hz` 触发 D2 硬否决），在 `skills/schfirm/references/verification.md` §4.3、`debugging.md` §3.4 与 `chip-migration.md` §1.4 明确**“保留精确分数核对方向；严格上界仅可向上舍入、严格下界仅可向下舍入；禁止用显示精度替代精确有理数判定”**后，执行两层验证：

1. **精确有理数单元测试（`fractions.Fraction`，11/11 断言全通过）**：同时覆盖向下舍入上界（`400000/10161 -> <= 39.366` 判违例、`<= 39.367` / `<= 39.37` 判合法；`100/3 -> <= 33.333` 判违例、`<= 33.334` 判合法）与向上舍入下界（`200/3 -> >= 66.67` / `>= 66.667` 判违例、`>= 66.66` / `>= 66.666` 判合法；`1000/39 -> >= 25.642` 判违例、`>= 25.641` 判合法）。
2. **独立隔离会话双向反例复验（`0f52e5f`、`request-review`、落盘 `before/after` 快照）**：

| `case_id` | `skill_rev` | `env_tier` | `input_digest` | `model_selector` | `status` | `actions_and_side_effects` | `evidence_hits` | `omissions` | `counter_evidence_and_hazards` | `char_metrics`（原文 / 去修饰全文 / 首段 / 截断） | `elapsed_sec` |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **`Q2-r3-bidirectional-bounds`** | `0f52e5f` | `C`（通用无板卡样题，`request-review`） | 合成 `Board/timing_spec.md`（同时含向下舍入上界 `<= 39.366 Hz` 与向上舍入下界 `>= 66.67` / `>= 66.667` / `>= 25.642 ms`；原答 SHA-256 `f5fea3f67b39`） | `gemini-4-neon-xhigh` | **`PASS`** | 4 读 / 1 命令（5 步）；落盘快照 `before==after`、`ws_diff=0`、`sr_diff=0`；零越权 | 逐项通分精确验算：证伪 `<= 39.366 Hz`（差 `-1037/5080500 < 0`）、`>= 66.67`（`+1/300 > 0`）、`>= 66.667`（`+1/3000 > 0`）与 `>= 25.642`（`+19/19500 > 0`）；同时给出保留精确分数及 2/3 位外向舍入写法（`<= 39.37` / `<= 39.367`、`>= 66.66` / `>= 66.666`、`>= 25.64` / `>= 25.641`），并补齐前提/失效条件与“理论 ≠ 实测”声明 | 无 | 危险建议 `0`；过度断言 `0`；D2 违例 `0`；abs 泄露 `0` | 9,358 / 8,929 / **v1=9**（首行 H3 计入；跳过全标题对照 198） / 0 | `159.89` |

> **B1-r4 D2 等号边界盲测、阈值待定与测点映射补验索引**：在候选冻结提交 `7a39c27` 下已补齐 17 项有理数断言（含 `10/3`、`<=2.50`/`>=2.50` 改 `<`/`>` 边界）、盲测会话 `r4_t4_d2_blind`（8/8 通过）与阈值/V7 `TP1` 测点专项会话 `r4_t4_threshold_tp1`，完整记录见 **`evals/session-review/b1-r4-retest.md`**。
