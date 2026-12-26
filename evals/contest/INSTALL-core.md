# SchFirm 核心包

## 先使用独立 Skill

解压后将 `skills/schfirm/` 交给支持 Skill 的宿主，或者让 AI 读取该目录内的 `SKILL.md`。若下载的是仅含 Skill 的小包，则直接使用解压后的 `schfirm/`。没有 Python 也可让 AI 对照提供的文本、配置与日志。没有 CubeMX 时把编辑结果标成配置草稿。

有 Python 3.11+ 时，在含 `SKILL.md` 的目录打开终端。Linux、macOS 可使用 `python3`。

```text
python -I -B -S scripts/check_env.py
python -I -B -S scripts/check_ioc.py examples/f103_minimal_modified.ioc
python -I -B -S scripts/check_ioc.py examples/f103_bad_conflicts.ioc
python -I -B -S scripts/audit_project.py snapshot .
```

第一条只查环境（四态与独立能力），不启动工具；加 `--verify-launch` 可对 CLI 工具做单次只读探活。第二条应退出 0，第三条应报告冲突并退出 1（支持 `--diff <副本.ioc>`）。输入错误退出 2。第四条提供只读工程快照、兼容/可移植预检（`preflight`）、CubeMX 日志解析（`parse-cubemx-log`）、工程对比（`compare-projects`）与构建核验（`compare-builds`）。示例只用于结构核对，详见 `references/ioc-editing.md`。如需解析嘉立创原生工程或运行 `schfirm check-resources --from-ioc`，回到含 wheel 和本文件的核心包根目录准备 CLI。

## 可选安装 CLI（Windows）

需要 PowerShell、uv 和 Python 3.11+。第一次准备 Python、构建工具或安装依赖时需要可访问的包源或已有缓存。包内不含 SDK、模型、插件、私人固件和离线依赖库。

先用 `Get-FileHash -LiteralPath '<ZIP路径>' -Algorithm SHA256` 与发布页或同目录的 `.zip.sha256` 比对，再把 ZIP 解压到**新目录**，在解压目录中打开 PowerShell。包内 `SHA256SUMS` 可用于核对解压后的文件。以下示例使用 Python 3.12，已有 Python 3.11 时可将版本参数改为 3.11。

```powershell
[Console]::OutputEncoding = [Text.UTF8Encoding]::new($false)
$env:PYTHONUTF8 = "1"
if (Test-Path .venv) { throw "请使用新目录" }
uv venv --python 3.12 .venv
if ($LASTEXITCODE) { throw "环境创建失败" }
$wheels = @(Get-ChildItem -File -Filter 'schfirm-*.whl')
if ($wheels.Count -ne 1) { throw "请在仅含一个发行 wheel 的核心包根目录运行" }
uv pip install --python .\.venv\Scripts\python.exe ($wheels[0].FullName)
if ($LASTEXITCODE) { throw "安装失败" }
$env:Path = "$(Resolve-Path .venv\Scripts);$env:Path"
if ((Get-Command schfirm).Source -ne (Resolve-Path .venv\Scripts\schfirm.exe).Path) { throw "命中了其他版本" }
.\.venv\Scripts\python.exe -I -X utf8 -c "import importlib.metadata as m, schfirm; print(m.version('schfirm'), schfirm.__file__)"
schfirm --help
schfirm doctor --task build
schfirm check-resources --from-ioc skills/schfirm/examples/f103_minimal_modified.ioc --baseline-ioc skills/schfirm/examples/f103_minimal_base.ioc
```

版本应与 `manifest.json` 一致，模块位置应在本目录的 `.venv` 下。环境报告区分可发现工具与缺失工具。资源检查应识别例程芯片并报告零冲突，板级未知项可使结果为 `CONDITIONAL_PASS`。这些查询在缺少 CubeMX 和编译器时也能运行。原生工程的查询环境可另用 `schfirm doctor --task schematic`。重开终端后重新设置本窗口的 Path，或直接使用 `.\.venv\Scripts\schfirm.exe`。请在同一环境启动 AI 宿主，明确让它读取 `skills/schfirm/SKILL.md`。安装 wheel 只提供 CLI。若宿主支持指定 Skill 目录，指向解压后的 `skills`。也可选用下方命令为本机 Codex 复制一份，遇同名目录会报错退出，请保留原目录。

```powershell
.\.venv\Scripts\python.exe -I -X utf8 -c "import pathlib, shutil; shutil.copytree('skills/schfirm', pathlib.Path.home()/'.codex/skills/schfirm')"
```

## 生成前复核

在已安装本版 CLI 的核心包根目录运行。以下操作只在新建的临时目录保存报告，不启动 CubeMX。结构脚本输出 ASCII 转义的 JSON，门禁支持 PowerShell 重定向生成的 UTF-8 或 UTF-16 文件。

```powershell
$r = New-Item -Type Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ([guid]::NewGuid().ToString()))
$a = "skills/schfirm/examples/f103_minimal_base.ioc"
$b = "skills/schfirm/examples/f103_minimal_modified.ioc"
python -I -B -S skills/schfirm/scripts/check_ioc.py $a --diff $b > "$r/diff.json"
if ($LASTEXITCODE) { throw "结构检查未通过" }
schfirm check-resources --from-ioc $b --baseline-ioc $a --out "$r/resources.json"
if ($LASTEXITCODE) { throw "资源检查失败" }
schfirm gate-ioc $a $b --structure "$r/diff.json" --resources "$r/resources.json"
if ($LASTEXITCODE) { throw "停止生成，检查原因并重新核对输入" }
```

预期 `data.decision=ALLOW`、`data.allowed=true`，BOOT0 未知单列，`board_verified` 与 `generator_started` 都为假。将最后一条命令的两个输入交换，保留报告不变，应为 `BLOCK`、退出 2。明确的资源冲突会得到 `FAIL`、退出 1。两项检查和复核要使用同版工具。报告来自可信的本轮运行，若输入或报告有变动必须重跑。原始字节摘要对换行和 BOM 也敏感。实用工程还要按 [IOC 操作步骤](skills/schfirm/references/ioc-editing.md) 查版本、钩子、隔离和授权。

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
