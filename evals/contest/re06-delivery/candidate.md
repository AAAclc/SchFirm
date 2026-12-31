# 图码直通 · B6 最终候选与离线复现记录（RE06 之后）

2026-12-30 · [方法演进](method-diff.md) · [12 组正反例](cases.md) · [三轮盲测结果](blind-results.md) · [B3 原候选](../ap10-autonomous/candidate.md#freeze)

**当前采用 B6。** 在两道不同的只读交付题中，B6 各答对 10/11 项，分别比同题对照多答对一项，验证页也最短。两场仍有遗漏，[原定判据](blind-results.md#decision)尚未满足。B6 的端到端自主返工、实板时限、L3/L4 和 CubeMX 实际生成均未在这组对照中验证。

<a id="freeze"></a>

## 1　候选身份与体量预算

B4 与 B6 的封存清单各含 262 个文件。仅有 2 个文件变化，即 [验证页](../../../skills/schfirm/references/verification.md)第 18、63 行和[输入清单](../fixtures/inputs.json)第 78 行的对应摘要，其余 260 个文件相同。清单登记的 27 项当前输入中，验证页变化，另 26 项不变。3 项审阅输入均未变。

[公开提交 080785b](https://github.com/AAAclc/SchFirm/tree/080785bddf54259b890133073a568b6282d1355c)含 293 个跟踪文件，其中 262 个与 B6 封存清单逐字节相同，另有 31 份 Markdown 文件。从该提交重打两包与下表相符。[安装页](../install.md#b6)列出复现命令，并将后续 README 修订引起的 wheel 摘要变化单列。

### 1.1 体量演进（UTF-8、无 BOM、LF、含文末换行）

| 候选 | `SKILL.md`（字符 / 字节） | `verification.md`（字符 / 字节） | 相对 B4 变化 | 说明 |
| --- | ---: | ---: | ---: | --- |
| B3 | 6,096 / 12,790 | 8,363 / 20,659 | — | AV09 冻结对照 |
| B4 | 6,094 / 12,724 | 8,277 / 20,405 | 基线 | RE05 冻结对照（RE06 严格确认 3/3） |
| B5 | 6,094 / 12,724 | 8,274 / 20,404 | −3 / −1 | DC05、DC06 各 9/11 |
| **B6（采用）** | **6,094 / 12,724** | **8,272 / 20,398** | **−5 / −7** | DC06、DC07 各 10/11，分别漏 A06、A09 |
| B7（未采用） | 6,094 / 12,724 | 8,274 / 20,402 | −3 / −3 | DC07 为 9/11 |

### 1.2 B6 完整 SHA-256 摘要

| 产物或文件 | SHA-256 | 相对 B4 变化 |
| --- | --- | --- |
| `skills/schfirm/SKILL.md` | `c071d9cc43a769c0d21d37e6dd76c0a0b2ce664bd218f6ac85675b32afbeba36` | 逐字节不变 |
| `skills/schfirm/references/verification.md` | `e547a5f9cb23085481bf01f025b54a2086d33417627174167c3eb2e92a15fe78` | 仅第 18、63 行两段更新 |
| `evals/contest/fixtures/inputs.json` | `04a0a6e7cb802a8327d79ccb949e2a184ac8aa9fe33eca77f556183210cbdec9` | 仅第 78 行验证页摘要更新 |
| 公开候选清单（262 项） | `7fae9c4b6f4c7311e942cb8074eae64e57a9b275713a25232ef4286b28984c2e` | 仅上述 2 项变化 |
| 核心包 `schfirm-core-0.1.1.zip`（37 项，487,336 B） | `5d4690a7c8a5aa3d46c16935c86e70b9b4c46764d943820d83bee3c95425937d` | 仅 `verification.md`、`inputs.json`、`SHA256SUMS` |
| 独立包 `schfirm-skill-0.1.1.zip`（18 项，135,756 B） | `45a3ffd6d5cf0871b2709da4f985a027d69cd0d97f29570676cf842fbf5e5dd3` | 仅 `verification.md`、`SHA256SUMS` |
| 内置 wheel `schfirm-0.1.1-py3-none-any.whl` | `d6c82a26d9eef2fcae0582acaf9d226a3049641a8452fab8e8a9cf84585c2ea6` | 与 B3/B4/B5 逐字节一致 |

---

## 2　离线回归与双包核验

下表记录封存候选的离线验收。复现环境为 CPython 3.12.15、锁定依赖和独立干净副本，设置 `UV_OFFLINE=1`、`UV_PYTHON_DOWNLOADS=never`、`PYTHONDONTWRITEBYTECODE=1`。公开提交的补充复验见[目标验收表](../../../ACCEPTANCE.md#b6)。

| 检查项 | 结果 | 核对要点 |
| --- | --- | --- |
| 冻结红检 / 绿检 | 红检 `rc=1` → 绿检 `rc=0` | 保留旧清单时仅 `skills/schfirm/references/verification.md` 失配，更新该项后恢复通过 |
| 定向回归集 | **106 passed**（`rc=0`） | 106 项测试全名与状态等同 B3/B4/B5，且为默认集严格子集（不累加计数） |
| 公开 Dock V2 构建 | 配置与编译均 `rc=0` | Arm GCC 13.3.1 + STM32CubeF1 1.8.7；FLASH `9,156 B`（13.97%）、RAM `1,648 B`（8.05%，`text=9148, data=8, bss=1640`） |
| Ruff 静态检查 | `All checks passed!`（`rc=0`） | 覆盖 `src`、`tests`、`evals/contest/bench` |
| 默认全量 pytest | **333 passed, 7 skipped, 7 deselected**（`rc=0`） | 340 项逐名、状态与 7 项跳过理由等同 B3/B4/B5；`test_dock_v2_elf` 为 `PASS` |
| 双包结构与篡改拒绝 | 通过（核心 37 项 / 独立 18 项 / 共用 16 项） | 外部 `.zip.sha256`、ZIP CRC、内部 `SHA256SUMS`、许可文件及 wheel `RECORD` 全过；篡改验证页后两种打包均 `rc=1` 拒绝且零输出 |
| 仓库外离线安装 | 核心 CLI 与独立无 CLI 脚本均通过 | 核心包完成原生 Dock V2 查询与 PUB-1 比对；独立包确认无 `schfirm` CLI 后以 `python -I -B -S` 通过全部只读脚本；解包文件零改动 |

7 项跳过理由与历史基准完全相同：本机历史平衡车日志/IOC 2 项、缺少授权私密压缩包 `PID_Project_Balance_Car.zip` 5 项；7 项 `cubemx_e2e` 按默认策略未选。
