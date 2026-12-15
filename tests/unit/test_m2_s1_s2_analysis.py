"""M2/S1/S2 单元测试：平衡车源工程体检（.map/GCC/调用序列/变异负例）与联合时序分析."""

from __future__ import annotations

import hashlib
import json
import shutil
import subprocess
import tempfile
import zipfile
from pathlib import Path
from typing import Any

import pytest

from schfirm.timing import (
    I2CTransactionSpec,
    analyze_control_sample_log,
    analyze_i2c_bus_only_log,
    estimate_i2c_sequence_timing,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
BALANCE_ZIP = (
    REPO_ROOT / "pid" / "平衡小车资料" / "che_pid" / "che_pid" / "PID_Project_Balance_Car.zip"
)
BALANCE_ZIP_SHA256 = "ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48"
S1_HARNESS_DIR = REPO_ROOT / "tests" / "fixtures" / "s1_balance_car_harness"


# ---------------------------------------------------------------------------
# S1: 源工程体检（.map / .list 活动路径 vs 丢弃函数、GCC 诊断、单周期全写入回放与变异检测）
# ---------------------------------------------------------------------------


def test_s1_archive_map_and_list_separate_active_vs_discarded() -> None:
    """S1：从随包 .map 与 .list 核实 PID_Update 与 HAL_UART_Transmit 位于丢弃区，活动路径为三环函数."""
    with zipfile.ZipFile(BALANCE_ZIP) as zf:
        map_text = zf.read("PID_Project_Balance_Car/Debug/PID_Project_Balance_Car.map").decode(
            "utf-8", errors="replace"
        )
        list_text = zf.read("PID_Project_Balance_Car/Debug/PID_Project_Balance_Car.list").decode(
            "utf-8", errors="replace"
        )

    discarded_section = map_text.split("Memory Configuration")[0]
    assert ".text.PID_Update" in discarded_section
    assert ".text.HAL_UART_Transmit_DMA" in discarded_section

    linked_section = map_text.split("Memory Configuration")[1]
    for fn in ("Zhili_PID", "Sudu_PID", "Zhuan_PID", "Smart_Car_Task"):
        assert fn in linked_section

    assert "<Smart_Car_Task>:" in list_text
    assert "<Zhili_PID>" in list_text
    assert "<Sudu_PID>" in list_text
    assert "<Zhuan_PID>" in list_text


def test_s1_arm_gcc_syntax_check_with_subdir_mk_flags() -> None:
    """S1：沿用 subdir.mk 目标宏与头路径执行 -fsyntax-only -Wall -Wextra，保留真实编译警告."""
    arm_gcc = shutil.which("arm-none-eabi-gcc")
    if not arm_gcc:
        pytest.skip("未检测到 arm-none-eabi-gcc，跳过 S1 GCC 语法检查")

    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(BALANCE_ZIP) as zf:
            zf.extractall(td)
        proj = Path(td) / "PID_Project_Balance_Car"
        common = [
            arm_gcc,
            "-mcpu=cortex-m3",
            "-std=gnu11",
            "-DDEBUG",
            "-DUSE_HAL_DRIVER",
            "-DSTM32F103xB",
            "-mthumb",
            "-mfloat-abi=soft",
            "-fsyntax-only",
            "-Wall",
            "-Wextra",
            f"-I{proj / 'Core/Inc'}",
            f"-I{proj / 'APP/Inc'}",
            f"-I{proj / 'Lib/Inc'}",
            f"-I{proj / 'Drivers/STM32F1xx_HAL_Driver/Inc'}",
            f"-I{proj / 'Drivers/STM32F1xx_HAL_Driver/Inc/Legacy'}",
            f"-I{proj / 'Drivers/CMSIS/Device/ST/STM32F1xx/Include'}",
            f"-I{proj / 'Drivers/CMSIS/Include'}",
        ]

        res_task = subprocess.run(
            [*common, str(proj / "APP/Src/task_main.c")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        assert res_task.returncode == 0
        assert "-Wreturn-type" in res_task.stderr
        assert "-Wunused-but-set-variable" in res_task.stderr
        assert "fabs" in res_task.stderr

        res_motor = subprocess.run(
            [*common, str(proj / "Lib/Src/Motor.c")],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        # Motor.c 尽管丢弃了 Motor_xianfu 返回值，GCC -Wall -Wextra 退出 0 且无警告 -> 需数据流复核
        assert res_motor.returncode == 0
        assert res_motor.stderr.strip() == ""


def _find_host_cc() -> str:
    for candidate in ("clang", "gcc", "cc"):
        found = shutil.which(candidate)
        if found:
            return found
    pytest.fail("Host C compiler (clang/gcc) required for P1-5 real Balance Car C replay")


def _compile_and_run_balance_car_c(
    work_dir: Path,
    *,
    mutate_fn: Any = None,
) -> tuple[dict[str, Any], str]:
    """Extract PID_Project_Balance_Car.zip to isolated dir, optionally mutate real C files, compile & run."""
    with zipfile.ZipFile(BALANCE_ZIP) as zf:
        zf.extractall(work_dir)
    proj = work_dir / "PID_Project_Balance_Car"
    if mutate_fn is not None:
        mutate_fn(proj)

    # Single forward declaration for non-control OLED helper so Clang compiles unmodified task_main.c
    compat = work_dir / "host_compat.h"
    compat.write_text("void OLED_Proc(void);\n", encoding="utf-8")
    exe = work_dir / "s1_replay.exe"
    cc = _find_host_cc()
    cmd = [
        cc,
        "-std=gnu11",
        "-O0",
        "-ffunction-sections",
        "-fdata-sections",
        "-Wall",
        "-Wextra",
        "-Wno-error=implicit-function-declaration",
        "-Wno-error=return-mismatch",
        "-include",
        str(compat),
        f"-I{S1_HARNESS_DIR / 'stubs'}",
        f"-I{proj / 'APP' / 'Inc'}",
        f"-I{proj / 'Lib' / 'Inc'}",
        str(S1_HARNESS_DIR / "s1_replay_driver.c"),
        str(proj / "APP" / "Src" / "task_main.c"),
        str(proj / "Lib" / "Src" / "Motor.c"),
        str(proj / "Lib" / "Src" / "zyf_pid.c"),
        "-o",
        str(exe),
    ]
    comp = subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    assert comp.returncode == 0, f"Host C compile failed:\n{comp.stderr}"

    run = subprocess.run([str(exe)], capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)
    assert run.returncode == 0, f"Host C replay failed:\nSTDOUT:\n{run.stdout}\nSTDERR:\n{run.stderr}"
    return json.loads(run.stdout), comp.stderr


def _strip_ub_values(payload: dict[str, Any]) -> dict[str, Any]:
    """Remove non-contract UB register observations when comparing deterministic control traces."""
    cloned = json.loads(json.dumps(payload))
    for key in ("over_15deg_25", "over_80deg_85"):
        section = cloned["c5_large_angle_boundaries"][key]
        section.pop("ub_observed_final_ccr1", None)
        section.pop("ub_observed_final_ccr2", None)
    return cloned


def test_s1_real_c_compilation_replay_and_source_mutations(tmp_path: Path) -> None:
    """P1-5：真实编译并运行原工程 C 源码（C1–C5 + 两项真实源码变异验证），保持原 zip 只读."""
    sha_before = hashlib.sha256(BALANCE_ZIP.read_bytes()).hexdigest()
    assert sha_before == BALANCE_ZIP_SHA256

    # 1. 基线：编译运行未改动的真实 task_main.c + Motor.c + zyf_pid.c
    base, base_stderr = _compile_and_run_balance_car_c(tmp_path / "baseline")
    assert "fabs" in base_stderr
    assert "Sudu_PID" in base_stderr
    assert "pwm_zhuan" in base_stderr

    # C1: IEEE-754 float (-1.8f - (-0.8f) = -0.99999994f -> 40.0f*err = -39.999996f -> int -39)
    c1 = base["c1_normal"]
    assert c1["zhili_out"] == -39
    assert c1["sudu_out"] == 0
    assert c1["zhuan_out"] == 10  # Zhuan_PID returns set_turn=10.0 instead of pwm_zhuan
    assert c1["pwm1"] == -149
    assert c1["pwm2"] == -169
    assert c1["writes"] == [
        {"motor": 1, "ccr": 3451, "brk": 1, "dir": 1},
        {"motor": 2, "ccr": 3431, "brk": 1, "dir": 0},
    ]

    # C2: 多拍编码器每 4 拍更新 + 速度环一阶低通与积分累积 + 偏角符号翻转
    c2 = base["c2_multitick_and_flip"]
    assert [t["speed_1"] for t in c2[:4]] == [0, 0, 0, 10]
    assert c2[3]["sudu_err0"] == pytest.approx(3.2, abs=1e-3)
    assert c2[3]["sudu_int"] == pytest.approx(3.2, abs=1e-3)
    assert c2[3]["sudu_out"] == 64
    assert c2[4]["sudu_int"] > c2[3]["sudu_int"]  # tick 5 multi-tick integral accumulation
    assert c2[5]["pitch"] == pytest.approx(-2.8, abs=1e-6)
    assert c2[5]["zhili_out"] == 40
    assert c2[5]["pwm1"] == 170
    assert c2[5]["pwm2"] == 150
    assert c2[5]["writes"] == [
        {"motor": 1, "ccr": 3430, "brk": 1, "dir": 0},
        {"motor": 2, "ccr": 3450, "brk": 1, "dir": 1},
    ]

    # C3: 独立直测 Motor1_SetPWM / Motor2_SetPWM 限幅边界（不经过 >15° 路径）
    c3_map = {item["input_pwm"]: item["writes"] for item in base["c3_motor_clamp_direct"]}
    assert c3_map[0] == [
        {"motor": 1, "ccr": 3600, "brk": 0, "dir": 0},
        {"motor": 2, "ccr": 3600, "brk": 0, "dir": 0},
    ]
    assert c3_map[1500][0]["ccr"] == 2100 and c3_map[1500][1]["ccr"] == 2100
    assert c3_map[-1500][0]["ccr"] == 2100 and c3_map[-1500][1]["ccr"] == 2100
    # 实证 Motor_xianfu 返回值被丢弃：±1501 写入 2099（非 2100），±2500 写入 1100
    assert c3_map[1501][0]["ccr"] == 2099 and c3_map[1501][1]["ccr"] == 2099
    assert c3_map[-1501][0]["ccr"] == 2099 and c3_map[-1501][1]["ccr"] == 2099
    assert c3_map[2500][0]["ccr"] == 1100 and c3_map[2500][1]["ccr"] == 1100
    assert c3_map[-2500][0]["ccr"] == 1100 and c3_map[-2500][1]["ccr"] == 1100

    # C4: Switch=0 明确停机 + 按键重开恢复控制
    c4 = base["c4_switch_off_and_reenable"]
    assert c4["switch_off_tick"]["switch_after"] == 0
    assert c4["switch_off_tick"]["writes"] == [
        {"motor": 1, "ccr": 3600, "brk": 0, "dir": 0},
        {"motor": 2, "ccr": 3600, "brk": 0, "dir": 0},
    ]
    assert c4["reenable_after_key1"]["switch_after"] == 1
    assert c4["reenable_after_key1"]["pwm1"] == -149

    # C5: 15° 安全边界 vs >15° 未定义覆写 vs >=80° 死分支
    # 可移植契约仅断言进入 UB 前的确定性动作（15°安全边界、清空积分、先写两次刹车 0、Switch 保持 1、80°分支跳过）；
    # 无值 return; 之后的写入次数仅作为当前宿主机 clang -O0 的单编译器观测记录，不作为跨编译器要求。
    c5 = base["c5_large_angle_boundaries"]
    assert c5["safe_15deg_edge"]["write_count"] == 2
    assert c5["safe_15deg_edge"]["zhili_out"] == -600
    assert c5["over_15deg_25"]["switch_after"] == 1
    assert c5["over_15deg_25"]["sudu_int_after"] == pytest.approx(0.0, abs=1e-6)
    assert c5["over_15deg_25"]["first_two_zero_brake"] is True
    assert c5["over_15deg_25"]["write_count"] >= 2
    assert c5["over_80deg_85"]["switch_after"] == 1
    assert c5["over_80deg_85"]["else_if_80deg_skipped"] is True
    assert c5["over_80deg_85"]["first_two_zero_brake"] is True
    assert c5["over_80deg_85"]["write_count"] >= 2
    if Path(_find_host_cc()).stem.lower().startswith("clang"):
        # 单编译器（clang -O0）观测记录：无值返回后控制流仍继续覆写两次电机，不可外推至其他编译器/优化级
        assert c5["over_15deg_25"]["overwritten_after_zero"] is True
        assert c5["over_80deg_85"]["overwritten_after_zero"] is True

    # 2. 真实源码变异 1（负例）：修改未链接函数 Lib/Src/zyf_pid.c:PID_Update -> 活动输出零变化
    def _mutate_unused_pid_update(proj: Path) -> None:
        target = proj / "Lib" / "Src" / "zyf_pid.c"
        text = target.read_text(encoding="utf-8", errors="replace")
        old = "p->Out = p->Kp * p->Error0 + p->Ki * p->ErrorInt + p->Kd * (p->Error0 - p->Error1);"
        assert old in text
        target.write_text(text.replace(old, "p->Out = 99999.0f;"), encoding="utf-8")

    mut_unused, _ = _compile_and_run_balance_car_c(
        tmp_path / "mut_unused_pid", mutate_fn=_mutate_unused_pid_update
    )
    assert _strip_ub_values(mut_unused) == _strip_ub_values(base)

    # 3. 真实源码变异 2（正例）：修改活动路径 APP/Src/task_main.c 中 zhili.Kp (40.0 -> 45.0) -> 立即检出偏差
    def _mutate_active_zhili_kp(proj: Path) -> None:
        target = proj / "APP" / "Src" / "task_main.c"
        text = target.read_text(encoding="utf-8", errors="replace")
        old = ".Kp = 40.0,"
        assert old in text
        target.write_text(text.replace(old, ".Kp = 45.0,", 1), encoding="utf-8")

    mut_active, _ = _compile_and_run_balance_car_c(
        tmp_path / "mut_active_kp", mutate_fn=_mutate_active_zhili_kp
    )
    assert mut_active["c1_normal"]["zhili_out"] == -44  # delta = -5
    assert mut_active["c1_normal"]["pwm1"] == -154
    assert mut_active["c1_normal"]["pwm2"] == -174
    assert mut_active["c1_normal"]["writes"][0]["ccr"] == 3446  # baseline 3451 -> delta -5
    assert mut_active["c2_multitick_and_flip"][5]["zhili_out"] == 45  # baseline 40 -> delta +5
    assert mut_active["c3_motor_clamp_direct"] == base["c3_motor_clamp_direct"]  # Motor.c unaffected

    # 4. 确认原压缩包只读未动
    sha_after = hashlib.sha256(BALANCE_ZIP.read_bytes()).hexdigest()
    assert sha_after == BALANCE_ZIP_SHA256


# ---------------------------------------------------------------------------
# S2: 软硬件联合时序分析（25.02 ms 推导、三组对照变体、两类日志回放）
# ---------------------------------------------------------------------------


def _oled_frame_transactions(pages: int) -> list[I2CTransactionSpec]:
    """按 oled.c 每页 3 笔命令(addr 1B + 2B) + 1 笔数据(addr 1B + ctrl 1B + 128B) 构造事务列表."""
    return [
        I2CTransactionSpec(label="oled_cmd", addr_bytes=1, payload_bytes=2, repeat=3 * pages),
        I2CTransactionSpec(label="oled_data", addr_bytes=1, payload_bytes=129, repeat=pages),
    ]


def test_s2_oled_timing_derivation_and_three_control_variants() -> None:
    """S2：验证 8 页 @ 400 kHz = 25.02 ms 推导及降半速、改页数、提前 NACK 三组对照."""
    # 基线：8 页 @ 400 kHz, 9 clk/byte
    base = estimate_i2c_sequence_timing(bus_hz=400_000, transactions=_oled_frame_transactions(8))
    assert base["full_frame_formula_applicable"] is True
    assert base["planned_transaction_count"] == 32
    assert base["total_bytes"] == 1112
    assert base["total_clocks"] == 10008
    assert base["theoretical_duration_ms"] == pytest.approx(25.02, abs=1e-6)

    # 对照 1：总线速率减半（200 kHz）-> 理论耗时精确翻倍（50.04 ms）
    half_clk = estimate_i2c_sequence_timing(bus_hz=200_000, transactions=_oled_frame_transactions(8))
    assert half_clk["theoretical_duration_ms"] == pytest.approx(50.04, abs=1e-6)

    # 对照 2：改刷新页数（4 页 @ 400 kHz）-> 按事务成比例重算（12.51 ms）
    half_pages = estimate_i2c_sequence_timing(
        bus_hz=400_000, transactions=_oled_frame_transactions(4)
    )
    assert half_pages["planned_transaction_count"] == 16
    assert half_pages["theoretical_duration_ms"] == pytest.approx(12.51, abs=1e-6)

    # 对照 3：设备提前 NACK -> 完整帧公式不再适用，返回截断估计
    nack = estimate_i2c_sequence_timing(
        bus_hz=400_000,
        transactions=_oled_frame_transactions(8),
        early_nack_at_transaction_index=0,
    )
    assert nack["full_frame_formula_applicable"] is False
    assert nack["completed_bytes_before_abort"] == 1
    assert nack["truncated_duration_ms"] == pytest.approx(0.0225, abs=1e-6)


def test_s2_bus_only_vs_timestamped_control_log_boundaries() -> None:
    """S2：分别核实仅 I²C 总线日志与带控制时间戳/样本序号日志可计算与不可计算的量."""
    bus_events = [
        {"start_ms": 0.0, "end_ms": 26.4, "addr": "0x3C", "ack": True, "role": "oled_refresh"},
        {"start_ms": 26.6, "end_ms": 27.2, "addr": "0x68", "ack": True, "role": "imu_read"},
        {"start_ms": 27.5, "end_ms": 53.9, "addr": "0x3C", "ack": True, "role": "oled_refresh"},
        {"start_ms": 54.1, "end_ms": 54.7, "addr": "0x68", "ack": True, "role": "imu_read"},
    ]
    bus_rep = analyze_i2c_bus_only_log(bus_events)
    assert bus_rep["role_occupancy_ms"]["oled_refresh"] == pytest.approx(52.8, abs=1e-6)
    assert bus_rep["imu_inter_read_intervals_ms"] == [pytest.approx(27.5, abs=1e-6)]
    assert bus_rep["nack_count"] == 0
    # 仅总线日志绝不能宣称算出了消费样本年龄或 CPU 姿态解算完成
    assert bus_rep["sample_age_computable"] is False
    assert bus_rep["cpu_pose_completion_proven"] is False

    # 带真实采样时间戳与样本序号的控制日志 -> 计算精确 sample_age_ms
    ctrl_true = [
        {"control_ts_ms": 28.0, "sample_seq": 10, "sample_ts_ms": 27.2},
        {"control_ts_ms": 29.0, "sample_seq": 10, "sample_ts_ms": 27.2},
        {"control_ts_ms": 30.0, "sample_seq": 10, "sample_ts_ms": 27.2},
        {"control_ts_ms": 55.0, "sample_seq": 11, "sample_ts_ms": 54.7},
    ]
    rep_true = analyze_control_sample_log(ctrl_true)
    assert rep_true["age_metric_kind"] == "true_sample_age_ms"
    assert rep_true["duplicate_sample_consume_count"] == 2
    assert rep_true["ages_ms"] == [0.8, 1.8, 2.8, 0.3]
    assert rep_true["max_age_ms"] == pytest.approx(2.8, abs=1e-6)

    # 缺少硬件采样时间、仅有软件更新时间戳 -> 必须显式标注 time_since_sw_update_ms
    ctrl_sw = [
        {"control_ts_ms": 28.0, "sample_seq": 10, "sw_update_ts_ms": 27.4},
        {"control_ts_ms": 29.0, "sample_seq": 10, "sw_update_ts_ms": 27.4},
    ]
    rep_sw = analyze_control_sample_log(ctrl_sw)
    assert rep_sw["age_metric_kind"] == "time_since_sw_update_ms"
    assert rep_sw["ages_ms"] == [0.6, 1.6]


def test_p1_6_i2c_bus_log_rejects_bad_ack_out_of_order_and_corrupt_timestamps() -> None:
    """P1-6：总线日志严格校验 ack 类型/缺失、乱序时间戳、NaN/Inf、倒置与空/单条边界."""
    # 1. ack="false" 字符串与缺失 ack 均不得计作成功
    bad_ack = [
        {"start_ms": 0.0, "end_ms": 1.0, "ack": "false", "role": "imu_read"},
        {"start_ms": 2.0, "end_ms": 3.0, "role": "imu_read"},
    ]
    r_ack = analyze_i2c_bus_only_log(bad_ack)
    assert r_ack["status"] == "INVALID_DATA"
    assert r_ack["raw_row_count"] == 2
    assert r_ack["valid_row_count"] == 0
    assert r_ack["rejected_row_count"] == 2
    assert r_ack["invalid_ack_count"] == 1
    assert r_ack["unknown_ack_count"] == 1
    assert r_ack["imu_successful_read_count"] == 0
    assert r_ack["rejected_rows"][0]["row_index"] == 1
    assert "invalid_ack_type:str" in r_ack["rejected_rows"][0]["reason"]
    assert r_ack["rejected_rows"][1]["row_index"] == 2
    assert "missing_ack" in r_ack["rejected_rows"][1]["reason"]

    # 2. 两笔已应答 IMU 读按 20-21、10-11 倒序送入：默认拒绝并指出原行号，不产生负间隔
    ooo = [
        {"start_ms": 20.0, "end_ms": 21.0, "ack": True, "role": "imu_read"},
        {"start_ms": 10.0, "end_ms": 11.0, "ack": True, "role": "imu_read"},
    ]
    r_ooo = analyze_i2c_bus_only_log(ooo)
    assert r_ooo["status"] == "INVALID_DATA"
    assert r_ooo["valid_row_count"] == 2
    assert r_ooo["imu_intervals_valid"] is False
    assert r_ooo["imu_inter_read_intervals_ms"] == []
    assert any(item["row_index"] == 2 for item in r_ooo["out_of_order_rows"])

    # 显式开启排序时保留原行号并算出正间隔 10.0 ms
    r_sorted = analyze_i2c_bus_only_log(ooo, sort_by_timestamp=True)
    assert r_sorted["status"] == "OK"
    assert r_sorted["sorted_by_timestamp"] is True
    assert r_sorted["original_row_indices"] == [2, 1]
    assert r_sorted["imu_inter_read_intervals_ms"] == [pytest.approx(10.0, abs=1e-6)]
    assert any(item["row_index"] == 2 for item in r_sorted["out_of_order_rows"])

    # 3. 空输入、单条事件、缺时间、NaN、Inf、结束早于开始
    r_empty = analyze_i2c_bus_only_log([])
    assert r_empty["status"] == "EMPTY"
    assert r_empty["raw_row_count"] == 0
    assert r_empty["sample_age_computable"] is False

    r_single = analyze_i2c_bus_only_log(
        [{"start_ms": 5.0, "end_ms": 6.2, "ack": True, "role": "imu_read"}]
    )
    assert r_single["status"] == "OK"
    assert r_single["valid_row_count"] == 1
    assert r_single["imu_inter_read_intervals_ms"] == []

    r_corrupt = analyze_i2c_bus_only_log(
        [
            {"start_ms": None, "end_ms": 1.0, "ack": True, "role": "imu_read"},
            {"start_ms": float("nan"), "end_ms": 2.0, "ack": True, "role": "imu_read"},
            {"start_ms": 2.0, "end_ms": float("inf"), "ack": True, "role": "imu_read"},
            {"start_ms": 5.0, "end_ms": 4.0, "ack": True, "role": "imu_read"},
            {"start_ms": 6.0, "end_ms": 7.0, "ack": True, "role": "imu_read"},
        ]
    )
    assert r_corrupt["status"] == "INVALID_DATA"
    assert r_corrupt["raw_row_count"] == 5
    assert r_corrupt["valid_row_count"] == 1
    assert r_corrupt["rejected_row_count"] == 4
    assert r_corrupt["valid_row_count"] + r_corrupt["rejected_row_count"] == r_corrupt["raw_row_count"]
    reasons = [row["reason"] for row in r_corrupt["rejected_rows"]]
    assert "missing_start_ms" in reasons[0]
    assert "non_finite_start_ms" in reasons[1]
    assert "non_finite_end_ms" in reasons[2]
    assert "end_before_start" in reasons[3]


def test_p1_6_control_log_separates_two_age_metrics_and_validates_edge_cases() -> None:
    """P1-6：混合时间戳分别统计两种年龄且不丢行，覆盖倒退、负年龄、双时间戳、缺时间戳与 NaN/Inf."""
    # 1. 核心反例：序号 1(ctrl=2, sample=1) + 序号 2(ctrl=20, sw_update=2) -> 分别统计 1 ms 与 18 ms
    mixed = [
        {"control_ts_ms": 2.0, "sample_seq": 1, "sample_ts_ms": 1.0},
        {"control_ts_ms": 20.0, "sample_seq": 2, "sw_update_ts_ms": 2.0},
    ]
    r_mix = analyze_control_sample_log(mixed)
    assert r_mix["status"] == "OK"
    assert r_mix["raw_row_count"] == 2
    assert r_mix["valid_row_count"] == 2
    assert r_mix["rejected_row_count"] == 0
    assert r_mix["missing_timestamp_count"] == 0
    assert r_mix["age_metric_kind"] == "mixed_separate_metrics"
    assert r_mix["ages_ms"] is None  # 严禁混算
    assert r_mix["true_sample_age"]["count"] == 1
    assert r_mix["true_sample_age"]["values_ms"] == [pytest.approx(1.0, abs=1e-6)]
    assert r_mix["true_sample_age"]["max_ms"] == pytest.approx(1.0, abs=1e-6)
    assert r_mix["true_sample_age"]["avg_ms"] == pytest.approx(1.0, abs=1e-6)
    assert r_mix["time_since_sw_update"]["count"] == 1
    assert r_mix["time_since_sw_update"]["values_ms"] == [pytest.approx(18.0, abs=1e-6)]
    assert r_mix["time_since_sw_update"]["max_ms"] == pytest.approx(18.0, abs=1e-6)
    assert r_mix["time_since_sw_update"]["avg_ms"] == pytest.approx(18.0, abs=1e-6)

    # 2. 双时间戳并存 + 均缺失 + 重复样本复用 -> 行数精确守恒
    both_and_none = [
        {"control_ts_ms": 10.0, "sample_seq": 1, "sample_ts_ms": 8.0, "sw_update_ts_ms": 9.0},
        {"control_ts_ms": 11.0, "sample_seq": 1},  # 均缺失且复用样本 1
    ]
    r_bn = analyze_control_sample_log(both_and_none)
    assert r_bn["status"] == "OK"
    assert r_bn["valid_row_count"] == 2
    assert r_bn["both_timestamps_count"] == 1
    assert r_bn["missing_timestamp_count"] == 1
    assert r_bn["duplicate_sample_consume_count"] == 1
    assert r_bn["true_sample_age"]["values_ms"] == [pytest.approx(2.0, abs=1e-6)]
    assert r_bn["time_since_sw_update"]["values_ms"] == [pytest.approx(1.0, abs=1e-6)]
    assert (
        r_bn["true_sample_age"]["count"]
        + r_bn["time_since_sw_update"]["count"]
        - r_bn["both_timestamps_count"]
        + r_bn["missing_timestamp_count"]
        == r_bn["valid_row_count"]
    )

    # 3. 异常输入：空输入、单条、负年龄、NaN/Inf、控制时刻倒退
    r_empty = analyze_control_sample_log([])
    assert r_empty["status"] == "EMPTY"
    assert r_empty["raw_row_count"] == 0

    r_single = analyze_control_sample_log(
        [{"control_ts_ms": 5.0, "sample_seq": 1, "sample_ts_ms": 4.5}]
    )
    assert r_single["status"] == "OK"
    assert r_single["control_intervals_ms"] == []
    assert r_single["true_sample_age"]["values_ms"] == [pytest.approx(0.5, abs=1e-6)]

    r_bad = analyze_control_sample_log(
        [
            {"control_ts_ms": 10.0, "sample_seq": 1, "sample_ts_ms": 12.0},  # 负真实样本年龄
            {"control_ts_ms": 12.0, "sample_seq": 2, "sw_update_ts_ms": 15.0},  # 负软件更新年龄
            {"control_ts_ms": float("nan"), "sample_seq": 3, "sample_ts_ms": 1.0},
            {"control_ts_ms": 20.0, "sample_seq": 4, "sample_ts_ms": float("inf")},
            {"control_ts_ms": 25.0, "sample_seq": 5, "sample_ts_ms": 24.0},
            {"control_ts_ms": 22.0, "sample_seq": 6, "sample_ts_ms": 21.5},  # 控制时刻倒退
        ]
    )
    assert r_bad["status"] == "INVALID_DATA"
    assert r_bad["raw_row_count"] == 6
    assert r_bad["rejected_row_count"] == 4
    assert r_bad["valid_row_count"] == 2
    assert r_bad["control_intervals_valid"] is False
    assert r_bad["control_intervals_ms"] == []
    assert any(item["row_index"] == 6 for item in r_bad["out_of_order_rows"])
    bad_reasons = [row["reason"] for row in r_bad["rejected_rows"]]
    assert "negative_true_sample_age_ms" in bad_reasons[0]
    assert "negative_sw_update_age_ms" in bad_reasons[1]
    assert "non_finite_control_ts_ms" in bad_reasons[2]
    assert "non_finite_sample_ts_ms" in bad_reasons[3]


def test_audit_f7_overlapping_bus_events_after_sort_and_unhashable_sample_seq() -> None:
    """独立复核 F7：同总线重叠事务（10-25 与 12-14）排序后不得产出负间隔或 OK；sample_seq=[] 按行拒绝不抛 TypeError."""
    overlapping = [
        {"start_ms": 10.0, "end_ms": 25.0, "ack": True, "role": "imu_read"},
        {"start_ms": 12.0, "end_ms": 14.0, "ack": True, "role": "imu_read"},
    ]
    r_unsorted = analyze_i2c_bus_only_log(overlapping, sort_by_timestamp=False)
    assert r_unsorted["status"] == "INVALID_DATA"
    assert r_unsorted["imu_intervals_valid"] is False
    assert r_unsorted["imu_inter_read_intervals_ms"] == []

    r_sorted = analyze_i2c_bus_only_log(overlapping, sort_by_timestamp=True)
    assert r_sorted["status"] == "INVALID_DATA"
    assert r_sorted["imu_intervals_valid"] is False
    assert r_sorted["imu_inter_read_intervals_ms"] == []
    assert r_sorted["overlapping_bus_events"]

    # 正常不重叠乱序（20-21、10-11）显式排序后仍为正间隔 10.0 ms 且 OK
    r_ok = analyze_i2c_bus_only_log(
        [
            {"start_ms": 20.0, "end_ms": 21.0, "ack": True, "role": "imu_read"},
            {"start_ms": 10.0, "end_ms": 11.0, "ack": True, "role": "imu_read"},
        ],
        sort_by_timestamp=True,
    )
    assert r_ok["status"] == "OK"
    assert r_ok["imu_inter_read_intervals_ms"] == [pytest.approx(10.0, abs=1e-6)]

    # sample_seq=[] 不可哈希类型：按行拒绝而非抛出未捕获 TypeError
    r_seq = analyze_control_sample_log(
        [
            {"control_ts_ms": 10.0, "sample_seq": [], "sample_ts_ms": 9.0},
            {"control_ts_ms": 11.0, "sample_seq": 1, "sample_ts_ms": 10.0},
        ]
    )
    assert r_seq["status"] == "INVALID_DATA"
    assert r_seq["rejected_row_count"] == 1
    assert r_seq["valid_row_count"] == 1
    assert "invalid_sample_seq_type:list" in r_seq["rejected_rows"][0]["reason"]
