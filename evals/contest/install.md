# T04 · SchFirm 0.1.0 独立安装与分发核验

[Windows 快速安装与移除](INSTALL-core.md) · [测试源码](../../tests/integration/test_m1_readonly_packaging.py) · [公开题](public-cases.md)

2026-12-25，Windows 本地，公开基线 `6905b50` 加 V01–V06（R1.3 冻结）与目标 F 工作副本。**核心 ZIP 与独立 Skill ZIP 均可独立安装，组合使用已在本机验证，含全部第三方 Skill 的整包暂不分发。** 本记录不代表已上传 GitHub Release、已完成多宿主测试或能离线首次安装。

## 当前候选包（V01–V06 R1.3 冻结 + 目标 F 文档同步）

`skills/schfirm/`（16 项文件：入口、3 个只读标准库脚本、9 份参考页、3 份示例）与 `src/schfirm/` 保持 R1.3 冻结状态不变；本批仅同步 `README.md` 后重新通过 `tools/build_core.py` 生成双包。历史 T08 与 T04 摘要保留在下文对照。

| 当前候选文件 | 大小 / 条目 | SHA-256 |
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

## 获取本地候选包

在源码根目录执行。首次构建需要 uv、Python 3.11+ 及构建后端，首次安装 wheel 需要 Python 运行依赖。缺少缓存时会访问包源。只做网表查询无需模型、SDK 或配套。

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

[构建入口](../../tools/build_core.py)在临时目录中用 `uv build --wheel` 构建。wheel 只取同一份 Python 源码，含入口、内嵌清单和许可。外包共 29 项，含 wheel、许可及第三方说明、清单、安装页、[输入映射](fixtures/inputs.json)、22 个带摘要的文件和 `SHA256SUMS`。其中包括一个 Skill 入口、七页方法、两份原生图纸及所需数据、公开网表、三份供读码的 C 文件和五份日志。包中不含可编译的完整 Dock 工程。校验单另存为 ZIP 同目录的 `.zip.sha256`。文件或构建环境变化后应重新取摘要。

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
