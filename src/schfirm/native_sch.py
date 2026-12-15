"""嘉立创EDA 专业版原生 .eprj3 / .esch2 原理图网表只读提取与严格逐针核对器（M2 §2.1 & P0-1/P0-2）.

设计原则：
1. 复用 v3_log.py 的最终一致性归并规则（ticket/client 判优、原子删除、整文档删除）；
2. 将物理连通分组与网络名解析分离：
   - 同一页内由无名导线（直连/折线）或直接针碰针相连的引脚必须互为对端，使用页内稳定合成标识
     `__unnamed__:<page>:<digest8>` 并标注 `net_source="unnamed_local_connectivity"`；
   - 不同无名组与跨页无名组绝不错误合并；真正单针悬空记作 `unconnected`；
   - 同连通组出现多个冲突标签时记作 `missing_field` 并上报 `conflicting_net_labels_in_group`；
3. 工程级摘要覆含入口文件及所有实际参与解析的原理图页，以相对路径排序构造可复现的 `input_manifest`
   与复合 SHA-256，内容变化立即失效且跨绝对目录搬移保持稳定；
4. 整表对比严禁静默字典覆盖或忽略无位号元件：明确区分“已证实不一致 (FAIL)”与“存在歧义/缺失
   导致无法完整比较 (BLOCKED)”，两者均不得输出 `zero_diff=true`。
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from schfirm.netlist import (
    ComponentRecord,
    ExportedNetlist,
    FieldPresenceStatus,
    NetlistFormatError,
    PinConnectionStatus,
    PinRecord,
    UncertaintyRecord,
    _designator_sort_key,
    _parse_bool_flag,
    _pin_sort_key,
)
from schfirm.v3_log import (
    V3FormatError,
    V3SubDocument,
    parse_v3_subdocuments_file,
    parse_v3_subdocuments_text,
)

_TEMPLATE_REF_RE = re.compile(r"^=\{([^}]+)\}$")
_UNSUPPORTED_CONNECTIVITY_TYPES = ("BUS", "BUS_ENTRY", "SHEET_SYMBOL", "HARNESS")
_EPS = 0.05


def _transform_point(
    px: float,
    py: float,
    cx: float,
    cy: float,
    rot_deg: float,
    is_mirror: bool,
) -> tuple[float, float]:
    """将符号局部坐标变换为原理图世界坐标（先 X 镜像，再逆时针旋转，最后平移）."""
    x = -float(px) if is_mirror else float(px)
    y = float(py)
    rad = math.radians(float(rot_deg))
    cos_a = math.cos(rad)
    sin_a = math.sin(rad)
    return (round(cx + x * cos_a - y * sin_a, 3), round(cy + x * sin_a + y * cos_a, 3))


def _point_on_segment(
    px: float,
    py: float,
    x1: float,
    y1: float,
    x2: float,
    y2: float,
    eps: float = _EPS,
) -> bool:
    dx = x2 - x1
    dy = y2 - y1
    len_sq = dx * dx + dy * dy
    if len_sq < eps * eps:
        return math.hypot(px - x1, py - y1) <= eps
    t = max(0.0, min(1.0, ((px - x1) * dx + (py - y1) * dy) / len_sq))
    return math.hypot(px - (x1 + t * dx), py - (y1 + t * dy)) <= eps


def _segments_touch(
    seg_a: tuple[float, float, float, float],
    seg_b: tuple[float, float, float, float],
    eps: float = _EPS,
) -> bool:
    ax1, ay1, ax2, ay2 = seg_a
    bx1, by1, bx2, by2 = seg_b
    return (
        _point_on_segment(ax1, ay1, bx1, by1, bx2, by2, eps)
        or _point_on_segment(ax2, ay2, bx1, by1, bx2, by2, eps)
        or _point_on_segment(bx1, by1, ax1, ay1, ax2, ay2, eps)
        or _point_on_segment(bx2, by2, ax1, ay1, ax2, ay2, eps)
    )


def _resolve_template_value(raw: str | None, attrs: dict[str, Any]) -> str | None:
    if raw is None:
        return None
    stripped = str(raw).strip()
    if not stripped:
        return None
    m = _TEMPLATE_REF_RE.match(stripped)
    if not m:
        return stripped
    ref_key = m.group(1)
    ref_val = attrs.get(ref_key)
    if ref_val is not None and str(ref_val).strip():
        return str(ref_val).strip()
    return stripped


def _extract_attr_multi(
    attrs: dict[str, Any], keys: tuple[str, ...]
) -> tuple[str | None, FieldPresenceStatus]:
    saw_empty = False
    for k in keys:
        if k in attrs and attrs[k] is not None:
            text = str(attrs[k]).strip()
            if text:
                return text, "present"
            saw_empty = True
    return None, ("empty" if saw_empty else "missing")


def _composite_manifest_sha256(manifest: list[dict[str, str]]) -> str:
    """对排序后的相对路径与内容摘要计算可复现的工程级复合 SHA-256."""
    ordered = sorted(manifest, key=lambda item: (item["relative_path"], item["role"]))
    encoded = json.dumps(ordered, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
        "utf-8"
    )
    return hashlib.sha256(encoded).hexdigest()


@dataclass
class _PendingPin:
    comp_idx: int
    pin_number: str
    pin_name: str
    pin_name_status: FieldPresenceStatus
    wx: float
    wy: float


@dataclass
class _PendingComponent:
    unique_id: str
    designator: str | None
    designator_status: FieldPresenceStatus
    name: str | None
    device_name: str | None
    mpn: str | None
    lcsc_part: str | None
    lcsc_status: FieldPresenceStatus
    footprint: str | None
    description: str | None
    add_into_bom: bool | None
    convert_to_pcb: bool | None
    page: str
    pin_map_status: FieldPresenceStatus


def _wire_coord(value: Any) -> float:
    if isinstance(value, bool):
        raise TypeError("布尔值不能用作导线坐标")
    coord = float(value)
    if not math.isfinite(coord):
        raise ValueError("导线坐标必须是有限数值")
    return round(coord, 3)


def _parse_single_page_subdocs(
    subdocs: list[V3SubDocument],
    *,
    page_label: str,
    pcb_only: bool,
    components_out: list[ComponentRecord],
    deleted_out: list[str],
    nets_map: dict[str, list[dict[str, Any]]],
    uncertainties: list[UncertaintyRecord],
) -> None:
    symbols: dict[str, V3SubDocument] = {}
    devices: dict[str, V3SubDocument] = {}
    sch_pages: list[V3SubDocument] = []

    for sub in subdocs:
        if sub.is_deleted:
            if sub.doc_type == "SCH_PAGE":
                uncertainties.append(
                    UncertaintyRecord(
                        kind="deleted_schematic_page",
                        subject=f"{page_label} ({sub.uuid})",
                        detail="原理图页带有整文档删除标记，已跳过该页。",
                    )
                )
            continue
        if sub.doc_type == "SYMBOL":
            symbols[sub.uuid] = sub
        elif sub.doc_type == "DEVICE":
            devices[sub.uuid] = sub
        elif sub.doc_type == "SCH_PAGE":
            sch_pages.append(sub)

    if not sch_pages:
        if any(sub.doc_type == "SCH_PAGE" and sub.is_deleted for sub in subdocs):
            return
        uncertainties.append(
            UncertaintyRecord(
                kind="missing_sch_page",
                subject=page_label,
                detail="未找到 SCH_PAGE 子文档，无法确认本页的电气连接。",
            )
        )
        return

    for sch_page in sch_pages:
        for unsup_type in _UNSUPPORTED_CONNECTIVITY_TYPES:
            unsup_recs = sch_page.by_type(unsup_type)
            if unsup_recs:
                uncertainties.append(
                    UncertaintyRecord(
                        kind="unsupported_primitive_coverage_gap",
                        subject=f"{page_label}:{unsup_type}",
                        detail=(
                            f"检测到 {len(unsup_recs)} 条暂未支持的连通图元 {unsup_type}，"
                            "涉及总线或层次方块图的网络需人工或导出网表复核。"
                        ),
                    )
                )

        # 收集页面内所有 ATTR，按 parentId 归组
        attrs_by_parent: dict[str, dict[str, Any]] = {}
        wire_nets_raw: dict[str, str] = {}
        for attr_rec in sch_page.by_type("ATTR"):
            payload = attr_rec.payload or {}
            parent_id = payload.get("parentId")
            key = payload.get("key")
            if parent_id is not None and key is not None:
                p_str = str(parent_id)
                k_str = str(key)
                attrs_by_parent.setdefault(p_str, {})[k_str] = payload.get("value")
                if k_str in ("NET", "Net"):
                    wire_nets_raw[p_str] = str(payload.get("value") or "").strip()

        # 1. 收集所有有效 WIRE 的几何 LINE 段（即使未加 NET 属性也纳入连通图！）
        active_wires = {rec.record_id for rec in sch_page.by_type("WIRE")}
        segments: list[tuple[float, float, float, float, str]] = []
        incomplete_wiring = False
        for line_rec in sch_page.by_type("LINE"):
            payload = line_rec.payload or {}
            lg = str(payload.get("lineGroup") or "")
            if not lg or ("WIRE", lg) in sch_page.deleted_record_keys:
                continue
            if lg not in active_wires and lg not in wire_nets_raw:
                incomplete_wiring = True
                uncertainties.append(
                    UncertaintyRecord(
                        kind="orphan_wire_segment",
                        subject=f"{page_label}:{line_rec.record_id}",
                        detail=f"线段引用的线组 {lg!r} 缺失，无法确认连通性。",
                    )
                )
                continue
            try:
                x1 = _wire_coord(payload["startX"])
                y1 = _wire_coord(payload["startY"])
                x2 = _wire_coord(payload["endX"])
                y2 = _wire_coord(payload["endY"])
            except (KeyError, TypeError, ValueError, OverflowError):
                incomplete_wiring = True
                uncertainties.append(
                    UncertaintyRecord(
                        kind="invalid_wire_geometry",
                        subject=f"{page_label}:{line_rec.record_id}",
                        detail="导线 LINE 缺少有效起止坐标，无法参与几何连通推断。",
                    )
                )
                continue
            segments.append((x1, y1, x2, y2, wire_nets_raw.get(lg, "")))

        # 2. 收集电源/接地/网络标识符号 (docType == 18) 与普通电气元件及其全部引脚坐标
        power_points: list[tuple[float, float, str]] = []
        pending_comps: list[_PendingComponent] = []
        pending_pins: list[_PendingPin] = []

        for comp_rec in sch_page.by_type("COMPONENT"):
            comp = comp_rec.payload or {}
            cid = comp_rec.record_id
            inst_attrs = {**(comp.get("attrs") or {}), **attrs_by_parent.get(cid, {})}

            sym_uid = str(inst_attrs.get("Symbol") or "")
            dev_uid = str(inst_attrs.get("Device") or "")
            sym_doc = symbols.get(sym_uid)
            dev_doc = devices.get(dev_uid)

            dev_attrs: dict[str, Any] = {}
            if dev_doc is not None:
                dev_meta_recs = dev_doc.by_type("META")
                if dev_meta_recs and dev_meta_recs[0].payload:
                    raw_dev_attrs = dev_meta_recs[0].payload.get("attributes")
                    if isinstance(raw_dev_attrs, dict):
                        dev_attrs = dict(raw_dev_attrs)

            merged_attrs = {**dev_attrs, **inst_attrs}

            if sym_doc is not None:
                meta_recs = sym_doc.by_type("META")
                meta = (meta_recs[0].payload or {}) if meta_recs else {}
                sym_doc_type = meta.get("docType")
                if sym_doc_type == 18:
                    net_label = str(
                        merged_attrs.get("NET")
                        or merged_attrs.get("Net")
                        or merged_attrs.get("Name")
                        or meta.get("title")
                        or ""
                    ).strip()
                    if net_label:
                        cx = float(comp.get("x", 0))
                        cy = float(comp.get("y", 0))
                        rot = float(comp.get("rotation", 0))
                        mir = bool(comp.get("isMirror", False))
                        for pin_rec in sym_doc.by_type("PIN"):
                            pval = pin_rec.payload or {}
                            wx, wy = _transform_point(
                                pval.get("x", 0), pval.get("y", 0), cx, cy, rot, mir
                            )
                            power_points.append((wx, wy, net_label))
                    continue
                if sym_doc_type == 20:
                    continue

            convert_to_pcb = _parse_bool_flag(merged_attrs.get("Convert to PCB"))
            if pcb_only and convert_to_pcb is False:
                continue

            unique_id = str(merged_attrs.get("Unique ID") or cid)
            designator, des_status = _extract_attr_multi(merged_attrs, ("Designator",))
            label = designator or f"<missing-designator:{unique_id}>"
            if des_status != "present":
                uncertainties.append(
                    UncertaintyRecord(
                        kind="missing_designator",
                        subject=f"{page_label}:{unique_id}",
                        detail=f"元件 Designator 字段状态为 {des_status}。",
                    )
                )

            raw_name, _ = _extract_attr_multi(merged_attrs, ("Name",))
            name = _resolve_template_value(raw_name, merged_attrs)
            device_name, _ = _extract_attr_multi(merged_attrs, ("DeviceName", "DesignItemID"))
            if device_name is None and dev_doc is not None:
                dmeta = dev_doc.by_type("META")
                if dmeta and dmeta[0].payload and dmeta[0].payload.get("title"):
                    device_name = str(dmeta[0].payload["title"]).strip() or None
            mpn, _ = _extract_attr_multi(
                merged_attrs, ("BOM_Manufacturer Part", "Manufacturer Part")
            )
            lcsc_part, lcsc_status = _extract_attr_multi(
                merged_attrs, ("BOM_Supplier Part", "Supplier Part")
            )
            footprint, _ = _extract_attr_multi(
                merged_attrs, ("FootprintName", "Supplier Footprint", "Origin Footprint")
            )
            description, _ = _extract_attr_multi(merged_attrs, ("Description",))
            add_into_bom = _parse_bool_flag(merged_attrs.get("Add into BOM"))

            if add_into_bom is False:
                uncertainties.append(
                    UncertaintyRecord(
                        kind="not_in_bom",
                        subject=label,
                        detail="Add into BOM=no（可能为选焊、测试点或仅焊盘占位，需按装配清单确认是否贴装）。",
                    )
                )
            if lcsc_status != "present":
                uncertainties.append(
                    UncertaintyRecord(
                        kind="missing_lcsc_part",
                        subject=label,
                        detail=f"立创 C 编号状态为 {lcsc_status}。",
                    )
                )

            comp_idx = len(pending_comps)
            if sym_doc is None:
                uncertainties.append(
                    UncertaintyRecord(
                        kind="missing_embedded_symbol",
                        subject=f"{page_label}:{label}",
                        detail=f"找不到内嵌 SYMBOL 定义 (uuid={sym_uid or '<empty>'})，无法展开引脚。",
                    )
                )
                pending_comps.append(
                    _PendingComponent(
                        unique_id=unique_id,
                        designator=designator,
                        designator_status=des_status,
                        name=name,
                        device_name=device_name,
                        mpn=mpn,
                        lcsc_part=lcsc_part,
                        lcsc_status=lcsc_status,
                        footprint=footprint,
                        description=description,
                        add_into_bom=add_into_bom,
                        convert_to_pcb=convert_to_pcb,
                        page=page_label,
                        pin_map_status="missing",
                    )
                )
                continue

            pending_comps.append(
                _PendingComponent(
                    unique_id=unique_id,
                    designator=designator,
                    designator_status=des_status,
                    name=name,
                    device_name=device_name,
                    mpn=mpn,
                    lcsc_part=lcsc_part,
                    lcsc_status=lcsc_status,
                    footprint=footprint,
                    description=description,
                    add_into_bom=add_into_bom,
                    convert_to_pcb=convert_to_pcb,
                    page=page_label,
                    pin_map_status="present",
                )
            )

            sym_pin_attrs: dict[str, dict[str, Any]] = {}
            for sa in sym_doc.by_type("ATTR"):
                spay = sa.payload or {}
                sparent = spay.get("parentId")
                skey = spay.get("key")
                if sparent is not None and skey is not None:
                    sym_pin_attrs.setdefault(str(sparent), {})[str(skey)] = spay.get("value")

            cx = float(comp.get("x", 0))
            cy = float(comp.get("y", 0))
            rot = float(comp.get("rotation", 0))
            mir = bool(comp.get("isMirror", False))
            comp_part_id = str(comp.get("partId") or "")

            for pin_rec in sym_doc.by_type("PIN"):
                pval = pin_rec.payload or {}
                pin_part_id = str(pval.get("partId") or "")
                if comp_part_id and pin_part_id and pin_part_id != comp_part_id:
                    continue
                pa = sym_pin_attrs.get(pin_rec.record_id, {})
                pnum_raw = pa.get("Pin Number")
                pin_number = str(pnum_raw).strip() if pnum_raw is not None else pin_rec.record_id
                pname_val, pname_status = _extract_attr_multi(pa, ("Pin Name",))
                pin_name = pname_val or ""
                wx, wy = _transform_point(pval.get("x", 0), pval.get("y", 0), cx, cy, rot, mir)
                pending_pins.append(
                    _PendingPin(
                        comp_idx=comp_idx,
                        pin_number=pin_number,
                        pin_name=pin_name,
                        pin_name_status=pname_status,
                        wx=wx,
                        wy=wy,
                    )
                )

        # 3. 统一页内几何连通并查集（线段 + 电源标志 + 全部引脚：连通分组与命名解耦！）
        seg_count = len(segments)
        pwr_count = len(power_points)
        pin_count = len(pending_pins)
        total_nodes = seg_count + pwr_count + pin_count
        uf = list(range(total_nodes))

        def _uf_find(idx: int, parent: list[int] = uf) -> int:
            while parent[idx] != idx:
                parent[idx] = parent[parent[idx]]
                idx = parent[idx]
            return idx

        def _uf_union(a: int, b: int, parent: list[int] = uf) -> None:
            ra, rb = _uf_find(a, parent), _uf_find(b, parent)
            if ra != rb:
                parent[rb] = ra

        # 线段 <-> 线段
        for i in range(seg_count):
            si = segments[i][:4]
            for j in range(i + 1, seg_count):
                if _segments_touch(si, segments[j][:4]):
                    _uf_union(i, j)

        # 电源标志 <-> 线段 / 电源标志
        for pi, (px, py, _) in enumerate(power_points):
            pnode = seg_count + pi
            for si_idx, seg in enumerate(segments):
                if _point_on_segment(px, py, seg[0], seg[1], seg[2], seg[3]):
                    _uf_union(pnode, si_idx)
            for pj in range(pi + 1, pwr_count):
                qx, qy, _ = power_points[pj]
                if math.hypot(px - qx, py - qy) <= _EPS:
                    _uf_union(pnode, seg_count + pj)

        # 元件引脚 <-> 线段 / 电源标志 / 直接碰触的其他引脚
        pin_base = seg_count + pwr_count
        for k, pin in enumerate(pending_pins):
            knode = pin_base + k
            for si_idx, seg in enumerate(segments):
                if _point_on_segment(pin.wx, pin.wy, seg[0], seg[1], seg[2], seg[3]):
                    _uf_union(knode, si_idx)
            for pi, (px, py, _) in enumerate(power_points):
                if math.hypot(pin.wx - px, pin.wy - py) <= _EPS:
                    _uf_union(knode, seg_count + pi)
            for m in range(k + 1, pin_count):
                other = pending_pins[m]
                if math.hypot(pin.wx - other.wx, pin.wy - other.wy) <= _EPS:
                    _uf_union(knode, pin_base + m)

        # 4. 为每个连通等价类解析显式标签或合成页内无名连通组 ID
        group_labels: dict[int, set[str]] = {}
        group_pin_indices: dict[int, list[int]] = {}
        for i, seg in enumerate(segments):
            if seg[4]:
                group_labels.setdefault(_uf_find(i), set()).add(seg[4])
        for pi, (_, _, pnet) in enumerate(power_points):
            group_labels.setdefault(_uf_find(seg_count + pi), set()).add(pnet)
        for k in range(pin_count):
            group_pin_indices.setdefault(_uf_find(pin_base + k), []).append(k)

        page_des_counts = Counter(pc.designator for pc in pending_comps if pc.designator)
        page_uid_counts = Counter(pc.unique_id for pc in pending_comps)
        used_unnamed_ids: set[str] = set()

        def _pin_display_token(
            pin_k: int,
            *,
            _pins: list[_PendingPin] = pending_pins,
            _comps: list[_PendingComponent] = pending_comps,
            _des_counts: Counter[str] = page_des_counts,
            _uid_counts: Counter[str] = page_uid_counts,
        ) -> str:
            pp_item = _pins[pin_k]
            pc_item = _comps[pp_item.comp_idx]
            if pc_item.designator and _des_counts[pc_item.designator] == 1:
                return f"{pc_item.designator}.{pp_item.pin_number}"
            if _uid_counts[pc_item.unique_id] == 1:
                return f"{pc_item.designator or '<missing>'}@{pc_item.unique_id}.{pp_item.pin_number}"
            return (
                f"{pc_item.designator or '<missing>'}@{pc_item.unique_id}"
                f"#c{pp_item.comp_idx}.{pp_item.pin_number}"
            )

        pin_resolved: dict[int, tuple[str | None, PinConnectionStatus, str]] = {}
        for root, pin_idxs in sorted(group_pin_indices.items()):
            labels = sorted(group_labels.get(root, set()))
            if len(labels) == 1:
                net_name = labels[0]
                for k in pin_idxs:
                    pin_resolved[k] = (net_name, "connected", "explicit_label")
            elif len(labels) > 1:
                ep_names = sorted(_pin_display_token(k) for k in pin_idxs)
                uncertainties.append(
                    UncertaintyRecord(
                        kind="conflicting_net_labels_in_group",
                        subject=f"{page_label}:{','.join(ep_names)}",
                        detail=f"同一物理连通组同时存在多个冲突网络标签 {labels}，拒绝任意择一。",
                    )
                )
                for k in pin_idxs:
                    pin_resolved[k] = (None, "missing_field", "conflicting_labels")
            else:
                # 无显式网名：区分真正单针悬空 vs ≥2 针物理相连的无名局部连通组
                # 使用页内元件序号 + unique_id + 针序号参与摘要，确保同页重复位号的多条独立导线绝不合并
                if len(pin_idxs) >= 2:
                    ep_keys = sorted(_pin_display_token(k) for k in pin_idxs)
                    sig_tokens = sorted(
                        (
                            f"c{pending_pins[k].comp_idx}:"
                            f"{pending_comps[pending_pins[k].comp_idx].unique_id}:"
                            f"{pending_comps[pending_pins[k].comp_idx].designator or ''}."
                            f"{pending_pins[k].pin_number}#p{k}"
                        )
                        for k in pin_idxs
                    )
                    sig_material = f"{page_label}|{'|'.join(sig_tokens)}".encode()
                    base_synth = (
                        f"__unnamed__:{page_label}:{hashlib.sha256(sig_material).hexdigest()[:8]}"
                    )
                    synth_id = base_synth
                    collision_seq = 2
                    while synth_id in used_unnamed_ids:
                        synth_id = f"{base_synth}_{collision_seq}"
                        collision_seq += 1
                    used_unnamed_ids.add(synth_id)
                    uncertainties.append(
                        UncertaintyRecord(
                            kind="unnamed_local_net",
                            subject=synth_id,
                            detail=(
                                f"页内无名导线/直连连通组（端点: {', '.join(ep_keys)}），"
                                "使用页内稳定合成标识记录互连关系，不视作用户网名且不跨页合并。"
                            ),
                        )
                    )
                    for k in pin_idxs:
                        pin_resolved[k] = (synth_id, "connected", "unnamed_local_connectivity")
                elif incomplete_wiring:
                    # 本页有未能定位的线段，无法由缺少对端推断引脚真正悬空。
                    pin_resolved[pin_idxs[0]] = (None, "missing_field", "incomplete_wire_connectivity")
                else:
                    for k in pin_idxs:
                        pin_resolved[k] = (None, "unconnected", "none")

        # 5. 组装每个元件的 PinRecord 与网表索引
        pins_by_comp: dict[int, list[PinRecord]] = {i: [] for i in range(len(pending_comps))}
        for k, pp in enumerate(pending_pins):
            net_val, conn_status, net_src = pin_resolved[k]
            pc = pending_comps[pp.comp_idx]
            if conn_status == "connected" and net_val is not None:
                nets_map.setdefault(net_val, []).append(
                    {
                        "designator": pc.designator,
                        "unique_id": pc.unique_id,
                        "component_name": pc.name or pc.device_name,
                        "page": page_label,
                        "pin_number": pp.pin_number,
                        "pin_name": pp.pin_name,
                        "add_into_bom": pc.add_into_bom,
                        "net_source": net_src,
                    }
                )
            pins_by_comp[pp.comp_idx].append(
                PinRecord(
                    pin_number=pp.pin_number,
                    pin_name=pp.pin_name,
                    net=net_val,
                    connection_status=conn_status,
                    pin_name_status=pp.pin_name_status,
                    net_source=net_src,
                )
            )

        for idx, pc in enumerate(pending_comps):
            comp_pins = sorted(pins_by_comp[idx], key=lambda p: _pin_sort_key(p.pin_number))
            components_out.append(
                ComponentRecord(
                    unique_id=pc.unique_id,
                    designator=pc.designator,
                    designator_status=pc.designator_status,
                    name=pc.name,
                    device_name=pc.device_name,
                    mpn=pc.mpn,
                    lcsc_part=pc.lcsc_part,
                    lcsc_status=pc.lcsc_status,
                    footprint=pc.footprint,
                    description=pc.description,
                    add_into_bom=pc.add_into_bom,
                    convert_to_pcb=pc.convert_to_pcb,
                    page=pc.page,
                    pin_map_status=pc.pin_map_status,
                    pins=tuple(comp_pins),
                )
            )


def _finalize_native_netlist(
    *,
    source_path: str,
    source_sha256: str,
    entry_file_sha256: str,
    input_manifest: list[dict[str, str]],
    pcb_only: bool,
    format_name: str,
    project_id: str | None,
    page_summary: str | None,
    components: list[ComponentRecord],
    deleted_components: list[str],
    nets_map: dict[str, list[dict[str, Any]]],
    uncertainties: list[UncertaintyRecord],
) -> ExportedNetlist:
    components.sort(key=_designator_sort_key)

    netlist = ExportedNetlist(
        source_path=source_path,
        source_sha256=source_sha256,
        entry_file_sha256=entry_file_sha256,
        input_manifest=input_manifest,
        pcb_only_filter=pcb_only,
        format_name=format_name,
        format_version="v3",
        project_id=project_id,
        page=page_summary,
        components=components,
        deleted_components=deleted_components,
        uncertainties=uncertainties,
    )

    des_counts = Counter(c.designator for c in components if c.designator is not None)
    for des, count in sorted(des_counts.items()):
        if count > 1:
            netlist.duplicate_designators.append(des)
            uids = sorted(c.unique_id for c in components if c.designator == des)
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="duplicate_designator",
                    subject=des,
                    detail=f"存在 {count} 个不同元件 ID ({', '.join(uids)}) 共用位号 '{des}'。",
                )
            )

    for net_name in sorted(nets_map):
        endpoints = sorted(
            nets_map[net_name],
            key=lambda e: (
                "" if e["designator"] is None else e["designator"],
                _pin_sort_key(e["pin_number"]),
                e["unique_id"],
            ),
        )
        netlist.nets[net_name] = endpoints
        if len(endpoints) == 1:
            ep = endpoints[0]
            subj = f"{ep['designator'] or ep['unique_id']}.{ep['pin_number']}"
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="single_endpoint_net",
                    subject=f"{net_name} ({subj})",
                    detail="命名网络仅连接到 1 个引脚，可能为悬空标签、跨页未合并或孤立测点。",
                )
            )

    return netlist


def read_native_esch2_text(
    text: str,
    *,
    source_name: str = "<memory>.esch2",
    page_label: str = "P1",
    pcb_only: bool = False,
) -> ExportedNetlist:
    """从内存文本只读解析单个原生 .esch2 原理图页."""
    try:
        subdocs = parse_v3_subdocuments_text(text, source_name=source_name)
    except V3FormatError as exc:
        raise NetlistFormatError(str(exc), error_type="parse_failure") from exc

    components: list[ComponentRecord] = []
    deleted: list[str] = []
    nets_map: dict[str, list[dict[str, Any]]] = {}
    uncertainties: list[UncertaintyRecord] = []
    _parse_single_page_subdocs(
        subdocs,
        page_label=page_label,
        pcb_only=pcb_only,
        components_out=components,
        deleted_out=deleted,
        nets_map=nets_map,
        uncertainties=uncertainties,
    )
    sha = hashlib.sha256(text.encode("utf-8")).hexdigest()
    return _finalize_native_netlist(
        source_path=source_name,
        source_sha256=sha,
        entry_file_sha256=sha,
        input_manifest=[{"relative_path": f"{page_label}.esch2", "role": "schematic_page", "sha256": sha}],
        pcb_only=pcb_only,
        format_name="easyeda_pro_native_esch2",
        project_id=None,
        page_summary=page_label,
        components=components,
        deleted_components=deleted,
        nets_map=nets_map,
        uncertainties=uncertainties,
    )


def read_native_esch2_file(path: Path, *, pcb_only: bool = False) -> ExportedNetlist:
    """从磁盘只读解析单个原生 .esch2 原理图页."""
    if not path.is_file():
        raise NetlistFormatError(f"原理图页文件不存在: {path}", error_type="file_not_found")
    raw_bytes = path.read_bytes()
    try:
        subdocs = parse_v3_subdocuments_file(path)
    except V3FormatError as exc:
        raise NetlistFormatError(str(exc), error_type="parse_failure") from exc

    page_label = f"{path.parent.name}/{path.stem}"
    components: list[ComponentRecord] = []
    deleted: list[str] = []
    nets_map: dict[str, list[dict[str, Any]]] = {}
    uncertainties: list[UncertaintyRecord] = []
    _parse_single_page_subdocs(
        subdocs,
        page_label=page_label,
        pcb_only=pcb_only,
        components_out=components,
        deleted_out=deleted,
        nets_map=nets_map,
        uncertainties=uncertainties,
    )
    sha = hashlib.sha256(raw_bytes).hexdigest()
    return _finalize_native_netlist(
        source_path=path.as_posix(),
        source_sha256=sha,
        entry_file_sha256=sha,
        input_manifest=[{"relative_path": path.name, "role": "schematic_page", "sha256": sha}],
        pcb_only=pcb_only,
        format_name="easyeda_pro_native_esch2",
        project_id=None,
        page_summary=page_label,
        components=components,
        deleted_components=deleted,
        nets_map=nets_map,
        uncertainties=uncertainties,
    )


def read_native_eprj3_project(path: Path, *, pcb_only: bool = False) -> ExportedNetlist:
    """从 .eprj3 工程文件只读发现并合并所有原理图页，输出涵盖入口与全部页面的可复现复合摘要."""
    if not path.is_file():
        raise NetlistFormatError(f"工程文件不存在: {path}", error_type="file_not_found")
    entry_bytes = path.read_bytes()
    entry_sha = hashlib.sha256(entry_bytes).hexdigest()
    try:
        proj_meta = json.loads(entry_bytes.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NetlistFormatError(f"{path}: .eprj3 JSON 解析失败: {exc}") from exc
    if not isinstance(proj_meta, dict):
        raise NetlistFormatError(f"{path}: .eprj3 顶层必须为 JSON 对象")

    proj_dir = path.parent
    sch_dir = proj_dir / "sch"
    esch_files = sorted(sch_dir.rglob("*.esch2")) if sch_dir.is_dir() else []
    if not esch_files:
        raise NetlistFormatError(
            f"{path}: 工程目录下未找到任何 sch/*/*.esch2 原理图页",
            error_type="missing_schematic_pages",
        )

    input_manifest: list[dict[str, str]] = [
        {"relative_path": path.name, "role": "project_entry", "sha256": entry_sha}
    ]
    components: list[ComponentRecord] = []
    deleted: list[str] = []
    nets_map: dict[str, list[dict[str, Any]]] = {}
    uncertainties: list[UncertaintyRecord] = []
    page_labels: list[str] = []

    for esch in esch_files:
        rel_posix = esch.relative_to(proj_dir).as_posix()
        esch_sha = hashlib.sha256(esch.read_bytes()).hexdigest()
        input_manifest.append(
            {"relative_path": rel_posix, "role": "schematic_page", "sha256": esch_sha}
        )
        rel_page = esch.relative_to(sch_dir).with_suffix("").as_posix()
        page_labels.append(rel_page)
        try:
            subdocs = parse_v3_subdocuments_file(esch)
        except V3FormatError as exc:
            raise NetlistFormatError(str(exc), error_type="parse_failure") from exc
        _parse_single_page_subdocs(
            subdocs,
            page_label=rel_page,
            pcb_only=pcb_only,
            components_out=components,
            deleted_out=deleted,
            nets_map=nets_map,
            uncertainties=uncertainties,
        )

    input_manifest.sort(key=lambda item: (item["relative_path"], item["role"]))
    composite_sha = _composite_manifest_sha256(input_manifest)
    project_id = str(proj_meta.get("name") or path.stem)
    return _finalize_native_netlist(
        source_path=path.as_posix(),
        source_sha256=composite_sha,
        entry_file_sha256=entry_sha,
        input_manifest=input_manifest,
        pcb_only=pcb_only,
        format_name="easyeda_pro_native_eprj3",
        project_id=project_id,
        page_summary=", ".join(page_labels),
        components=components,
        deleted_components=deleted,
        nets_map=nets_map,
        uncertainties=uncertainties,
    )


def _group_components_strict(
    netlist: ExportedNetlist, side: str
) -> tuple[dict[str, list[ComponentRecord]], list[dict[str, Any]]]:
    by_des: dict[str, list[ComponentRecord]] = {}
    missing_des: list[dict[str, Any]] = []
    for comp in netlist.components:
        if comp.designator is None:
            missing_des.append(
                {
                    "kind": "missing_designator",
                    "side": side,
                    "unique_id": comp.unique_id,
                    "page": comp.page,
                    "pin_count": len(comp.pins),
                }
            )
        else:
            by_des.setdefault(comp.designator, []).append(comp)
    return by_des, missing_des


def _index_pins_strict(
    comp: ComponentRecord, side: str
) -> tuple[dict[str, PinRecord], list[dict[str, Any]]]:
    by_num: dict[str, list[PinRecord]] = {}
    for p in comp.pins:
        by_num.setdefault(p.pin_number, []).append(p)
    unique_map: dict[str, PinRecord] = {}
    uncomp: list[dict[str, Any]] = []
    for pnum, plist in sorted(by_num.items(), key=lambda kv: _pin_sort_key(kv[0])):
        if len(plist) > 1:
            uncomp.append(
                {
                    "kind": "duplicate_pin_number",
                    "side": side,
                    "designator": comp.designator,
                    "unique_id": comp.unique_id,
                    "page": comp.page,
                    "pin_number": pnum,
                    "count": len(plist),
                }
            )
        else:
            unique_map[pnum] = plist[0]
    return unique_map, uncomp


def compare_netlists(
    native: ExportedNetlist,
    reference: ExportedNetlist,
) -> dict[str, Any]:
    """严格逐项核对两侧网表（P0-2）：禁止静默字典覆盖，明确区分 mismatch (FAIL) 与 uncomparable (BLOCKED)."""
    native_by_des, native_missing_des = _group_components_strict(native, "native")
    ref_by_des, ref_missing_des = _group_components_strict(reference, "reference")
    native_global_uid_counts = Counter(c.unique_id for c in native.components)
    ref_global_uid_counts = Counter(c.unique_id for c in reference.components)
    native_idx_by_obj = {id(c): idx for idx, c in enumerate(native.components)}
    ref_idx_by_obj = {id(c): idx for idx, c in enumerate(reference.components)}

    uncomparable_items: list[dict[str, Any]] = [*native_missing_des, *ref_missing_des]
    missing_components: list[str] = []
    extra_components: list[str] = []
    pin_mismatches: list[dict[str, Any]] = []
    component_attr_mismatches: list[dict[str, Any]] = []

    matched_pairs: list[tuple[ComponentRecord, ComponentRecord, str]] = []
    all_designators = sorted(set(native_by_des) | set(ref_by_des))

    for des in all_designators:
        n_list = native_by_des.get(des, [])
        r_list = ref_by_des.get(des, [])

        if not n_list:
            if len(r_list) > 1:
                uncomparable_items.append(
                    {
                        "kind": "ambiguous_duplicate_designator",
                        "designator": des,
                        "native_candidates": [],
                        "reference_candidates": [
                            {"unique_id": c.unique_id, "page": c.page} for c in r_list
                        ],
                    }
                )
            missing_components.append(des)
            continue

        if not r_list:
            if len(n_list) > 1:
                uncomparable_items.append(
                    {
                        "kind": "ambiguous_duplicate_designator",
                        "designator": des,
                        "native_candidates": [
                            {"unique_id": c.unique_id, "page": c.page} for c in n_list
                        ],
                        "reference_candidates": [],
                    }
                )
            extra_components.append(des)
            continue

        if len(n_list) == 1 and len(r_list) == 1:
            matched_pairs.append((n_list[0], r_list[0], "unique_designator"))
            continue

        # 存在重复位号：仅当双方 unique_id 非空、在全表范围内全局唯一且完全一一对应时才允许消歧匹配，否则记作不可比较
        n_uids = [c.unique_id for c in n_list]
        r_uids = [c.unique_id for c in r_list]
        if (
            len(n_list) == len(r_list)
            and all(u.strip() for u in n_uids)
            and len(set(n_uids)) == len(n_uids)
            and set(n_uids) == set(r_uids)
            and all(native_global_uid_counts[u] == 1 for u in n_uids)
            and all(ref_global_uid_counts[u] == 1 for u in r_uids)
        ):
            r_by_uid = {c.unique_id: c for c in r_list}
            for nc in sorted(n_list, key=lambda c: c.unique_id):
                matched_pairs.append((nc, r_by_uid[nc.unique_id], "unique_id_disambiguation"))
        else:
            uncomparable_items.append(
                {
                    "kind": "ambiguous_duplicate_designator",
                    "designator": des,
                    "native_candidates": [
                        {"unique_id": c.unique_id, "page": c.page, "pin_count": len(c.pins)}
                        for c in sorted(n_list, key=lambda x: (x.unique_id, x.page or ""))
                    ],
                    "reference_candidates": [
                        {"unique_id": c.unique_id, "page": c.page, "pin_count": len(c.pins)}
                        for c in sorted(r_list, key=lambda x: (x.unique_id, x.page or ""))
                    ],
                }
            )

    matched_pins = 0
    compared_component_count = 0

    # 使用两侧元件实例自身序号（而非可能跨页复用的 unique_id 字符串）绑定配对身份（pair:<idx>），
    # 既保证仅改页面文件名时不产生假差异，又彻底杜绝跨页复用局部 ID / 显式 ID 或同页重复位号掩盖换线。
    native_canon_by_idx: dict[int, str] = {}
    ref_canon_by_idx: dict[int, str] = {}
    for pair_idx, (nc, rc, _basis) in enumerate(matched_pairs):
        pid = f"pair:{pair_idx}"
        native_canon_by_idx[native_idx_by_obj[id(nc)]] = pid
        ref_canon_by_idx[ref_idx_by_obj[id(rc)]] = pid

    def _build_unnamed_endpoint_sets(
        nl: ExportedNetlist,
        canon_by_idx: dict[int, str],
        side_tag: str,
    ) -> dict[str, frozenset[tuple[str, str]]]:
        groups: dict[str, set[tuple[str, str]]] = {}
        for comp_idx, comp in enumerate(nl.components):
            comp_identity = canon_by_idx.get(comp_idx, f"{side_tag}_unmatched:{comp_idx}")
            for pin in comp.pins:
                if pin.net and pin.net_source == "unnamed_local_connectivity":
                    groups.setdefault(pin.net, set()).add((comp_identity, pin.pin_number))
        return {k: frozenset(v) for k, v in groups.items()}

    native_unnamed_sets = _build_unnamed_endpoint_sets(native, native_canon_by_idx, "native")
    ref_unnamed_sets = _build_unnamed_endpoint_sets(reference, ref_canon_by_idx, "reference")

    for nc, rc, match_basis in matched_pairs:
        des = nc.designator or nc.unique_id
        if nc.pin_map_status != "present" or rc.pin_map_status != "present":
            uncomparable_items.append(
                {
                    "kind": "missing_pin_map",
                    "designator": des,
                    "match_basis": match_basis,
                    "native_pin_map_status": nc.pin_map_status,
                    "reference_pin_map_status": rc.pin_map_status,
                    "native_page": nc.page,
                    "reference_page": rc.page,
                }
            )
            continue

        if len(nc.pins) == 0 and len(rc.pins) == 0:
            uncomparable_items.append(
                {
                    "kind": "empty_pin_map",
                    "designator": des,
                    "match_basis": match_basis,
                    "native_pin_count": 0,
                    "reference_pin_count": 0,
                    "native_page": nc.page,
                    "reference_page": rc.page,
                }
            )
            continue

        compared_component_count += 1
        for attr_name in ("mpn", "lcsc_part"):
            nv = getattr(nc, attr_name)
            rv = getattr(rc, attr_name)
            if nv != rv:
                component_attr_mismatches.append(
                    {
                        "designator": des,
                        "page": nc.page,
                        "attribute": attr_name,
                        "native": nv,
                        "reference": rv,
                    }
                )

        npins, n_pin_uncomp = _index_pins_strict(nc, "native")
        rpins, r_pin_uncomp = _index_pins_strict(rc, "reference")
        uncomparable_items.extend(n_pin_uncomp)
        uncomparable_items.extend(r_pin_uncomp)

        dup_nums = {
            item["pin_number"]
            for item in (*n_pin_uncomp, *r_pin_uncomp)
            if item["kind"] == "duplicate_pin_number"
        }

        for pnum in sorted(set(rpins) - set(npins) - dup_nums, key=_pin_sort_key):
            pin_mismatches.append(
                {
                    "designator": des,
                    "page": nc.page,
                    "pin_number": pnum,
                    "kind": "missing_pin_in_native",
                    "reference": rpins[pnum].to_dict(),
                }
            )
        for pnum in sorted(set(npins) - set(rpins) - dup_nums, key=_pin_sort_key):
            pin_mismatches.append(
                {
                    "designator": des,
                    "page": nc.page,
                    "pin_number": pnum,
                    "kind": "extra_pin_in_native",
                    "native": npins[pnum].to_dict(),
                }
            )
        for pnum in sorted((set(npins) & set(rpins)) - dup_nums, key=_pin_sort_key):
            np = npins[pnum]
            rp = rpins[pnum]
            if np.connection_status == "missing_field" or rp.connection_status == "missing_field":
                uncomparable_items.append(
                    {
                        "kind": (
                            "incomplete_wire_connectivity"
                            if "incomplete_wire_connectivity" in (np.net_source, rp.net_source)
                            else "missing_pin_net_field"
                        ),
                        "designator": des,
                        "page": nc.page,
                        "pin_number": pnum,
                        "native_status": np.connection_status,
                        "reference_status": rp.connection_status,
                    }
                )
                continue
            diffs: dict[str, dict[str, Any]] = {}
            if np.pin_name != rp.pin_name:
                diffs["pin_name"] = {"native": np.pin_name, "reference": rp.pin_name}
            if (
                np.net_source == "unnamed_local_connectivity"
                and rp.net_source == "unnamed_local_connectivity"
            ):
                n_eps = native_unnamed_sets.get(np.net or "")
                r_eps = ref_unnamed_sets.get(rp.net or "")
                if n_eps != r_eps:
                    diffs["net"] = {
                        "native": np.net,
                        "reference": rp.net,
                        "native_endpoints": [list(x) for x in sorted(n_eps)] if n_eps else [],
                        "reference_endpoints": [list(x) for x in sorted(r_eps)] if r_eps else [],
                    }
            elif np.net != rp.net:
                diffs["net"] = {"native": np.net, "reference": rp.net}
            if np.connection_status != rp.connection_status:
                diffs["connection_status"] = {
                    "native": np.connection_status,
                    "reference": rp.connection_status,
                }
            if diffs:
                pin_mismatches.append(
                    {
                        "designator": des,
                        "page": nc.page,
                        "pin_number": pnum,
                        "kind": "pin_value_mismatch",
                        "diffs": diffs,
                    }
                )
            else:
                matched_pins += 1

    coverage_gaps = [
        {"side": side, **gap.to_dict()}
        for side, netlist in (("native", native), ("reference", reference))
        for gap in netlist.coverage_gaps
    ]

    has_confirmed_diffs = bool(
        missing_components or extra_components or pin_mismatches or component_attr_mismatches
    )
    has_uncomparable = bool(uncomparable_items)
    both_empty = (
        len(native.components) == 0
        and len(reference.components) == 0
        and not has_confirmed_diffs
        and not has_uncomparable
    )
    parsed_pins_exact_match = (
        not has_confirmed_diffs
        and not has_uncomparable
        and not both_empty
        and compared_component_count == len(native.components) == len(reference.components)
        and matched_pins == native.total_pins == reference.total_pins
        and matched_pins > 0
    )

    if has_confirmed_diffs:
        comparable_status = "mismatch"
    elif has_uncomparable:
        comparable_status = "uncomparable"
    elif both_empty:
        comparable_status = "empty_inputs"
    elif coverage_gaps:
        comparable_status = "partial_coverage_match"
    elif parsed_pins_exact_match:
        comparable_status = "exact_match"
    else:
        comparable_status = "uncomparable"

    full_coverage = comparable_status == "exact_match" and parsed_pins_exact_match and not coverage_gaps
    zero_diff = full_coverage

    return {
        "zero_diff": zero_diff,
        "comparable_status": comparable_status,
        "full_coverage": full_coverage,
        "parsed_pins_exact_match": parsed_pins_exact_match,
        "coverage_gap_count": len(coverage_gaps),
        "coverage_gaps": coverage_gaps,
        "native_input": {
            "source_path": native.source_path,
            "source_sha256": native.source_sha256,
            "format": native.format_name,
            "pcb_only_filter": native.pcb_only_filter,
            "input_manifest": list(native.input_manifest),
        },
        "reference_input": {
            "source_path": reference.source_path,
            "source_sha256": reference.source_sha256,
            "format": reference.format_name,
            "pcb_only_filter": reference.pcb_only_filter,
            "input_manifest": list(reference.input_manifest),
        },
        "native_summary": native.summary_dict(),
        "reference_summary": reference.summary_dict(),
        "compared_component_count": compared_component_count,
        "matched_pin_count": matched_pins,
        "uncomparable_count": len(uncomparable_items),
        "uncomparable_items": uncomparable_items,
        "missing_components_in_native": missing_components,
        "extra_components_in_native": extra_components,
        "pin_diff_count": len(pin_mismatches),
        "component_attr_diff_count": len(component_attr_mismatches),
        "pin_mismatches": pin_mismatches,
        "component_attr_mismatches": component_attr_mismatches,
    }
