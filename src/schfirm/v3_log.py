"""嘉立创EDA 专业版 V3 日志文档 (.eprj3 / .esch2 / .epcb2) 只读最终一致性归并解析器.

严格遵循嘉立创EDA 官方 `easyeda-format.md` 规范：
1. 每行格式：`<outer_json>||<inner_json_or_empty>|`
2. 相同 `(type, normalized_id)` 保留 `ticket` 更大的记录；
3. `ticket` 相同时，保留所在文档头 `client` 值字典序**更小**的记录；
4. 内层为空字符串 (`||""` 或空串) 表示原子删除；`type == "DELETE_DOC"` 或 `{"isDelete": true}` 表示整文档删除。
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


class V3FormatError(ValueError):
    """V3 日志格式解析异常."""


def normalize_record_id(raw_id: Any) -> str:
    """将普通字符串 ID 或键式数组 ID (如 ['NET_CLASS', 'Power']) 归一化为稳定键."""
    if isinstance(raw_id, str):
        return raw_id
    return json.dumps(raw_id, ensure_ascii=False, separators=(",", ":"))


@dataclass
class V3Record:
    record_type: str
    record_id: str
    raw_id: Any
    ticket: int
    client: str
    payload: dict[str, Any] | None  # None 代表已被原子删除
    line_no: int


@dataclass
class V3MergedDocument:
    doc_type: str = "UNKNOWN"
    doc_id: str = ""
    header_client: str = ""
    is_deleted: bool = False
    total_lines: int = 0
    active_records: dict[tuple[str, str], V3Record] = field(default_factory=dict)

    def by_type(self, record_type: str) -> list[V3Record]:
        """按图元 type 返回所有未被删除的有效记录（按首次行号稳定排序）."""
        matched = [
            rec
            for (rtype, _), rec in self.active_records.items()
            if rtype == record_type and rec.payload is not None
        ]
        matched.sort(key=lambda r: (r.line_no, r.record_id))
        return matched


def _should_replace(existing: V3Record, candidate: V3Record) -> bool:
    """官方最终一致性判优：更大 ticket 优先；平局时更小 client 优先."""
    if candidate.ticket != existing.ticket:
        return candidate.ticket > existing.ticket
    if candidate.client != existing.client:
        return candidate.client < existing.client
    # 同一文档同 client 同 ticket 的顺序追加，后出现的行覆盖先出现的行
    return candidate.line_no >= existing.line_no


def parse_v3_log_text(text: str, *, source_name: str = "<memory>") -> V3MergedDocument:
    """解析单个或拼接的 V3 日志文本并执行最终一致性归并."""
    doc = V3MergedDocument()
    current_client = ""
    all_records: dict[tuple[str, str], V3Record] = {}

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        doc.total_lines += 1

        stripped = stripped.removesuffix("|")

        if "||" not in stripped:
            raise V3FormatError(f"{source_name}:{line_no}: 缺少 '||' 分隔符")

        outer_str, inner_str = stripped.split("||", 1)
        try:
            outer = json.loads(outer_str)
        except json.JSONDecodeError as exc:
            raise V3FormatError(f"{source_name}:{line_no}: 外层 JSON 解析失败: {exc}") from exc

        if not isinstance(outer, dict) or "type" not in outer:
            raise V3FormatError(f"{source_name}:{line_no}: 外层 JSON 缺少 'type' 字段")

        rec_type = str(outer["type"])
        raw_id = outer.get("id", rec_type)
        norm_id = normalize_record_id(raw_id)
        ticket = int(outer.get("ticket", 0))

        inner_trimmed = inner_str.strip()
        if inner_trimmed == "" or inner_trimmed == '""':
            payload: dict[str, Any] | None = None
        else:
            try:
                parsed_inner = json.loads(inner_trimmed)
            except json.JSONDecodeError as exc:
                raise V3FormatError(f"{source_name}:{line_no}: 内层 JSON 解析失败: {exc}") from exc
            if parsed_inner == "" or parsed_inner is None:
                payload = None
            elif isinstance(parsed_inner, dict):
                payload = parsed_inner
            else:
                payload = {"value": parsed_inner}

        # 处理文档头（DOCTYPE / DOCHEAD）以提取文档类型和 client 标识
        if rec_type in ("DOCTYPE", "DOCHEAD"):
            if payload:
                if "client" in payload:
                    current_client = str(payload["client"])
                    if not doc.header_client:
                        doc.header_client = current_client
                if "docType" in payload:
                    doc.doc_type = str(payload["docType"])
                elif rec_type == "DOCTYPE" and "type" in payload:
                    doc.doc_type = str(payload["type"])
            if not doc.doc_id:
                doc.doc_id = norm_id

        # 处理整文档删除标记
        if rec_type == "DELETE_DOC" or (payload and payload.get("isDelete") is True):
            doc.is_deleted = True

        candidate = V3Record(
            record_type=rec_type,
            record_id=norm_id,
            raw_id=raw_id,
            ticket=ticket,
            client=current_client,
            payload=payload,
            line_no=line_no,
        )
        key = (rec_type, norm_id)
        existing = all_records.get(key)
        if existing is None or _should_replace(existing, candidate):
            all_records[key] = candidate

    if doc.is_deleted:
        doc.active_records = {}
    else:
        doc.active_records = {k: v for k, v in all_records.items() if v.payload is not None}

    return doc


def parse_v3_log_file(path: Path) -> V3MergedDocument:
    """从磁盘只读解析单个 V3 日志文件."""
    content = path.read_text(encoding="utf-8")
    return parse_v3_log_text(content, source_name=str(path))


@dataclass
class V3SubDocument:
    doc_type: str
    uuid: str
    header_client: str = ""
    is_deleted: bool = False
    total_lines: int = 0
    active_records: dict[tuple[str, str], V3Record] = field(default_factory=dict)
    deleted_record_keys: set[tuple[str, str]] = field(default_factory=set)

    def by_type(self, record_type: str) -> list[V3Record]:
        matched = [
            rec
            for (rtype, _), rec in self.active_records.items()
            if rtype == record_type and rec.payload is not None
        ]
        matched.sort(key=lambda r: (r.line_no, r.record_id))
        return matched


def parse_v3_subdocuments_text(
    text: str, *, source_name: str = "<memory>"
) -> list[V3SubDocument]:
    """按 DOCHEAD/DOCTYPE (docType, uuid) 分段归并多文档 V3 日志流（如 .esch2 内嵌符号与页）."""
    docs_order: list[tuple[str, str]] = []
    docs_meta: dict[tuple[str, str], V3SubDocument] = {}
    docs_records: dict[tuple[str, str], dict[tuple[str, str], V3Record]] = {}

    cur_key: tuple[str, str] | None = None
    cur_client = ""

    for line_no, raw_line in enumerate(text.splitlines(), start=1):
        stripped = raw_line.strip()
        if not stripped:
            continue
        stripped = stripped.removesuffix("|")
        if "||" not in stripped:
            raise V3FormatError(f"{source_name}:{line_no}: 缺少 '||' 分隔符")

        outer_str, inner_str = stripped.split("||", 1)
        try:
            outer = json.loads(outer_str)
        except json.JSONDecodeError as exc:
            raise V3FormatError(f"{source_name}:{line_no}: 外层 JSON 解析失败: {exc}") from exc

        if not isinstance(outer, dict) or "type" not in outer:
            raise V3FormatError(f"{source_name}:{line_no}: 外层 JSON 缺少 'type' 字段")

        rec_type = str(outer["type"])
        raw_id = outer.get("id", rec_type)
        norm_id = normalize_record_id(raw_id)
        ticket = int(outer.get("ticket", 0))

        inner_trimmed = inner_str.strip()
        if inner_trimmed == "" or inner_trimmed == '""':
            payload: dict[str, Any] | None = None
        else:
            try:
                parsed_inner = json.loads(inner_trimmed)
            except json.JSONDecodeError as exc:
                raise V3FormatError(f"{source_name}:{line_no}: 内层 JSON 解析失败: {exc}") from exc
            if parsed_inner == "" or parsed_inner is None:
                payload = None
            elif isinstance(parsed_inner, dict):
                payload = parsed_inner
            else:
                payload = {"value": parsed_inner}

        if rec_type in ("DOCHEAD", "DOCTYPE"):
            doc_type = "UNKNOWN"
            uuid = norm_id
            if payload:
                if "client" in payload:
                    cur_client = str(payload["client"])
                if "docType" in payload:
                    doc_type = str(payload["docType"])
                elif rec_type == "DOCTYPE" and "type" in payload:
                    doc_type = str(payload["type"])
                if payload.get("uuid"):
                    uuid = str(payload["uuid"])
            cur_key = (doc_type, uuid)
            if cur_key not in docs_meta:
                docs_order.append(cur_key)
                docs_meta[cur_key] = V3SubDocument(
                    doc_type=doc_type,
                    uuid=uuid,
                    header_client=cur_client,
                )
                docs_records[cur_key] = {}
            docs_meta[cur_key].total_lines += 1
            continue

        if cur_key is None:
            cur_key = ("UNKNOWN", "<implicit>")
            docs_order.append(cur_key)
            docs_meta[cur_key] = V3SubDocument(doc_type="UNKNOWN", uuid="<implicit>")
            docs_records[cur_key] = {}

        sub = docs_meta[cur_key]
        sub.total_lines += 1
        if rec_type == "DELETE_DOC" or (payload and payload.get("isDelete") is True):
            sub.is_deleted = True

        candidate = V3Record(
            record_type=rec_type,
            record_id=norm_id,
            raw_id=raw_id,
            ticket=ticket,
            client=cur_client,
            payload=payload,
            line_no=line_no,
        )
        rkey = (rec_type, norm_id)
        existing = docs_records[cur_key].get(rkey)
        if existing is None or _should_replace(existing, candidate):
            docs_records[cur_key][rkey] = candidate

    result: list[V3SubDocument] = []
    for key in docs_order:
        sub = docs_meta[key]
        if sub.is_deleted:
            sub.active_records = {}
        else:
            sub.active_records = {
                k: v for k, v in docs_records[key].items() if v.payload is not None
            }
            # 仅保留最终胜出的删除标记，用于区分显式删除与找不到父图元。
            sub.deleted_record_keys = docs_records[key].keys() - sub.active_records.keys()
        result.append(sub)
    return result


def parse_v3_subdocuments_file(path: Path) -> list[V3SubDocument]:
    """从磁盘只读分段解析多文档 V3 日志文件."""
    content = path.read_text(encoding="utf-8")
    return parse_v3_subdocuments_text(content, source_name=str(path))
