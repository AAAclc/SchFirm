# SchFirm 独立安装与分发核验

[Windows 快速安装与移除](INSTALL-core.md) · [测试源码](../../tests/integration/test_m1_readonly_packaging.py) · [公开题](public-cases.md)

独立 Skill ZIP 可直接交给支持 Skill 的宿主。核心 ZIP 另含 wheel、公开案例及安装说明。

<a id="b6"></a>

## B6 · 从固定提交构建并安装

**请先核对提交号。** B6 使用 [080785b](https://github.com/AAAclc/SchFirm/tree/080785bddf54259b890133073a568b6282d1355c)。[63813ee 的两包](#v011)也叫 `0.1.1`，内容不同。[P4-T8 下载项](#p4-t8-发布)对应 `0.1.0`。复现 B6 请从以下固定提交取源码，使用新目录，避免覆盖同名文件。

准备 Git、Python 3.11+ 和 [uv](https://docs.astral.sh/uv/)。首次安装或构建可能需要包源。在 PowerShell 中运行以下命令。若已在指定提交的干净源码根目录，可从 `git rev-parse HEAD` 开始。

```powershell
git clone https://github.com/AAAclc/SchFirm.git SchFirm-B6
Set-Location SchFirm-B6
git switch --detach 080785bddf54259b890133073a568b6282d1355c
git rev-parse HEAD
uv sync --frozen
uv run --frozen python tools/build_core.py dist/b6
uv run --frozen python tools/build_core.py dist/b6 --skill-only
Get-FileHash -Algorithm SHA256 -LiteralPath 'dist/b6/schfirm-core-0.1.1.zip','dist/b6/schfirm-skill-0.1.1.zip'
```

| B6 固定提交产物 | 大小与范围 | SHA-256 |
| --- | --- | --- |
| `schfirm-core-0.1.1.zip` | 487,336 B，37 项 | `5d4690a7c8a5aa3d46c16935c86e70b9b4c46764d943820d83bee3c95425937d` |
| `schfirm-skill-0.1.1.zip` | 135,756 B，18 项 | `45a3ffd6d5cf0871b2709da4f985a027d69cd0d97f29570676cf842fbf5e5dd3` |
| `schfirm-0.1.1-py3-none-any.whl` | 92,315 B，位于核心包内 | `d6c82a26d9eef2fcae0582acaf9d226a3049641a8452fab8e8a9cf84585c2ea6` |

用完整 SHA-256 对照上表和同目录的 `.zip.sha256`，解压后再核对 `SHA256SUMS`。摘要不同应先检查提交、工作区、换行与构建环境。上表对应 Windows、Python 3.12.15 的[复验记录](re06-delivery/candidate.md#freeze)。

- **仅使用 Skill**　解压独立包，让宿主读取 `schfirm/SKILL.md`。可以直接分析已提供的文本和日志。三个只读脚本使用 Python 标准库。
- **读取嘉立创原生工程**　解压核心包，在解压根目录按 [Windows 安装说明](INSTALL-core.md)安装 wheel，运行 `schfirm doctor --task schematic` 和 [PUB-1](INSTALL-core.md#试跑-pub-1)。原始工程预期 172/172。用[换线网表](public-cases.md#pub-1)对照时预期 170/172，退出 1。
- **重新构建 Dock V2**　需要完整源码和[交叉编译环境](../../README.md#分层复测)。核心 ZIP 随附的是读图和读码所需的材料。

### 本地文档修订后的复打记录

[构建工具](../../tools/build_core.py)会将根目录 README 的正文写入 wheel 的 `METADATA`。本地文档修订后，wheel 内仅该文件和 `RECORD` 有变化，核心 ZIP 内仅 wheel 和 `SHA256SUMS` 有变化。独立 Skill 包仍与上表逐字节一致。下列摘要仅对应这次文档修订的复打件，未发布。

| 本地复打件 | 字节 | SHA-256 |
| --- | ---: | --- |
| 核心包 | 487,947 | `981fdb8961e7cccf76f8ae2a802bb009c6849176056d353f582b74ee0db889f1` |
| 内置 wheel | 92,925 | `d8a5c6d950f537fd24969bc4735c8aff240080e2d87bb1005ffd4b91ae84be2d` |

<a id="v011"></a>

## 0.1.1 历史复验 · 63813ee

[受测提交与结果](v011/README.md)　·　[两包与清单摘要](v011/registration.json)　·　[生成前复核](INSTALL-core.md#生成前复核)

在 `63813ee` 完整源码根目录运行下列命令。使用空输出目录可以避免与其他批次混放。下方 P4-T8 的下载链接对应 0.1.0，旧版不包含本版新增的 `gate-ioc` 命令。

```text
uv sync --frozen
uv run --frozen python tools/build_core.py
uv run --frozen python tools/build_core.py --skill-only
```

| 文件 | 实际大小与范围 | SHA-256 |
| --- | --- | --- |
| `schfirm-core-0.1.1.zip` | 478,145 B，37 项 | `c39368383fd7c98f30b65712e22101658ebb972f046578a81bbd282954df8252` |
| `schfirm-skill-0.1.1.zip` | 126,549 B，18 项 | `8b0589af0a174d0962e3b8b3859c8ac0df10130720564c71922d7616e42b3da3` |
| `schfirm-0.1.1-py3-none-any.whl` | 92,315 B，位于核心包内 | `d6c82a26d9eef2fcae0582acaf9d226a3049641a8452fab8e8a9cf84585c2ea6` |

同一环境重复构建得到相同的 ZIP 和校验文件。两份 ZIP 内的 16 个入口、参考、脚本和示例文件逐字节一致。解压后核对内置 `SHA256SUMS`。独立包直接读取 `schfirm/SKILL.md`，核心包指向 `skills/schfirm/SKILL.md`。核心包内置 `INSTALL.md` 的相对链接按解压后的目录解析，仓库侧可直接打开 [IOC 操作方法](../../skills/schfirm/references/ioc-editing.md)。

已在仓库外新建 Python 3.12.15 环境，从核心包离线安装 wheel，核实模块和 CLI 来自新目录。实录环境有依赖缓存，首次安装可能需要联网。可实际生成的完整公开 IOC 在[源码样例目录](../cubemx-validation/fixtures/)，与随包教学片段分开。模型、SDK、编译器和评测台需另备。

## P4-T8 发布

`v0.1.0-p4-t8` 对应比赛仓库的 P4-T8 源码。下载后可使用 [Windows 安装说明](INSTALL-core.md)及 [三道公开案例](public-cases.md)复验。文件完整性用同名 `.sha256` 校验，资源工具与跨模型成绩见 [P4-T8 验收报告](../cubemx-validation/p4-t8.md)。

| 安装包 | SHA-256 |
| --- | --- |
| [核心 ZIP](https://github.com/AAAclc/SchFirm/releases/download/v0.1.0-p4-t8/schfirm-core-0.1.0.zip) | `6fead06b63834742bfaabf6b0a31c3311af2fed66701028e402b31da704cbd22` |
| [独立 Skill ZIP](https://github.com/AAAclc/SchFirm/releases/download/v0.1.0-p4-t8/schfirm-skill-0.1.0.zip) | `a1cafeaa328f8c8bcb3b9b959afe5dbc38e3016cba745f5af9380e0b6d4722e1` |

核心包包含完整资源检查，可验证 F411CEU6 公开样例的两条 DMA Stream。独立包提供入口文档和 Python 标准库脚本，可检查样例的 IOC 结构。

## P4-T7 本地发布候选

两个包均为 0.1.0。在两个仓库外中文含空格的空目录分别重建，ZIP 与外置 SHA-256 校验文件逐字节一致。保持此前 16 项 Skill、公开题输入和 wheel 运行源码。核心包只同步安装说明和 wheel 的 README 元数据，独立 Skill ZIP 与 P3 逐字节一致。

| 候选文件 | 大小与条目 | SHA-256 |
| --- | --- | --- |
| `schfirm-core-0.1.0.zip` | 472,426 字节，37 项 | `8ce2ddde9a168ff0fd8e0968116c1eedc04d788d725ea6fa560efdeff439792d` |
| `schfirm-0.1.0-py3-none-any.whl` | 88,645 字节，位于核心包内 | `3674db5faeb3581f07c2b3d523a9c189122519dd5273a680f7094c0306f16923` |
| `schfirm-skill-0.1.0.zip` | 125,143 字节，18 项 | `035d97f370bb32d4dd7bfad6e5dc37dd7b169c51dffe0301fffdda894689fd75` |

两个解压目录均通过 `python -I -B -S` 的环境探测、IOC 检查和工程快照。随包的 IOC 对照示例增加 I²C 和 DMA，共 20 项键差异。损坏示例仍返回冲突。核心包按 [Windows 安装说明](INSTALL-core.md)使用本机缓存安装 wheel，核对包版本及来源。安装后的 `doctor --task build` 通过，IOC 资源正例零冲突，实板未知项保留条件通过。资源负例被拦截，PUB-1 正常和换线对照分别匹配 172 和 170 个针脚。分享原生网表查询输出时，请按示例传入相对路径，CLI 会回显调用方提供的输入路径。

完整包包含公开题所需材料。两包均未收录私有平衡车固件、厂商 SDK、第三方 Skill、账户凭据或调试产物。当前记录对应本地候选，GitHub Release 上传不在本轮范围。

## R1.3 历史候选（V01–V06 冻结与目标 F 文档同步）

2026-12-25 的 Windows 验收基于公开基线 `6905b50`、R1.3 冻结内容及目标 F 工作副本。

`skills/schfirm/`（16 项文件：入口、3 个只读标准库脚本、9 份参考页、3 份示例）与 `src/schfirm/` 保持 R1.3 冻结状态不变；本批仅同步 `README.md` 后重新通过 `tools/build_core.py` 生成双包。历史 T08 与 T04 摘要保留在下文对照。

| R1.3 候选文件 | 大小 / 条目 | SHA-256 |
| --- | --- | --- |
| `schfirm-core-0.1.0.zip` | 461,176 字节，37 项 | `f8070903a112c0a7febfa0bc93c642aca4994ba3e319552ade8decdf4ad38c42` |
| `schfirm-0.1.0-py3-none-any.whl` | 88,356 字节（包内） | `14bc47067149d6000921a4bd96d96d7b43ec1592a448af2ce06fb7cf310422cf` |
| `schfirm-skill-0.1.0.zip`（`--skill-only`） | 114,488 字节，18 项（16 项 Skill + LICENSE + SHA256SUMS） | `156002bf2bce50ff293c23bd8d968b390be89cc049a7f1ad3f0a6c1574b0a21c` |

## T08 历史工作副本

[短问优化](../session-review/retest.md)更新了入口、信号追踪参考页、输入摘要和 README。用 `uv run --frozen python tools/build_core.py dist/t08` 单独生成候选。T04 的旧摘要仅供追溯。两个包版本号相同，复测时按摘要区分。

| T08 文件 | SHA-256 |
| --- | --- |
| `schfirm-core-0.1.0.zip`，370,422 字节 | `c3a8b3e7485a5d0c93f7063bc93c41dd123ca9b594a3e0a187f983d7c21ab589` |
| `schfirm-0.1.0-py3-none-any.whl` | `64f712cb84c81619353607cee9c32b8ebf7c65a17f1c271e68d5ce78097045bc` |

已在仓库外核对 29 个条目和内部摘要，使用本机缓存安装 wheel。独立 CLI 在 14 个临时工作区查到预期的配套数量，未执行模型会话。

## T04 历史候选的构建与校验

以下命令与摘要对应 T04 当时的源码。复现 B6 请使用[页首步骤](#b6)。只需要独立 Skill 时，用 `python -I -B -S tools/build_core.py --skill-only` 生成小包，使用 Python 标准库即可。构建核心包另需 uv 和构建后端，安装 wheel 需要运行依赖。缺少缓存时会访问包源。公开网表查询可在无模型账号、厂商 SDK 或配套 Skill 的环境中运行。

```powershell
uv sync --frozen
uv run --frozen python tools/build_core.py
Get-FileHash dist/schfirm-core-0.1.0.zip -Algorithm SHA256
uv run --frozen pytest -ra tests/integration/test_m1_readonly_packaging.py::test_core_bundle_outside_checkout
```

| T04 历史候选 | SHA-256 |
| --- | --- |
| `schfirm-core-0.1.0.zip`，370,928 字节 | `f12ec2e1e85d37a252db93fe32d8ed84ef51d2a1aeae2f3fa521897e33ef8d4f` |
| `schfirm-0.1.0-py3-none-any.whl` | `34d7a2439ac2e17d962b51bf80706f873d93c3f6b61960d9dcbf0eca9fd3406f` |

[构建入口](../../tools/build_core.py)在临时目录中用 `uv build --wheel` 构建。wheel 只取同一份 Python 源码，含入口、内嵌清单和许可。历史 T04 外包共 29 项，含 wheel、许可及第三方说明、清单、安装页、[输入映射](fixtures/inputs.json)、22 个带摘要的文件和 `SHA256SUMS`。其中包括一个 Skill 入口、七页方法、两份原生图纸及所需数据、公开网表、三份供读码的 C 文件和五份日志。包中不含可编译的完整 Dock 工程。校验单另存为 ZIP 同目录的 `.zip.sha256`。文件或构建环境变化后应重新取摘要。

已展开 ZIP 和 wheel 核对路径、源码和元数据，扫描凭据形态、私有目录和本机身份信息。无私人归档、密钥命中、用户路径、缓存、无关固件、外部插件或自动执行钩子。命中的本地文件协议前缀属于方法页的禁用示例，CLI 保留已有 Windows 通用工具探测路径。子进程运行时的本机路径不随包分发。

## 安装实测

使用 Python 3.12.15、uv 0.13.0，实际 wheel 环境为 Jinja2 3.1.6、MarkupSafe 3.0.4、pyserial 3.5、PyYAML 6.0.5。虚拟环境安装按 wheel 依赖范围解析。仓库回归另用 `uv.lock`。在仓库外含中文与空格的新目录按包内 `INSTALL.md` 实跑。首次检查发现隔离解释器打印中文路径会乱码，改用 UTF-8 后已用最终包复验。

| 检查 | 本次观测 |
| --- | --- |
| 来源 | 正向检查 PATH、包元数据版本 0.1.0、模块在私有环境的 site-packages 中。将模拟旧命令 0.0.0 排在前面，来源核对退出 1。恢复后才执行查询 |
| 无配套 | 限定空的 `SCHFIRM_SKILL_ROOTS`，帮助可读，`doctor --task schematic` 退出 0、发现 0 项。PUB-1 原图匹配 172，差异 0，退出 0。换线匹配 170，差异 2，退出 1，符合负例预期 |
| 宿主入口 | 可直接指定 `skills/schfirm/SKILL.md`。在模拟空主目录复制到 `~/.codex/skills/schfirm`，核对八个文件后移除。已有同名目录时复制失败，移除便携安装后原文件摘要不变。未启动新宿主自动加载测试 |
| 本机组合 | 指定两处已授权 Skill 根，在解压目录执行 `schfirm tools --discover-workspace hardware`。发现 18，实际调用 workflow、keil、gcc、eide 四项，均返回成功。工程输入和配套文件前后摘要相同。本次未请求串口或设备操作 |

## 配套分发边界

按 [manifest.json](../../manifest.json) 逐项比对本机配套的 `SKILL.md` 摘要前缀和许可文件。18 项摘要均匹配。来源与版权见[第三方说明](../../THIRD_PARTY_NOTICES.md)。下表仅用于记录本机安装内容。未发现独立许可的项目仍须核对上游授权。

| 本机项 | 本地许可材料 | 本次处理 |
| --- | --- | --- |
| easyeda-agent | MIT | 二进制与资源边界待核，仅本机复用 |
| embedded-review | MIT | 附属脚本和资源待核，仅本机复用 |
| embedded-dev、embedded-development、stm32-freertos-developer、embedded-code-review | 四项均未见独立许可 | 本机发现 |
| workflow、keil、gcc、eide | 四项均未见独立许可 | 本机发现，复核通过的只读入口已调用 |
| jlink、openocd、probe-rs、stm32-debug、embedded-debugger | 五项均未见独立许可 | 本机发现，未调试或烧录 |
| serial、can、terminal | 三项均未见独立许可 | 本机发现，未收发 |

已有授权副本可在同一窗口设置 `$env:SCHFIRM_SKILL_ROOTS = "根目录一;根目录二"`，每个根目录下一级为各 Skill 文件夹。执行 `schfirm doctor --task schematic` 查看发现结果。执行入口仍须逐项通过清单检查。需要隔离时把变量指向一个新建的空目录。核心包不自动安装配套，也不需要修改全局 PATH。
