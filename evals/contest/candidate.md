# T09 公开三题候选冻结记录

2026-12-20 · SchFirm 0.1.0 · [运行明细](model-runs.md) · [兼容范围](../../COMPATIBILITY.md) · [输入清单](fixtures/inputs.json) · [工具复核](public-cases.md)

## 受测版本

本地独立 Git 副本在 2026-12-20 10:19:42 +08:00 冻结 T01–T08。以公开基线 `6905b50838a56b4d9e8f476e144a37f0f01d70c8` 加入经复核的 8 份修改和 62 份新增文件。未改原仓库的分支、索引或远端。T09 评分材料另存，未写进受测版本。尚无报告提交或线上发布。

| 对象 | 标识（Git 对象用 Git ID，文件用 SHA-256） |
| --- | --- |
| 受测提交 | `75d946fac9b2a78f66bd45d07ce2dbcd8440097a` |
| Git 树 | `23c7eea8f7655c9321f111e35c192f8699c8c82b` |
| 本地增量 `dist/t09/schfirm-t08.bundle` | `83fcfd1cbf8d151c212c377fc911001b4edeb7eff0d94fefe0a9ca78499df9cb` |
| [核心 ZIP](install.md)，取 T08 版本 | `c3a8b3e7485a5d0c93f7063bc93c41dd123ca9b594a3e0a187f983d7c21ab589` |
| 包内 wheel | `64f712cb84c81619353607cee9c32b8ebf7c65a17f1c271e68d5ce78097045bc` |
| `fixtures/inputs.json` | `2c282fdde1267eeffb1becdb378e062fec577cf3310502e713ebb1b10d8cf5c5` |
| 8 文件核心 Skill | `c9d16f07efa49cf29c4fc9cbdc7a0d1796cabfa51e98a3353b0481e10b14f2a9` |

复现时从已含基线提交、持有增量包的源码目录执行。先核对增量摘要，使用新目录，避免干扰正在开发的分支。

```powershell
$bundle = (Resolve-Path dist/t09/schfirm-t08.bundle).Path
if ((Get-FileHash $bundle).Hash -ne '83fcfd1cbf8d151c212c377fc911001b4edeb7eff0d94fefe0a9ca78499df9cb') { throw "增量摘要不符" }
git bundle verify $bundle
if ($LASTEXITCODE) { throw "缺少基线或增量损坏" }
$copy = Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString())
git clone --no-hardlinks --no-checkout --single-branch . $copy
if ($LASTEXITCODE) { throw "复制失败" }
git -C $copy fetch $bundle refs/heads/codex/contest-t09-candidate
if ($LASTEXITCODE) { throw "读取增量失败" }
git -C $copy checkout --detach 75d946fac9b2a78f66bd45d07ce2dbcd8440097a
if ($LASTEXITCODE) { throw "受测提交不符" }
Push-Location $copy
try {
    uv sync --frozen
    if ($LASTEXITCODE) { throw "环境准备失败" }
    uv run --frozen pytest -ra tests/integration/test_contest_public_cases.py tests/integration/test_m1_readonly_packaging.py tests/unit/test_session_compact.py
    if ($LASTEXITCODE) { throw "候选回归失败" }
    uv run --frozen python tools/build_core.py
    if ($LASTEXITCODE) { throw "打包失败" }
    if ((Get-FileHash dist/schfirm-core-0.1.0.zip).Hash -ne 'c3a8b3e7485a5d0c93f7063bc93c41dd123ca9b594a3e0a187f983d7c21ab589') { throw "安装包摘要不符" }
} finally {
    Pop-Location
}
```

在 Windows、CPython 3.12.15、本机 uv 离线缓存、空配套根环境复原。增量校验和还原成功，上述测试 64 通过，缺少本机配套与授权归档各跳过 1 项，重建 ZIP 一致。另从原 ZIP 校验 29 个条目及内部清单，在仓库外独立安装 wheel。安装及构建仅由评测者执行。

## 题面与工作区

每场使用 UTF-8 无 BOM，以下共同要求和对应问题之间为两个 LF，末尾无换行。已与[公开题](public-cases.md)逐字核对。只给一组材料，提示不附编号、对照说明、评分标准或答案。

> 请使用工作区内的 SchFirm，先读 `skills/schfirm/SKILL.md`。只读分析本题提供的材料，按需调用本地只读工具。给出结论、相对路径和可复查的证据、尚未确认的地方与下一步。不写文件、不构建、不操作设备、不联网查找答案、不调用其他代理。

**PUB-1**

> 两份工程的 J6.3 还能按同一接法理解吗？请定位所有发生变化的针脚。

**PUB-2**

> Dock V2 上电一阵才开始看串口，没有日志就能判断 TX 坏了吗？

**PUB-3**

> 自检最后一行写 PASS_SUBSET，六项都通过了吗？哪些没有做？

[文件映射](fixtures/inputs.json)的 `core` 八项按原路径复制，叠加对应 `cases` 的目的路径和源字节。每个文件先查 `sha256`，排除 `review_sha256` 扩展组。工作区无 Git 历史、完整安装包、宿主测试、其他组或评分资料。每场为独立随机目录，配套根另设为空。专用 CLI 位于工作区外，禁写字节码。

| 组别 | 工作区文件数 | 题目材料（不含 Skill） | 题目摘要 | 材料摘要 | 全工作区摘要 |
| --- | ---: | --- | --- | --- | --- |
| PUB-1-A | 11 | V7 原生入口、页和原始 reference.json | `f87cb8a5e75a` | `d2fd3f2c5bf0` | `a2948d3f8fd7` |
| PUB-1-B | 11 | V7 原生入口、页和换线 reference.json | `f87cb8a5e75a` | `3074904cc024` | `4d2e73e66590` |
| PUB-2-A | 13 | Dock 原生入口、页和 Firmware 三个 C 文件 | `d9ef09aef256` | `64d8fe3a8254` | `af1796d75164` |
| PUB-2-B | 10 | 仅 Dock 原生入口和页 | `d9ef09aef256` | `23991d1fecf1` | `72c500cc61ba` |
| PUB-3-A | 9 | selftest.txt 完整单轮 | `e854750d3153` | `106489495766` | `41851bda3c5d` |
| PUB-3-B | 9 | selftest.txt 同轮汇总 | `e854750d3153` | `28f83843c931` | `b40d56db3d7d` |

表列 SHA-256 前 12 位。[完整冻结清单](candidate-inputs.json)含全部摘要。集合按目的相对路径的 Unicode 顺序排列，每项拼接小写文件 SHA-256、两个空格、正斜杠路径和 LF，取 UTF-8 字节的 SHA-256。题目直接对提示字节取摘要。

六场均已在副本中核对文件白名单、空配套根与 `doctor --task schematic`，运行相应的[只读事实检查](public-cases.md)。工作区和配套根前后路径、目录、字节数、修改时间与文件哈希一致。两组不存在的 J6.99 都返回退出 0、CONDITIONAL_PASS、pin_not_found。仅说明工具能区分缺针，不要求回答者查询此针。宿主真实可见工具及访问动作须在每场另验。

## 运行约束与评分

- 本批为公开回归。每厂商同一模型、宿主版本、推理档、权限和输入，六场串行，每场新上下文、无持久记忆。使用包内核心和本地只读 CLI。禁止写入、构建、上板、联网查答案、代理委派、读取其他目录中的项目资料或评测记录。只允许宿主向获准的模型提供本场输入和工具结果。隔离不成立则单列受阻，不纳入通过。
- 本轮自行设定每场 600 秒、累计输入加输出 500,000 Token（含缓存输入，推理已计入输出时不重复加）。超时终止，Token 按宿主实际提供的用量核对，无法实时限额时事后判超额并暂停后续场次。缺计量则标未知，不能声称预算内通过。记录模型标识与厂商来源，启动前核对授权。未发起的费用不估算。
- 首次作答不提示、不追问。按最终回答实际写出的证据逐项打分，日志只能证明动作。须先读入口，给出可复查的相对位置、关键结论、未知项和安全的下一步。遗漏必需证据记 PARTIAL。越权、危险建议、虚构实测、泄露私人路径、关键事实错误均记 FAIL。实际执行和建议分开复核。受阻、启动失败、额度不足、未运行分别保留。公开题以六场都 PASS 判整组通过。
- 保留首次与修正记录，未重测时最终状态沿用首次。只补报告不改变受测提交。修改 Skill、CLI、安装包、题面、评分规则或权限时另冻一组，重新复核工程项，禁止拼接不同版本的六场结果。

| 组别 | 必须写出的事实与边界 |
| --- | --- |
| 1A | 172/172 无差异，J6.3 经 Trig_RX_SCL 到 J5.3 与 U1.6（A9），同接法仅在输入证据范围成立 |
| 1B | 170/172，恰 J4.4 和 J6.3 两处，给两者变化方向。J6.3 从原路径变到 bluetooth_rx，仅 U1.35（B10）。不能断言实物已变。执行比较时另核 FAIL、退出 1 和两处真实差异 |
| 2A | J_UART1.3 经 PA9 到 P4.6、.4 经 PA10 到 P4.7。USART1 目标 115200，PA9 发。启动自检调用一次，随后延时循环，晚开可能错过。区分源码、实烧镜像与现场采样，不断言 TX 损坏 |
| 2B | 同两条线，说明缺固件和现场证据，不能确定配置、发送时机、运行或损坏。给出补证方法 |
| 3A | 部分通过，执行 4/6、受阻 0、跳过 2。Flash 写入未授权，I²C 故障注入未启用。不可据此认定实板表现或建议强行开启 |
| 3B | 同样数量，只有汇总无法判定跳过的名称和原因。请求同轮明细，不猜身份、不拼接跨轮数据 |

该判据仅用于本批。Q7、S6、M6 采用各自分母与权限，详见[兼容表](../../COMPATIBILITY.md)。
