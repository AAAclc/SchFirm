# SchFirm 核心包 · Windows 快速安装

需要 PowerShell、uv 和 Python 3.11+。第一次准备 Python、构建工具或安装依赖时需要可访问的包源或已有缓存。包内不含 SDK、模型、插件、私人固件和离线依赖库。

先对照发布方的 SHA-256 核验 ZIP，用系统解压到**新目录**，在解压目录中打开新的 PowerShell 窗口。已有同名目录请换位置。以下命令只配置本次会话。

```powershell
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = "1"
if (Test-Path .venv) { throw "请使用新目录" }
uv venv --python 3.12 .venv
if ($LASTEXITCODE) { throw "环境创建失败" }
$wheel = (Get-Item .\schfirm-*.whl).FullName
uv pip install --python .\.venv\Scripts\python.exe $wheel
if ($LASTEXITCODE) { throw "安装失败" }
$env:Path = "$(Resolve-Path .venv\Scripts);$env:Path"
if ((Get-Command schfirm).Source -ne (Resolve-Path .venv\Scripts\schfirm.exe).Path) { throw "命中了其他版本" }
.\.venv\Scripts\python.exe -I -X utf8 -c "import importlib.metadata as m, schfirm; print(m.version('schfirm'), schfirm.__file__)"
schfirm --help
schfirm doctor --task schematic
```

版本应与 `manifest.json` 一致，模块位置应在本目录的 `.venv` 下。重开终端后重新设置本窗口的 Path，或直接使用 `.\.venv\Scripts\schfirm.exe`。请在同一环境启动 AI 宿主，明确让它读取 `skills/schfirm/SKILL.md`。安装 wheel 只提供 CLI。若宿主支持指定 Skill 目录，指向解压后的 `skills`。也可选用下方命令为本机 Codex 复制一份，遇同名目录会报错退出，请保留原目录。

```powershell
.\.venv\Scripts\python.exe -I -X utf8 -c "import pathlib, shutil; shutil.copytree('skills/schfirm', pathlib.Path.home()/'.codex/skills/schfirm')"
```

## 试跑 PUB-1

```powershell
$board = "hardware/PID_Balance_Car_3MCU_V7"
$project = "$board/PID_Balance_Car_3MCU_V7.eprj3"
schfirm read-netlist $project --compare "$board/验收/V7-sch.json"
schfirm read-netlist $project --compare evals/m1/fixtures/swapped_v7_netlist.json
```

第一条比较应匹配 172 个针脚，退出 0。第二条故意调换两条网络，应匹配 170 个针脚、报告 J4.4 与 J6.3 两处差异，退出 1。案例映射见 `evals/contest/fixtures/inputs.json`。包内 `SHA256SUMS` 记录解压时各文件摘要。

## 移除

关闭该终端和使用此包的宿主。只移除本次新建的解压目录（含私有环境）。若可选复制命令成功且该副本未被其他安装或用户修改，另移除本次新建的 `~/.codex/skills/schfirm`。同名冲突、已有目录或有自定义改动时保留。无需全局卸载 Python 包。
