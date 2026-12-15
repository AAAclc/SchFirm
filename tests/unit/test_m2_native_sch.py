"""M2 §2.1 & P0-1/P0-2 单元测试：原生 .eprj3/.esch2 连通分组、复合摘要、严格逐针对比与全部反例."""

from __future__ import annotations

import json
import shutil
from pathlib import Path

import pytest

from schfirm.cli import main as cli_main
from schfirm.native_sch import (
    compare_netlists,
    read_native_eprj3_project,
    read_native_esch2_text,
)
from schfirm.netlist import (
    ComponentRecord,
    ExportedNetlist,
    PinRecord,
    parse_exported_netlist,
    read_exported_netlist_file,
    trace_endpoint,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
V7_EPRJ3 = REPO_ROOT / "hardware" / "PID_Balance_Car_3MCU_V7" / "PID_Balance_Car_3MCU_V7.eprj3"
V7_EXPORTED = REPO_ROOT / "hardware" / "PID_Balance_Car_3MCU_V7" / "验收" / "V7-sch.json"
DOCK_V2_EPRJ3 = (
    REPO_ROOT
    / "hardware"
    / "carrier_lqfp48_v2"
    / "SchFirm_Carrier_Dock_V2"
    / "SchFirm_Carrier_Dock_V2.eprj3"
)


def _minimal_symbol_lines(sym_uuid: str) -> list[str]:
    return [
        f'{{"type":"DOCHEAD","ticket":1}}||{{"docType":"SYMBOL","client":"c1","uuid":"{sym_uuid}"}}|',
        '{"type":"META","ticket":1,"id":"META"}||{"title":"RES_2P","docType":2}|',
        '{"type":"PART","ticket":1,"id":"1"}||{"title":"1"}|',
        '{"type":"PIN","ticket":1,"id":"p1"}||{"partId":"1","x":-10,"y":0,"length":10,"rotation":0}|',
        '{"type":"ATTR","ticket":1,"id":"pa1"}||{"parentId":"p1","key":"Pin Number","value":"1"}|',
        '{"type":"ATTR","ticket":1,"id":"pa2"}||{"parentId":"p1","key":"Pin Name","value":"A"}|',
        '{"type":"PIN","ticket":1,"id":"p2"}||{"partId":"1","x":10,"y":0,"length":10,"rotation":180}|',
        '{"type":"ATTR","ticket":1,"id":"pa3"}||{"parentId":"p2","key":"Pin Number","value":"2"}|',
        '{"type":"ATTR","ticket":1,"id":"pa4"}||{"parentId":"p2","key":"Pin Name","value":"B"}|',
    ]


def test_v7_native_eprj3_zero_diff_against_exported_json() -> None:
    """验收项 A（原生读取）：V7 .eprj3 与 V7-sch.json 44 件、172 针逐项零差异."""
    native = read_native_eprj3_project(V7_EPRJ3)
    exported = read_exported_netlist_file(V7_EXPORTED)
    diff = compare_netlists(native, exported)

    assert diff["zero_diff"] is True
    assert diff["comparable_status"] == "exact_match"
    assert diff["full_coverage"] is True
    assert diff["compared_component_count"] == 44
    assert diff["matched_pin_count"] == 172
    assert diff["uncomparable_count"] == 0
    assert diff["pin_diff_count"] == 0
    assert diff["component_attr_diff_count"] == 0
    assert native.components[0].page == "Schematic1/P1"
    assert len(native.input_manifest) == 2  # entry .eprj3 + P1.esch2

    j6_p3 = trace_endpoint(native, "J6.3")
    assert j6_p3["resolved"] is True
    assert j6_p3["pin"]["net"] == "Trig_RX_SCL"


def test_dock_v2_native_eprj3_cross_project_verification() -> None:
    """用 Carrier Dock V2 复核原生解析（34 PCB 器件 / 124 焊盘，含旋转与电源符号）."""
    pcb_nl = read_native_eprj3_project(DOCK_V2_EPRJ3, pcb_only=True)
    assert len(pcb_nl.components) == 34
    assert pcb_nl.total_pins == 124
    assert pcb_nl.pcb_only_filter is True

    full_nl = read_native_eprj3_project(DOCK_V2_EPRJ3, pcb_only=False)
    assert len(full_nl.components) == 37
    assert full_nl.total_pins == 176
    assert full_nl.unconnected_pins == 11

    assert trace_endpoint(pcb_nl, "J_UART1.3")["pin"]["net"] == "PA9"
    assert trace_endpoint(pcb_nl, "J_UART1.4")["pin"]["net"] == "PA10"
    assert trace_endpoint(pcb_nl, "J_UART1.1")["pin"]["connection_status"] == "unconnected"
    assert trace_endpoint(pcb_nl, "D1.1")["pin"]["net"] == "PB12"
    assert trace_endpoint(pcb_nl, "D1.2")["pin"]["net"] == "FAULT_DIODE_A"
    assert trace_endpoint(pcb_nl, "U2.1")["pin"]["net"] == "PA4"
    assert trace_endpoint(pcb_nl, "U3.1")["pin"]["net"] == "PB9"
    assert trace_endpoint(pcb_nl, "U3.4")["pin"]["net"] == "PB8"


def test_p0_1_unnamed_wires_direct_polyline_isolation_and_conflict(tmp_path: Path) -> None:
    """P0-1：直连、无名直线、无名折线、两组独立无名线、跨页无名线、真正悬空针、同组冲突标签."""
    # 1. 同页：
    #    - R1 (100,100) 的 R1.2=(110,100) 与 R2 (160,100) 的 R2.1=(150,100) 由无名直线相连
    #    - R3 (100,200) 的 R3.2=(110,200) 与 R4 (160,220) 的 R4.1=(150,220) 由无名折线相连
    #    - R5 (100,300) 的 R5.2=(110,300) 与 R6 (120,300) 的 R6.1=(110,300) 直接针碰针相连
    #    - R1.1=(90,100) 真正悬空未连
    #    - R7 (300,100) 的 R7.2=(310,100) 与 R8 (360,100) 的 R8.1=(350,100) 连在同一组两条冲突标签导线 DATA/OTHER
    p1_lines = [
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg1"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c1"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R1"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c2"}||{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R2"}}|',
        '{"type":"WIRE","ticket":1,"id":"w_unnamed_1"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l_u1"}||{"lineGroup":"w_unnamed_1","startX":110,"startY":100,"endX":150,"endY":100}|',
        '{"type":"COMPONENT","ticket":1,"id":"c3"}||{"partId":"1","x":100,"y":200,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R3"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c4"}||{"partId":"1","x":160,"y":220,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R4"}}|',
        '{"type":"WIRE","ticket":1,"id":"w_poly"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l_p1"}||{"lineGroup":"w_poly","startX":110,"startY":200,"endX":130,"endY":200}|',
        '{"type":"LINE","ticket":1,"id":"l_p2"}||{"lineGroup":"w_poly","startX":130,"startY":200,"endX":130,"endY":220}|',
        '{"type":"LINE","ticket":1,"id":"l_p3"}||{"lineGroup":"w_poly","startX":130,"startY":220,"endX":150,"endY":220}|',
        '{"type":"COMPONENT","ticket":1,"id":"c5"}||{"partId":"1","x":100,"y":300,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R5"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c6"}||{"partId":"1","x":120,"y":300,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R6"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c7"}||{"partId":"1","x":300,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R7"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c8"}||{"partId":"1","x":360,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R8"}}|',
        '{"type":"WIRE","ticket":1,"id":"w_cf1"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l_cf1"}||{"lineGroup":"w_cf1","startX":310,"startY":100,"endX":330,"endY":100}|',
        '{"type":"ATTR","ticket":1,"id":"a_cf1"}||{"parentId":"w_cf1","key":"NET","value":"DATA"}|',
        '{"type":"WIRE","ticket":1,"id":"w_cf2"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l_cf2"}||{"lineGroup":"w_cf2","startX":330,"startY":100,"endX":350,"endY":100}|',
        '{"type":"ATTR","ticket":1,"id":"a_cf2"}||{"parentId":"w_cf2","key":"NET","value":"OTHER"}|',
    ]

    # 2. 跨页无名导线（P2 上同坐标的无名导线绝对不能与 P1 合并！）
    p2_lines = [
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg2"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c9"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R9"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c10"}||{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R10"}}|',
        '{"type":"WIRE","ticket":1,"id":"w_p2_u"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l_p2_u"}||{"lineGroup":"w_p2_u","startX":110,"startY":100,"endX":150,"endY":100}|',
    ]

    proj = tmp_path / "UnnamedProj"
    sch_dir = proj / "sch" / "Schematic1"
    sch_dir.mkdir(parents=True)
    eprj = proj / "UnnamedProj.eprj3"
    eprj.write_text(json.dumps({"name": "UnnamedProj", "format": "folder"}), encoding="utf-8")
    (sch_dir / "P1.esch2").write_text("\n".join(p1_lines) + "\n", encoding="utf-8")
    (sch_dir / "P2.esch2").write_text("\n".join(p2_lines) + "\n", encoding="utf-8")

    nl = read_native_eprj3_project(eprj)

    # 无名直线：R1.2 <-> R2.1
    ep_r1_2 = trace_endpoint(nl, "R1.2")
    assert ep_r1_2["resolved"] is True
    assert ep_r1_2["pin"]["connection_status"] == "connected"
    assert ep_r1_2["pin"]["net_source"] == "unnamed_local_connectivity"
    assert ep_r1_2["pin"]["net"].startswith("__unnamed__:Schematic1/P1:")
    assert {(p["designator"], p["pin_number"]) for p in ep_r1_2["pin"]["peers"]} == {("R2", "1")}

    # 无名折线：R3.2 <-> R4.1，且与 R1.2 绝不合并
    ep_r3_2 = trace_endpoint(nl, "R3.2")
    assert ep_r3_2["resolved"] is True
    assert ep_r3_2["pin"]["net"] != ep_r1_2["pin"]["net"]
    assert {(p["designator"], p["pin_number"]) for p in ep_r3_2["pin"]["peers"]} == {("R4", "1")}

    # 直接针碰针：R5.2 <-> R6.1，且与前面两组均独立
    ep_r5_2 = trace_endpoint(nl, "R5.2")
    assert ep_r5_2["resolved"] is True
    assert ep_r5_2["pin"]["net"] not in {ep_r1_2["pin"]["net"], ep_r3_2["pin"]["net"]}
    assert {(p["designator"], p["pin_number"]) for p in ep_r5_2["pin"]["peers"]} == {("R6", "1")}

    # 跨页无名线：P2 的 R9.2 <-> R10.1 绝不与 P1 合并
    ep_r9_2 = trace_endpoint(nl, "R9.2")
    assert ep_r9_2["resolved"] is True
    assert ep_r9_2["pin"]["net"].startswith("__unnamed__:Schematic1/P2:")
    assert ep_r9_2["pin"]["net"] != ep_r1_2["pin"]["net"]
    assert {(p["designator"], p["pin_number"]) for p in ep_r9_2["pin"]["peers"]} == {("R10", "1")}

    # 真正悬空针：R1.1 -> unconnected
    ep_r1_1 = trace_endpoint(nl, "R1.1")
    assert ep_r1_1["resolved"] is True
    assert ep_r1_1["pin"]["connection_status"] == "unconnected"
    assert ep_r1_1["pin"]["net"] is None

    # 同组冲突标签 DATA/OTHER：R7.2 必须为 missing_field + conflicting_net_labels_in_group
    ep_r7_2 = trace_endpoint(nl, "R7.2")
    assert ep_r7_2["resolved"] is False
    assert ep_r7_2["reason"] == "missing_pin_net_field"
    assert any(u.kind == "conflicting_net_labels_in_group" for u in nl.uncertainties)


def test_p0_1_project_digest_tracks_pages_and_is_relocation_stable(tmp_path: Path) -> None:
    """P0-1：页面改名/改线/增删页面均使工程 source_sha256 变化；整目录搬迁至新路径摘要不变."""
    proj_a = tmp_path / "dir_alpha" / "ProjA"
    sch_a = proj_a / "sch" / "Schematic1"
    sch_a.mkdir(parents=True)
    eprj_a = proj_a / "ProjA.eprj3"
    eprj_a.write_text(json.dumps({"name": "ProjA", "format": "folder"}), encoding="utf-8")

    def _write_p1(net_attr_line: str | None) -> None:
        lines = [
            *_minimal_symbol_lines("sym_r"),
            '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg1"}|',
            '{"type":"COMPONENT","ticket":1,"id":"c1"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R1"}}|',
            '{"type":"COMPONENT","ticket":1,"id":"c2"}||{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R2"}}|',
            '{"type":"WIRE","ticket":1,"id":"w1"}||{}|',
            '{"type":"LINE","ticket":1,"id":"l1"}||{"lineGroup":"w1","startX":110,"startY":100,"endX":150,"endY":100}|',
        ]
        if net_attr_line:
            lines.append(net_attr_line)
        (sch_a / "P1.esch2").write_text("\n".join(lines) + "\n", encoding="utf-8")

    _write_p1(None)
    nl_unnamed = read_native_eprj3_project(eprj_a)
    _write_p1('{"type":"ATTR","ticket":1,"id":"a1"}||{"parentId":"w1","key":"NET","value":"DATA"}|')
    nl_data = read_native_eprj3_project(eprj_a)
    _write_p1('{"type":"ATTR","ticket":1,"id":"a1"}||{"parentId":"w1","key":"NET","value":"OTHER"}|')
    nl_other = read_native_eprj3_project(eprj_a)

    # 入口文件摘要不变，但工程复合摘要三次必须互不相同
    assert nl_unnamed.entry_file_sha256 == nl_data.entry_file_sha256 == nl_other.entry_file_sha256
    assert len({nl_unnamed.source_sha256, nl_data.source_sha256, nl_other.source_sha256}) == 3

    # 新增 P2 页面 -> 摘要变化
    shutil.copy2(sch_a / "P1.esch2", sch_a / "P2.esch2")
    nl_two_pages = read_native_eprj3_project(eprj_a)
    assert nl_two_pages.source_sha256 != nl_other.source_sha256

    # 相同内容搬到另一个绝对目录 -> 摘要完全稳定一致
    proj_b = tmp_path / "dir_beta 中文空格" / "ProjA"
    shutil.copytree(proj_a, proj_b)
    nl_moved = read_native_eprj3_project(proj_b / "ProjA.eprj3")
    assert nl_moved.source_sha256 == nl_two_pages.source_sha256


def test_p0_2_strict_compare_blocks_duplicates_missing_empty_and_catches_diffs(
    tmp_path: Path, capsys
) -> None:
    """P0-2：重复位号/顺序反转/两侧互换/重复针号/缺位号/缺针表/双空/单网改动均不得误报 zero_diff=true."""
    dup_wrong_right = parse_exported_netlist(
        {
            "version": "2.0.0",
            "components": {
                "uid_a": {
                    "props": {"Designator": "J1"},
                    "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "WRONG"}},
                },
                "uid_b": {
                    "props": {"Designator": "J1"},
                    "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "RIGHT"}},
                },
            },
        },
        source_path="dup1.json",
    )
    dup_right_wrong = parse_exported_netlist(
        {
            "version": "2.0.0",
            "components": {
                "uid_b": {
                    "props": {"Designator": "J1"},
                    "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "RIGHT"}},
                },
                "uid_a": {
                    "props": {"Designator": "J1"},
                    "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "WRONG"}},
                },
            },
        },
        source_path="dup2.json",
    )
    single_right = parse_exported_netlist(
        {
            "version": "2.0.0",
            "components": {
                "uid_ref": {
                    "props": {"Designator": "J1"},
                    "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "RIGHT"}},
                }
            },
        },
        source_path="ref.json",
    )

    # 1. 重复位号（含顺序反转和两侧互换）-> 必须 uncomparable & zero_diff=False
    for left, right in [
        (dup_wrong_right, single_right),
        (dup_right_wrong, single_right),
        (single_right, dup_wrong_right),
    ]:
        d = compare_netlists(left, right)
        assert d["zero_diff"] is False
        assert d["comparable_status"] == "uncomparable"
        assert d["uncomparable_count"] == 1
        assert d["uncomparable_items"][0]["kind"] == "ambiguous_duplicate_designator"

    # CLI --compare 对重复位号必须返回 BLOCKED 且退出码非 0 (rc=2)
    f_dup = tmp_path / "dup.json"
    f_ref = tmp_path / "ref.json"
    f_dup.write_text(
        json.dumps(
            {
                "version": "2.0.0",
                "components": {
                    "uid_a": {
                        "props": {"Designator": "J1"},
                        "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "WRONG"}},
                    },
                    "uid_b": {
                        "props": {"Designator": "J1"},
                        "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "RIGHT"}},
                    },
                },
            }
        ),
        encoding="utf-8",
    )
    f_ref.write_text(
        json.dumps(
            {
                "version": "2.0.0",
                "components": {
                    "uid_ref": {
                        "props": {"Designator": "J1"},
                        "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "RIGHT"}},
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    rc_blk = cli_main(["read-netlist", str(f_dup), "--compare", str(f_ref)])
    assert rc_blk == 2
    out_blk = json.loads(capsys.readouterr().out)
    assert out_blk["status"] == "BLOCKED"
    assert out_blk["data"]["comparison"]["zero_diff"] is False

    # 2. 重复针号 -> uncomparable
    dup_pin_nl = ExportedNetlist(
        source_path="dup_pin.json",
        source_sha256="x",
        format_name="test",
        format_version="2.0.0",
        project_id=None,
        page="P1",
        components=[
            ComponentRecord(
                unique_id="u1",
                designator="J1",
                designator_status="present",
                name=None,
                device_name=None,
                mpn=None,
                lcsc_part=None,
                lcsc_status="missing",
                footprint=None,
                description=None,
                add_into_bom=True,
                pin_map_status="present",
                pins=(
                    PinRecord("1", "A", "WRONG", "connected", "present"),
                    PinRecord("1", "A", "RIGHT", "connected", "present"),
                ),
            )
        ],
    )
    d_dp = compare_netlists(dup_pin_nl, single_right)
    assert d_dp["zero_diff"] is False
    assert d_dp["comparable_status"] == "uncomparable"
    assert any(i["kind"] == "duplicate_pin_number" for i in d_dp["uncomparable_items"])

    # 3. 缺位号与缺 pinInfoMap -> uncomparable
    no_des = parse_exported_netlist(
        {"version": "2.0.0", "components": {"u1": {"props": {}, "pinInfoMap": {}}}},
        source_path="no_des.json",
    )
    assert compare_netlists(no_des, single_right)["zero_diff"] is False

    no_pm = parse_exported_netlist(
        {"version": "2.0.0", "components": {"u1": {"props": {"Designator": "J1"}}}},
        source_path="no_pm.json",
    )
    d_pm = compare_netlists(no_pm, single_right)
    assert d_pm["zero_diff"] is False
    assert d_pm["comparable_status"] == "uncomparable"
    assert any(i["kind"] == "missing_pin_map" for i in d_pm["uncomparable_items"])

    # 4. 两侧均空 -> empty_inputs, zero_diff=False
    empty_a = parse_exported_netlist({"version": "2.0.0", "components": {}}, source_path="ea.json")
    empty_b = parse_exported_netlist({"version": "2.0.0", "components": {}}, source_path="eb.json")
    d_empty = compare_netlists(empty_a, empty_b)
    assert d_empty["zero_diff"] is False
    assert d_empty["comparable_status"] == "empty_inputs"

    # 5. 单网改动 -> mismatch (FAIL)
    single_wrong = parse_exported_netlist(
        {
            "version": "2.0.0",
            "components": {
                "uid_ref": {
                    "props": {"Designator": "J1"},
                    "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "WRONG"}},
                }
            },
        },
        source_path="wrong.json",
    )
    d_mis = compare_netlists(single_wrong, single_right)
    assert d_mis["zero_diff"] is False
    assert d_mis["comparable_status"] == "mismatch"
    assert d_mis["pin_diff_count"] == 1


def test_native_sch_negative_cases_deletion_tiebreak_missing_and_coverage_gap() -> None:
    """M2 §2.1 负例：原子删除、重复记录判优、缺内嵌符号、未连接与未支持 BUS 覆盖缺口."""
    lines = [
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"client_z","uuid":"pg1"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_r1"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R_OLD"}}|',
        '{"type":"ATTR","ticket":5,"id":"a_des"}||{"parentId":"c_r1","key":"Designator","value":"R1"}|',
        '{"type":"ATTR","ticket":2,"id":"a_des"}||{"parentId":"c_r1","key":"Designator","value":"R_STALE"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_del"}||{"partId":"1","x":200,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R_DEL"}}|',
        '{"type":"COMPONENT","ticket":2,"id":"c_del"}||""|',
        '{"type":"COMPONENT","ticket":1,"id":"c_miss"}||{"partId":"1","x":300,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_nonexistent","Designator":"U_MISS"}}|',
        '{"type":"WIRE","ticket":1,"id":"w1"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l1"}||{"lineGroup":"w1","startX":90,"startY":100,"endX":50,"endY":100}|',
        '{"type":"ATTR","ticket":10,"id":"wn1"}||{"parentId":"w1","key":"NET","value":"WRONG_Z"}|',
        '{"type":"BUS","ticket":1,"id":"b1"}||{}|',
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"client_a","uuid":"pg1"}|',
        '{"type":"ATTR","ticket":10,"id":"wn1"}||{"parentId":"w1","key":"NET","value":"SIG_WIN"}|',
    ]
    nl = read_native_esch2_text("\n".join(lines), page_label="Schematic1/P1")

    assert {c.designator for c in nl.components} == {"R1", "U_MISS"}
    assert trace_endpoint(nl, "R1.1")["pin"]["net"] == "SIG_WIN"
    assert trace_endpoint(nl, "R1.2")["pin"]["connection_status"] == "unconnected"
    assert trace_endpoint(nl, "U_MISS.1")["reason"] == "missing_pin_map"
    kinds = {u.kind for u in nl.uncertainties}
    assert {"missing_embedded_symbol", "unsupported_primitive_coverage_gap"}.issubset(kinds)


def test_native_eprj3_multipage_same_net_merge(tmp_path: Path) -> None:
    """M2 §2.1 多页同名网络合并：P1 的 R1.1 与 P2 的 R2.1 同名网络 SHARED_BUS 跨页合网."""
    proj_dir = tmp_path / "MultiPageProj"
    sch_dir = proj_dir / "sch" / "Schematic1"
    sch_dir.mkdir(parents=True)
    eprj = proj_dir / "MultiPageProj.eprj3"
    eprj.write_text(json.dumps({"name": "MultiPageProj", "format": "folder"}), encoding="utf-8")

    p1_lines = [
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg1"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_r1"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R1"}}|',
        '{"type":"WIRE","ticket":1,"id":"w1"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l1"}||{"lineGroup":"w1","startX":90,"startY":100,"endX":60,"endY":100}|',
        '{"type":"ATTR","ticket":1,"id":"wn1"}||{"parentId":"w1","key":"NET","value":"SHARED_BUS"}|',
    ]
    p2_lines = [
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg2"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_r2"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R2"}}|',
        '{"type":"WIRE","ticket":1,"id":"w2"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l2"}||{"lineGroup":"w2","startX":90,"startY":100,"endX":60,"endY":100}|',
        '{"type":"ATTR","ticket":1,"id":"wn2"}||{"parentId":"w2","key":"NET","value":"SHARED_BUS"}|',
    ]
    (sch_dir / "P1.esch2").write_text("\n".join(p1_lines) + "\n", encoding="utf-8")
    (sch_dir / "P2.esch2").write_text("\n".join(p2_lines) + "\n", encoding="utf-8")

    nl = read_native_eprj3_project(eprj)
    assert len(nl.components) == 2
    assert {c.designator: c.page for c in nl.components} == {
        "R1": "Schematic1/P1",
        "R2": "Schematic1/P2",
    }
    ep = trace_endpoint(nl, "R1.1")
    assert ep["resolved"] is True
    assert ep["pin"]["net"] == "SHARED_BUS"
    assert {(p["designator"], p["pin_number"], p["page"]) for p in ep["pin"]["peers"]} == {
        ("R2", "1", "Schematic1/P2")
    }


def test_cli_read_netlist_compare_v7_native_and_exported(capsys) -> None:
    """CLI --compare 模式直接对 V7 .eprj3 与 V7-sch.json 跑逐针零差异验收."""
    rc = cli_main(["read-netlist", str(V7_EPRJ3), "--compare", str(V7_EXPORTED)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "PASS"
    assert out["data"]["comparison"]["zero_diff"] is True
    assert out["data"]["comparison"]["matched_pin_count"] == 172


def test_audit_f1_duplicate_pin_number_endpoint_blocked_order_independent(
    tmp_path: Path, capsys
) -> None:
    """独立复核 F1：同元件两记录同声明针号 1（WRONG/RIGHT），交换顺序端点查询均 BLOCKED 且候选一致."""
    doc_a = {
        "version": "2.0.0",
        "components": {
            "cid1": {
                "props": {"Designator": "J1"},
                "pinInfoMap": {
                    "k1": {"name": "P_W", "number": "1", "net": "WRONG"},
                    "k2": {"name": "P_R", "number": "1", "net": "RIGHT"},
                },
            }
        },
    }
    doc_b = {
        "version": "2.0.0",
        "components": {
            "cid1": {
                "props": {"Designator": "J1"},
                "pinInfoMap": {
                    "k2": {"name": "P_R", "number": "1", "net": "RIGHT"},
                    "k1": {"name": "P_W", "number": "1", "net": "WRONG"},
                },
            }
        },
    }
    nl_a = parse_exported_netlist(doc_a, source_path="dup_pin_a.json")
    nl_b = parse_exported_netlist(doc_b, source_path="dup_pin_b.json")
    assert nl_a.has_structural_gaps is True

    qa = trace_endpoint(nl_a, "J1.1")
    qb = trace_endpoint(nl_b, "J1.1")
    assert qa["ambiguous"] is True and qa["resolved"] is False
    assert qa["reason"] == "ambiguous_pin" and qa["pin"] is None
    assert len(qa["candidates"]) == 2
    assert qa["candidates"] == qb["candidates"]

    fa = tmp_path / "dup_pin_a.json"
    fb = tmp_path / "dup_pin_b.json"
    fa.write_text(json.dumps(doc_a), encoding="utf-8")
    fb.write_text(json.dumps(doc_b), encoding="utf-8")
    assert cli_main(["read-netlist", str(fa), "--endpoint", "J1.1"]) == 0
    out_a = json.loads(capsys.readouterr().out)
    assert cli_main(["read-netlist", str(fb), "--endpoint", "J1.1"]) == 0
    out_b = json.loads(capsys.readouterr().out)
    assert out_a["status"] == "BLOCKED" and out_b["status"] == "BLOCKED"
    assert out_a["data"]["query_result"]["candidates"] == out_b["data"]["query_result"]["candidates"]


def test_audit_f2_both_sides_explicit_empty_pin_map_never_exact_match(
    tmp_path: Path, capsys
) -> None:
    """独立复核 F2：两侧仅有 J1 且 pinInfoMap={} 时（0 针可比）严禁签发 exact_match/zero_diff=true."""
    empty_pm = {
        "version": "2.0.0",
        "components": {"cid1": {"props": {"Designator": "J1"}, "pinInfoMap": {}}},
    }
    nl1 = parse_exported_netlist(empty_pm, source_path="e1.json")
    nl2 = parse_exported_netlist(empty_pm, source_path="e2.json")
    diff = compare_netlists(nl1, nl2)
    assert diff["zero_diff"] is False
    assert diff["full_coverage"] is False
    assert diff["comparable_status"] == "uncomparable"
    assert any(item["kind"] == "empty_pin_map" for item in diff["uncomparable_items"])

    f1 = tmp_path / "e1.json"
    f2 = tmp_path / "e2.json"
    f1.write_text(json.dumps(empty_pm), encoding="utf-8")
    f2.write_text(json.dumps(empty_pm), encoding="utf-8")
    rc = cli_main(["read-netlist", str(f1), "--compare", str(f2)])
    assert rc == 2
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "BLOCKED"
    assert out["data"]["comparison"]["zero_diff"] is False


def test_audit_f3_bus_primitive_coverage_gap_propagates_to_compare(
    tmp_path: Path, capsys
) -> None:
    """独立复核 F3：命名导线页加入未支持的 BUS 图元后，对比必须分离已解析一致与覆盖缺口，不得报无警告 PASS."""
    base_lines = [
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg1"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_r1"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R1"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_r2"}||{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R2"}}|',
        '{"type":"WIRE","ticket":1,"id":"w1"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l1"}||{"lineGroup":"w1","startX":110,"startY":100,"endX":150,"endY":100}|',
        '{"type":"ATTR","ticket":1,"id":"wn1"}||{"parentId":"w1","key":"NET","value":"DATA"}|',
    ]
    bus_lines = [*base_lines, '{"type":"BUS","ticket":1,"id":"b1"}||{}|']
    f_bus = tmp_path / "bus_page.esch2"
    f_ref = tmp_path / "ref_page.esch2"
    f_bus.write_text("\n".join(bus_lines) + "\n", encoding="utf-8")
    f_ref.write_text("\n".join(base_lines) + "\n", encoding="utf-8")

    rc = cli_main(["read-netlist", str(f_bus), "--compare", str(f_ref)])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "CONDITIONAL_PASS"
    assert out["warnings"]
    comp = out["data"]["comparison"]
    assert comp["parsed_pins_exact_match"] is True
    assert comp["full_coverage"] is False
    assert comp["zero_diff"] is False
    assert comp["comparable_status"] == "partial_coverage_match"
    assert comp["coverage_gap_count"] >= 1


def test_audit_f8_unnamed_wire_renamed_page_file_no_false_diff(tmp_path: Path) -> None:
    """独立复核 F8：仅改含无名导线的 .esch2 文件名时，跨文件对比按端点集合匹配不报假差异."""
    unnamed_lines = [
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg1"}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_r1"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R1"}}|',
        '{"type":"COMPONENT","ticket":1,"id":"c_r2"}||{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R2"}}|',
        '{"type":"WIRE","ticket":1,"id":"w1"}||{}|',
        '{"type":"LINE","ticket":1,"id":"l1"}||{"lineGroup":"w1","startX":110,"startY":100,"endX":150,"endY":100}|',
    ]
    text = "\n".join(unnamed_lines) + "\n"
    p1 = tmp_path / "P1.esch2"
    p2 = tmp_path / "P2_renamed.esch2"
    p1.write_text(text, encoding="utf-8")
    p2.write_text(text, encoding="utf-8")

    nl1 = read_native_esch2_text(p1.read_text(encoding="utf-8"), page_label="Schematic1/P1")
    nl2 = read_native_esch2_text(p2.read_text(encoding="utf-8"), page_label="Schematic1/P2_renamed")
    diff = compare_netlists(nl1, nl2)
    assert diff["zero_diff"] is True
    assert diff["comparable_status"] == "exact_match"
    assert diff["matched_pin_count"] == 4


def test_audit_r2_item_a_cross_page_duplicate_designator_unnamed_swap_detected(
    tmp_path: Path, capsys
) -> None:
    """第二轮复核项 A：跨页重复位号(R1/R2)但唯一 ID 不同(A1/A2/B1/B2)，换线必须检出 4 针差异，仅改页名仍 PASS."""

    def _build_two_page_proj(
        root: Path,
        *,
        p1_pair: tuple[tuple[str, str], tuple[str, str]],
        p2_pair: tuple[tuple[str, str], tuple[str, str]],
        p1_name: str = "P1.esch2",
        p2_name: str = "P2.esch2",
    ) -> Path:
        sch = root / "sch" / "Schematic1"
        sch.mkdir(parents=True, exist_ok=True)
        eprj = root / "toy.eprj3"
        eprj.write_text(json.dumps({"name": "toy", "format": "folder"}), encoding="utf-8")

        def _page_text(pg_uuid: str, c1: tuple[str, str], c2: tuple[str, str]) -> str:
            (id1, des1), (id2, des2) = c1, c2
            lines = [
                *_minimal_symbol_lines("sym_r"),
                f'{{"type":"DOCHEAD","ticket":1}}||{{"docType":"SCH_PAGE","client":"c1","uuid":"{pg_uuid}"}}|',
                f'{{"type":"COMPONENT","ticket":1,"id":"{id1}"}}||{{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{{"Symbol":"sym_r","Designator":"{des1}"}}}}|',
                f'{{"type":"COMPONENT","ticket":1,"id":"{id2}"}}||{{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{{"Symbol":"sym_r","Designator":"{des2}"}}}}|',
                '{"type":"WIRE","ticket":1,"id":"w1"}||{}|',
                '{"type":"LINE","ticket":1,"id":"l1"}||{"lineGroup":"w1","startX":110,"startY":100,"endX":150,"endY":100}|',
            ]
            return "\n".join(lines) + "\n"

        (sch / p1_name).write_text(_page_text("pg1", *p1_pair), encoding="utf-8")
        (sch / p2_name).write_text(_page_text("pg2", *p2_pair), encoding="utf-8")
        return eprj

    orig = _build_two_page_proj(
        tmp_path / "orig",
        p1_pair=(("A1", "R1"), ("A2", "R2")),
        p2_pair=(("B1", "R1"), ("B2", "R2")),
    )
    renamed = _build_two_page_proj(
        tmp_path / "renamed",
        p1_pair=(("A1", "R1"), ("A2", "R2")),
        p2_pair=(("B1", "R1"), ("B2", "R2")),
        p1_name="P1_alt.esch2",
        p2_name="P2_alt.esch2",
    )
    swapped = _build_two_page_proj(
        tmp_path / "swapped",
        p1_pair=(("A1", "R1"), ("B2", "R2")),
        p2_pair=(("B1", "R1"), ("A2", "R2")),
    )

    nl_orig = read_native_eprj3_project(orig)
    nl_renamed = read_native_eprj3_project(renamed)
    nl_swapped = read_native_eprj3_project(swapped)

    # 1. 仅重命名页面 -> 仍应 PASS、8 针精确匹配
    d_ren = compare_netlists(nl_orig, nl_renamed)
    assert d_ren["zero_diff"] is True
    assert d_ren["comparable_status"] == "exact_match"
    assert d_ren["matched_pin_count"] == 8

    # 2. 跨页交换对端(A1->B2, B1->A2) -> 正反向比对均必须检出 4 针差异 FAIL
    for left, right in ((nl_orig, nl_swapped), (nl_swapped, nl_orig)):
        d_sw = compare_netlists(left, right)
        assert d_sw["zero_diff"] is False
        assert d_sw["full_coverage"] is False
        assert d_sw["comparable_status"] == "mismatch"
        assert d_sw["pin_diff_count"] == 4

    rc = cli_main(["read-netlist", str(orig), "--compare", str(swapped)])
    assert rc == 1
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "FAIL"
    assert out["data"]["comparison"]["zero_diff"] is False


def test_audit_r2_component_and_endpoint_query_consistency(tmp_path: Path, capsys) -> None:
    """第二轮复核：重复针号/空针表查元件必须 BLOCKED，含 BUS 页查端点和元件必须显式带覆盖缺口."""
    dup_file = tmp_path / "dup_pin.json"
    dup_file.write_text(
        json.dumps(
            {
                "version": "2.0.0",
                "components": {
                    "c1": {
                        "props": {"Designator": "J1"},
                        "pinInfoMap": {
                            "k1": {"name": "A", "number": "1", "net": "WRONG"},
                            "k2": {"name": "B", "number": "1", "net": "RIGHT"},
                            "k3": {"name": "C", "number": "2", "net": "GND"},
                        },
                    }
                },
            }
        ),
        encoding="utf-8",
    )
    assert cli_main(["read-netlist", str(dup_file), "--component", "J1"]) == 0
    out_comp = json.loads(capsys.readouterr().out)
    assert out_comp["status"] == "BLOCKED"
    assert out_comp["data"]["query_result"]["reason"] == "duplicate_pin_number"
    assert out_comp["data"]["query_result"]["resolved"] is False
    assert out_comp["data"]["query_result"]["matches"]  # 保留局部已知事实

    # J1.2 唯一针仍可独立查询（不会因同器件的 1 脚重复而误判 ambiguous_designator）
    assert cli_main(["read-netlist", str(dup_file), "--endpoint", "J1.2"]) == 0
    out_p2 = json.loads(capsys.readouterr().out)
    assert out_p2["status"] == "PASS"
    assert out_p2["data"]["query_result"]["pin"]["net"] == "GND"

    # 空针表查元件必须 BLOCKED
    empty_file = tmp_path / "empty_pm.json"
    empty_file.write_text(
        json.dumps({"version": "2.0.0", "components": {"c1": {"props": {"Designator": "J1"}, "pinInfoMap": {}}}}),
        encoding="utf-8",
    )
    assert cli_main(["read-netlist", str(empty_file), "--component", "J1"]) == 0
    out_empty = json.loads(capsys.readouterr().out)
    assert out_empty["status"] == "BLOCKED"
    assert out_empty["data"]["query_result"]["reason"] == "empty_pin_map"

    # 含 BUS 图元的页查端点和查元件都必须透出 coverage_gaps 并降级为 CONDITIONAL_PASS
    bus_file = tmp_path / "bus_query.esch2"
    bus_file.write_text(
        "\n".join(
            [
                *_minimal_symbol_lines("sym_r"),
                '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg1"}|',
                '{"type":"COMPONENT","ticket":1,"id":"c_r1"}||{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R1"}}|',
                '{"type":"COMPONENT","ticket":1,"id":"c_r2"}||{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{"Symbol":"sym_r","Designator":"R2"}}|',
                '{"type":"WIRE","ticket":1,"id":"w1"}||{}|',
                '{"type":"LINE","ticket":1,"id":"l1"}||{"lineGroup":"w1","startX":110,"startY":100,"endX":150,"endY":100}|',
                '{"type":"ATTR","ticket":1,"id":"wn1"}||{"parentId":"w1","key":"NET","value":"DATA"}|',
                '{"type":"BUS","ticket":1,"id":"b1"}||{}|',
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    for flag, target in (("--endpoint", "R1.2"), ("--component", "R1")):
        assert cli_main(["read-netlist", str(bus_file), flag, target]) == 0
        q_out = json.loads(capsys.readouterr().out)
        assert q_out["status"] == "CONDITIONAL_PASS"
        assert q_out["data"]["coverage_gaps"]
        assert q_out["warnings"]


def test_audit_r3_p0_1_cross_page_reused_internal_or_explicit_id_swap_detected(
    tmp_path: Path, capsys
) -> None:
    """第三轮复核 P0-1：跨页复用局部 ID (c1/c2) 或显式 Unique ID 时，位号唯一换线必须检出 4 针差异；身份不足时阻断."""

    def _build_local_id_proj(
        root: Path,
        *,
        p1_des: tuple[str, str],
        p2_des: tuple[str, str],
        p1_ids: tuple[str, str] = ("c1", "c2"),
        p2_ids: tuple[str, str] = ("c1", "c2"),
        explicit_uid: bool = False,
        p1_name: str = "P1.esch2",
        p2_name: str = "P2.esch2",
        wire_net_p1: str | None = None,
        wire_net_p2: str | None = None,
    ) -> Path:
        sch = root / "sch" / "Schematic1"
        sch.mkdir(parents=True, exist_ok=True)
        eprj = root / "toy.eprj3"
        eprj.write_text(json.dumps({"name": "toy", "format": "folder"}), encoding="utf-8")

        def _page(pg_uuid: str, des_pair: tuple[str, str], id_pair: tuple[str, str], wnet: str | None) -> str:
            a1: dict[str, str] = {"Symbol": "sym_r", "Designator": des_pair[0]}
            a2: dict[str, str] = {"Symbol": "sym_r", "Designator": des_pair[1]}
            if explicit_uid:
                a1["Unique ID"] = id_pair[0]
                a2["Unique ID"] = id_pair[1]
            lines = [
                *_minimal_symbol_lines("sym_r"),
                f'{{"type":"DOCHEAD","ticket":1}}||{{"docType":"SCH_PAGE","client":"c1","uuid":"{pg_uuid}"}}|',
                json.dumps({"type": "COMPONENT", "ticket": 1, "id": id_pair[0]})
                + "||"
                + json.dumps({"partId": "1", "x": 100, "y": 100, "rotation": 0, "isMirror": False, "attrs": a1})
                + "|",
                json.dumps({"type": "COMPONENT", "ticket": 1, "id": id_pair[1]})
                + "||"
                + json.dumps({"partId": "1", "x": 160, "y": 100, "rotation": 0, "isMirror": False, "attrs": a2})
                + "|",
                '{"type":"WIRE","ticket":1,"id":"w"}||{}|',
                '{"type":"LINE","ticket":1,"id":"l"}||{"lineGroup":"w","startX":110,"startY":100,"endX":150,"endY":100}|',
            ]
            if wnet:
                lines.append(
                    f'{{"type":"ATTR","ticket":1,"id":"wn"}}||{{"parentId":"w","key":"NET","value":"{wnet}"}}|'
                )
            return "\n".join(lines) + "\n"

        (sch / p1_name).write_text(_page("pg1", p1_des, p1_ids, wire_net_p1), encoding="utf-8")
        (sch / p2_name).write_text(_page("pg2", p2_des, p2_ids, wire_net_p2), encoding="utf-8")
        return eprj

    # 1a. 省略显式 Unique ID、跨页复用局部 c1/c2：仅改页名 PASS，正反向换线均报 4 针差异 FAIL
    orig = _build_local_id_proj(tmp_path / "local_orig", p1_des=("R1", "R2"), p2_des=("R3", "R4"))
    ren = _build_local_id_proj(
        tmp_path / "local_ren",
        p1_des=("R1", "R2"),
        p2_des=("R3", "R4"),
        p1_name="Q1.esch2",
        p2_name="Q2.esch2",
    )
    swap = _build_local_id_proj(tmp_path / "local_swap", p1_des=("R1", "R4"), p2_des=("R3", "R2"))

    assert cli_main(["read-netlist", str(orig), "--compare", str(ren)]) == 0
    out_ren = json.loads(capsys.readouterr().out)
    assert out_ren["status"] == "PASS"
    assert out_ren["data"]["comparison"]["zero_diff"] is True
    assert out_ren["data"]["comparison"]["matched_pin_count"] == 8

    for left, right in ((orig, swap), (swap, orig)):
        assert cli_main(["read-netlist", str(left), "--compare", str(right)]) == 1
        out_sw = json.loads(capsys.readouterr().out)
        assert out_sw["status"] == "FAIL"
        assert out_sw["data"]["comparison"]["zero_diff"] is False
        assert out_sw["data"]["comparison"]["full_coverage"] is False
        assert out_sw["data"]["comparison"]["pin_diff_count"] == 4

    # 1b. 显式 Unique ID 跨页重复（u1/u2）：位号唯一时正反向换线同样检出 4 针差异 FAIL
    exp_orig = _build_local_id_proj(
        tmp_path / "exp_orig",
        p1_des=("R1", "R2"),
        p2_des=("R3", "R4"),
        p1_ids=("u1", "u2"),
        p2_ids=("u1", "u2"),
        explicit_uid=True,
    )
    exp_swap = _build_local_id_proj(
        tmp_path / "exp_swap",
        p1_des=("R1", "R4"),
        p2_des=("R3", "R2"),
        p1_ids=("u1", "u2"),
        p2_ids=("u1", "u2"),
        explicit_uid=True,
    )
    for left, right in ((exp_orig, exp_swap), (exp_swap, exp_orig)):
        d_exp = compare_netlists(read_native_eprj3_project(left), read_native_eprj3_project(right))
        assert d_exp["comparable_status"] == "mismatch"
        assert d_exp["zero_diff"] is False
        assert d_exp["pin_diff_count"] == 4

    # 1c. 跨页共享命名网络且两页复用局部 ID c1 时，trace_endpoint 不得将另一页同 c1 的不同位号元件误当作自身剔除
    named_shared = _build_local_id_proj(
        tmp_path / "named_shared",
        p1_des=("R1", "R2"),
        p2_des=("R3", "R4"),
        wire_net_p1="BUS_SHARED",
        wire_net_p2="BUS_SHARED",
    )
    nl_shared = read_native_eprj3_project(named_shared)
    ep_r1_2 = trace_endpoint(nl_shared, "R1.2")
    assert ep_r1_2["resolved"] is True
    peer_des = {p["designator"] for p in ep_r1_2["pin"]["peers"]}
    assert peer_des == {"R2", "R3", "R4"}

    # 1d. 位号重复且局部 ID 亦跨页复用（甚至交错 P1: R1=c1,R2=c2; P2: R1=c2,R2=c1）无法全局消歧 -> 必须 BLOCKED (rc=2)
    ambig_a = _build_local_id_proj(
        tmp_path / "ambig_a",
        p1_des=("R1", "R2"),
        p2_des=("R1", "R2"),
        p1_ids=("c1", "c2"),
        p2_ids=("c2", "c1"),
    )
    ambig_b = _build_local_id_proj(
        tmp_path / "ambig_b",
        p1_des=("R1", "R2"),
        p2_des=("R1", "R2"),
        p1_ids=("c1", "c2"),
        p2_ids=("c2", "c1"),
    )
    assert cli_main(["read-netlist", str(ambig_a), "--compare", str(ambig_b)]) == 2
    out_ambig = json.loads(capsys.readouterr().out)
    assert out_ambig["status"] == "BLOCKED"
    assert out_ambig["data"]["comparison"]["comparable_status"] == "uncomparable"
    assert out_ambig["data"]["comparison"]["zero_diff"] is False


def test_audit_r3_p0_2_same_page_duplicate_designators_two_unnamed_wires_not_merged(
    tmp_path: Path, capsys
) -> None:
    """第三轮复核 P0-2：同页两组重复位号 R1/R2 的独立无名线必须保持 2 条双端点网，双向换线检出 4 针差异."""

    def _same_page_text(top_right_uid: str, bot_right_uid: str, *, dup_uid: bool = False) -> str:
        u_a1 = "A1"
        u_a2 = top_right_uid
        u_b1 = "A1" if dup_uid else "B1"
        u_b2 = top_right_uid if dup_uid else bot_right_uid
        return (
            "\n".join(
                [
                    *_minimal_symbol_lines("sym_r"),
                    '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","client":"c1","uuid":"pg1"}|',
                    f'{{"type":"COMPONENT","ticket":1,"id":"A1"}}||{{"partId":"1","x":100,"y":100,"rotation":0,"isMirror":false,"attrs":{{"Symbol":"sym_r","Designator":"R1","Unique ID":"{u_a1}"}}}}|',
                    f'{{"type":"COMPONENT","ticket":1,"id":"{top_right_uid}"}}||{{"partId":"1","x":160,"y":100,"rotation":0,"isMirror":false,"attrs":{{"Symbol":"sym_r","Designator":"R2","Unique ID":"{u_a2}"}}}}|',
                    '{"type":"WIRE","ticket":1,"id":"w"}||{}|',
                    '{"type":"LINE","ticket":1,"id":"l"}||{"lineGroup":"w","startX":110,"startY":100,"endX":150,"endY":100}|',
                    f'{{"type":"COMPONENT","ticket":1,"id":"B1"}}||{{"partId":"1","x":100,"y":200,"rotation":0,"isMirror":false,"attrs":{{"Symbol":"sym_r","Designator":"R1","Unique ID":"{u_b1}"}}}}|',
                    f'{{"type":"COMPONENT","ticket":1,"id":"{bot_right_uid}"}}||{{"partId":"1","x":160,"y":200,"rotation":0,"isMirror":false,"attrs":{{"Symbol":"sym_r","Designator":"R2","Unique ID":"{u_b2}"}}}}|',
                    '{"type":"WIRE","ticket":1,"id":"w2"}||{}|',
                    '{"type":"LINE","ticket":1,"id":"l2"}||{"lineGroup":"w2","startX":110,"startY":200,"endX":150,"endY":200}|',
                ]
            )
            + "\n"
        )

    orig_file = tmp_path / "same-page-dup-orig.esch2"
    ren_file = tmp_path / "same-page-dup-renamed.esch2"
    swap_file = tmp_path / "same-page-dup-swap.esch2"
    orig_text = _same_page_text("A2", "B2")
    orig_file.write_text(orig_text, encoding="utf-8")
    ren_file.write_text(orig_text, encoding="utf-8")
    swap_file.write_text(_same_page_text("B2", "A2"), encoding="utf-8")

    # 1. 单独读取：状态为 CONDITIONAL_PASS，且严格解析出 2 条独立无名网络、每条恰好 2 个端点
    assert cli_main(["read-netlist", str(orig_file)]) == 0
    single_out = json.loads(capsys.readouterr().out)
    assert single_out["status"] == "CONDITIONAL_PASS"
    assert single_out["data"]["summary"]["named_net_count"] == 2
    parsed_nets = single_out["data"]["nets"]
    assert len(parsed_nets) == 2
    endpoint_sets = {
        frozenset((ep["unique_id"], ep["pin_number"]) for ep in eps)
        for eps in parsed_nets.values()
    }
    assert endpoint_sets == {
        frozenset({("A1", "2"), ("A2", "1")}),
        frozenset({("B1", "2"), ("B2", "1")}),
    }

    # 2. 原样对照与仅改文件名均 PASS (8/8)
    for ref_ok in (orig_file, ren_file):
        assert cli_main(["read-netlist", str(orig_file), "--compare", str(ref_ok)]) == 0
        ok_out = json.loads(capsys.readouterr().out)
        assert ok_out["status"] == "PASS"
        assert ok_out["data"]["comparison"]["zero_diff"] is True
        assert ok_out["data"]["comparison"]["matched_pin_count"] == 8

    # 3. 双向换线均报 FAIL (rc=1, pin_diff_count=4)
    for left, right in ((orig_file, swap_file), (swap_file, orig_file)):
        assert cli_main(["read-netlist", str(left), "--compare", str(right)]) == 1
        sw_out = json.loads(capsys.readouterr().out)
        assert sw_out["status"] == "FAIL"
        assert sw_out["data"]["comparison"]["zero_diff"] is False
        assert sw_out["data"]["comparison"]["pin_diff_count"] == 4

    # 4. 同页身份不足（重复位号且 Unique ID 亦重复）时，单读仍保留 2 条物理网，比对拒绝签发零差异 (BLOCKED, rc=2)
    no_id_a = tmp_path / "same-page-insufficient-a.esch2"
    no_id_b = tmp_path / "same-page-insufficient-b.esch2"
    no_id_a.write_text(_same_page_text("A2", "B2", dup_uid=True), encoding="utf-8")
    no_id_b.write_text(_same_page_text("A2", "B2", dup_uid=True), encoding="utf-8")
    nl_noid = read_native_esch2_text(no_id_a.read_text(encoding="utf-8"), page_label="P1")
    assert len(nl_noid.nets) == 2
    assert all(len(eps) == 2 for eps in nl_noid.nets.values())
    assert cli_main(["read-netlist", str(no_id_a), "--compare", str(no_id_b)]) == 2
    blk_out = json.loads(capsys.readouterr().out)
    assert blk_out["status"] == "BLOCKED"
    assert blk_out["data"]["comparison"]["zero_diff"] is False


def _wire_page(*extra: str) -> str:
    """R1.2 和 R2.1 之间的连接由 extra 决定，R1.1 始终接到 AUX。"""
    return "\n".join([
        *_minimal_symbol_lines("sym_r"),
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"pg1"}|',
        '{"type":"COMPONENT","id":"c1"}||{"x":100,"y":100,"attrs":{"Symbol":"sym_r","Designator":"R1"}}|',
        '{"type":"COMPONENT","id":"c2"}||{"x":160,"y":100,"attrs":{"Symbol":"sym_r","Designator":"R2"}}|',
        '{"type":"WIRE","id":"aux"}||{}|',
        '{"type":"LINE","id":"la"}||{"lineGroup":"aux","startX":90,"startY":100,"endX":50,"endY":100}|',
        '{"type":"ATTR","id":"na"}||{"parentId":"aux","key":"NET","value":"AUX"}|',
        *extra,
    ])


@pytest.mark.parametrize("end", ['"endY":100', '"endX":150,"endY":null', '"endX":"NaN","endY":100'])
def test_audit_r4_invalid_wire_never_proves_disconnection(tmp_path: Path, capsys, end: str) -> None:
    page = tmp_path / "bad.esch2"
    page.write_text(_wire_page(
        '{"type":"WIRE","id":"w"}||{}|',
        '{"type":"LINE","id":"bad"}||{"lineGroup":"w","startX":110,"startY":100,' + end + '}|',
    ), encoding="utf-8")
    absent = tmp_path / "absent.esch2"
    absent.write_text(_wire_page(), encoding="utf-8")

    def run(*args: str) -> dict:
        cli_main(["read-netlist", *args])
        return json.loads(capsys.readouterr().out)

    good = run(str(absent), "--endpoint", "R1.2")
    assert good["status"] == "PASS"
    assert good["data"]["query_result"]["pin"]["connection_status"] == "unconnected"
    for flags in ((), ("--summary-only",), ("--net", "AUX"), ("--endpoint", "R1.1")):
        out = run(str(page), *flags)
        assert out["status"] == "CONDITIONAL_PASS"
        gap = out["data"]["coverage_gaps"][0]
        assert gap["kind"] == "invalid_wire_geometry" and gap["subject"].endswith(":bad")
    for flag, target in (("--component", "R1"), ("--endpoint", "R1.2"), ("--endpoint", "R2.1")):
        out = run(str(page), flag, target)
        assert out["status"] == "BLOCKED"
        q = out["data"]["query_result"]
        assert not q["resolved"] and q["reason"] == "incomplete_wire_connectivity"
        if flag == "--endpoint":
            assert q["pin"]["connection_status"] == "missing_field"
    for a, b, side in ((page, absent, "native"), (absent, page, "reference")):
        out = run(str(a), "--compare", str(b))
        assert out["status"] == "BLOCKED"
        diff = out["data"]["comparison"]
        assert not diff["zero_diff"] and not diff["full_coverage"]
        assert diff["coverage_gaps"][0]["side"] == side
        assert diff["coverage_gaps"][0]["kind"] == "invalid_wire_geometry"


def test_audit_r4_orphan_line_differs_from_deleted_wire() -> None:
    line = '{"type":"LINE","id":"l"}||{"lineGroup":"w","startX":110,"startY":100,"endX":150,"endY":100}|'
    wire = '{"type":"WIRE","id":"w","ticket":1}||{}|'
    removed = '{"type":"WIRE","id":"w","ticket":2}||""|'
    absent = read_native_esch2_text(_wire_page())
    intact = read_native_esch2_text(_wire_page(wire, line))
    assert compare_netlists(intact, absent)["pin_diff_count"] == 2
    deleted = read_native_esch2_text(_wire_page(wire, line, removed))
    assert compare_netlists(deleted, absent)["zero_diff"] is True
    orphan = read_native_esch2_text(_wire_page(line))
    diff = compare_netlists(orphan, absent)
    assert not diff["zero_diff"] and diff["coverage_gap_count"] == 1
    assert not trace_endpoint(orphan, "R1.2")["resolved"]


def test_audit_r4_missing_page_cannot_sign_off_project_but_deleted_page_can(tmp_path: Path) -> None:
    project = tmp_path / "toy.eprj3"
    project.write_text("{}", encoding="utf-8")
    sch = tmp_path / "sch"
    sch.mkdir()
    (sch / "P1.esch2").write_text(_wire_page(), encoding="utf-8")
    other = sch / "P2.esch2"
    ref = read_native_eprj3_project(project)
    other.write_text("\n".join(_minimal_symbol_lines("sym_r")), encoding="utf-8")
    incomplete = read_native_eprj3_project(project)
    diff = compare_netlists(incomplete, ref)
    assert diff["parsed_pins_exact_match"] and not diff["zero_diff"]
    assert diff["coverage_gaps"][0]["kind"] == "missing_sch_page"
    assert trace_endpoint(incomplete, "R1.2")["pin"]["connection_status"] == "unconnected"
    other.write_text(
        '{"type":"DOCHEAD","ticket":1}||{"docType":"SCH_PAGE","uuid":"pg2"}|\n'
        '{"type":"DELETE_DOC","ticket":2,"id":"deleted"}||{}|',
        encoding="utf-8",
    )
    assert compare_netlists(read_native_eprj3_project(project), ref)["zero_diff"] is True
