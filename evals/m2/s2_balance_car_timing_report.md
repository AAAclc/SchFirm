# S2 软硬件联合时序分析报告：1 ms 控制周期 vs 共享 I²C OLED 阻塞刷新（含 P1-6 严格日志校验加固）

- **对应优化项**：补充计划 S2（联合时序分析 · M2–M3 · 衔接 D、F）及整改计划 P1-6
- **输入快照**：
  - 硬件网表：`hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json`（及原生 `PID_Balance_Car_3MCU_V7.eprj3` 逐针零差异确认）
  - 固件存档：`pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip`
- **结论边界**：本报告已完成**配置级理论推算**与**离线对照/异常日志回放验证**；真实板卡 `TP3.3`/`TP3.4` 逻辑分析仪波形采集**实板未验证**（待后续获准并接入实物后执行 S3）。

## 1. 从中断配置追到共享总线与消费端

| 观测量 | 硬件 / 源码出处 | 独立推导结论 |
| --- | --- | --- |
| **控制中断周期** | `.ioc:200`、`Core/Src/tim.c:46–51`（72 MHz、PSC=`72-1`、ARR=`1000-1`）、`task_main.c:210–243` | 配置推算 `TIM1` 中断周期为 **1.00 ms**；仅在 `Switch != 0` 时调用 `Smart_Car_Task()`。 |
| **编码器读取间隔** | `APP/Src/task_main.c:226–237` | 每 4 次 `TIM1` 回调读取一次（`Encoder_count >= 4`），配置推算 **4.00 ms**（保留与代码注释 `//5ms` 的不一致）。 |
| **姿态数据生产路径** | `task_main.c:197–203, 259–303`、`Lib/Src/mpu6050.c:147, 169–170` | 主循环 `main_task()` 顺序执行：**先阻塞调用 `OLED_Proc()` 全屏刷新，再调用 `MPU6050_Read_All(&hi2c1, &MM)`**；`TIM1` 中断直接消费共享全局变量 `MM`。 |
| **共享物理线路** | `V7-sch.json` & 原生 `.eprj3` 追踪 `iic_scl` / `iic_sda` | `iic_scl`：`U1.16 (B8)`、`J1.3`、`OLED1.3`、`R3.2`、`TP3.3`；<br>`iic_sda`：`U1.17 (B9)`、`J1.4`、`OLED1.4`、`R4.2`、`TP3.4`。<br>MPU6050 与 OLED 共用同一条 `I2C1` 总线；`R3/R4` 在网表中 `Add into BOM=no`，实际焊接与模块内上拉需实物确认。 |

## 2. OLED 全屏阻塞刷新理论总线占用推导

- **总线速率**：`Core/Src/i2c.c:41` 配置 `hi2c1.Init.ClockSpeed = 400000`（400 kHz 快速模式）。
- **每帧事务结构**（`Lib/Src/oled.c:33–35, 49–62, 173–184`）：
  - `OLED_PAGE = 8` 页、`OLED_COLUMN = 128` 列；
  - 每页发送 3 笔命令事务（设置页地址 + 列低地址 + 列高地址）：每笔 1 个 I²C 地址字节 + 2 个负载字节（控制字节 `0x00` + 命令字节）= `3 × (1 + 2) = 9` 字节；
  - 每页发送 1 笔显存数据事务：1 个 I²C 地址字节 + 1 个控制字节 (`0x40`) + 128 字节列数据 = `130` 字节；
  - 8 页合计：`8 × (9 + 130) = 1,112` 字节；
  - 按 NXP UM10204 §3.1.6 每字节含 ACK/NACK 共 9 个 SCL 时钟：`1,112 × 9 = 10,008` 时钟；
  - 理论总线时钟占用：`10,008 ÷ 400,000 = 0.02502 s = 25.02 ms`（通过 `schfirm.timing.estimate_i2c_sequence_timing` 独立验证）。

> **前提与边界**：上述 `25.02 ms` 仅假设全部 32 笔事务均正常 ACK 且实际 SCL 恰好为 400 kHz，**未计入** START/STOP、HAL 软件开销、MPU6050 自身读取与卡尔曼滤波耗时。它提示：在 1 ms 控制中断下，控制任务极可能连续约 25 次以上消费同一份历史姿态数据；但**不能将其写作实测刷新时间，也不能在无实测前直接断言它是失稳根因**。

## 3. 配置推算 vs 离线回放 vs 实板实测对照汇总

自动化复现见 `tests/unit/test_m2_s1_s2_analysis.py`（7 项全过）：

| 场景 / 变体 | 配置理论推算 | 离线日志回放结果 | 实板实测状态 | 差异解释与可证明边界 |
| --- | --- | --- | --- | --- |
| **基线（8 页 @ 400 kHz）** | `32` 笔事务、`1,112 B`、`10,008 clk` → **`25.02 ms`** | 合成总线日志复现 IMU 间隔受 OLED 占用拉长（`27.5 ms`） | **实板未验证** | 推算值不含起止与软件间隙；实板需以 `TP3` 波形为准 |
| **对照 1 · 总线降半速（200 kHz）** | `10,008 ÷ 200,000` → **`50.04 ms`**（精确 2.0×） | — | **实板未验证** | 验证估算工具严格随 `bus_hz` 成反比，未写死常数 |
| **对照 2 · 改刷新页数（4 页 @ 400 kHz）** | `16` 笔事务、`556 B`、`5,004 clk` → **`12.51 ms`**（精确 0.5×） | — | **实板未验证** | 局部刷新线性改变总线占用 |
| **对照 3 · 设备提前 NACK（第 0 笔）** | `full_frame_formula_applicable = false`，截断下界 `0.0225 ms` | — | **实板未验证** | **OLED 未装或提前 NACK 时，25.02 ms 完整帧公式直接失效** |
| **回放 1 · 仅 I²C 总线帧日志** | 预测 OLED 占用主窗口、相邻 IMU 读间隔 > 25 ms | OLED 占用 `52.8 ms`（两帧）、IMU 间隔 `27.5 ms`、`nack_count = 0`；`sample_age_computable = false`、`cpu_pose_completion_proven = false` | **实板未验证** | **仅总线抓包无法证明 CPU 姿态解算完成或消费时样本年龄** |
| **回放 2 · 带控制时间戳与样本序号日志** | 预测 1 ms 控制节拍多次复用同一样本序号 | 纯 `sample_ts_ms` 给出 `true_sample_age_ms`；纯 `sw_update_ts_ms` 给出 `time_since_sw_update_ms`；**混合日志分别独立统计两桶，绝不混算或静默丢行** | **实板未验证** | 须在同一单调毫秒时基下对齐；仅固件日志不能替代物理总线波形 |

## 4. P1-6 不可信日志与混合时间戳校验边界

`src/schfirm/timing.py` 已强制执行以下可追溯校验规则（均由 `test_p1_6_*` 单测锁定）：

1. **统一时基与行数守恒**：要求同一批次时间戳（ms）来自同一单调递增时基；每份输出均返回可核对的 `raw_row_count`、`valid_row_count`、`rejected_row_count`（恒满足 `valid + rejected == raw`）及带 1-based 原行号与具体原因的 `rejected_rows`。
2. **严格布尔 ACK（`analyze_i2c_bus_only_log`）**：仅接受 Python `bool`；字符串 `"false"` 等非法类型记入 `invalid_ack_count` 并拒绝，缺失 `ack` 记入 `unknown_ack_count` 并拒绝，**两者均不得计作成功读数**。
3. **时间倒置、乱序、同总线重叠与非有限值拒绝**：对缺时间、`NaN`、`±Inf`、`end_ms < start_ms`、控制时刻倒退、负年龄（`control_ts < sample_ts` 或 `control_ts < sw_update_ts`）及不可哈希 `sample_seq`（如列表/字典）逐行拒绝且不抛未捕获异常；默认（`sort_by_timestamp=False`）拒绝产出负数间隔并标出乱序原行号；显式 `sort_by_timestamp=True` 排序后**仍会复检单总线重叠事务与结束时刻倒置**（如 `10–25` 与 `12–14` 记入 `overlapping_bus_events` 并返回 `INVALID_DATA`，绝不输出 `-11 ms` 或 `OK`）。
4. **双年龄指标隔离统计（`analyze_control_sample_log`）**：始终独立输出 `true_sample_age`（`count`、`values_ms`、`row_indices`、`max_ms`、`avg_ms`）与 `time_since_sw_update` 两桶；例如记录 1 `(ctrl=2, sample=1)` 与记录 2 `(ctrl=20, sw_update=2)` 分别得出 `true_sample_age = 1.0 ms (n=1)` 与 `time_since_sw_update = 18.0 ms (n=1)`，且混态时 `ages_ms = None` 禁止混算；单行同时具备或同时缺失两类时间戳时分别计入 `both_timestamps_count` 与 `missing_timestamp_count`，满足 `true.count + sw.count - both + missing == valid_row_count`。

## 5. 面向 S3 的最小区分硬件观测计划（待实物与授权）

1. **测点与通道**：依据 `hardware/PID_Balance_Car_3MCU_V7/验收/V7背面测点坐标.csv`，探针接入背面 **`TP3.3` (`iic_scl`)**、**`TP3.4` (`iic_sda`)** 与共地，采样率 ≥ 4 MHz（≥ 10× 400 kHz SCL）。
2. **第一轮只读判别**：连续采集 ≥ 200 ms I²C 事务并解码地址 `0x3C` (OLED 7-bit, 写字节 `0x78`) 与 `0x68` (MPU6050 7-bit)：
   - 若实测每帧 OLED 事务占用 ~25–30 ms 且相邻成功 `0x68` 读取间隔被拉长至 ~28–35 ms，则证实总线阻塞假设；
   - 若出现大量 `0x3C` NACK（如未插屏幕），则改查软件超时等待或 CPU 软浮点占用；
   - 若需同时测量消费样本年龄，再配合一路 GPIO 翻转测点或带时间戳/样本序号的串口帧做时间对齐。
