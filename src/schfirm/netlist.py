"""嘉立创EDA 专业版导出网表 JSON 只读解析与端点追踪器.

设计原则：
1. 严禁硬编码板型、位号或网名；所有结论仅从输入网表结构推导。
2. 明确区分：已连接 (connected)、显式未连接 (unconnected)、字段缺失 (missing_field)、
   缺失针表 (missing_pin_map)、重复位号歧义 (ambiguous_designator)、已删除元件 (deleted)
   与解析/类型错误 (NetlistFormatError)，绝不以空字符串一概替代或静默任取首项。
3. 支持按位号、端点 (如 J6.3) 或网络名追踪两端及共享节点。
"""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

PinConnectionStatus = Literal["connected", "unconnected", "missing_field"]
FieldPresenceStatus = Literal["present", "empty", "missing"]


class NetlistFormatError(ValueError):
    """网表 JSON 格式损坏、缺少必要结构或字段类型非法时抛出."""

    def __init__(
        self,
        message: str,
        *,
        error_type: str = "parse_failure",
        subject: str | None = None,
    ) -> None:
        super().__init__(message)
        self.error_type = error_type
        self.subject = subject


@dataclass(frozen=True)
class PinRecord:
    pin_number: str
    pin_name: str
    net: str | None
    connection_status: PinConnectionStatus
    pin_name_status: FieldPresenceStatus
    net_source: str = "explicit_label"

    def to_dict(self) -> dict[str, Any]:
        return {
            "pin_number": self.pin_number,
            "pin_name": self.pin_name,
            "net": self.net,
            "connection_status": self.connection_status,
            "pin_name_status": self.pin_name_status,
            "net_source": self.net_source,
        }


@dataclass(frozen=True)
class ComponentRecord:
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
    pin_map_status: FieldPresenceStatus
    pins: tuple[PinRecord, ...]
    page: str | None = None
    convert_to_pcb: bool | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "unique_id": self.unique_id,
            "designator": self.designator,
            "designator_status": self.designator_status,
            "name": self.name,
            "device_name": self.device_name,
            "mpn": self.mpn,
            "lcsc_part": self.lcsc_part,
            "lcsc_status": self.lcsc_status,
            "footprint": self.footprint,
            "description": self.description,
            "add_into_bom": self.add_into_bom,
            "convert_to_pcb": self.convert_to_pcb,
            "page": self.page,
            "pin_map_status": self.pin_map_status,
            "pin_count": len(self.pins),
            "pins": [p.to_dict() for p in self.pins],
        }


@dataclass(frozen=True)
class UncertaintyRecord:
    kind: str
    subject: str
    detail: str

    def to_dict(self) -> dict[str, str]:
        return {
            "kind": self.kind,
            "subject": self.subject,
            "detail": self.detail,
        }


@dataclass
class ExportedNetlist:
    source_path: str
    source_sha256: str
    format_name: str
    format_version: str | None
    project_id: str | None
    page: str | None
    components: list[ComponentRecord] = field(default_factory=list)
    deleted_components: list[str] = field(default_factory=list)
    duplicate_designators: list[str] = field(default_factory=list)
    nets: dict[str, list[dict[str, Any]]] = field(default_factory=dict)
    uncertainties: list[UncertaintyRecord] = field(default_factory=list)
    entry_file_sha256: str | None = None
    input_manifest: list[dict[str, str]] = field(default_factory=list)
    pcb_only_filter: bool = False

    @property
    def total_pins(self) -> int:
        return sum(len(c.pins) for c in self.components)

    @property
    def connected_pins(self) -> int:
        return sum(
            1 for c in self.components for p in c.pins if p.connection_status == "connected"
        )

    @property
    def unconnected_pins(self) -> int:
        return sum(
            1 for c in self.components for p in c.pins if p.connection_status == "unconnected"
        )

    @property
    def missing_net_pins(self) -> int:
        return sum(
            1 for c in self.components for p in c.pins if p.connection_status == "missing_field"
        )

    @property
    def missing_pin_map_components(self) -> int:
        return sum(1 for c in self.components if c.pin_map_status != "present")

    @property
    def coverage_gaps(self) -> list[UncertaintyRecord]:
        """所有可能漏掉电气连接的解析缺口，供查询、摘要和整表比较共用。"""
        return [
            u for u in self.uncertainties
            if u.kind.endswith("_coverage_gap")
            or u.kind in {"invalid_wire_geometry", "orphan_wire_segment", "missing_sch_page"}
        ]

    @property
    def has_structural_gaps(self) -> bool:
        return (
            self.missing_net_pins > 0
            or self.missing_pin_map_components > 0
            or bool(self.deleted_components)
            or bool(self.duplicate_designators)
            or any(c.designator_status != "present" for c in self.components)
            or bool(self.coverage_gaps)
            or any(u.kind == "duplicate_pin_number" for u in self.uncertainties)
        )

    def summary_dict(self) -> dict[str, Any]:
        return {
            "component_count": len(self.components),
            "deleted_component_count": len(self.deleted_components),
            "duplicate_designator_count": len(self.duplicate_designators),
            "missing_pin_map_component_count": self.missing_pin_map_components,
            "pin_count": self.total_pins,
            "connected_pin_count": self.connected_pins,
            "unconnected_pin_count": self.unconnected_pins,
            "missing_net_field_pin_count": self.missing_net_pins,
            "named_net_count": len(self.nets),
            "uncertainty_count": len(self.uncertainties),
        }

    def to_dict(self, *, summary_only: bool = False) -> dict[str, Any]:
        payload: dict[str, Any] = {
            "source_path": self.source_path,
            "source_sha256": self.source_sha256,
            "entry_file_sha256": self.entry_file_sha256 or self.source_sha256,
            "input_manifest": list(self.input_manifest),
            "pcb_only_filter": self.pcb_only_filter,
            "format": self.format_name,
            "format_version": self.format_version,
            "project_id": self.project_id,
            "page": self.page,
            "summary": self.summary_dict(),
            "deleted_components": list(self.deleted_components),
            "duplicate_designators": list(self.duplicate_designators),
            "uncertainties": [u.to_dict() for u in self.uncertainties],
            "coverage_gaps": [u.to_dict() for u in self.coverage_gaps],
        }
        if not summary_only:
            payload["components"] = [c.to_dict() for c in self.components]
            payload["nets"] = self.nets
        return payload


def _extract_field(
    mapping: dict[str, Any], key: str
) -> tuple[str | None, FieldPresenceStatus]:
    if key not in mapping or mapping[key] is None:
        return None, "missing"
    raw = str(mapping[key]).strip()
    if raw == "":
        return None, "empty"
    return raw, "present"


def _parse_bool_flag(raw: Any) -> bool | None:
    if raw is None:
        return None
    if isinstance(raw, bool):
        return raw
    text = str(raw).strip().lower()
    if text in ("yes", "true", "1"):
        return True
    if text in ("no", "false", "0"):
        return False
    return None


def _pin_sort_key(pin_number: str) -> tuple[int, int, str]:
    if pin_number.isdigit():
        return (0, int(pin_number), pin_number)
    return (1, 0, pin_number)


def _designator_sort_key(comp: ComponentRecord) -> tuple[int, str, str]:
    if comp.designator is None:
        return (1, "", comp.unique_id)
    return (0, comp.designator, comp.unique_id)


def parse_exported_netlist(
    raw_data: Any,
    *,
    source_path: str = "<memory>",
    source_sha256: str = "",
) -> ExportedNetlist:
    """解析 EasyEDA Pro 导出的网表 JSON 字典（v2.0.0 schema）."""
    if not isinstance(raw_data, dict):
        raise NetlistFormatError(f"{source_path}: 顶层结构必须是 JSON 对象")

    raw_components = raw_data.get("components")
    if not isinstance(raw_components, dict):
        raise NetlistFormatError(f"{source_path}: 缺少有效的 'components' 对象映射")

    version_val = raw_data.get("version")
    project_id_val = raw_data.get("projectId")
    page_val = raw_data.get("page") or raw_data.get("sheetName")

    netlist = ExportedNetlist(
        source_path=source_path,
        source_sha256=source_sha256,
        format_name="easyeda_pro_exported_json",
        format_version=str(version_val) if version_val is not None else None,
        project_id=str(project_id_val) if project_id_val is not None else None,
        page=str(page_val) if page_val is not None else None,
    )

    if netlist.page is None:
        netlist.uncertainties.append(
            UncertaintyRecord(
                kind="missing_page_metadata",
                subject=source_path,
                detail="导出网表 JSON 顶层未携带原理图页号/页名字段，跨页归属需结合原始工程核对。",
            )
        )

    nets_map: dict[str, list[dict[str, Any]]] = {}

    for uid, comp_obj in raw_components.items():
        uid_str = str(uid)
        if comp_obj is None:
            netlist.deleted_components.append(uid_str)
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="deleted_component",
                    subject=uid_str,
                    detail="元件记录为 null，视为已删除占位，不纳入有效器件列表。",
                )
            )
            continue

        if not isinstance(comp_obj, dict):
            raise NetlistFormatError(
                f"{source_path}: 元件 '{uid_str}' 必须是 JSON 对象或 null",
                error_type="invalid_field_type",
                subject=uid_str,
            )

        props = comp_obj.get("props")
        if props is None:
            props = {}
        elif not isinstance(props, dict):
            raise NetlistFormatError(
                f"{source_path}: 元件 '{uid_str}' 的 props 必须是对象",
                error_type="invalid_field_type",
                subject=uid_str,
            )

        if comp_obj.get("isDelete") is True or props.get("isDelete") is True:
            netlist.deleted_components.append(uid_str)
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="deleted_component",
                    subject=str(props.get("Designator") or uid_str),
                    detail="元件带有 isDelete=true 标记，已排除出有效器件列表。",
                )
            )
            continue

        designator, des_status = _extract_field(props, "Designator")
        label = designator or f"<missing-designator:{uid_str}>"
        if des_status != "present":
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="missing_designator",
                    subject=uid_str,
                    detail=f"元件 Designator 字段状态为 {des_status}。",
                )
            )

        name, _ = _extract_field(props, "Name")
        device_name, _ = _extract_field(props, "DeviceName")
        mpn, _ = _extract_field(props, "BOM_Manufacturer Part")
        lcsc_part, lcsc_status = _extract_field(props, "BOM_Supplier Part")
        footprint, _ = _extract_field(props, "FootprintName")
        if footprint is None:
            footprint, _ = _extract_field(props, "Origin Footprint")
        description, _ = _extract_field(props, "Description")
        add_into_bom = _parse_bool_flag(props.get("Add into BOM"))
        convert_to_pcb = _parse_bool_flag(props.get("Convert to PCB"))

        if add_into_bom is False:
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="not_in_bom",
                    subject=label,
                    detail="Add into BOM=no（可能为选焊、测试点或仅焊盘占位，需按装配清单确认是否贴装）。",
                )
            )

        if lcsc_status != "present":
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="missing_lcsc_part",
                    subject=label,
                    detail=f"立创 C 编号 (BOM_Supplier Part) 状态为 {lcsc_status}。",
                )
            )

        pin_map = comp_obj.get("pinInfoMap")
        pin_map_status: FieldPresenceStatus = "present"
        if pin_map is None:
            pin_map_status = "missing"
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="missing_pin_map",
                    subject=label,
                    detail="元件缺少 pinInfoMap 字段，无法确认引脚列表与连接。",
                )
            )
            pin_map = {}
        elif not isinstance(pin_map, dict):
            raise NetlistFormatError(
                f"{source_path}: 元件 '{label}' 的 pinInfoMap 必须是对象",
                error_type="invalid_field_type",
                subject=label,
            )

        pins: list[PinRecord] = []
        for pin_key, pin_obj in pin_map.items():
            if not isinstance(pin_obj, dict):
                raise NetlistFormatError(
                    f"{source_path}: 元件 '{label}' 引脚 '{pin_key}' 必须是 JSON 对象",
                    error_type="invalid_field_type",
                    subject=f"{label}.{pin_key}",
                )
            pin_num_raw = pin_obj.get("number")
            pin_number = str(pin_num_raw).strip() if pin_num_raw is not None else str(pin_key)
            endpoint_label = f"{label}.{pin_number}"
            pin_name_val, pin_name_status = _extract_field(pin_obj, "name")
            pin_name = pin_name_val or ""

            if "net" not in pin_obj or pin_obj["net"] is None:
                net_val: str | None = None
                conn_status: PinConnectionStatus = "missing_field"
                net_src = "missing"
                netlist.uncertainties.append(
                    UncertaintyRecord(
                        kind="missing_pin_net_field",
                        subject=endpoint_label,
                        detail="引脚缺少 'net' 字段（与显式空串未连接区分），连接状态未知。",
                    )
                )
            else:
                raw_net = pin_obj["net"]
                if not isinstance(raw_net, str):
                    raise NetlistFormatError(
                        f"{source_path}: 端点 '{endpoint_label}' 的 'net' 字段必须为字符串或 null，"
                        f"实际类型为 {type(raw_net).__name__}",
                        error_type="invalid_field_type",
                        subject=endpoint_label,
                    )
                net_raw = raw_net.strip()
                if net_raw == "":
                    net_val = None
                    conn_status = "unconnected"
                    net_src = "none"
                else:
                    net_val = net_raw
                    conn_status = "connected"
                    net_src = "explicit_label"
                    nets_map.setdefault(net_raw, []).append(
                        {
                            "designator": designator,
                            "unique_id": uid_str,
                            "component_name": name or device_name,
                            "pin_number": pin_number,
                            "pin_name": pin_name,
                            "add_into_bom": add_into_bom,
                            "net_source": net_src,
                        }
                    )

            pins.append(
                PinRecord(
                    pin_number=pin_number,
                    pin_name=pin_name,
                    net=net_val,
                    connection_status=conn_status,
                    pin_name_status=pin_name_status,
                    net_source="missing" if conn_status == "missing_field" else net_src,
                )
            )

        pin_num_counts = Counter(p.pin_number for p in pins)
        for pnum, cnt in sorted(pin_num_counts.items(), key=lambda kv: _pin_sort_key(kv[0])):
            if cnt > 1:
                netlist.uncertainties.append(
                    UncertaintyRecord(
                        kind="duplicate_pin_number",
                        subject=f"{label}.{pnum}",
                        detail=f"同一元件存在 {cnt} 条重复针号 '{pnum}' 记录，端点查询必须消歧或阻断。",
                    )
                )

        pins.sort(
            key=lambda p: (
                _pin_sort_key(p.pin_number),
                p.pin_name,
                p.net or "",
                p.connection_status,
            )
        )
        netlist.components.append(
            ComponentRecord(
                unique_id=uid_str,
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
                page=netlist.page,
                pin_map_status=pin_map_status,
                pins=tuple(pins),
            )
        )

    netlist.components.sort(key=_designator_sort_key)

    # 检测重复位号（不同元件 unique_id 共用同一位号）
    des_counts = Counter(c.designator for c in netlist.components if c.designator is not None)
    for des, count in sorted(des_counts.items()):
        if count > 1:
            netlist.duplicate_designators.append(des)
            uids = sorted(c.unique_id for c in netlist.components if c.designator == des)
            netlist.uncertainties.append(
                UncertaintyRecord(
                    kind="duplicate_designator",
                    subject=des,
                    detail=(
                        f"存在 {count} 个不同元件 ID ({', '.join(uids)}) 共用位号 '{des}'，"
                        "端点查询需按 unique_id 或封装/器件名消歧，不能静默任取首项。"
                    ),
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


def read_exported_netlist_file(path: Path) -> ExportedNetlist:
    """从磁盘只读解析导出的 EasyEDA Pro 网表 JSON 文件."""
    if not path.exists():
        raise NetlistFormatError(f"网表文件不存在: {path}", error_type="file_not_found")
    raw_bytes = path.read_bytes()
    sha = hashlib.sha256(raw_bytes).hexdigest()
    try:
        raw_data = json.loads(raw_bytes.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise NetlistFormatError(f"{path}: JSON 解析失败: {exc}") from exc
    nl = parse_exported_netlist(raw_data, source_path=path.as_posix(), source_sha256=sha)
    nl.entry_file_sha256 = sha
    nl.input_manifest = [{"relative_path": path.name, "role": "exported_netlist", "sha256": sha}]
    return nl


def _build_traced_component(netlist: ExportedNetlist, comp: ComponentRecord) -> dict[str, Any]:
    traced_pins: list[dict[str, Any]] = []
    for pin in comp.pins:
        peers: list[dict[str, Any]] = []
        if pin.net is not None:
            skipped_self = False
            for ep in netlist.nets.get(pin.net, []):
                same_page = (
                    ("page" not in ep) or (comp.page is None) or (ep.get("page") == comp.page)
                )
                is_self = (
                    not skipped_self
                    and same_page
                    and ep.get("designator") == comp.designator
                    and ep["unique_id"] == comp.unique_id
                    and ep["pin_number"] == pin.pin_number
                )
                if is_self:
                    skipped_self = True
                else:
                    peers.append(ep)
        traced_pins.append(
            {
                **pin.to_dict(),
                "peer_count": len(peers),
                "peers": peers,
            }
        )
    return {
        "unique_id": comp.unique_id,
        "designator": comp.designator,
        "name": comp.name,
        "device_name": comp.device_name,
        "mpn": comp.mpn,
        "lcsc_part": comp.lcsc_part,
        "lcsc_status": comp.lcsc_status,
        "footprint": comp.footprint,
        "add_into_bom": comp.add_into_bom,
        "pin_map_status": comp.pin_map_status,
        "pins": traced_pins,
    }


def trace_component(netlist: ExportedNetlist, designator: str) -> dict[str, Any]:
    """按位号追踪单个器件所有引脚及其对端连接；重复位号时显式标记歧义."""
    matches = sorted(
        (c for c in netlist.components if c.designator == designator),
        key=lambda c: c.unique_id,
    )
    if not matches:
        return {
            "found": False,
            "resolved": False,
            "ambiguous": False,
            "reason": "component_not_found",
            "query": designator,
            "matches": [],
        }

    traced_matches = [_build_traced_component(netlist, comp) for comp in matches]
    if len(traced_matches) > 1:
        return {
            "found": True,
            "resolved": False,
            "ambiguous": True,
            "reason": "ambiguous_designator",
            "query": designator,
            "matches": traced_matches,
        }

    single = traced_matches[0]
    if single["pin_map_status"] != "present":
        return {
            "found": True,
            "resolved": False,
            "ambiguous": False,
            "reason": "missing_pin_map",
            "query": designator,
            "matches": traced_matches,
        }

    if len(single["pins"]) == 0:
        return {
            "found": True,
            "resolved": False,
            "ambiguous": False,
            "reason": "empty_pin_map",
            "query": designator,
            "matches": traced_matches,
        }

    dup_pin_nums = sorted(
        (
            num
            for num, cnt in Counter(p["pin_number"] for p in single["pins"]).items()
            if cnt > 1
        ),
        key=_pin_sort_key,
    )
    if dup_pin_nums:
        return {
            "found": True,
            "resolved": False,
            "ambiguous": True,
            "reason": "duplicate_pin_number",
            "duplicate_pin_numbers": dup_pin_nums,
            "query": designator,
            "matches": traced_matches,
        }

    incomplete = any(p["net_source"] == "incomplete_wire_connectivity" for p in single["pins"])
    return {
        "found": True,
        "resolved": not incomplete,
        "ambiguous": False,
        "reason": "incomplete_wire_connectivity" if incomplete else "ok",
        "query": designator,
        "matches": traced_matches,
    }


def trace_endpoint(netlist: ExportedNetlist, endpoint: str) -> dict[str, Any]:
    """按 '位号.针号'（如 J6.3）追踪单个引脚与同网所有对端；歧义或缺失针表时拒绝返回唯一结论."""
    if "." not in endpoint:
        raise ValueError(f"端点格式应为 '<位号>.<针号>'，收到: {endpoint!r}")
    designator, pin_number = endpoint.split(".", 1)
    comp_trace = trace_component(netlist, designator)

    if not comp_trace["found"]:
        return {
            "found": False,
            "resolved": False,
            "ambiguous": False,
            "reason": "component_not_found",
            "query": endpoint,
            "pin": None,
            "candidates": [],
        }

    if comp_trace["reason"] == "ambiguous_designator":
        candidates: list[dict[str, Any]] = []
        for comp in comp_trace["matches"]:
            matched_pin = next(
                (p for p in comp["pins"] if p["pin_number"] == pin_number),
                None,
            )
            candidates.append(
                {
                    "unique_id": comp["unique_id"],
                    "designator": comp["designator"],
                    "name": comp["name"],
                    "footprint": comp["footprint"],
                    "pin_map_status": comp["pin_map_status"],
                    "pin": matched_pin,
                }
            )
        return {
            "found": True,
            "resolved": False,
            "ambiguous": True,
            "reason": "ambiguous_designator",
            "query": endpoint,
            "pin": None,
            "candidates": candidates,
        }

    comp = comp_trace["matches"][0]
    if comp["pin_map_status"] != "present":
        return {
            "found": False,
            "resolved": False,
            "ambiguous": False,
            "reason": "missing_pin_map",
            "query": endpoint,
            "component": {
                "unique_id": comp["unique_id"],
                "designator": comp["designator"],
                "name": comp["name"],
                "add_into_bom": comp["add_into_bom"],
                "pin_map_status": comp["pin_map_status"],
            },
            "pin": None,
            "candidates": [],
        }

    matched_pins = [pin for pin in comp["pins"] if pin["pin_number"] == pin_number]
    comp_meta = {
        "unique_id": comp["unique_id"],
        "designator": comp["designator"],
        "name": comp["name"],
        "add_into_bom": comp["add_into_bom"],
        "pin_map_status": comp["pin_map_status"],
    }
    if len(matched_pins) > 1:
        sorted_candidates = sorted(
            matched_pins,
            key=lambda p: (
                str(p.get("pin_name") or ""),
                str(p.get("net") or ""),
                str(p.get("connection_status") or ""),
            ),
        )
        return {
            "found": True,
            "resolved": False,
            "ambiguous": True,
            "reason": "ambiguous_pin",
            "query": endpoint,
            "component": comp_meta,
            "pin": None,
            "candidates": sorted_candidates,
        }

    if len(matched_pins) == 1:
        pin = matched_pins[0]
        is_missing_net = pin["connection_status"] == "missing_field"
        reason = "missing_pin_net_field" if is_missing_net else "ok"
        if pin["net_source"] == "incomplete_wire_connectivity":
            reason = "incomplete_wire_connectivity"
        return {
            "found": True,
            "resolved": not is_missing_net,
            "ambiguous": False,
            "reason": reason,
            "query": endpoint,
            "component": comp_meta,
            "pin": pin,
            "candidates": [],
        }

    return {
        "found": False,
        "resolved": False,
        "ambiguous": False,
        "reason": "pin_not_found",
        "query": endpoint,
        "component": comp_meta,
        "pin": None,
        "candidates": [],
    }


def trace_net(netlist: ExportedNetlist, net_name: str) -> dict[str, Any]:
    """按网络名返回连接的全部端点."""
    endpoints = netlist.nets.get(net_name)
    return {
        "found": endpoints is not None,
        "resolved": endpoints is not None,
        "reason": "ok" if endpoints is not None else "net_not_found",
        "query": net_name,
        "endpoint_count": len(endpoints) if endpoints is not None else 0,
        "endpoints": list(endpoints) if endpoints is not None else [],
    }
