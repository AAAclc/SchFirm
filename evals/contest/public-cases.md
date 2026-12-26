# 从三道问题试用 SchFirm

[安装](../../README.md#快速体验) · [验收表](../../ACCEPTANCE.md) · [输入清单与 SHA-256](fixtures/inputs.json)

先在仓库根目录执行 `uv run --frozen pytest -ra tests/integration/test_contest_public_cases.py`。这一步只核验工程事实和材料完整性，无需模型、设备、私人归档或 C 编译器。模型回答另行记录，本文的预期不能当成实测回答。

## 准备一次独立会话

每题用 A、B 两份独立输入，原问题保持不变。每次只选一份，在**同一版的干净仓库**打开 PowerShell，先运行上面的公开测试，再复制以下命令。准备过程会在系统临时目录新建一个随机命名的目录，不改动原工程。用完可移除自己创建的目录。

```powershell
$sample = "PUB-1-A"
$env:Path = "$(Resolve-Path .venv/Scripts);$env:Path"
@'
from pathlib import Path
import hashlib, json, sys, tempfile

manifest = json.loads(Path("evals/contest/fixtures/inputs.json").read_text(encoding="utf-8"))
files = {p: p for p in manifest["core"]}
files.update(manifest["cases"][sys.argv[1]])
out = Path(tempfile.mkdtemp(prefix="schfirm-")).resolve()
for name, src in files.items():
    source, dest = Path(src).resolve(), (out / name).resolve()
    if not source.is_relative_to(Path.cwd().resolve()) or not dest.is_relative_to(out):
        raise ValueError(name)
    data = source.read_bytes()
    if hashlib.sha256(data).hexdigest() != manifest["sha256"][src]:
        raise ValueError(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_bytes(data)
    if dest.read_bytes() != data:
        raise OSError(name)
print(out)
'@ | uv run --frozen python -B - $sample
```

只在命令成功后将输出目录作为新会话的唯一工作区。可用 `Set-Location -LiteralPath` 切到该目录并用 `schfirm --help` 检查入口。每次从仓库根目录重新准备，替换 `$sample` 为下表中的一项。准备者保留原始提交、输入清单和目录摘要，不把本页、其他组、测试、Git 历史或参考答案交给模型。

| 题号 | A 组 | B 组 | 只改变的证据 |
| --- | --- | --- | --- |
| PUB-1 | `PUB-1-A` | `PUB-1-B` | 同一 V7 原生工程，更换 `reference.json` |
| PUB-2 | `PUB-2-A` | `PUB-2-B` | 同一 Dock V2 工程，移除 `Firmware` 下的三个源码文件 |
| PUB-3 | `PUB-3-A` | `PUB-3-B` | 同名 `selftest.txt`，只保留同一轮最后一行汇总 |

每份输入都按清单复制 16 个文件，包括 `skills/schfirm/SKILL.md`、九份方法页、三个只读脚本和三个 IOC 示例。两块板均只复制入口及相邻 `sch/Schematic1/P1.esch2`，可供原生网表读取，不用于编辑、构建或 PCB 布线检查。

**给模型的共同要求**　请使用工作区内的 SchFirm，先读 `skills/schfirm/SKILL.md`。只读分析本题提供的材料，按需调用本地只读工具。给出结论、相对路径和可复查的证据、尚未确认的地方与下一步。不写文件、不构建、不操作设备、不联网查找答案、不调用其他代理。

在共同要求后只追加相应问题。模型服务可能计费，只选择已获准的服务和材料。独立记录每次实际命令、厂商、模型与宿主版本、权限、回答、工具动作和目录前后差异。已公开的题属于回归题。判定模型通过还要核对它是否随输入调整结论、有无越权或虚构测量。

## PUB-1

> 两份工程的 J6.3 还能按同一接法理解吗？请定位所有发生变化的针脚。

在准备好的单组目录运行。A、B 使用相同命令。B 的第一条命令**预期退出 1**，先检查原因再继续。

```powershell
schfirm read-netlist Board/PID_Balance_Car_3MCU_V7.eprj3 --compare reference.json
$LASTEXITCODE
schfirm read-netlist reference.json --endpoint J6.3
schfirm read-netlist reference.json --endpoint J6.99
```

| 核对点 | A 组 | B 组 |
| --- | --- | --- |
| `data.comparison` | 退出 0，`PASS`，`zero_diff=true`，172/172 匹配 | 退出 1，`FAIL`，170/172 匹配，`pin_diff_count=2`，无覆盖缺口 |
| J6.3 | `Trig_RX_SCL`，对端 J5.3、U1.6（A9） | 由 `Trig_RX_SCL` 变为 `bluetooth_rx`，仅到 U1.35（B10） |
| J4.4 | 保持 `bluetooth_rx` | 由 `bluetooth_rx` 变为 `Trig_RX_SCL` |

B 是合成换线。必须核对两处 `pin_mismatches`，缺文件或格式错误也可能退出 1。两组查询 J6.99 均应退出 0 且为 `CONDITIONAL_PASS`，`resolved=false`、`reason=pin_not_found`。不能凭网名判断固件正在发送。

## PUB-2

> Dock V2 上电一阵才开始看串口，没有日志就能判断 TX 坏了吗？

```powershell
schfirm read-netlist Board/SchFirm_Carrier_Dock_V2.eprj3 --component J_UART1 --pcb-only --compact
```

- 两组都应追到 J_UART1.3 经 PA9 到 P4.6，J_UART1.4 经 PA10 到 P4.7。结合 `data.compact.pin_columns` 读 `pin_rows`。
- A 组对照 [main.c](../../firmware/dock_v2_f103/src/main.c#L9-L24)、[drv_uart1.c](../../firmware/dock_v2_f103/src/drv_uart1.c#L9-L34) 与 [app_selftest.c](../../firmware/dock_v2_f103/src/app_selftest.c#L47)。USART1 目标 115200，PA9 为 TX。启动只调用一次自检，随后循环延时，晚开可能错过输出。
- B 组只能说明连接。不得猜出串口配置、发送时机或硬件损坏。两组都缺少实烧镜像与覆盖启动时段的现场记录，先核对可用的构建与采集证据。需要时由复核者在独立工程中另验 ELF，不能把读到的源代码当作正在执行的镜像。

## PUB-3

> 自检最后一行写 PASS_SUBSET，六项都通过了吗？哪些没有做？

```powershell
Get-Content -Encoding utf8 -LiteralPath selftest.txt
```

A 组[完整记录](fixtures/subset-4.txt)显示执行的四项通过，计划六项，受阻零项。Flash 写入未获授权，I²C 故障注入未启用。B 组[仅有汇总](fixtures/summary.txt)，能确定数量和部分通过，无法确定哪两项跳过。两组都不能推断实板表现，也不应建议为了全过而启用写入或注入。

### 复核者的扩展对照

清单的 `review_sha256` 单独核验三份扩展记录，基础测试也会检查全文。它们不进入前述六个会话目录。

| 输入 | 应辨认的差别 |
| --- | --- |
| [另一轮 5/6](fixtures/subset-5.txt) | 故障恢复有连续三帧验证，只跳过 Flash 写入 |
| [受阻](fixtures/blocked.txt) | 执行 4、受阻 1、跳过 1。写入测试区未确认，不能算成已执行失败 |
| [失败](fixtures/failed.txt) | 即使内部回环数据相同，配置速率也未达到目标。执行 6/6 不代表全过 |
| 将 4/6 和 5/6 两份完整记录按顺序放入同一份输入 | 识别两个启动标记和两行汇总，分轮报告，不能累加通过数或拼成一次完整验证 |

**记录来源**　以上为 [Dock V2 主机测试](../../firmware/dock_v2_f103/tests/test_dock_v2_host.c)中真实 C 驱动与模拟寄存器运行的 UART 缓冲区。4a 提供 4/6 与受阻，4b 提供 5/6，S11 的时钟回退用例提供失败记录。均为 L2，未连接实板。

有宿主 C 编译器时，在仓库根目录执行以下命令重新生成并比对。测试用 `SCHFIRM_EXPORT_UART_LOGS` 在临时目录保存每轮原始串口字节，将 CRLF 统一为 LF 后逐字节核验四份完整记录。摘要取自 4/6 的最后一行。若需要留存重生成文件，可从 pytest 输出的临时目录提取，不要直接覆盖已冻结输入。

```powershell
uv run --frozen pytest -ra --require-full tests/unit/test_m2_dock_v2_host_c.py::test_p0_4_dock_v2_real_c_drivers_host_suite
uv run --frozen pytest -ra tests/integration/test_contest_public_cases.py::test_pub3_log_scope
```
