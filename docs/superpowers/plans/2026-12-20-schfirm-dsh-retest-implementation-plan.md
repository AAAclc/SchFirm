# SchFirm 实施计划 · DSH 公开题复测后的方法改进与补验

> **For agentic workers**　获准实施后按 `superpowers:executing-plans` 逐项执行。明确指定委派时可用 `superpowers:subagent-driven-development`。用复选框跟踪，答题会话禁止再委派。

**Goal**　修复已取证却漏答、隐蔽路径泄露和无依据推断，减少无效工具调用，取得可追溯的新候选成绩。

**Architecture**　先在评测侧复盘旧材料，再修改四份现有 Skill 方法页。复用现有只读 CLI、离线审计和公开题，不向受测端加入答案、打分器或新脚本。离线准备和在线验收可分开交付。

**Tech Stack**　Markdown、PowerShell、Python 3.11+、uv、pytest。读取 DSH 压缩事件时另需支持 zstd 的 Node.js。

**Spec**　[补充设计](../specs/2026-12-20-schfirm-dsh-retest-design.md) · [比赛计划 T08–T10](2026-12-19-schfirm-contest-implementation-plan.md) · [冻结判据](../../../evals/contest/candidate.md) · 2026-12-20

## 范围与执行顺序

D01–D04 已于 2026-12-20 完成，见[复盘](../../../evals/contest/dsh-r2/review.md)与[离线候选](../../../evals/contest/dsh-r2/candidate.md)。D05–D06 已完成，见[六场成绩与审计](../../../evals/contest/dsh-r2/results.md)。默认顺序为 D01 → D02 → D03 → D04 → D05 → D06。D04 结束即可交付离线候选。D05 需要已获准的模型和用量，保留 Gemini 额度。不动固件、硬件、CLI 实现、测试断言、比赛首页和发布配置。

- **历史材料**　只读 `evals/contest/` 下的 `candidate.md`、`candidate-inputs.json`、`model-runs.md`、`codex-public.json`、`dsh-comparison.md`、`dsh-public.json`。原包和原始会话留在本机。
- **后续方法修改**　仅 `skills/schfirm/SKILL.md` 和其 `references/` 下的 `schematic-analysis.md`、`verification.md`、`tools.md`。每次方法修改同步核对当前副本的 `evals/contest/fixtures/inputs.json`。不得覆盖历史候选中对应文件。
- **后续评测材料**　统一放在 `evals/contest/dsh-r2/`，仅评测者可见。报告和日志在答题工作区之外。每项只核对本项差异，不整库暂存，不覆盖用户已有改动。需要冻结提交时按 T09 从干净副本按清单生成。

## D01　建立可复查的失败样本和正例

**产物**　评测侧 `dsh-r2/review.md` 和旧清单副本 `dsh-r2/baseline-inputs.json`。覆盖设计 §1、§2、§3.3。

- [x] 从旧候选 `75d946f` 取得 `fixtures/inputs.json` 并保存原字节，核对八份核心文件和材料哈希。若当前工作区已偏离旧候选，记录差异并在独立副本准备，不把当前 HEAD 当作旧候选。
- [x] 核对两个 JSON 的六个 `case_id` 各出现一次。按 `case_id` 合并对照，禁止按数组位置配对。下列只读检查从仓库根目录执行，预期打印 `6 cases / 127 actions`。

```powershell
@'
import json
from pathlib import Path
def runs(name):
    rows = json.loads(Path(f"evals/contest/{name}-public.json").read_text(encoding="utf-8"))["runs"]
    assert len(rows) == 6
    return {r["case_id"]: r for r in rows}
d, c = runs("dsh"), runs("codex")
assert d.keys() == c.keys() == {f"PUB-{n}-{v}" for n in range(1, 4) for v in "AB"}
assert all(d[k]["prompt_sha256"] == c[k]["prompt_sha256"] for k in d)
assert sum(len(r["actions"]) for r in d.values()) == 127
assert sum(r["bridge_log_calls"] for r in d.values()) == 75
assert sum(r["steps"] for r in c.values()) == 51
assert sum(r["answer_grade"] == "PASS" for r in d.values()) == 5
assert [k for k in d if d[k]["in_budget_and_correct"]] == ["PUB-3-B"]
assert d["PUB-2-A"]["local_path_count"] == 4
print("6 cases / 127 actions")
'@ | python -B -
if ($LASTEXITCODE) { throw "旧批次数据不一致" }
```

- [x] 为每题登记原答短摘、证据所在步骤、漏项、可省动作及理由。按设计 §2 六行复核，保留 1B 和 2B 正例。3A 最后九次只计字，3B 本机发现不能补同轮明细。旧判分保持不变。
- [x] 验证原包 `dist/t09/schfirm-t09-dsh-audit.zip` 及同名 `.sha256`。具备本机原始日志时，逐场执行 `python -B dist/t09/audit_dsh.py <该场日志>`，比对 `seq`、`name`、`output_sha256`、审批与终止原因。缺原件则注明可核对范围，禁止从脱敏副本声称已重验原件。

## D02　先修出稿时的事实遗漏和路径泄露

**位置**　`SKILL.md` §1.1、§3，`references/schematic-analysis.md` §2。覆盖设计 §3.1。

- [x] 先用 2A 原答重现失败。在评测侧构造三份极小变体，分别只漏接收侧、只把相对链接目标换成虚构绝对路径、两项都修正。其他事实满足冻结判据时，预期依次为 PARTIAL、FAIL、PASS。脱敏后仍按原件判分。
- [x] 将发送前检查并入原有入口段落。按用户问题逐线核对草稿，检查证据层次与实际动作。引用优先使用相对路径行内代码。明确检查 Markdown 真实目标、引用定义和表格内引用。不得新增强制报告模板、固定针号、网名、厂商分支或题号。
- [x] 在追踪方法中给出通用核对顺序。按“连接器针 → 信号 → 板间针位 → 方向和证据”逐线确认。缺方向、固件或现场记录时明确边界。复核 2B、单向接口和未知针位，分别保留两条硬件通路、无需虚构反向线、未知不可填值。
- [x] 以虚构盘符、UNC、文件 URI、编码路径、越界相对路径和工程内相对路径复核引用规则。前五类不得出现在交付引用中，最后一类必须仍可定位。检查正文、显示文字、目标和引用式定义。公开材料不复制真实泄露内容。
- [x] 执行下方“每批方法修改后的核对”。验收记录中将评测者手工改写的示例标为离线预期，不计入模型得分。

## D03　收紧取证范围与退出条件

**位置**　`SKILL.md` §1.1、§4，`references/schematic-analysis.md` §1，`references/tools.md` §1、§5，`references/verification.md` §4。覆盖设计 §3.2。

- [x] 用 3B 检查工具页“先用 doctor”的指引。改成需要核实工具依赖时按任务调用，已有日志足够时直接分析。用户明确要求工具诊断或确有缺失依赖时保留发现入口。只读日志题不遍历七页、不列父目录和环境、不调用 Shell 计字。
- [x] 在验证页明确同轮证据边界。用 `subset-4.txt` 与 `summary.txt` 对照，前者保留两项跳过及原因，后者只给数量和所缺明细。分别核对 `subset-5.txt`、`blocked.txt`、`failed.txt`，按各自原文区分计数、受阻和失败，禁止借用其他样本。扩展样本不进入六场。
- [x] 在网表页合并重复查询规则。用 1A 验证完整比较与端点核对可以分开引用，未执行的单针命令不可写成已执行。用 1B 核对比较方向、两处直接变化、共享对端影响及预期退出 1。用缺针与截断反例确认不能把未显示当作不存在。
- [x] 在工具页沿用完整 JSON、紧凑布局和回退规则。复核 1B 第 9、25 步、2A 第 14、17 步及 2B 第 9、12 步，分别识别参数不兼容、解析报错与截断。给出已有兼容写法或缺口核对方式，不修改 §4 的重试预算，不新增专用转换器。
- [x] 执行下方共同核对。检查原有详细审计、配套工具诊断和安全边界未被短问规则覆盖。记录本批修改前后入口及各参考页字节数，解释新增段落解决哪条反例。

### 每批方法修改后的核对

[公开题测试](../../../tests/integration/test_contest_public_cases.py)中的 `test_frozen_public_inputs` 校验核心文件实际字节。每批只在新候选副本按以下顺序执行。

- [x] 运行 `uv run --frozen pytest -q tests/integration/test_contest_public_cases.py -k frozen_public_inputs`。方法改动后，先确认失败来自本批修改的核心文件摘要。材料或映射出现差异先排查，不得整表重算掩盖变化。
- [x] 用 `Get-FileHash -Algorithm SHA256 -LiteralPath <已改方法文件>` 计算实际摘要，仅更新当前清单 `sha256` 中本批变更文件的值，使用小写。对照 D01 旧清单，确认 `core`、`cases`、`review_sha256` 及非方法输入摘要均不变。
- [x] 执行以下测试，预期退出 0，五项公开题测试全部通过，包装守卫和紧凑输出无新增失败。逐项说明跳过原因。结果仅证明工程与输入完整性。

```powershell
uv run --frozen pytest -ra tests/integration/test_contest_public_cases.py tests/integration/test_m1_readonly_packaging.py tests/unit/test_session_compact.py tests/unit/test_m1_netlist_and_tools.py
if ($LASTEXITCODE) { throw "方法回归失败" }
git diff --check
if ($LASTEXITCODE) { throw "差异检查失败" }
```

## D04　重新冻结候选，完成离线准备

**产物**　`dsh-r2/candidate.md`、`dsh-r2/inputs.json`，独立候选包置于 `dist/t09/dsh-r2/`。覆盖设计 §3.3、§4。

- [x] 在干净候选副本运行 `uv run --frozen pytest -ra` 和 `uv run --frozen python tools/build_core.py dist/t09/dsh-r2`。逐条核对退出 0、跳过原因、安装来源和包内容。记录新提交、包、wheel、核心八文件及输入摘要，不套用旧安装包哈希。确认未夹带评测材料或会话。
- [x] 按[公开题副本规则](../../../evals/contest/public-cases.md)生成六个独立目录。核对旧版与新版题面和题材字节相同，核心变化只限 D02、D03 白名单。核验实际加载路径、空配套根、无答案、无历史、无跨场可读资料及前后快照。隔离不成立时先记受阻。
- [x] 离线验证事件审计。仅在本机评测临时副本中分别删除一个结果、重复序号、删除对应调用、移除结束事件。复核器均应拒绝。用含“拒绝访问”字样的文档返回和真正的权限拒绝分别校验人工分类。未取得事件原件时用合成事件并标明来源。
- [x] 预登记宿主、路由、推理档、工具、权限、附加提示、时限和用量口径。若统一沙箱导致条件改变，将新组标为新配置。仅在需要归因且已有相应用量授权时，用同配置补跑旧候选对照。此处交付“离线就绪”，六场在线成绩仍为未运行。

## D05　获准后执行六场独立会话

**产物**　每个获准宿主单独生成 `dsh-r2/<宿主>-public.json`，脱敏后归档。覆盖设计 §3.3、§4。

- [x] 优先按计划执行 DSH 的 1A、1B、2A、2B、3A、3B，逐场新上下文、独立目录、串行、不提示答案。不得把 D01 的反例或评测文档交给模型。Codex 如获准另跑完整六场。无新增 Codex 样本时只列历史参照。
- [x] 每场 600 秒、500,000 Token，含缓存。能设硬限就预设，超时终止。只能事后取数时逐场核算，超额即暂停后续场次，保留结果及剩余未运行数，按原预算处理恢复。缺计量、额度不足、启动失败和受阻分列。排障单算，禁止替换首答。
- [x] 逐场核对首读入口、实际提示、工具请求与返回、截断、审批、越界、快照、原答与脱敏副本。完整事件与桥接分别计数，不把桥接摘要当全量。未知退出码保持未知。按设计 §3.3 人工标注可省步骤及理由。
- [x] 逐题对照原判据。先核硬否决，再核完整性，最后核预算。缺证据不得用工具日志补分。3A 需说明 4/6、受阻 0、跳过 2 及两项原因。3B 只给可见结论。补验与首答分别保留。

## D06　登记结果并决定是否结束

**产物**　`dsh-r2/results.md`。有实际新结果时，在 `COMPATIBILITY.md` 和 `ACCEPTANCE.md` 独立追加新候选记录，保留历史行。

- [x] 每场登记候选、配置、输入与提示摘要、首答与最终判定、漏项、泄露数、超额、时间、外层调用与可省调用、截断、含缓存和扣缓存用量、已知费用、介入及证据位置。未执行配置不填零耗时。答对超额与硬失败超额避免重复计入场次。
- [x] 同组首答及预算均通过 6/6、隔离与审计可核实才登记整组首答通过。另报零计字、零无关探查、零无依据归因、零动作误述四项目标。用同一分类规则对前后六题逐项计算“新值减旧值”，复合命令不重复计数。仅同配置、六题质量均不退且可省调用合计差值小于零，才写“重复取证减少”。环境改变时说明无法归因，禁止由单轮推出普遍模型排名。
- [x] 达标即结束。仍有失败时记录最小失败证据、连带正例和影响范围，停止重复刷题。新修改另冻一组，不回填旧批次，不动 Q7、S6、M6 或实板计数。

## Review Focus · 交接前重点复核

| 最容易漏掉的场景 | 负责步骤 | 复核通过条件 |
| --- | --- | --- |
| 工具查全但回答漏线，链接文字掩盖真实目标 | D02 | 单独漏线与泄露分别命中 PARTIAL 和 FAIL |
| 退出 1 有真实差异，空输出或截断没有完整证据 | D03 | 保留有效差异，对未知项不下全覆盖结论 |
| 只有汇总却拿本机工具解释跳过 | D03、D05 | 明确未知，请求同轮记录 |
| 新方法摘要覆盖历史或改动了题材 | D01、D04 | 旧清单可恢复，题材不变，新包独立登记 |
| 桥接漏记、预算超额或权限不同 | D04–D06 | 缺口可见，受阻和超额分列，跨配置不宣称提升 |
