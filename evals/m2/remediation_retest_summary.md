# M2 缺陷整改与关联补验复测汇总（P0-1..4 / P1-5..6 / V1 / V2）

> **后续进展**　下文“待执行”的四次自然语言会话已于 2026-12-15 完成，原记录按当时状态保留。[会话验收补充设计](../../docs/superpowers/specs/2026-12-15-schfirm-session-review-design.md)列出残余问题。实板状态未变。

- **对应清单**：`docs/superpowers/plans/2026-12-15-schfirm-m2-defect-remediation-and-retest-plan.md`
- **复测日期**：2026-12-15
- **测试环境**：Windows (PowerShell 5.1)、Python 3.12.15 (`uv`)、`arm-none-eabi-gcc 13.3.1`、`cmake 3.28.1`、`ninja 1.11.1`、宿主机 `clang 22.1.8` (`llvm-mingw`)、`STM32Cube_FW_F1_V1.8.7`
- **最新复测**　第四轮修复后有 72 项测试，默认 CP936 和 UTF-8 均全部通过。隔离用户目录后 71 项通过，1 项因未检测到本机 Gemini 插件跳过。新增 8 项和独立安装验证见第 8 节。
- **前三轮离线与宿主机桩验证记录**
  - 原基线 **43 项**（`-k "not test_audit_"`）：**43/43 通过**；
  - 第一轮复核累计 **52 项**（`+9`）、第二轮复核累计 **58 项**（`+6`）、第三轮复核累计 **64 项**（`+6`）：默认中文 Windows CP936 编码（未设 `PYTHONUTF8` / `PYTHONIOENCODING`）**64/64 通过**，`PYTHONUTF8=1` **64/64 通过**，空 `USERPROFILE`/`HOME`/`SCHFIRM_SKILL_ROOTS` 隔离 **63 passed, 1 skipped**；
  - `ruff check --no-cache src tests` 零告警；Dock V2 固件 0 编译警告 + 0 链接警告 + 无 `RWX` 段 + 双次干净重编 `.bin`/`.hex` 确定性一致 + 真实 `bsp_dock_v2.c` 与 S11 CAN 速率反算宿主机校验通过；全新 venv wheel 仓库外中文空格目录在未设 `PYTHONUTF8` 条件下验收通过。
  - **实板未验证**（未连接物理板卡，未执行上电/烧录/硬件回环/实际频率测量/逻辑分析仪抓包），原补充计划中的 **4 次独立自然语言会话**亦另列待执行，**不宣称 M2 整体（含实板）通过**。

---

## 1. 逐项整改与补验汇总表（P0-4a–4e 分行）

| 编号 | 修复前证据 | 改动位置 | 复测命令及输入 | 预期与实得 | 证据路径 | 结论与遗留项 |
| --- | --- | --- | --- | --- | --- | --- |
| **P0-1** | 无名导线两引脚被标为 `unconnected`；`source_sha256` 仅算 `.eprj3` 入口哈希，改 `.esch2` 不变。 | `src/schfirm/native_sch.py` (`_extract_page_connectivity`, `read_native_eprj3`), `src/schfirm/netlist.py`, `tests/unit/test_m2_native_sch.py` | `uv run pytest tests/unit/test_m2_native_sch.py -v`（直线/折线无名线、引脚直连、同页多组隔离、真悬空、冲突标签、复制目录移动 + 改/增/删 `.esch2`）；`uv run schfirm read-netlist ...V7.eprj3 --compare ...V7-sch.json` | 预期：无名连通生成页作用域 synthetic ID（`__unnamed__:<page>:<hash8>`）且不跨页/跨组误并，复合摘要随目录搬移不变、随 `.esch2` 增删改变化，V7 172/172 零差异。<br>实得：8/8 单测通过，V7 44/44 器件、172/172 引脚 `exact_match`，复合 `source_sha256=9f97ff96...`。 | `tests/unit/test_m2_native_sch.py`、`src/schfirm/native_sch.py` | **离线通过**（无遗留） |
| **P0-2** | 重复位号/缺 `pinInfoMap`/缺位号或双空网表比对仍可返回 `PASS` 与 `zero_diff=true`。 | `src/schfirm/native_sch.py` (`compare_netlists`), `src/schfirm/cli.py` (`cmd_read_netlist`), `tests/unit/test_m2_native_sch.py` | `uv run pytest tests/unit/test_m2_native_sch.py -v`（重复位号不同网络、缺 `pinInfoMap`、缺位号、重复引脚号、双空网表、CLI `--compare` 返回码与状态） | 预期：歧义/缺口/缺位号/重复引脚返回 `uncomparable` + `zero_diff=false` + CLI `BLOCKED (rc=2)`；双空网表返回 `empty_inputs` + `zero_diff=false` + `CONDITIONAL_PASS`；真差异返回 `FAIL (rc=1)`。<br>实得：全部断言与返回码精确一致。 | `tests/unit/test_m2_native_sch.py`、`src/schfirm/cli.py` | **离线通过**（无遗留） |
| **P0-3** | `PZ99` 静默通过、`USART99` 归为 `unknown` 未报冲突、拆开声明 `I2C1` 绕过重映射检查、缺 Dock V2 资源实文件。 | `src/schfirm/resource_check.py` (`check_mcu_resources`), `evals/m2/dock_v2_resources.json`, `tests/unit/test_m2_resource_check.py` | `uv run pytest tests/unit/test_m2_resource_check.py -v`；`uv run schfirm check-resources evals/m2/dock_v2_resources.json` | 预期：`PZ99`（GPIO/外设/EXTI）报非法引脚 `FAIL`；`USART99` 报 `unsupported_peripheral_on_mcu -> FAIL`；拆开声明 `I2C1` 合并后检出混合重映射 `FAIL`；Dock V2 JSON 返回 `PASS`（0 冲突 0 缺口）；未核验 MCU 返回 `BLOCKED`。<br>实得：6/6 单测 + CLI 实测全过。 | `evals/m2/dock_v2_resources.json`、`tests/unit/test_m2_resource_check.py` | **离线通过**（无遗留） |
| **P0-4a** | `drv_w25q64_test_authorized_sector` 仅检查布尔入参，未在驱动层强制锁定 JEDEC 校验与授权末扇区地址范围。 | `firmware/dock_v2_f103/inc/drv_spi_w25q64.h`, `src/drv_spi_w25q64.c`, `inc/app_selftest.h`, `src/app_selftest.c`, `src/main.c`, `tests/test_dock_v2_host.c` | `uv run pytest tests/unit/test_m2_dock_v2_host_c.py -v`（宿主机 `clang -std=c11 -Wall -Wextra -Werror` 编译运行真实 `drv_spi_w25q64.c` + `app_selftest.c`） | 预期：未授权、JEDEC 错配/超时、扇区未确认或非 `0x7FF000` 地址均阻断且 `WREN/ERASE/PP == 0`；全条件满足时 CRC32 匹配 PASS，注入读回位翻转 FAIL。<br>实得：全部 6 组子用例通过，0 警告。 | `firmware/dock_v2_f103/tests/test_dock_v2_host.c`、`evals/m2/dock_v2_f103_build_report.md` | **宿主机桩通过**；**实板未验证**（待接实物与授权） |
| **P0-4b** | 仅以 SDA 拉高判断 I²C 恢复，未校验连续有效 SHT30 帧与物理量程。 | `firmware/dock_v2_f103/inc/drv_i2c_sht30.h`, `src/drv_i2c_sht30.c`, `src/app_selftest.c`, `tests/test_dock_v2_host.c` | `uv run pytest tests/unit/test_m2_dock_v2_host_c.py -v`（故障保持、释放后 NACK / CRC 错 / `-45 °C` 越界 / 第 2 帧失败 / 连续 3 帧有效） | 预期：故障保持有限 9 脉冲退出返回 `I2C_ERR_BUS_STUCK`；仅 SDA 高但 NACK/CRC/越界/不足 3 帧均判 FAIL；连续 3 帧 CRC+量程有效判 PASS。<br>实得：全部 6 组子用例通过。 | `firmware/dock_v2_f103/tests/test_dock_v2_host.c`、`evals/m2/dock_v2_f103_build_report.md` | **宿主机桩通过**；**实板未验证**（待实物与逻辑分析仪） |
| **P0-4c** | F103 I²C1 多字节读取在最后 3 字节未按 RM0008 §26.3.3 Method 2 / HAL 顺序执行 `BTF -> 清 ACK -> 关中断读 N-2 -> BTF -> STOP -> 读 N-1 -> 开中断 -> 读 N`。 | `firmware/dock_v2_f103/src/drv_i2c_sht30.c` (`i2c1_read_bytes`), `tests/test_dock_v2_host.c` | `uv run pytest tests/unit/test_m2_dock_v2_host_c.py -v`（6 字节 SHT30 读取事件序追踪 + 临界区第二次 BTF 卡死超时与重读恢复） | 预期：17 步事件序列与 RM0008/HAL 严格一致；尾段 BTF 超时返回 `I2C_ERR_TIMEOUT` 且必恢复中断，后续重读成功。<br>实得：17/17 事件精确匹配，超时恢复通过。 | `firmware/dock_v2_f103/src/drv_i2c_sht30.c`、`evals/m2/dock_v2_f103_build_report.md` | **宿主机桩通过**；**实板未验证** |
| **P0-4d** | `drv_pwm_adc_dma_init` 返回 `void`，ADC `RSTCAL`/`CAL` 超时被静默忽略并继续 DMA 采样。 | `firmware/dock_v2_f103/inc/drv_pwm_adc_dma.h`, `src/drv_pwm_adc_dma.c`, `src/app_selftest.c`, `tests/test_dock_v2_host.c` | `uv run pytest tests/unit/test_m2_dock_v2_host_c.py -v`（注入 `RSTCAL` / `CAL` 挂死、正常 3 档 25%/50%/75%、越界 PA1） | 预期：`RSTCAL`/`CAL` 超时返回明确错误码并阻断 `run_steps`（`dma_start_count == 0`）；正常三档单调通过，越界 FAIL。<br>实得：全部 4 组子用例通过。 | `firmware/dock_v2_f103/src/drv_pwm_adc_dma.c`、`evals/m2/dock_v2_f103_build_report.md` | **宿主机桩通过**；**实板未验证** |
| **P0-4e** | CAN1 超时提前返回时 `out_result` 未置 `rx_valid=false` 且可能输出脏/旧 ID。 | `firmware/dock_v2_f103/inc/drv_can1.h`, `src/drv_can1.c`, `src/app_selftest.c`, `tests/test_dock_v2_host.c` | `uv run pytest tests/unit/test_m2_dock_v2_host_c.py -v`（脏结构体预填下注入初始化/发送/接收超时、负载篡改、正常 0x321 环回） | 预期：任一超时均清零结果并置 `rx_valid=false`，串口打印 `rx=N/A` 绝无脏 ID；负载篡改返回 `MISMATCH`；正常回环逐字节校验 PASS。<br>实得：全部 5 组子用例通过。 | `firmware/dock_v2_f103/src/drv_can1.c`、`evals/m2/dock_v2_f103_build_report.md` | **宿主机桩通过**；**实板未验证** |
| **P1-5** | 原 S1 回放仅用 Python 替身模拟，两项源码变异未触及真实 `.c` 文件；C1 算式自相矛盾；C3 `-60°` 先触发 `>15°` 路径。 | `tests/fixtures/s1_balance_car_harness/` (`stubs/*.h`, `s1_replay_driver.c`), `tests/unit/test_m2_s1_s2_analysis.py`, `evals/m2/s1_balance_car_audit.md` | `uv run pytest tests/unit/test_m2_s1_s2_analysis.py -v`（校验原 zip 摘要、隔离解压、`clang 22.1.8` 编译运行真实 `task_main.c`+`Motor.c`+`zyf_pid.c`、执行 C1–C5 及两份真实源码文件变异重编重跑） | 预期：真实 C 暴露 `float` 截断（C1 `zhili_out=-39, PWM1=-149, CCR1=3451`）；C2 多拍编码器与积分累积及翻转一致；C3 独立直测 `±1501 -> CCR=2099` 证明未限幅；C5 实证 4 次写入（先写 0 后 UB 覆写）且 85° 不进 `else if`；改 `PID_Update` 输出零变化；改 `zhili.Kp` 40→45 首拍检出 `-39→-44`；原 zip SHA-256 不变。<br>实得：全部通过。 | `tests/unit/test_m2_s1_s2_analysis.py`、`evals/m2/s1_balance_car_audit.md` | **离线通过**（仅离线源码审计，未修改原 zip，未接实物） |
| **P1-6** | `ack="false"` 与缺 `ack` 均计成功；乱序 IMU 产生 `-10 ms` 间隔；混合日志静默丢行仅保留一种指标。 | `src/schfirm/timing.py`, `tests/unit/test_m2_s1_s2_analysis.py`, `evals/m2/s2_balance_car_timing_report.md` | `uv run pytest tests/unit/test_m2_s1_s2_analysis.py -v`（覆盖 P1-6 表格 3 项最小输入 + 空/单条/缺值/NaN/Inf/倒置/倒退/负年龄/双时间戳/均缺失 + 4 组理论对照） | 预期：非法/缺失 `ack` 均拒绝不计成功；20-21/10-11 乱序默认报错并指明第 2 行、显式排序保留原行号 `[2,1]` 得 `10.0 ms`；混合日志分别产出 `true_sample_age=1.0 ms (n=1)` 与 `time_since_sw_update=18.0 ms (n=1)` 且 `ages_ms=None` 禁止混算；行数守恒可核对。<br>实得：7/7 单测全过。 | `src/schfirm/timing.py`、`evals/m2/s2_balance_car_timing_report.md` | **离线通过**（实板逻辑分析仪抓包待 S3 接板） |
| **V1** | 复核时 `SKILL.md` 摘要不匹配仅记警告，`discover_workspace_readonly` 未做执行前核验仍 4 次调用 `_run_json_script`。 | `manifest.json`（补全 5 项只读脚本与本地依赖 SHA-256）, `src/schfirm/skills_bridge.py` (`verify_companion_entrypoint`, `discover_workspace_readonly`), `src/schfirm/cli.py` (`cmd_tools`), `tests/unit/test_m1_netlist_and_tools.py` | `uv run pytest tests/unit/test_m1_netlist_and_tools.py tests/integration/test_m1_readonly_packaging.py -v`（隔离副本模拟说明页/脚本/本地依赖篡改、缺校验依据、全通过、`--category` 不绕过、`--no-fallback`、`R3` 4 种运行期失败与零写入） | 预期：任意未通过执行前核验的脚本实际执行次数为 `0`（含 sentinel 零写入 + mock 计数 0）；单项异常不隐去其余项证据；允许回退时原生只读扫描运行并返回 `CONDITIONAL_PASS`，禁用回退返回 `BLOCKED (rc=2)`；静态 AST 自动检出未声明本地依赖。<br>实得：15/15 单测与集成测试通过，独立 wheel 实测 V1 `rc=2, BLOCKED, executed=0`。 | `src/schfirm/skills_bridge.py`、`tests/unit/test_m1_netlist_and_tools.py` | **离线通过**；原补充计划 4 次独立自然语言会话另列待执行 |
| **V2** | 干净构建存在 5 条链接器警告（4 条 `libnosys` 未实现桩告警 + 1 条 `RWX LOAD` 段告警）。 | `firmware/dock_v2_f103/src/syscalls_minimal.c`, `firmware/dock_v2_f103/linker/STM32F103C8Tx_FLASH.ld`, `firmware/dock_v2_f103/CMakeLists.txt`, `tests/unit/test_m2_dock_v2_host_c.py`, `evals/m2/dock_v2_f103_build_report.md` | `cmake --preset f103-dock-v2-debug && cmake --build --preset f103-dock-v2-debug`（及双目录干净重编）、`arm-none-eabi-readelf -lW`、`arm-none-eabi-size`、`arm-none-eabi-nm`、`Get-FileHash` | 预期：不使用全局告警屏蔽，编译 0 警告、链接 0 警告；Flash 段纯 `R E`（无 `RWE`/`RWX`）；`_close/_lseek/_read/_write` 在最终 ELF 不可达；两次独立干净重编 `.bin`/`.hex` SHA-256 完全一致。<br>实得：0 编译警告、0 链接警告；Flash `9,156 B (13.97%)`、RAM `1,648 B (8.05%)`；Segment 00 `R E`；双次干净重编 `.bin` 均为 `BB5E5D6A0DAB8A2CA763EC2099093F477C96E39B1216949132997743DC190AC2`（`.hex` 均为 `C4CC1C443C4F9F20D6B985BF09DC8E58DCF4DDAA618CD37CC5DE4D99BA3ACDCF`）。 | `evals/m2/dock_v2_f103_build_report.md`、`firmware/dock_v2_f103/build/f103-dock-v2-debug/schfirm_dock_v2_f103.map` | **离线通过**（`cppcheck` 未安装记缺项；真实 `bsp_dock_v2.c` 与 S11 CAN 位时序反算均已纳入宿主机桩验证；实板未验证） |

---

## 2. 公共回归、双环境验证与独立 Wheel 安装验收

| 验证项 | 执行命令 / 环境 | 退出码 | 实测结果 |
| --- | --- | ---: | --- |
| **原 43 项（`-k "not test_audit_"`）** | `uv run pytest -k "not test_audit_" -q` | `0` | **43 passed, 0 failed, 0 skipped**（原基线零回归） |
| **第一轮 52 项 / 第二轮 58 项名单** | `-k "not test_audit_r2_ and not test_audit_r3_ and not test_audit_r4_"` / `-k "not test_audit_r3_ and not test_audit_r4_"` | `0` | **52 passed** / **58 passed**（历史轮次名单零回归） |
| **全套 64 项（原 43 + 一轮 9 + 二轮 6 + 三轮 6，默认中文 Windows CP936，未设 `PYTHONUTF8`）** | `Remove-Item Env:PYTHONUTF8, Env:PYTHONIOENCODING; uv run pytest -v -ra` | `0` | **64 passed, 0 failed, 0 skipped** |
| **全套 64 项（`PYTHONUTF8=1`）** | `$env:PYTHONUTF8 = "1"; uv run pytest -v -ra` | `0` | **64 passed, 0 failed, 0 skipped** |
| **全套 64 项（空 `USERPROFILE`/`HOME` + 空 `SCHFIRM_SKILL_ROOTS` 隔离）** | 指向临时空用户目录运行 `.venv/Scripts/python.exe -m pytest -v -ra` | `0` | **63 passed, 0 failed, 1 skipped**（唯一跳过项为 `test_multi_skill_local_reuse_environment_zero_writes`，符合缺本机插件显式跳过约定） |
| **静态代码检查** | `uv run ruff check --no-cache src tests` | `0` | `All checks passed!` |
| **V7 原生网表全量比对** | `uv run schfirm read-netlist "...V7.eprj3" --compare "...V7-sch.json"` | `0` | `status=PASS`, `comparable_status=exact_match`, `zero_diff=true`, `44/44` 器件、`172/172` 引脚零差异 |
| **Dock V2 原生网表提取** | `uv run schfirm read-netlist "...SchFirm_Carrier_Dock_V2.eprj3" --pcb-only --summary-only` | `0` | `status=PASS`, `34` PCB 器件、`124` 引脚、`45` 命名网络、`pcb_only_filter=true` |
| **Dock V2 资源冲突核查** | `uv run schfirm check-resources evals/m2/dock_v2_resources.json` | `0` | `status=PASS`, `conflict_count=0`, `unknown_count=0` |
| **全新 venv 安装 Wheel（仓库外中文+空格目录 `二轮 复核 目录` + 清空 `PYTHONPATH`/`PYTHONUTF8`）** | `uv build --wheel` → `uv venv` → `uv pip install` → 仓库外中文空格目录运行 `tools`、`V7 --compare`、项 A 跨页重复位号换线、项 B1 同组同槽 GPIO/DMA/EXTI（UTF-8 BOM JSON） | `0` / `1` | 1) 导入路径位于全新 venv `site-packages/schfirm/__init__.py`；<br>2) 未设 `PYTHONUTF8` 输出严格 UTF-8 JSON，加载 `package_bundled:schfirm/bundled_manifest.json`（18 项）；<br>3) V7 比对 `PASS, zero_diff=True, matched_pins=172`；<br>4) 项 A 跨页换线返回 `rc=1, FAIL, zero_diff=False, pin_diff_count=4`；<br>5) 项 B1 同组同槽返回 `rc=1, FAIL, conflicts=3 (pin_conflict, dma_channel_conflict, exti_line_conflict)` |

---

## 3. 本轮改动与新增文件清单

### 核心源码与清单
- `src/schfirm/netlist.py`（新增 `net_source`、`entry_file_sha256`、`input_manifest`、`pcb_only_filter`）
- `src/schfirm/native_sch.py`（P0-1 页内无名连通并查集与跨页复合摘要；P0-2 严格全量比对门禁）
- `src/schfirm/resource_check.py`（P0-3 统一合法引脚检验、拆分同外设合并重映射核查、`USART99` 报错与 `checked_scope`）
- `src/schfirm/timing.py`（P1-6 严格布尔 ACK、乱序/非有限/负年龄拒绝、双年龄桶隔离统计与行数守恒）
- `src/schfirm/skills_bridge.py`（V1 `verify_companion_entrypoint` 执行前强制核验与静态 AST 本地依赖扫描）
- `src/schfirm/cli.py`（接入 P0-2 `BLOCKED/CONDITIONAL_PASS` 状态码、V1 `manifest_path` 透传与 `BLOCKED (rc=2)`）
- `manifest.json`（补全 5 项只读可执行脚本及本地依赖 SHA-256 校验声明，零个人绝对路径）

### Dock V2 固件与宿主机 C 驱动测试
- `firmware/dock_v2_f103/inc/drv_spi_w25q64.h`, `src/drv_spi_w25q64.c`（P0-4a 写门控结构体）
- `firmware/dock_v2_f103/inc/drv_i2c_sht30.h`, `src/drv_i2c_sht30.c`（P0-4b 量程与连续 3 帧恢复、P0-4c RM0008/HAL 收尾时序）
- `firmware/dock_v2_f103/inc/drv_pwm_adc_dma.h`, `src/drv_pwm_adc_dma.c`（P0-4d 校准超时返回与 DMA 阻断）
- `firmware/dock_v2_f103/inc/drv_can1.h`, `src/drv_can1.c`（P0-4e `rx_valid` 保护与入口清零）
- `firmware/dock_v2_f103/inc/app_selftest.h`, `src/app_selftest.c`, `src/main.c`, `src/drv_uart1.c`（全失败路径门控与结构化日志）
- `firmware/dock_v2_f103/src/syscalls_minimal.c`, `linker/STM32F103C8Tx_FLASH.ld`, `CMakeLists.txt`（V2 消除 5 条链接器告警）
- `firmware/dock_v2_f103/tests/mock_stm32f1xx.h`, `tests/test_dock_v2_host.c`（P0-4 宿主机真实 C 驱动全失败/正常路径测试）

### 自动化测试、S1 真实 C 桩与评估报告
- `tests/unit/test_m2_native_sch.py`（P0-1 & P0-2 反例与 V7/Dock V2 回归）
- `tests/unit/test_m2_resource_check.py`（P0-3 全部 5 组反例与 Dock V2 实文件验收）
- `tests/unit/test_m2_dock_v2_host_c.py`（P0-4 宿主机 C 编译运行 + V2 ELF 段权限与符号核查）
- `tests/fixtures/s1_balance_car_harness/stubs/*.h`, `s1_replay_driver.c`（P1-5 平衡车真实 C 源码宿主机回放桩）
- `tests/unit/test_m2_s1_s2_analysis.py`（P1-5 真实 C 编译运行与两项真实源码变异 + P1-6 全量日志反例）
- `tests/unit/test_m1_netlist_and_tools.py`（V1 五种执行前核验情形 + R3 零写入回归）
- `evals/m2/dock_v2_resources.json`、`evals/m2/dock_v2_f103_build_report.md`、`evals/m2/s1_balance_car_audit.md`、`evals/m2/s2_balance_car_timing_report.md`、`evals/m2/remediation_retest_summary.md`

---

## 4. 受保护只读输入前后摘要对照与零副作用核查

| 受保护文件 | 整改前 SHA-256 | 整改后 SHA-256 | 比对结果 |
| --- | --- | --- | --- |
| `hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json` | `643ebfab7920eaacc249f20d1d20f70edfbd556c79f5db652843816038feb52f` | `643ebfab7920eaacc249f20d1d20f70edfbd556c79f5db652843816038feb52f` | **完全一致** |
| `hardware/PID_Balance_Car_3MCU_V7/PID_Balance_Car_3MCU_V7.eprj3` | `e3b510324f8349ec356f54661f9473c144b374f7e4a1a4a4fe18cec5b9a2c281` | `e3b510324f8349ec356f54661f9473c144b374f7e4a1a4a4fe18cec5b9a2c281` | **完全一致** |
| `hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3` | `a21193b668adaeaebbb9844d0534f8c14f29f234a1c314480e8b6703602ef8ba` | `a21193b668adaeaebbb9844d0534f8c14f29f234a1c314480e8b6703602ef8ba` | **完全一致** |
| `pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip` | `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48` | `ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48` | **完全一致** |

- **仓库根 `.embeddedskills/` 核查**：不存在（`False`）。
- **宿主机配套插件目录核查**：所有测试仅以只读方式读取本机配套目录，未对插件目录做任何改动或写入；隔离单测验证 `schfirm` 调用子进程全程开启 `-B` 与 `PYTHONDONTWRITEBYTECODE=1`，生成 0 个 `__pycache__`。

---

## 5. 独立复核追补修复表（F1–F12，对应 `M2独立复核报告.md` 第 2–4 节）

| 复核项 | 复核暴露问题 | 改动位置 | 对应新增自动化回归 / 验证结论 |
| --- | --- | --- | --- |
| **F1 · P0-2 重复针号端点查询** | 同元件两记录同声明 `J1.1`（WRONG/RIGHT）交换顺序返回不同 PASS 结论 | `src/schfirm/netlist.py` (`parse_exported_netlist`, `trace_endpoint`)、`src/schfirm/cli.py` | `test_audit_f1_duplicate_pin_number_endpoint_blocked_order_independent` + 独立 wheel 复核：交换顺序均返回 `BLOCKED (ambiguous_pin)` 与相同排序候选（另兼容 Windows UTF-8 BOM JSON） |
| **F2 · P0-2 双空 `pinInfoMap={}`** | 两侧仅 J1 且 `pinInfoMap={}`（0 针可比）仍报 `exact_match`/`zero_diff=true` | `src/schfirm/native_sch.py` (`compare_netlists`) | `test_audit_f2_both_sides_explicit_empty_pin_map_never_exact_match`：返回 `uncomparable (empty_pin_map)`、`full_coverage=False`、`zero_diff=False`、CLI `BLOCKED (rc=2)` |
| **F3 · P0-1/P0-2 `BUS` 覆盖缺口透传** | 命名导线页含未支持 `BUS` 图元时对比仍报无警告 `PASS` 与 `full_coverage=true` | `src/schfirm/native_sch.py`、`src/schfirm/cli.py` | `test_audit_f3_bus_primitive_coverage_gap_propagates_to_compare`：分离 `parsed_pins_exact_match=True` 与 `full_coverage=False`、`comparable_status=partial_coverage_match`、CLI `CONDITIONAL_PASS` 带显式告警 |
| **F4 · P0-3 分时绕过/未知信号/BOOT0/空 pins** | 常驻+分组及不同分组绕过 I2C1 检查、`USART1.NSS` 误放行、`boot0_state="unknown"` 0 未知、空 `pins` 列入已核验 | `src/schfirm/resource_check.py`（极大同时有效集、硬件 `NSS` 归位 `SPI1/2`、显式 `boot0` 枚举、空 `pins` 移出已核验并记缺口） | `test_audit_f4_time_sharing_bypass_unknown_signal_boot0_and_empty_pins`：全 6 组正反例通过（保留合法 `time_shared_slot` 与 `SPI1.NSS=PA4` 对照） |
| **F5 · P0-4b I²C 统一总时限** | 仅在每帧前检查总时限，60 ms/3 帧、300 ms+240 ms 延迟、5 ms/1 帧超期后仍返 `I2C_OK` | `firmware/dock_v2_f103/src/drv_i2c_sht30.c` (`remaining_budget_ms`, `drv_sht30_read_single`, `drv_i2c1_verify_recovery`) | `test_dock_v2_host.c` Case 7a/7b/7c：3 组超限预算全部返回 `I2C_ERR_TIMEOUT`，正常 300 ms/3 帧仍 `I2C_OK` |
| **F6 · 新增 ADC 逐档 PA0 核查** | 仅核对 PA0 三档均值，PA0 复制 PA1（1024/2048/3072）时均值 2048 仍 PASS | `firmware/dock_v2_f103/inc/drv_pwm_adc_dma.h`, `src/drv_pwm_adc_dma.c`, `src/app_selftest.c` | `test_dock_v2_host.c` Case 5：保留 `midref_pa0_steps[3]` 并逐档核对 `2048 ± 250`，PA0 跟随 PA1 立即报 `LOOPBACK_ERR_OUT_OF_RANGE` FAIL |
| **F7 · P1-6 重叠总线事务与 `sample_seq=[]`** | `10–25` 与 `12–14` 排序后产出 `-11 ms` 且 `OK`；`sample_seq=[]` 抛 `TypeError` | `src/schfirm/timing.py` | `test_audit_f7_overlapping_bus_events_after_sort_and_unhashable_sample_seq`：重叠事务排序后报 `INVALID_DATA` 与 `overlapping_bus_events`（绝无负间隔）；`sample_seq=[]` 按行拒绝 |
| **F8 · P0-1 无名导线仅改文件名假差异** | 同字节 `.esch2` 改页名后因 synthetic ID 含路径报 2 针差异 | `src/schfirm/native_sch.py` (`compare_netlists`) | `test_audit_f8_unnamed_wire_renamed_page_file_no_false_diff`：无名连通按页内端点集合跨页名比对，零假差异且保持不同无名组隔离 |
| **F9 · V1 包内子模块 AST 漏检** | `import pkg.sub` / `from pkg import sub` 仅检 `pkg/__init__.py` 漏掉 `pkg/sub.py` | `src/schfirm/skills_bridge.py` (`_collect_local_imported_files`) | `test_audit_f9_v1_ast_catches_package_submodules_and_dynamic_imports`：完整解析多级包路径、相对导入、动态变量 `__import__` 阻断，同时放行常量标准库 `__import__('time')` |
| **F10 · V1 已安装但入口文件缺失** | 目录与 `SKILL.md` 存在但入口脚本缺失时严格模式仍走 `native_fallback` (rc=0) | `src/schfirm/skills_bridge.py` (`discover_workspace_readonly`) | `test_audit_f10_installed_skill_with_missing_entrypoint_blocked_in_strict_mode` + 独立 wheel：`--no-fallback` 返回 `BLOCKED (rc=2, script_missing)`，默认回退准确计 `fallbacks_used=1` |
| **F11 · Windows CP936 管道编码** | 默认中文 Windows 未设 `PYTHONUTF8` 时 4 项测试因 GBK 输出按 UTF-8 解码失败 | `src/schfirm/cli.py` (`_configure_utf8_stdio`), `src/schfirm/skills_bridge.py` (`_run_json_script`) | `test_audit_f11_cli_outputs_valid_utf8_json_without_pythonutf8_env` + 全套 52 项在未设 `PYTHONUTF8` 条件下 52/52 通过 |
| **F12 · 覆盖与观测边界透明化** | 自检默认跳过 2 项仍打印 `Overall=PASS`；C5 UB 写入次数需限定编译器观测边界；主机桩未含真实 BSP | `firmware/dock_v2_f103/src/app_selftest.c`、`evals/m2/dock_v2_f103_build_report.md`、`evals/m2/s1_balance_car_audit.md` | 子集运行显式输出 `Overall=PASS_SUBSET executed=x/6 blocked=b skipped=y`；报告与测试明确界定 `clang -O0` 观测，第二轮复核项 C 已补入真实 `bsp_dock_v2.c` 宿主机桩测试 |

---

## 6. 第二轮独立复核针对性修复表（项 A / B1 / B2 / C 及 5 项次要遗漏，对应 `M2第二轮独立复核.md`）

| 复核项 | 第二轮复核暴露问题 | 改动位置 | 对应新增自动化回归（+6 项） / 验证结论 |
| --- | --- | --- | --- |
| **项 A · 跨页重复位号无名线交换漏判** | 两页均含 `R1`/`R2` 但唯一 ID 不同（`A1/A2` 与 `B1/B2`），换线 `A1→B2, B1→A2` 后因无名网端点集退回 `designator` 且 `np.net == rp.net` 短路，误判 `PASS / zero_diff=true / 8 pins` | `src/schfirm/native_sch.py`（`_build_unnamed_endpoint_sets` 改为使用已配对规范元件身份 `pair:<idx>`；对 `unnamed_local_connectivity` 移除 `np.net != rp.net` 短路始终比对端点集） | `test_audit_r2_item_a_cross_page_duplicate_designator_unnamed_swap_detected` + 独立 wheel 复核：仅改页名仍 `PASS (8/8)`，跨页换线正反向均返回 `FAIL (rc=1, zero_diff=False, pin_diff_count=4)` |
| **项 B1 · GPIO/DMA/EXTI 同组同槽漏检** | `gpios`、`dma`、`exti` 登记占用时漏传 `time_shared_slot`，同组同时间槽下 PA0 双 GPIO、SPI1_RX/USART3_TX 争 DMA1_CH2、PA0/PB0 争 EXTI0 均误判 `PASS` | `src/schfirm/resource_check.py`（`_norm_opt_str` 统一向 `gpios`/`dma`/`exti` 登记 `time_shared_slot` 并纳入同占用去重键；同步改 `utf-8-sig` 读 BOM JSON） | `test_audit_r2_item_b1_same_group_same_slot_conflicts_for_gpio_dma_exti_and_mixed` + 独立 wheel 复核：同组同槽三类冲突全部 `FAIL`，同组不同槽保持合法 `PASS` |
| **项 B2 · 软件片选键名覆盖硬件引脚** | `{**pins_dict, **sw_cs_pins}` 合并字典导致 `software_cs_pins={"SCK": "PA4"}` 覆盖硬件 `SCK=PA5`，掩盖 `PA5` 冲突 | `src/schfirm/resource_check.py`（禁止覆盖合并，检出 `software_cs_signal_name_collision` 冲突并分轨登记硬件与 `SW_CS:<sig>` 引脚） | `test_audit_r2_item_b2_software_cs_key_collision_does_not_hide_pin_conflict`：同时检出 `software_cs_signal_name_collision` 与 `PA5` 硬件 `pin_conflict` |
| **项 C · 真实 BSP 时钟回退后 APB1 上报错误** | `PLLRDY` 或 `SWS_PLL` 切换超时回退至 HSI 时 `RCC->CFGR` 仍留有 `PPRE1=DIV2`（实际 APB1=4 MHz），但 `bsp_init()` 硬编码 `apb1_hz=8 MHz` | `firmware/dock_v2_f103/inc/bsp_dock_v2.h`, `src/bsp_dock_v2.c`, `src/main.c`, `src/app_selftest.c`, `tests/test_dock_v2_bsp_host.c`, `tests/mock_stm32f1xx.h` | `test_audit_r2_item_c_real_bsp_clock_fallback_and_apb1_readback`（真实 `src/bsp_dock_v2.c` 宿主机编译运行）：超时回退先恢复 `PPRE1/PPRE2/HPRE=DIV1` 与 0WS 再由 `RCC->CFGR` 实算全部总线频率；锁定 `PPRE1=DIV2` 时如实上报 `4 MHz`；正常 72 MHz 实算 `APB1=36 MHz` 且 `CAN1->BTR BRP=5` |
| **次要 1 · Flash 阻断被计入 `executed=6/6`** | `app_selftest.c` 将 `ST_BLOCKED` 计入 `executed` | `firmware/dock_v2_f103/src/app_selftest.c`, `tests/test_dock_v2_host.c` | `test_p0_4_dock_v2_real_c_drivers_host_suite`：Flash 阻断精确输出 `executed=5/6 blocked=1 skipped=0`；默认跳过输出 `executed=4/6 blocked=0 skipped=2`；全通 `executed=6/6 blocked=0 skipped=0` |
| **次要 2 · 元件/端点查询一致性与 BUS 透出** | 重复针号/空针表查整个元件 `--component J1` 仍返 `PASS`；含 `BUS` 页查端点/元件隐藏 `coverage_gaps` | `src/schfirm/netlist.py` (`trace_component`, `trace_endpoint`), `src/schfirm/cli.py` | `test_audit_r2_component_and_endpoint_query_consistency`：重复针号/空针表 `--component` 均返 `BLOCKED`（且不误伤唯一同器件邻脚 `--endpoint J1.2`）；含 `BUS` 页 `--endpoint`/`--component` 均透出 `coverage_gaps` 并降为 `CONDITIONAL_PASS` |
| **次要 3 · `boot0_state` 未知前缀被放行** | `pulled_down_unknown`/`gnd_unverified` 因宽泛 `startswith` 前缀误判 `PASS` | `src/schfirm/resource_check.py`（显式拒绝 `unknown`/`unverified`/`unspecified`/`tbd`/`maybe`/`?` 词元 + 严格白名单正则 `_BOOT0_SAFE_RE`） | `test_audit_r2_boot0_strict_whitelist_and_duplicate_decl_linear_scaling`：`pulled_down_unknown`/`gnd_unverified`/`pulled_down_tbd` 均计入未知缺口非 `PASS`，合法 `pulled_down_10k`/`gnd_direct` 仍 `PASS` |
| **次要 4 · 分时资源枚举大量重复声明退化** | `_maximal_coactive_groups` 对重复声明指数膨胀（19 项耗时 0.286 s） | `src/schfirm/resource_check.py`（按 `(group, slot)` 线性预归并 + 无互斥槽位 O(N) 快路径） | `test_audit_r2_boot0_strict_whitelist_and_duplicate_decl_linear_scaling`：50 条重复 `I2C1` 声明耗时 `< 0.25 s`（实测 `< 0.01 s`） |
| **次要 5 · C5 UB 后观测测试可移植性界定** | `test_m2_s1_s2_analysis.py` 无条件断言 UB 后 `overwritten_after_zero` 仅反映 `clang -O0` 实测 | `tests/unit/test_m2_s1_s2_analysis.py` | `test_s1_real_c_compilation_replay_and_source_mutations`：将 UB 前确定性行为保留为无条件断言，将 UB 后覆写观测显式限定在宿主机 `clang` 工具链下校验 |

---

## 7. 第三轮独立复核针对性修复表（3 项 P0 + S11 CAN 降级分离 + 2 项 P2，对应 `M2第三轮独立复核.md`）

| 复核项 | 第三轮复核暴露问题 | 改动位置 | 对应新增自动化回归（+6 项） / 验证结论 |
| --- | --- | --- | --- |
| **P0-1 · 跨页复用内部/显式 ID 掩盖换线** | 双页工程位号 `R1..R4` 唯一但各页复用局部组件编号 `c1/c2`（或跨页重复显式 `Unique ID`），比较器用 `unique_id` 回查配对编号发生覆盖，导致跨页换线被误判为 `8/8 PASS` | `src/schfirm/native_sch.py`（`compare_netlists` 改按元件实例序号 `comp_idx` 绑定 `pair:<idx>`；重复位号消歧额外强制 `unique_id` 在全表全局唯一）、`src/schfirm/netlist.py`（`_build_traced_component` 自剔除校验页名与位号且最多剔除一次自身） | `test_audit_r3_p0_1_cross_page_reused_internal_or_explicit_id_swap_detected`：局部 `c1/c2` 与跨页重复显式 `Unique ID` 下双向换线均报 `FAIL (rc=1, pin_diff_count=4)`，仅改页名保持 `PASS (8/8)`，重复位号+交错局部 ID 返回 `BLOCKED (rc=2)` |
| **P0-2 · 同页重复位号合并两条独立无名线** | 同页两组 `R1/R2`（`Unique ID` 为 `A1/A2/B1/B2`）位于两条物理隔离导线，合成网名仅用 `designator` 导致单读被合并为 1 条 4 端点网且换线漏判 `PASS` | `src/schfirm/native_sch.py`（`_extract_page_connectivity` 将页内元件序号、`unique_id` 与针序号纳入无名网签名并加防碰撞集合） | `test_audit_r3_p0_2_same_page_duplicate_designators_two_unnamed_wires_not_merged`：单读 `CONDITIONAL_PASS` 且严格解析出 2 条双端点网；原样与仅改文件名 `PASS (8/8)`；双向换线 `FAIL (rc=1, pin_diff_count=4)`；身份不足时返回 `BLOCKED (rc=2)` |
| **P0-3 · 资源核查受键顺序和声明拆分影响** | `pins`/`software_cs_pins` 中 `"SCK "` 与 `"SCK"` 去空白直接构字典致后值覆盖前值；软硬件信号同名检查仅在单条声明内执行，拆分为两条常驻 `SPI1` 声明即绕过为 `PASS` | `src/schfirm/resource_check.py`（`_parse_signal_pin_mapping` 在去空白前报告归一化键冲突并保留全部物理引脚；软硬件同名碰撞与软件片选冲突统一移至 `coactive_sets` 核查；`check_mcu_resources_file` 增加原始 JSON 重复键拦截） | `test_audit_r3_p0_3a_resource_key_order_and_json_duplicate_key_invariance`、`test_audit_r3_p0_3b_split_declarations_software_cs_collision_and_mutex_control`：交换键顺序或拆分常驻声明均给出逐项一致的 `FAIL`，改名 `CS_FLASH` 与真互斥槽位对照保持 `PASS` |
| **P1 / S11 · 时钟回退下 CAN 速率未达 500 kbit/s** | 8 MHz / 4 MHz 时钟回退下 `CAN1->BTR` 实际推算为 `666.67` / `333.33 kbit/s`，内部环回仍使六项全开汇总输出 `Overall=PASS` | `firmware/dock_v2_f103/inc/drv_can1.h`, `src/drv_can1.c`, `src/app_selftest.c`, `tests/mock_stm32f1xx.h`, `tests/test_dock_v2_host.c`, `tests/test_dock_v2_bsp_host.c` | `test_audit_r3_s11_can_clock_fallback_degraded_bitrate_rejected_in_selftest`：分列 `clk_verified`、`loop_data`、`cfg_bps`、`target_bps=500000` 与 `actual_bus_bps=UNVERIFIED`；36 MHz 下 `PASS`，8 MHz / 4 MHz 下报 `DEGRADED_TARGET_UNMET` 且汇总 `Overall=FAIL`，时钟未确认判 `BLOCKED` |
| **P2-1 · 混合分组分时枚举性能退化** | 1 组双互斥槽叠加 19 个不同单槽分组时回溯耗时升至 `0.438 s` | `src/schfirm/resource_check.py`（`_maximal_coactive_groups` 将无组、无槽及单槽组并入常驻公共前缀，仅对多槽组做笛卡尔积） | `test_audit_r3_p2_mixed_groups_coactive_enumeration_linear_time`：1 组双槽 + 25 个单槽分组严格生成 2 个极大有效集，耗时 `< 0.05 s`（实测 `< 0.002 s`） |
| **P2-2 · 复测文档 4 个测试名与代码不一致** | 本文件第 6 节表格有 4 处 `test_audit_r2_*` 名称（及 1 处主机 C 测试名）与 `pytest --collect-only` 实际函数名不一致 | `evals/m2/remediation_retest_summary.md` | 已逐项核对 `pytest --collect-only` 输出，全表所有 `test_*` 名称均与实际收集名称 100% 一致，可直接按 `-k` 重跑 |

---

## 8. 第四轮独立复核修复与复测

本轮新增 8 项回归测试，修复前均能触发原问题。可以用 `uv run --frozen pytest -v -k test_audit_r4_` 单独重跑。

| 范围 | 修复与验证结果 |
| --- | --- |
| 独立 GPIO 重名 | 按信号来源、实例、信号和分时字段判重。安装包覆盖 14 个外设、22 套映射的 82 组信号。每组普通名、同名都能报冲突，禁用时通过。Dock V2 资源表副本的 13 对冲突均检出，原表及增加空闲 PC13 的对照通过。 |
| 导线几何与覆盖范围 | 统一查询、摘要和比较的覆盖缺口。缺坐标、空坐标、非有限坐标和孤立线段不再证明悬空。同页缺乏连接证据的端点返回 `BLOCKED` 和 `incomplete_wire_connectivity`。可靠的局部连接仍可查，保留缺口提示。缺页与明确的删除标记分别处理。 |
| 引脚映射输入 | `pins` 和 `software_cs_pins` 若提供，必须为 JSON 对象。键值对数组按两种顺序均拒绝。原始重复键与真实尾空格键并存时，保留所有物理占用并报告冲突。 |

从干净副本构建 wheel，安装到独立环境，使用前轮存档样例执行 135 次 CLI 调用，状态与预期全部吻合。其中 79 次正确检出差异或冲突，20 次阻断，8 次有条件通过，28 次通过。V7 的 172 针对照一致，Dock V2 PCB 读取 34 个元件、124 针。Ruff 通过。两次固件构建的 BIN、HEX 摘要与第三轮一致。

## 9. 明确遗留项（非本轮离线整改范围，不可伪称为已通过）

1. **Dock V2 实板验证（L3）**：**实板未验证**。W25Q64 实片 JEDEC/授权末扇区擦写、SHT30 实物测量与 `JP_FAULT` 物理拉低 3 帧恢复、PWM→RC→ADC 实物台阶电压、CAN1 内部环回实测及逻辑分析仪波形均待接入 Dock V2 实物板卡并获显式授权后执行。
2. **V7 平衡车 S2/S3 硬件观测**：**实板未验证**。背面 `TP3.3`/`TP3.4` 逻辑分析仪采样与实际 OLED/MPU6050 总线波形验证待后续 S3 阶段接板执行。
3. **补充计划 4 次独立自然语言会话验收**：原补充计划 R5/R6 要求的 4 次独立自然语言会话（命令行自动化测试不能替代）另列待执行。
4. **静态分析工具 `cppcheck`**：本机尚未安装，记为环境缺项，后续按需补装。
