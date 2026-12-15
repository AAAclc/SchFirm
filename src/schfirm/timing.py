"""通用软硬件联合时序估算与离线日志分析工具（S2 / P1-6 加固版）.

设计边界：
1. 严禁写入任何特定板卡、屏幕或固件的固定常数；全部参数由调用方按实际源码与配置传入。
2. 明确区分配置推算（theoretical）与日志/实测统计（observed），并显式标注每种日志能算与不能算的量。
3. 当发生提前 NACK / 中止时，显式判定完整帧理论公式不再适用。
4. 严格校验日志输入：同一单调毫秒时基、严格布尔 ACK、拒绝 NaN/Inf/缺值/倒置/乱序/负年龄，
   分别独立统计真实样本年龄（true_sample_age_ms）与距软件更新时间（time_since_sw_update_ms），
   绝不混算、绝不静默丢行，并保证原始行数 = 有效行数 + 拒绝行数可核对。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

TIMEBASE_ASSUMPTION = (
    "同一分析批次内的所有时间戳（ms）必须来自同一单调递增的参考时基；"
    "跨时钟域或未经同步对齐的日志不可直接相减。"
)


@dataclass(frozen=True)
class I2CTransactionSpec:
    """单笔 I²C 事务规格（地址字节数通常为 1，负载字节数含控制字节与数据字节）."""

    label: str
    addr_bytes: int
    payload_bytes: int
    repeat: int = 1


def _parse_finite_float(value: Any, field_name: str) -> tuple[float | None, str | None]:
    """严格解析有限浮点数：拒绝 None、bool、非数值、NaN 和 Inf."""
    if value is None:
        return None, f"missing_{field_name}"
    if isinstance(value, bool):
        return None, f"invalid_bool_for_{field_name}"
    if not isinstance(value, (int, float)):
        return None, f"non_numeric_{field_name}"
    num = float(value)
    if not math.isfinite(num):
        return None, f"non_finite_{field_name}"
    return num, None


def _parse_strict_ack(event: dict[str, Any]) -> tuple[bool | None, str | None]:
    """严格解析 I²C ACK 标志：仅接受真正的 bool；缺失记 missing_ack，字符串/整数等非法类型一律拒绝."""
    if "ack" not in event or event["ack"] is None:
        return None, "missing_ack"
    val = event["ack"]
    if isinstance(val, bool):
        return val, None
    return None, f"invalid_ack_type:{type(val).__name__}"


def _build_age_bucket(metric_name: str, values: list[float], row_indices: list[int]) -> dict[str, Any]:
    return {
        "metric_name": metric_name,
        "count": len(values),
        "values_ms": values,
        "row_indices": row_indices,
        "max_ms": max(values) if values else None,
        "avg_ms": round(sum(values) / len(values), 6) if values else None,
    }


def estimate_i2c_sequence_timing(
    *,
    bus_hz: float,
    transactions: list[I2CTransactionSpec],
    clocks_per_byte: int = 9,
    early_nack_at_transaction_index: int | None = None,
) -> dict[str, Any]:
    """按给定 I²C 总线配置与事务序列计算理论总线时钟占用（不计入起止条件与软件间隙）."""
    if isinstance(bus_hz, bool) or not math.isfinite(bus_hz) or bus_hz <= 0:
        raise ValueError(f"bus_hz 必须为有限正数，收到: {bus_hz}")
    if isinstance(clocks_per_byte, bool) or clocks_per_byte <= 0:
        raise ValueError(f"clocks_per_byte 必须为正整数，收到: {clocks_per_byte}")

    expanded: list[tuple[str, int]] = []
    for spec in transactions:
        if spec.repeat < 0 or spec.addr_bytes < 0 or spec.payload_bytes < 0:
            raise ValueError(f"事务参数不可为负: {spec}")
        total_bytes = spec.addr_bytes + spec.payload_bytes
        for _ in range(spec.repeat):
            expanded.append((spec.label, total_bytes))

    full_bytes = sum(b for _, b in expanded)
    full_clocks = full_bytes * clocks_per_byte
    full_ms = (full_clocks / bus_hz) * 1000.0

    if early_nack_at_transaction_index is not None:
        if early_nack_at_transaction_index < 0 or early_nack_at_transaction_index >= len(expanded):
            raise ValueError(
                f"early_nack_at_transaction_index={early_nack_at_transaction_index} "
                f"超出事务总数 {len(expanded)}"
            )
        completed_bytes = sum(b for _, b in expanded[:early_nack_at_transaction_index]) + 1
        completed_clocks = completed_bytes * clocks_per_byte
        completed_ms = (completed_clocks / bus_hz) * 1000.0
        return {
            "kind": "theoretical_estimate",
            "bus_hz": bus_hz,
            "clocks_per_byte": clocks_per_byte,
            "planned_transaction_count": len(expanded),
            "full_frame_formula_applicable": False,
            "early_nack_at_transaction_index": early_nack_at_transaction_index,
            "aborted_transaction_label": expanded[early_nack_at_transaction_index][0],
            "completed_bytes_before_abort": completed_bytes,
            "completed_clocks_before_abort": completed_clocks,
            "truncated_duration_ms": round(completed_ms, 6),
            "full_frame_reference_ms": round(full_ms, 6),
            "assumptions_and_limits": [
                "因设备提前 NACK，完整帧公式不再适用；仅给出截断到 NACK 地址字节的理论下界。",
                "理论推算未计入 START/STOP 条件、总线仲裁、软件间隙和重试策略，不可视作实测波形时间。",
            ],
        }

    return {
        "kind": "theoretical_estimate",
        "bus_hz": bus_hz,
        "clocks_per_byte": clocks_per_byte,
        "planned_transaction_count": len(expanded),
        "full_frame_formula_applicable": True,
        "total_bytes": full_bytes,
        "total_clocks": full_clocks,
        "theoretical_duration_ms": round(full_ms, 6),
        "assumptions_and_limits": [
            "假设全部事务成功应答、实际时钟等于配置值，未计入起止条件、软件间隙与其他外设读写。",
            "仅作为配置级时间预算提示，不替代逻辑分析仪/示波器实测或系统失稳根因判定。",
        ],
    }


def analyze_i2c_bus_only_log(
    events: list[dict[str, Any]],
    *,
    sort_by_timestamp: bool = False,
) -> dict[str, Any]:
    """分析仅含 I²C 帧的总线日志（如逻辑分析仪解码 CSV）：严格校验 ACK 与时间单调性，明确不可算样本年龄."""
    raw_count = len(events)
    if raw_count == 0:
        return {
            "log_type": "i2c_bus_only",
            "status": "EMPTY",
            "event_count": 0,
            "raw_row_count": 0,
            "valid_row_count": 0,
            "missing_field_count": 0,
            "rejected_row_count": 0,
            "rejected_rows": [],
            "unknown_ack_count": 0,
            "invalid_ack_count": 0,
            "nack_count": 0,
            "role_occupancy_ms": {},
            "imu_successful_read_count": 0,
            "imu_inter_read_intervals_ms": [],
            "imu_max_inter_read_interval_ms": None,
            "out_of_order_rows": [],
            "overlapping_bus_events": [],
            "sorted_by_timestamp": sort_by_timestamp,
            "original_row_indices": [],
            "errors": [],
            "sample_age_computable": False,
            "cpu_pose_completion_proven": False,
            "timebase_assumption": TIMEBASE_ASSUMPTION,
            "reason": "empty_capture",
        }

    valid_events: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []
    missing_field_count = 0
    unknown_ack_count = 0
    invalid_ack_count = 0

    for row_idx, ev in enumerate(events, start=1):
        if not isinstance(ev, dict):
            rejected_rows.append({"row_index": row_idx, "reason": "row_not_dict"})
            continue

        start_ms, start_err = _parse_finite_float(ev.get("start_ms"), "start_ms")
        end_ms, end_err = _parse_finite_float(ev.get("end_ms"), "end_ms")
        ack_val, ack_err = _parse_strict_ack(ev)

        reasons: list[str] = []
        if start_err is not None:
            reasons.append(start_err)
            if start_err.startswith("missing_"):
                missing_field_count += 1
        if end_err is not None:
            reasons.append(end_err)
            if end_err.startswith("missing_"):
                missing_field_count += 1
        if ack_err is not None:
            reasons.append(ack_err)
            if ack_err == "missing_ack":
                unknown_ack_count += 1
                missing_field_count += 1
            else:
                invalid_ack_count += 1

        if start_ms is not None and end_ms is not None and end_ms < start_ms:
            reasons.append("end_before_start")

        if reasons:
            rejected_rows.append(
                {
                    "row_index": row_idx,
                    "reasons": reasons,
                    "reason": ";".join(reasons),
                }
            )
            continue

        assert start_ms is not None and end_ms is not None and ack_val is not None
        valid_events.append(
            {
                "row_index": row_idx,
                "start_ms": start_ms,
                "end_ms": end_ms,
                "ack": ack_val,
                "role": str(ev.get("role") or "unknown"),
            }
        )

    # 检测原始输入顺序中的时间倒退/乱序（保留 1-based 原行号）
    out_of_order_rows: list[dict[str, Any]] = []
    prev_start: float | None = None
    prev_row_idx: int | None = None
    prev_imu_end: float | None = None
    prev_imu_row_idx: int | None = None
    for item in valid_events:
        if prev_start is not None and item["start_ms"] < prev_start:
            out_of_order_rows.append(
                {
                    "row_index": item["row_index"],
                    "prev_row_index": prev_row_idx,
                    "reason": "start_ms_out_of_order",
                    "start_ms": item["start_ms"],
                    "prev_start_ms": prev_start,
                }
            )
        prev_start = item["start_ms"]
        prev_row_idx = item["row_index"]

        if item["ack"] and item["role"] == "imu_read":
            if prev_imu_end is not None and item["end_ms"] < prev_imu_end:
                out_of_order_rows.append(
                    {
                        "row_index": item["row_index"],
                        "prev_row_index": prev_imu_row_idx,
                        "reason": "imu_end_ms_out_of_order",
                        "end_ms": item["end_ms"],
                        "prev_end_ms": prev_imu_end,
                    }
                )
            prev_imu_end = item["end_ms"]
            prev_imu_row_idx = item["row_index"]

    ordered_events = (
        sorted(valid_events, key=lambda x: (x["start_ms"], x["end_ms"], x["row_index"]))
        if sort_by_timestamp
        else valid_events
    )

    # 校验单条 I²C 总线上是否存在重叠事务或排序后仍存在结束时刻倒置（同一物理总线不可并行传输）
    overlapping_bus_events: list[dict[str, Any]] = []
    prev_ordered_end: float | None = None
    prev_ordered_row: int | None = None
    prev_ordered_imu_end: float | None = None
    prev_ordered_imu_row: int | None = None
    for item in ordered_events:
        if prev_ordered_end is not None and item["start_ms"] < prev_ordered_end:
            overlapping_bus_events.append(
                {
                    "row_index": item["row_index"],
                    "prev_row_index": prev_ordered_row,
                    "reason": "overlapping_bus_transaction",
                    "start_ms": item["start_ms"],
                    "prev_end_ms": prev_ordered_end,
                }
            )
        if prev_ordered_end is None or item["end_ms"] > prev_ordered_end:
            prev_ordered_end = item["end_ms"]
            prev_ordered_row = item["row_index"]

        if item["ack"] and item["role"] == "imu_read":
            if prev_ordered_imu_end is not None and item["end_ms"] < prev_ordered_imu_end:
                overlapping_bus_events.append(
                    {
                        "row_index": item["row_index"],
                        "prev_row_index": prev_ordered_imu_row,
                        "reason": "imu_end_ms_inverted_after_ordering",
                        "end_ms": item["end_ms"],
                        "prev_end_ms": prev_ordered_imu_end,
                    }
                )
            prev_ordered_imu_end = item["end_ms"]
            prev_ordered_imu_row = item["row_index"]

    role_occupancy_ms: dict[str, float] = {}
    imu_ok_end_ts: list[float] = []
    nack_count = 0
    for item in ordered_events:
        dur = item["end_ms"] - item["start_ms"]
        role = item["role"]
        role_occupancy_ms[role] = round(role_occupancy_ms.get(role, 0.0) + dur, 6)
        if not item["ack"]:
            nack_count += 1
        elif role == "imu_read":
            imu_ok_end_ts.append(item["end_ms"])

    errors: list[str] = []
    if rejected_rows:
        errors.append(f"rejected_invalid_rows:{len(rejected_rows)}")
    if out_of_order_rows and not sort_by_timestamp:
        bad_rows = sorted({int(o["row_index"]) for o in out_of_order_rows})
        errors.append(f"out_of_order_timestamps_at_rows:{bad_rows}")
    if overlapping_bus_events:
        ov_rows = sorted({int(o["row_index"]) for o in overlapping_bus_events})
        errors.append(f"overlapping_or_inverted_bus_events_at_rows:{ov_rows}")

    # 存在未排序乱序或同总线重叠/倒置时，拒绝产出不可信或负数 IMU 间隔
    if (out_of_order_rows and not sort_by_timestamp) or overlapping_bus_events:
        imu_intervals: list[float] = []
        imu_intervals_valid = False
    else:
        imu_intervals = [
            round(imu_ok_end_ts[i] - imu_ok_end_ts[i - 1], 6)
            for i in range(1, len(imu_ok_end_ts))
        ]
        imu_intervals_valid = True

    status = "INVALID_DATA" if errors else "OK"
    return {
        "log_type": "i2c_bus_only",
        "status": status,
        "event_count": raw_count,
        "raw_row_count": raw_count,
        "valid_row_count": len(valid_events),
        "missing_field_count": missing_field_count,
        "rejected_row_count": len(rejected_rows),
        "rejected_rows": rejected_rows,
        "unknown_ack_count": unknown_ack_count,
        "invalid_ack_count": invalid_ack_count,
        "nack_count": nack_count,
        "role_occupancy_ms": role_occupancy_ms,
        "imu_successful_read_count": len(imu_ok_end_ts),
        "imu_intervals_valid": imu_intervals_valid,
        "imu_inter_read_intervals_ms": imu_intervals,
        "imu_max_inter_read_interval_ms": max(imu_intervals) if imu_intervals else None,
        "out_of_order_rows": out_of_order_rows,
        "overlapping_bus_events": overlapping_bus_events,
        "sorted_by_timestamp": sort_by_timestamp,
        "original_row_indices": [item["row_index"] for item in ordered_events],
        "errors": errors,
        "sample_age_computable": False,
        "cpu_pose_completion_proven": False,
        "timebase_assumption": TIMEBASE_ASSUMPTION,
        "limitations": [
            "仅凭 I²C 总线帧无法证明 CPU 已完成姿态解算，也无法获知控制任务实际消费时刻。",
            "须配合带控制时间戳与样本序号的固件记录或时间对齐事件，才能计算消费时样本年龄。",
        ],
    }


def analyze_control_sample_log(
    records: list[dict[str, Any]],
    *,
    sort_by_timestamp: bool = False,
) -> dict[str, Any]:
    """分析带控制时间戳与样本序号的日志：分别独立统计真实样本年龄与距软件更新时间，拒绝乱序与负年龄."""
    raw_count = len(records)
    if raw_count == 0:
        return {
            "log_type": "control_sample_trace",
            "status": "EMPTY",
            "record_count": 0,
            "raw_row_count": 0,
            "valid_row_count": 0,
            "missing_timestamp_count": 0,
            "both_timestamps_count": 0,
            "rejected_row_count": 0,
            "rejected_rows": [],
            "out_of_order_rows": [],
            "sorted_by_timestamp": sort_by_timestamp,
            "original_row_indices": [],
            "unique_sample_count": 0,
            "duplicate_sample_consume_count": 0,
            "control_intervals_ms": [],
            "age_metric_kind": "none",
            "true_sample_age": _build_age_bucket("true_sample_age_ms", [], []),
            "time_since_sw_update": _build_age_bucket("time_since_sw_update_ms", [], []),
            "ages_ms": [],
            "max_age_ms": None,
            "avg_age_ms": None,
            "errors": [],
            "timebase_assumption": TIMEBASE_ASSUMPTION,
            "reason": "empty_trace",
        }

    valid_records: list[dict[str, Any]] = []
    rejected_rows: list[dict[str, Any]] = []

    for row_idx, rec in enumerate(records, start=1):
        if not isinstance(rec, dict):
            rejected_rows.append({"row_index": row_idx, "reason": "row_not_dict"})
            continue

        reasons: list[str] = []
        ctrl_ts, ctrl_err = _parse_finite_float(rec.get("control_ts_ms"), "control_ts_ms")
        if ctrl_err is not None:
            reasons.append(ctrl_err)

        if "sample_seq" not in rec or rec["sample_seq"] is None:
            reasons.append("missing_sample_seq")
        else:
            raw_seq = rec["sample_seq"]
            if isinstance(raw_seq, bool) or not isinstance(raw_seq, (int, str)):
                reasons.append(f"invalid_sample_seq_type:{type(raw_seq).__name__}")

        has_sample_ts = "sample_ts_ms" in rec and rec["sample_ts_ms"] is not None
        has_sw_ts = "sw_update_ts_ms" in rec and rec["sw_update_ts_ms"] is not None
        sample_ts: float | None = None
        sw_ts: float | None = None

        if has_sample_ts:
            sample_ts, s_err = _parse_finite_float(rec["sample_ts_ms"], "sample_ts_ms")
            if s_err is not None:
                reasons.append(s_err)
            elif ctrl_ts is not None and sample_ts is not None and (ctrl_ts - sample_ts) < 0:
                reasons.append("negative_true_sample_age_ms")

        if has_sw_ts:
            sw_ts, sw_err = _parse_finite_float(rec["sw_update_ts_ms"], "sw_update_ts_ms")
            if sw_err is not None:
                reasons.append(sw_err)
            elif ctrl_ts is not None and sw_ts is not None and (ctrl_ts - sw_ts) < 0:
                reasons.append("negative_sw_update_age_ms")

        if reasons:
            rejected_rows.append(
                {
                    "row_index": row_idx,
                    "reasons": reasons,
                    "reason": ";".join(reasons),
                }
            )
            continue

        assert ctrl_ts is not None
        valid_records.append(
            {
                "row_index": row_idx,
                "control_ts_ms": ctrl_ts,
                "sample_seq": rec["sample_seq"],
                "sample_ts_ms": sample_ts,
                "sw_update_ts_ms": sw_ts,
            }
        )

    out_of_order_rows: list[dict[str, Any]] = []
    prev_ts_check: float | None = None
    prev_row_check: int | None = None
    for item in valid_records:
        if prev_ts_check is not None and item["control_ts_ms"] < prev_ts_check:
            out_of_order_rows.append(
                {
                    "row_index": item["row_index"],
                    "prev_row_index": prev_row_check,
                    "reason": "control_ts_ms_out_of_order",
                    "control_ts_ms": item["control_ts_ms"],
                    "prev_control_ts_ms": prev_ts_check,
                }
            )
        prev_ts_check = item["control_ts_ms"]
        prev_row_check = item["row_index"]

    ordered_records = (
        sorted(valid_records, key=lambda x: (x["control_ts_ms"], x["row_index"]))
        if sort_by_timestamp
        else valid_records
    )

    control_intervals: list[float] = []
    ages_true: list[float] = []
    true_row_indices: list[int] = []
    ages_sw_update: list[float] = []
    sw_row_indices: list[int] = []
    missing_timestamp_count = 0
    both_timestamps_count = 0
    reused_count = 0
    seen_seqs: set[Any] = set()
    prev_seq: Any = None
    prev_ctrl_ts: float | None = None

    for item in ordered_records:
        ctrl_ts = item["control_ts_ms"]
        seq = item["sample_seq"]
        row_idx = item["row_index"]

        if prev_ctrl_ts is not None and (not out_of_order_rows or sort_by_timestamp):
            control_intervals.append(round(ctrl_ts - prev_ctrl_ts, 6))
        prev_ctrl_ts = ctrl_ts

        if prev_seq is not None and seq == prev_seq:
            reused_count += 1
        prev_seq = seq
        seen_seqs.add(seq)

        s_ts = item["sample_ts_ms"]
        sw_ts = item["sw_update_ts_ms"]
        if s_ts is not None and sw_ts is not None:
            both_timestamps_count += 1
            ages_true.append(round(ctrl_ts - s_ts, 6))
            true_row_indices.append(row_idx)
            ages_sw_update.append(round(ctrl_ts - sw_ts, 6))
            sw_row_indices.append(row_idx)
        elif s_ts is not None:
            ages_true.append(round(ctrl_ts - s_ts, 6))
            true_row_indices.append(row_idx)
        elif sw_ts is not None:
            ages_sw_update.append(round(ctrl_ts - sw_ts, 6))
            sw_row_indices.append(row_idx)
        else:
            missing_timestamp_count += 1

    true_bucket = _build_age_bucket("true_sample_age_ms", ages_true, true_row_indices)
    sw_bucket = _build_age_bucket("time_since_sw_update_ms", ages_sw_update, sw_row_indices)

    if ages_true and ages_sw_update:
        age_metric_kind = "mixed_separate_metrics"
        # 严禁将两种语义混算为单一序列，调用方必须分别读取 true_sample_age 与 time_since_sw_update
        single_ages: list[float] | None = None
        single_max: float | None = None
        single_avg: float | None = None
    elif ages_true:
        age_metric_kind = "true_sample_age_ms"
        single_ages = ages_true
        single_max = true_bucket["max_ms"]
        single_avg = true_bucket["avg_ms"]
    elif ages_sw_update:
        age_metric_kind = "time_since_sw_update_ms"
        single_ages = ages_sw_update
        single_max = sw_bucket["max_ms"]
        single_avg = sw_bucket["avg_ms"]
    else:
        age_metric_kind = "missing_timestamps"
        single_ages = []
        single_max = None
        single_avg = None

    errors: list[str] = []
    if rejected_rows:
        errors.append(f"rejected_invalid_rows:{len(rejected_rows)}")
    if out_of_order_rows and not sort_by_timestamp:
        bad_rows = sorted({int(o["row_index"]) for o in out_of_order_rows})
        errors.append(f"out_of_order_control_ts_at_rows:{bad_rows}")

    status = "INVALID_DATA" if errors else "OK"
    return {
        "log_type": "control_sample_trace",
        "status": status,
        "record_count": raw_count,
        "raw_row_count": raw_count,
        "valid_row_count": len(valid_records),
        "missing_timestamp_count": missing_timestamp_count,
        "both_timestamps_count": both_timestamps_count,
        "rejected_row_count": len(rejected_rows),
        "rejected_rows": rejected_rows,
        "out_of_order_rows": out_of_order_rows,
        "sorted_by_timestamp": sort_by_timestamp,
        "original_row_indices": [item["row_index"] for item in ordered_records],
        "unique_sample_count": len(seen_seqs),
        "duplicate_sample_consume_count": reused_count,
        "control_intervals_valid": not out_of_order_rows or sort_by_timestamp,
        "control_intervals_ms": control_intervals,
        "age_metric_kind": age_metric_kind,
        "true_sample_age": true_bucket,
        "time_since_sw_update": sw_bucket,
        "ages_ms": single_ages,
        "max_age_ms": single_max,
        "avg_age_ms": single_avg,
        "errors": errors,
        "timebase_assumption": TIMEBASE_ASSUMPTION,
    }
