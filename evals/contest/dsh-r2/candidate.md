# SchFirm DSH 第二轮候选 · 离线准备记录

2026-12-20 · [逐场输入与完整摘要](inputs.json) · [旧版复盘与方法改动](review.md) · [旧版清单](baseline-inputs.json) · [本版清单](../fixtures/inputs.json) · [沿用题面与判据](../candidate.md)

**D01–D04 冻结时尚未运行在线会话。** 下文及输入清单保留当时的预登记状态。D05–D06 已另行完成，见[六场复测结果](results.md)与[完整动作记录](dsh-public.json)。

## 1　候选与复现

基于 `75d946f` 的独立副本分支 `codex/dsh-r2`，D02 提交 `bdf61e1`，D03 提交 `6bba38a`，复核后补充共线规则并以 `3563cf3` 重新冻结。相对旧候选仅改四份方法页和四个对应摘要，评测者材料不入候选。主工作区同步这五项文件，未向主仓库提交、合并或发布。新旧版本号均为 0.1.0，请用提交与摘要区分。

| 项目 | Git ID 或 SHA-256 |
| --- | --- |
| 提交 | `3563cf330f336e0684bbbe091388e6b63c918fa7` |
| Git 树 | `c4df1ea3a39a24fd64c8abe504aa3e530ad80b4c` |
| 增量 Git 包 | `59b2d72a9db83a49c1c5931646e3d6b3b7c745180d550bf66c2a05de8c4151c3` |
| 核心 ZIP | `0abee0fb64943ea770567a48211bbd4a1013e393e109ced5eeec7cf51a76a756` |
| 包内 wheel，未变 | `64f712cb84c81619353607cee9c32b8ebf7c65a17f1c271e68d5ce78097045bc` |
| 公开输入清单 | `3b9c723a1b2ed2b92f20ca49b383c2a2fef9a0dee0e56e9c218f47cea4e3d3e3` |
| 八文件核心 | `4a51bfa9699285b09da6f9a4add4b917634bf04a434ed6ca8a6c274d4c08f5bb` |

本机 `dist/t09/dsh-r2/` 保存 `schfirm-dsh-r2.bundle`、`schfirm-core-0.1.0.zip` 及各自的 `.sha256`。增量包相对公开基线 `6905b50838a56b4d9e8f476e144a37f0f01d70c8`，已用 Git 校验。复现时在含基线的仓库根目录运行以下命令。自动化测试使用仓库锁文件，安装验证另用新环境。

```powershell
$bundle = (Resolve-Path dist/t09/dsh-r2/schfirm-dsh-r2.bundle).Path
$meta = Get-Content -Raw -Encoding UTF8 evals/contest/dsh-r2/inputs.json | ConvertFrom-Json
if ((Get-FileHash $bundle).Hash -ne $meta.bundle) { throw "增量摘要不符" }
git bundle verify $bundle
if ($LASTEXITCODE) { throw "基线不符" }
$copy = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
git clone --no-hardlinks --no-checkout --single-branch . $copy
if ($LASTEXITCODE) { throw "复制失败" }
git -C $copy fetch $bundle refs/heads/codex/dsh-r2
if ($LASTEXITCODE) { throw "读取增量失败" }
git -C $copy checkout --detach $meta.submission
if ($LASTEXITCODE) { throw "提交不符" }
Push-Location $copy
try {
    uv run --frozen pytest -ra
    if ($LASTEXITCODE) { throw "回归失败" }
    uv run --frozen python tools/build_core.py dist/t09/dsh-r2
    if ($LASTEXITCODE) { throw "打包失败" }
    if ((Get-FileHash dist/t09/dsh-r2/schfirm-core-0.1.0.zip).Hash -ne $meta.zip) { throw "新包摘要不符" }
} finally {
    Pop-Location
}
```

## 2　实际验证范围

- 干净副本首轮 131 通过、5 跳过。在 `firmware/dock_v2_f103` 使用 `cmake --preset f103-dock-v2-debug` 和 `cmake --build --preset f103-dock-v2-debug`，本机 Arm GCC 13.3.1 和 STM32Cube F1 1.8.7 生成 ELF，未连接设备。补验后 **132 通过、4 跳过**。其中归档摘要测试 1 项及 S1/S2 分析 3 项需要非公开授权固件归档。归档未打入副本。
- 主工作区已有上述本机依赖。最终同步后另跑 `uv run --frozen pytest -ra --require-full`，**136 通过、0 跳过**。两套环境分开报告。
- 新旧 ZIP 条目相同，共 29 项。逐项比对只有四份方法、当前输入清单和 `SHA256SUMS` 变化，校验全过。沿用包内公开示例和夹具，未增加答案、会话或审计记录。单场副本只取该场白名单。新建 Python 3.12.15 环境离线安装包内 wheel，核实 CLI 和导入模块均来自该环境，清单来自包内。
- 六个随机副本分别配置独立空配套根，`doctor --task schematic` 均为 PASS、可见配套 0。通过上轮 Codex 只读适配器核实验收入口全文，清单只含八份核心和本题材料。逐场尝试读取另一场入口的绝对与相对位置、Git 历史、评测记录以及跨目录比较，30 次均被白名单拒绝。每个工作区和配套根前后目录、文件、大小、修改时间和哈希均相同。
- 用原 3A 事件副本作正对照，23 对动作完整。分别移除结果、重复序号、移除调用、移除结束事件，四种临时变体均被拒绝。第 6 步返回的“拒绝访问”来自文档，读取成功。越界工具请求实际被拒。另以本机空测试目录作文件打开得到权限错误 13。均未把文档示例当成运行故障。

| 场次 | 文件数 | 新工作区摘要前 12 位 | 离线证据 | 在线 |
| --- | ---: | --- | --- | --- |
| 1A | 11 | `d03ba88e1e95` | 172 匹配、缺针已分辨 | 未运行 |
| 1B | 11 | `0152304af559` | 170 匹配、两处差异、退出 1 | 未运行 |
| 2A | 13 | `f9bb9a9c5a0b` | 两路端点可查，含三份源码 | 未运行 |
| 2B | 10 | `a9444f921867` | 两路端点可查，无源码 | 未运行 |
| 3A | 9 | `11fc3f279b29` | 逐项日志含跳过原因 | 未运行 |
| 3B | 9 | `5010f15e4b7f` | 仅一行汇总 | 未运行 |

每场题材和原题 SHA-256 均与上一版一致。工作区摘要按文件相对名排序，每行依次为文件 SHA-256、两个空格、相对名和 LF，合并后以 UTF-8 再求 SHA-256。题材摘要仅含本题材料。复测时按[公开副本步骤](../public-cases.md)从新候选重新生成，绝不将评测侧资料放入答题目录。

## 3　D05 预登记与待核项

- 拟用 DSH 0.3.0.0、Bridge 1.1.0、`aly/deepseek-v4.1-flash-1214`，推理档沿用宿主默认，串行六个新上下文，无持久记忆。按[输入记录](inputs.json)的共同要求、两个 LF 和对应问题组合，末尾不加换行，调度端不追加提示。预计宿主可能沿用上一版 236 字符附加说明，实际追加文本和注入目录须在启动时复核。
- 计划仅提供 `list_files`、`read_lines`、`schfirm_read_netlist`，禁用其他工具与委派，禁止写入、构建、上板、联网查题。**离线仅证明适配器执行了白名单**，未证明 DSH 可以禁用原生 Shell 或注入这一工具组。启动前用无答案探针核验真实宿主、权限和工具。无法满足隔离就记受阻，不能回退到不受限的 Shell 计分。
- 新组工具配置有变化。旧 DSH 不能直接作方法增益对照，未经授权不额外跑旧候选或 Codex。每场 600 秒、500,000 Token（含缓存），按实际字段去重。超时终止，超额暂停后续场次，计量缺失不认证预算内通过。记录首次与修正、桥接与完整调用、权限、截断、时间、缓存、费用与干预。费用缺失写未知。按原判据独立记分，不补分、不拼组。
