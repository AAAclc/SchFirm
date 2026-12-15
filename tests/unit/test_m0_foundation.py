"""M0 底座单元测试：嘉立创 V3 日志最终一致性归并 & SHA-256 哈希链防跳步门禁."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from schfirm.envelope import (
    GateViolationError,
    build_envelope,
    verify_upstream_artifact,
    write_stage_artifact,
)
from schfirm.v3_log import parse_v3_log_text


def test_v3_log_larger_ticket_wins() -> None:
    log = """
    {"type":"DOCTYPE","id":"DOCTYPE","ticket":1}||{"docType":"SCH_PAGE","client":"c_b"}|
    {"type":"COMPONENT","id":"comp1","ticket":1}||{"designator":"U1","mpn":"STM32F103C8T6"}|
    {"type":"COMPONENT","id":"comp1","ticket":5}||{"designator":"U1","mpn":"CH32V203C8T6"}|
    {"type":"COMPONENT","id":"comp1","ticket":3}||{"designator":"U1","mpn":"OLD_IGNORED"}|
    """
    doc = parse_v3_log_text(log)
    assert doc.doc_type == "SCH_PAGE"
    comps = doc.by_type("COMPONENT")
    assert len(comps) == 1
    assert comps[0].payload is not None
    assert comps[0].payload["mpn"] == "CH32V203C8T6"


def test_v3_log_equal_ticket_smaller_client_wins() -> None:
    """官方 easyeda-format.md 规范：ticket 相同时保留文档头 client 更小的记录."""
    log_b_then_a = """
    {"type":"DOCTYPE","id":"d1","ticket":1}||{"docType":"SCH_PAGE","client":"client_z"}|
    {"type":"NET_FLAG","id":"net1","ticket":10}||{"net":"I2C_WRONG"}|
    {"type":"DOCTYPE","id":"d1","ticket":1}||{"docType":"SCH_PAGE","client":"client_a"}|
    {"type":"NET_FLAG","id":"net1","ticket":10}||{"net":"I2C1_SDA"}|
    """
    doc1 = parse_v3_log_text(log_b_then_a)
    assert doc1.by_type("NET_FLAG")[0].payload == {"net": "I2C1_SDA"}

    # 反序拼接同样必须收敛到更小的 client_a
    log_a_then_b = """
    {"type":"DOCTYPE","id":"d1","ticket":1}||{"docType":"SCH_PAGE","client":"client_a"}|
    {"type":"NET_FLAG","id":"net1","ticket":10}||{"net":"I2C1_SDA"}|
    {"type":"DOCTYPE","id":"d1","ticket":1}||{"docType":"SCH_PAGE","client":"client_z"}|
    {"type":"NET_FLAG","id":"net1","ticket":10}||{"net":"I2C_WRONG"}|
    """
    doc2 = parse_v3_log_text(log_a_then_b)
    assert doc2.by_type("NET_FLAG")[0].payload == {"net": "I2C1_SDA"}


def test_v3_log_atomic_deletion_and_keyed_id() -> None:
    log = """
    {"type":"DOCTYPE","id":"DOCTYPE","ticket":1}||{"docType":"SCH_PAGE","client":"c1"}|
    {"type":"WIRE","id":"w1","ticket":1}||{"net":"BOOT0_CFG"}|
    {"type":"WIRE","id":"w2","ticket":1}||{"net":"FLOATING_WIRE"}|
    {"type":"WIRE","id":"w2","ticket":2}||""|
    {"type":"NET_CLASS","id":["NET_CLASS","Power"],"ticket":1}||{"width":20}|
    """
    doc = parse_v3_log_text(log)
    wires = doc.by_type("WIRE")
    assert len(wires) == 1
    assert wires[0].record_id == "w1"
    net_classes = doc.by_type("NET_CLASS")
    assert len(net_classes) == 1
    assert net_classes[0].raw_id == ["NET_CLASS", "Power"]


def test_v3_log_delete_doc_clears_active_records() -> None:
    log = """
    {"type":"DOCTYPE","id":"DOCTYPE","ticket":1}||{"docType":"SCH_PAGE","client":"c1"}|
    {"type":"COMPONENT","id":"c1","ticket":1}||{"designator":"R1"}|
    {"type":"DELETE_DOC","id":"DELETE_DOC","ticket":2}||{"isDelete":true}|
    """
    doc = parse_v3_log_text(log)
    assert doc.is_deleted is True
    assert doc.active_records == {}


def test_envelope_hash_chain_blocks_tampering_and_failed_upstream(tmp_path: Path) -> None:
    artifact_path = tmp_path / "check_schematic.json"
    env = build_envelope(
        stage="check_schematic",
        tier="hard_fact",
        status="PASS",
        data={"conflict_count": 0},
    )
    sha = write_stage_artifact(artifact_path, env)

    verified = verify_upstream_artifact(artifact_path, expected_stage="check_schematic")
    assert verified.artifact_sha256 == sha

    # 模拟篡改 JSON 中的硬事实数据但不重算合法签名 -> 必须被拦截
    tampered = json.loads(artifact_path.read_text(encoding="utf-8"))
    tampered["data"]["conflict_count"] = 99
    artifact_path.write_text(json.dumps(tampered), encoding="utf-8")
    with pytest.raises(GateViolationError, match="哈希校验失败"):
        verify_upstream_artifact(artifact_path, expected_stage="check_schematic")

    # 模拟前置阶段为 BLOCKED 状态 -> 下游门禁必须拒绝跳步执行
    blocked_path = tmp_path / "blocked.json"
    write_stage_artifact(
        blocked_path,
        build_envelope(
            stage="check_schematic",
            tier="hard_fact",
            status="BLOCKED",
            data={"conflict": "PB6+PB9 impossible I2C1"},
        ),
    )
    with pytest.raises(GateViolationError, match="未通过门禁"):
        verify_upstream_artifact(blocked_path, expected_stage="check_schematic")
