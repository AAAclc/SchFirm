#!/usr/bin/env python3
"""Offline structural checker for STM32CubeMX .ioc text files.

Runs with Python 3.11+ standard library only, including ``python -I -B -S``.
Read-only: outputs a JSON report to stdout and never writes or modifies files.

Exit codes:
    0: No structural issues found in this offline check.
    1: Structural conflict or inconsistency detected.
    2: Input, decoding, syntax, or CLI error.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from collections import defaultdict
from dataclasses import dataclass
from itertools import islice
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
TOOL_NAME = "check_ioc"

EXIT_OK = 0
EXIT_CONFLICT = 1
EXIT_INPUT_ERROR = 2

STATUS_OK = "no_structural_issues"
STATUS_CONFLICT = "structural_conflict"
STATUS_INPUT_ERROR = "input_error"

_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")

_KNOWN_METADATA_KEYS = frozenset(
    {
        "File.Version",
        "KeepUserPlacement",
        "Mcu.CPN",
        "Mcu.Family",
        "Mcu.Name",
        "Mcu.Package",
        "Mcu.ThirdPartyNb",
        "Mcu.UserConstants",
        "Mcu.UserName",
        "MxCube.Version",
        "MxDb.Version",
        "board",
        "isbadioc",
    }
)

_KNOWN_STANDARD_PREFIXES = frozenset(
    {
        "CAD",
        "GPIO",
        "NVIC",
        "PCC",
        "PinOutPanel",
        "ProjectManager",
        "RCC",
        "SH",
    }
)

_PATH_LIKE_PM_SUFFIXES = ("Location", "Path", "CustomerFirmwarePackage")
_ABS_PATH_VAL_RE = re.compile(r"(?i)^(?:[a-z]:[\\/]|\\\\|/)")
_EXTI_SIG_RE = re.compile(r"^GPIO_EXTI(\d+)$")
_SH_CONFNB_RE = re.compile(r"^SH\.([^.]+)\.ConfNb$")
_SH_INDEX_RE = re.compile(r"^SH\.([^.]+)\.(0|[1-9]\d*)$")
_F103_SWD_PINS = frozenset({"PA13", "PA14"})
_F103_SWD_SIGNALS = frozenset({"SYS_JTMS-SWDIO", "SYS_JTCK-SWCLK", "SYS_SWDIO", "SYS_SWCLK"})

_KNOWN_PIN_ATTRS = frozenset(
    {
        "Signal",
        "Mode",
        "Locked",
        "GPIOParameters",
        "PinState",
        "SH",
    }
)

_KNOWN_DMA_PARAMS = frozenset(
    {
        "Instance",
        "Direction",
        "PeriphInc",
        "MemInc",
        "PeriphDataAlignment",
        "MemDataAlignment",
        "Mode",
        "Priority",
        "FIFOMode",
        "FIFOThreshold",
        "MemBurst",
        "PeriphBurst",
        "RequestParameters",
        "Request",
        "Channel",
    }
)

_NON_NEG_INT_RE = re.compile(r"^(?:0|[1-9]\d*)$")
_IP_INDEX_RE = re.compile(r"^Mcu\.IP(0|[1-9]\d*)$")
_IP_BAD_INDEX_RE = re.compile(r"^Mcu\.IP(0\d+|-\d+)$")
_PIN_INDEX_RE = re.compile(r"^Mcu\.Pin(0|[1-9]\d*)$")
_PIN_BAD_INDEX_RE = re.compile(r"^Mcu\.Pin(0\d+|-\d+)$")
_DMA_REQ_INDEX_RE = re.compile(r"^Dma\.Request(0|[1-9]\d*)$")
_DMA_REQ_BAD_INDEX_RE = re.compile(r"^Dma\.Request(0\d+|-\d+)$")
_DMA_PARAM_RE = re.compile(r"^Dma\.([^.]+)\.(0|[1-9]\d*)\.([^.]+)$")
_DMA_PARAM_BAD_INDEX_RE = re.compile(r"^Dma\.([^.]+)\.(0\d+|-\d+)\.([^.]+)$")
_DMA_INSTANCE_KIND_RE = re.compile(r"^([A-Za-z0-9]+?)_(Channel|Stream)(\d+)$", re.IGNORECASE)
_GPIO_PIN_RE = re.compile(r"^(P[A-Z]\d+(?:_C)?)(?:$|(?=[-\s(/\[]))")
_OTHER_PIN_BASE_RE = re.compile(r"^([^\s(/\[]+)")


@dataclass(frozen=True)
class IocEntry:
    """Single parsed key-value entry from an .ioc file."""

    key: str
    value: str
    line: int
    end_line: int


@dataclass(frozen=True)
class ParseResult:
    """Parsed structure and text metadata of an .ioc file."""

    entries: list[IocEntry]
    has_utf8_bom: bool
    line_ending: str
    physical_line_count: int
    comment_line_count: int
    blank_line_count: int
    parse_errors: list[dict[str, Any]]


def _scope_metadata() -> dict[str, Any]:
    return {
        "mode": "offline_text_structure_only",
        "read_only": True,
        "device_availability_verdict": "not_evaluated",
        "checks": [
            "utf8_bom_crlf_comments_and_escapes",
            "unknown_entries_preservation",
            "duplicate_keys",
            "mcu_ip_and_pin_counts",
            "duplicate_physical_pins_with_aliases",
            "pin_signal_consistency",
            "dma_requests_and_channel_stream_conflicts",
            "dma_ip_sh_exti_keep_user_code_and_ip_parameters",
        ],
        "notes": [
            "Offline structural inspection of .ioc text only.",
            "Does not evaluate MCU peripheral availability, pin mux legality, or silicon constraints.",
        ],
    }


def _safe_filename(raw_path: str) -> str:
    """Return only the basename without leaking any local directory or drive."""
    cleaned = raw_path.strip().rstrip("\\/")
    if not cleaned:
        return ""
    parts = re.split(r"[\\/]", cleaned)
    name = parts[-1]
    if len(name) == 2 and name[1] == ":" and name[0].isalpha():
        return ""
    return name


def _make_issue(
    code: str,
    severity: str,
    message: str,
    lines: list[int] | None = None,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    issue: dict[str, Any] = {
        "code": code,
        "severity": severity,
        "message": message,
        "lines": sorted(set(lines)) if lines else [],
    }
    if details:
        issue["details"] = details
    return issue


def _detect_line_ending(text: str) -> str:
    crlf_count = text.count("\r\n")
    without_crlf = text.replace("\r\n", "")
    lf_count = without_crlf.count("\n")
    cr_count = without_crlf.count("\r")
    kinds = [
        name
        for name, count in (("crlf", crlf_count), ("lf", lf_count), ("cr", cr_count))
        if count > 0
    ]
    if not kinds:
        return "none"
    if len(kinds) == 1:
        return kinds[0]
    return "mixed"


def _has_odd_trailing_backslashes(text: str) -> bool:
    count = 0
    idx = len(text) - 1
    while idx >= 0 and text[idx] == "\\":
        count += 1
        idx -= 1
    return (count % 2) == 1


def _unescape_properties(raw: str) -> str:
    """Unescape Java .properties / STM32CubeMX escape sequences."""
    out: list[str] = []
    i = 0
    n = len(raw)
    while i < n:
        ch = raw[i]
        if ch == "\\" and i + 1 < n:
            nxt = raw[i + 1]
            if nxt == "t":
                out.append("\t")
                i += 2
            elif nxt == "n":
                out.append("\n")
                i += 2
            elif nxt == "r":
                out.append("\r")
                i += 2
            elif nxt == "f":
                out.append("\f")
                i += 2
            elif nxt == "u" and i + 6 <= n:
                hex_part = raw[i + 2 : i + 6]
                if all(c in _HEX_DIGITS for c in hex_part):
                    out.append(chr(int(hex_part, 16)))
                    i += 6
                else:
                    out.append("u")
                    i += 2
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _split_key_value(logical_line: str) -> tuple[str, str] | None:
    """Split a logical .ioc properties line into unescaped (key, value)."""
    n = len(logical_line)
    i = 0
    key_tokens: list[tuple[str, bool]] = []
    sep_pos = -1

    while i < n:
        ch = logical_line[i]
        if ch == "\\" and i + 1 < n:
            if (
                logical_line[i + 1] == "u"
                and i + 6 <= n
                and all(c in _HEX_DIGITS for c in logical_line[i + 2 : i + 6])
            ):
                key_tokens.append((logical_line[i : i + 6], False))
                i += 6
            else:
                key_tokens.append((logical_line[i : i + 2], False))
                i += 2
        elif ch in ("=", ":"):
            sep_pos = i
            break
        else:
            key_tokens.append((ch, ch in (" ", "\t", "\f")))
            i += 1

    if sep_pos == -1:
        return None

    while key_tokens and key_tokens[-1][1]:
        key_tokens.pop()
    raw_key = "".join(tok for tok, _ in key_tokens)
    if not raw_key:
        return None

    val_start = sep_pos + 1
    while val_start < n and logical_line[val_start] in (" ", "\t", "\f"):
        val_start += 1
    raw_val = logical_line[val_start:]

    return _unescape_properties(raw_key), _unescape_properties(raw_val)


def parse_ioc_text(text: str, *, has_utf8_bom: bool = False) -> ParseResult:
    """Parse .ioc text with BOM, CRLF, comments, continuations, and escapes."""
    if text.startswith("\ufeff"):
        has_utf8_bom = True
        text = text[1:]

    line_ending = _detect_line_ending(text)
    lines = text.splitlines()
    total_lines = len(lines)

    entries: list[IocEntry] = []
    parse_errors: list[dict[str, Any]] = []
    comment_count = 0
    blank_count = 0

    i = 0
    while i < total_lines:
        stripped = lines[i].lstrip(" \t\f")
        if not stripped:
            blank_count += 1
            i += 1
            continue
        if stripped[0] in ("#", "!"):
            comment_count += 1
            i += 1
            continue

        start_line = i + 1
        logical = stripped
        while _has_odd_trailing_backslashes(logical):
            logical = logical[:-1]
            i += 1
            if i < total_lines:
                logical += lines[i].lstrip(" \t\f")
            else:
                break
        end_line = min(i + 1, total_lines)
        i += 1

        parsed_pair = _split_key_value(logical)
        if parsed_pair is None:
            parse_errors.append(
                _make_issue(
                    code="MALFORMED_LINE",
                    severity="error",
                    message=f"Line {start_line} is not a valid key=value property entry.",
                    lines=[start_line],
                )
            )
            continue

        key, value = parsed_pair
        # Keep pathological identifiers out of int() and of the diagnostic report.
        if re.search(r"\d{12,}", key) or (
            key in {"Mcu.IPNb", "Mcu.PinsNb", "Dma.RequestsNb"} and len(value.strip()) > 11
        ):
            parse_errors.append(
                _make_issue(
                    "INDEX_TOO_LONG", "error", "Excessively long index or count.", [start_line]
                )
            )
            continue
        entries.append(IocEntry(key=key, value=value, line=start_line, end_line=end_line))

    return ParseResult(
        entries=entries,
        has_utf8_bom=has_utf8_bom,
        line_ending=line_ending,
        physical_line_count=total_lines,
        comment_line_count=comment_count,
        blank_line_count=blank_count,
        parse_errors=parse_errors,
    )


def _classify_pin(pin_name: str) -> tuple[str, str | None]:
    """Classify a pin entry as ('virtual', None) or ('physical', normalized_base)."""
    if pin_name.startswith("VP_"):
        return "virtual", None
    gpio_match = _GPIO_PIN_RE.match(pin_name)
    if gpio_match:
        return "physical", gpio_match.group(1)
    other_match = _OTHER_PIN_BASE_RE.match(pin_name)
    if other_match:
        return "physical", other_match.group(1)
    return "physical", pin_name


def _dma_resource_kind(instance: str) -> str:
    match = _DMA_INSTANCE_KIND_RE.match(instance.strip())
    if not match:
        return "instance"
    return match.group(2).lower()


def _check_indexed_group(
    *,
    nb_key: str,
    item_prefix: str,
    index_re: re.Pattern[str],
    bad_index_re: re.Pattern[str],
    entries_by_key: dict[str, IocEntry],
    issues: list[dict[str, Any]],
    has_related_keys: bool = False,
) -> tuple[int | None, dict[int, IocEntry]]:
    indexed: dict[int, IocEntry] = {}
    for key, entry in entries_by_key.items():
        match = index_re.fullmatch(key)
        if match:
            idx = int(match[1])
            indexed[idx] = entry
            if not entry.value.strip():
                issues.append(
                    _make_issue("EMPTY_INDEXED_VALUE", "conflict", f"{key} is empty.", [entry.line])
                )
        elif bad_index_re.fullmatch(key):
            issues.append(
                _make_issue("INVALID_INDEX", "conflict", f"Invalid index in {key}.", [entry.line])
            )

    count = entries_by_key.get(nb_key)
    lines = [e.line for e in indexed.values()]
    if count is None:
        if indexed or has_related_keys:
            issues.append(_make_issue("MISSING_COUNT_KEY", "conflict", f"Missing {nb_key}.", lines))
        return None, indexed
    raw = count.value.strip()
    if not _NON_NEG_INT_RE.fullmatch(raw):
        issues.append(_make_issue("INVALID_COUNT", "conflict", f"Invalid {nb_key}.", [count.line]))
        return None, indexed
    declared = int(raw)
    if len(indexed) != declared:
        issues.append(
            _make_issue(
                "COUNT_MISMATCH",
                "conflict",
                f"{nb_key} is {declared}, found {len(indexed)} entries.",
                [count.line],
            )
        )
    # Never allocate a list or set sized from an untrusted declaration.
    missing = list(islice((i for i in range(declared) if i not in indexed), 10))
    if missing:
        issues.append(
            _make_issue(
                "MISSING_INDEX",
                "conflict",
                f"First missing {item_prefix} indices: {missing}.",
                [count.line],
            )
        )
    extra = [e for idx, e in indexed.items() if idx >= declared]
    if extra:
        issues.append(
            _make_issue(
                "INDEX_OUT_OF_RANGE",
                "conflict",
                f"Index outside the range declared by {nb_key}.",
                [e.line for e in extra],
            )
        )
    return declared, indexed


def _build_input_error_report(
    filename: str,
    issues: list[dict[str, Any]],
    *,
    fmt: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_NAME,
        "read_only": True,
        "status": STATUS_INPUT_ERROR,
        "exit_code": EXIT_INPUT_ERROR,
        "input": {"filename": filename},
        "scope": _scope_metadata(),
        "format": fmt,
        "summary": {
            "issue_count": len(issues),
            "unknown_entry_count": 0,
        },
        "issues": issues,
        "unknown_entries": [],
    }


def check_ioc_text(
    text: str,
    *,
    filename: str = "",
    has_utf8_bom: bool = False,
) -> dict[str, Any]:
    """Run offline structural checks on .ioc text and return a JSON-serializable report."""
    safe_name = _safe_filename(filename) if filename else ""
    parsed = parse_ioc_text(text, has_utf8_bom=has_utf8_bom)

    unique_keys = {entry.key for entry in parsed.entries}
    fmt_info = {
        "has_utf8_bom": parsed.has_utf8_bom,
        "line_ending": parsed.line_ending,
        "physical_line_count": parsed.physical_line_count,
        "comment_line_count": parsed.comment_line_count,
        "blank_line_count": parsed.blank_line_count,
        "entry_count": len(parsed.entries),
        "unique_key_count": len(unique_keys),
    }

    if parsed.parse_errors:
        return _build_input_error_report(safe_name, parsed.parse_errors, fmt=fmt_info)

    if not parsed.entries:
        return _build_input_error_report(
            safe_name,
            [
                _make_issue(
                    code="EMPTY_INPUT",
                    severity="error",
                    message="Input contains no .ioc key=value entries.",
                )
            ],
            fmt=fmt_info,
        )

    issues: list[dict[str, Any]] = []
    advisories: list[dict[str, Any]] = []

    # 1. Duplicate keys (last occurrence wins for lookup, matching Java Properties)
    key_occurrences: dict[str, list[IocEntry]] = {}
    entries_by_key: dict[str, IocEntry] = {}
    for entry in parsed.entries:
        key_occurrences.setdefault(entry.key, []).append(entry)
        entries_by_key[entry.key] = entry

    for key, occurrences in key_occurrences.items():
        if len(occurrences) > 1:
            issues.append(
                _make_issue(
                    code="DUPLICATE_KEY",
                    severity="conflict",
                    message=f"Duplicate key '{key}' appears {len(occurrences)} times.",
                    lines=[e.line for e in occurrences],
                    details={
                        "key": key,
                        "count": len(occurrences),
                        "values_differ": len({e.value for e in occurrences}) > 1,
                    },
                )
            )

    def conflict(code, message, entries, **details):
        issues.append(_make_issue(code, "conflict", message, [e.line for e in entries], details))

    # Allow a pin-only or DMA-only excerpt. MCU project metadata implies both lists.
    project = any(key in entries_by_key for key in ("Mcu.Name", "Mcu.Family", "File.Version"))

    def group(count, prefix, good, bad, required=project):
        return _check_indexed_group(
            nb_key=count,
            item_prefix=prefix,
            index_re=good,
            bad_index_re=bad,
            entries_by_key=entries_by_key,
            issues=issues,
            has_related_keys=required,
        )

    ip_declared, ip_indexed = group("Mcu.IPNb", "Mcu.IP", _IP_INDEX_RE, _IP_BAD_INDEX_RE)
    pin_declared, pin_indexed = group("Mcu.PinsNb", "Mcu.Pin", _PIN_INDEX_RE, _PIN_BAD_INDEX_RE)
    ips = defaultdict(list)
    for entry in ip_indexed.values():
        ips[entry.value.strip()].append(entry)
    for ip, uses in ips.items():
        if len(uses) > 1:
            conflict("DUPLICATE_IP_ENTRY", "Repeated IP name.", uses, ip=ip)

    # Aliases (PC13-TAMPER-RTC etc.) share pads. Virtual pins have no pad.
    declared_pin_map = defaultdict(list)
    physical_pin_usages = defaultdict(list)
    virtual_pin_usages = defaultdict(list)
    for entry in pin_indexed.values():
        name = entry.value.strip()
        if not name:
            continue
        declared_pin_map[name].append(entry)
        kind, pad = _classify_pin(name)
        if kind == "virtual":
            virtual_pin_usages[name].append(entry)
        else:
            physical_pin_usages[pad].append(entry)
    for name, uses in virtual_pin_usages.items():
        if len(uses) > 1:
            conflict("DUPLICATE_VIRTUAL_PIN", "Repeated virtual pin.", uses, pin=name)
    signals = {}
    signal_pads = defaultdict(list)
    for key, entry in entries_by_key.items():
        if not key.endswith(".Signal") or key.count(".") != 1:
            continue
        name = key.removesuffix(".Signal")
        signals[name] = entry
        if not entry.value.strip():
            conflict("EMPTY_PIN_SIGNAL", "Signal is empty.", [entry], pin=name)
        _, pad = _classify_pin(name)
        if pad:
            signal_pads[pad].append(entry)
        if name not in declared_pin_map:
            aliases = [e.value.strip() for e in physical_pin_usages.get(pad, [])]
            conflict(
                "SIGNAL_UNDECLARED_PIN",
                "Signal refers to an unlisted pin.",
                [entry],
                pin=name,
                declared_aliases_for_physical_pin=aliases,
            )
    for name, uses in declared_pin_map.items():
        if name not in signals:
            conflict("PIN_MISSING_SIGNAL", "Pin has no Signal entry.", uses, pin=name)
    for pad in sorted(physical_pin_usages.keys() | signal_pads.keys()):
        pins = physical_pin_usages.get(pad, [])
        uses = signal_pads.get(pad, [])
        if len(pins) > 1 or len(uses) > 1:
            conflict(
                "DUPLICATE_PHYSICAL_PIN",
                "Several entries name the same pad.",
                pins + uses,
                physical_pin=pad,
            )

    dma_groups = defaultdict(dict)
    for key, entry in entries_by_key.items():
        match = _DMA_PARAM_RE.fullmatch(key)
        if match:
            dma_groups[match[1], int(match[2])][match[3]] = entry
        elif _DMA_PARAM_BAD_INDEX_RE.fullmatch(key):
            conflict("INVALID_INDEX", "Invalid DMA index.", [entry])
    dma_declared, dma_indexed = group(
        "Dma.RequestsNb",
        "Dma.Request",
        _DMA_REQ_INDEX_RE,
        _DMA_REQ_BAD_INDEX_RE,
        required=bool(dma_groups),
    )
    for i, entry in dma_indexed.items():
        name = entry.value.strip()
        target = dma_groups.get((name, i), {}).get("Instance")
        if target is None:
            conflict(
                "DMA_MISSING_INSTANCE",
                "DMA request has no corresponding Instance.",
                [entry],
                index=i,
            )
        elif not target.value.strip():
            conflict("DMA_EMPTY_INSTANCE", "DMA Instance is empty.", [target], index=i)

    used = defaultdict(list)
    for (name, i), params in dma_groups.items():
        if i not in dma_indexed:
            conflict(
                "DMA_ORPHAN_REQUEST_CONFIG",
                "DMA configuration without request.",
                params.values(),
                index=i,
            )
        elif dma_indexed[i].value.strip() != name:
            conflict(
                "DMA_REQUEST_NAME_MISMATCH",
                "DMA request and parameter names differ.",
                [dma_indexed[i], *params.values()],
                index=i,
            )
        inst = params.get("Instance")
        if inst and inst.value.strip():
            used[inst.value.strip().upper()].append(inst)
    for uses in used.values():
        if len(uses) > 1:
            instance = uses[0].value.strip()
            conflict(
                "DMA_INSTANCE_CONFLICT",
                "DMA instance assigned more than once.",
                uses,
                instance=instance,
                resource_kind=_dma_resource_kind(instance),
                usages=[{"key": e.key, "line": e.line} for e in uses],
            )

    # 5. Cross-section invariants: DMA in Mcu.IP*, KeepUserCode, SH.*, EXTI, SWD, IPParameters, Paths
    if (
        (dma_indexed or dma_groups)
        and (project or ip_declared is not None or ip_indexed)
        and "DMA" not in ips
    ):
        dma_lines = list(dma_indexed.values()) or [
            next(iter(params.values())) for params in dma_groups.values() if params
        ]
        conflict(
            "DMA_IP_NOT_DECLARED",
            "DMA requests are configured but DMA is missing from Mcu.IP list.",
            dma_lines[:5],
        )

    keep_uc = entries_by_key.get("ProjectManager.KeepUserCode")
    if keep_uc is not None and keep_uc.value.strip().lower() == "false":
        conflict(
            "KEEP_USER_CODE_DISABLED",
            "ProjectManager.KeepUserCode is false; regeneration risks overwriting user code.",
            [keep_uc],
        )

    # SH.* shared signal table consistency
    sh_confnb: dict[str, IocEntry] = {}
    sh_items: dict[str, dict[int, IocEntry]] = defaultdict(dict)
    for key, entry in entries_by_key.items():
        m_nb = _SH_CONFNB_RE.fullmatch(key)
        if m_nb:
            sh_confnb[m_nb.group(1)] = entry
            continue
        m_idx = _SH_INDEX_RE.fullmatch(key)
        if m_idx:
            sh_items[m_idx.group(1)][int(m_idx.group(2))] = entry

    active_signal_values = {e.value.strip() for e in signals.values() if e.value.strip()}
    for sh_sig in sorted(set(sh_confnb.keys()) | set(sh_items.keys())):
        nb_entry = sh_confnb.get(sh_sig)
        idx_map = sh_items.get(sh_sig, {})
        if nb_entry is not None:
            raw_nb = nb_entry.value.strip()
            if not _NON_NEG_INT_RE.fullmatch(raw_nb) or int(raw_nb) != len(idx_map):
                conflict(
                    "SH_COUNT_MISMATCH",
                    f"SH.{sh_sig}.ConfNb does not match indexed SH entries.",
                    [nb_entry, *idx_map.values()],
                    signal=sh_sig,
                )
        if sh_sig not in active_signal_values:
            conflict(
                "SH_UNDECLARED_SIGNAL",
                f"Shared signal '{sh_sig}' is not referenced by any <Pin>.Signal entry.",
                ([nb_entry] if nb_entry else []) + list(idx_map.values()),
                signal=sh_sig,
            )

    # Generic EXTI same-line conflict across distinct physical pins
    exti_lines: dict[str, list[tuple[str, IocEntry]]] = defaultdict(list)
    for pin_name, sig_entry in signals.items():
        m_exti = _EXTI_SIG_RE.fullmatch(sig_entry.value.strip())
        if m_exti:
            _, pad = _classify_pin(pin_name)
            if pad:
                exti_lines[m_exti.group(1)].append((pad, sig_entry))
    for line_num, entries_list in sorted(exti_lines.items()):
        distinct_pads = {pad for pad, _ in entries_list}
        if len(distinct_pads) > 1:
            conflict(
                "EXTI_LINE_CONFLICT",
                f"EXTI line {line_num} is assigned to multiple physical pins.",
                [e for _, e in entries_list],
                exti_line=f"EXTI{line_num}",
                pins=sorted(distinct_pads),
            )

    # Verified F103 SWD protection warning (never extrapolated to unknown MCU families)
    mcu_fam = (entries_by_key.get("Mcu.Family").value.strip() if "Mcu.Family" in entries_by_key else "")
    mcu_name_vals = [
        entries_by_key[k].value.strip()
        for k in ("Mcu.CPN", "Mcu.UserName", "Mcu.Name")
        if k in entries_by_key
    ]
    is_verified_f103 = mcu_fam == "STM32F1" and any(v.startswith("STM32F103") for v in mcu_name_vals)
    if is_verified_f103:
        for pin_name, sig_entry in signals.items():
            _, pad = _classify_pin(pin_name)
            sig_val = sig_entry.value.strip()
            if pad in _F103_SWD_PINS and sig_val and sig_val not in _F103_SWD_SIGNALS:
                issues.append(
                    _make_issue(
                        code="SWD_PIN_REPURPOSED",
                        severity="warning",
                        message=f"Verified F103 SWD pin {pad} is reassigned to '{sig_val}'.",
                        lines=[sig_entry.line],
                        details={"pin": pad, "signal": sig_val},
                    )
                )

    # Absolute path advisory in ProjectManager.* path fields (never echo raw path value)
    for key, entry in entries_by_key.items():
        if key.startswith("ProjectManager.") and key.endswith(_PATH_LIKE_PM_SUFFIXES):
            val = entry.value.strip()
            if val and _ABS_PATH_VAL_RE.search(val):
                advisories.append(
                    _make_issue(
                        code="ABSOLUTE_PATH_IN_IOC",
                        severity="warning",
                        message=f"'{key}' contains a machine-specific absolute path.",
                        lines=[entry.line],
                        details={"key": key},
                    )
                )

    # Bidirectional <IP>.IPParameters check when IPParameters is declared for an IP
    ip_entry_keys: dict[str, list[tuple[str, IocEntry]]] = defaultdict(list)
    for key, entry in entries_by_key.items():
        if "." in key:
            prefix, _, param = key.partition(".")
            if prefix in ips and param:
                ip_entry_keys[prefix].append((param, entry))
    for ip_name, param_entries in sorted(ip_entry_keys.items()):
        ip_params_entry = entries_by_key.get(f"{ip_name}.IPParameters")
        if ip_params_entry is None:
            continue
        declared_params = [p.strip() for p in ip_params_entry.value.split(",") if p.strip()]
        declared_set = set(declared_params)
        actual_map = {param: ent for param, ent in param_entries}
        for req_param in declared_params:
            if req_param not in actual_map:
                advisories.append(
                    _make_issue(
                        code="IP_PARAMETER_MISSING_VALUE",
                        severity="warning",
                        message=f"{ip_name}.IPParameters lists '{req_param}' without a '{ip_name}.{req_param}' key.",
                        lines=[ip_params_entry.line],
                        details={"ip": ip_name, "parameter": req_param},
                    )
                )
        for param, ent in param_entries:
            if param in ("IPParameters", "Mode") or param.startswith("VirtualMode-"):
                continue
            if param not in declared_set:
                advisories.append(
                    _make_issue(
                        code="IP_PARAMETER_UNLISTED",
                        severity="warning",
                        message=f"'{ip_name}.{param}' is not listed in {ip_name}.IPParameters.",
                        lines=[ent.line],
                        details={"ip": ip_name, "parameter": param},
                    )
                )

    unknown_entries: list[dict[str, Any]] = []
    known_unchecked_count = 0
    for entry in parsed.entries:
        cat = _classify_key_recognition(entry.key, declared_pin_map, ips)
        if cat == "known_unchecked":
            known_unchecked_count += 1
        elif cat == "unknown":
            unknown_entries.append(
                {
                    "key": entry.key,
                    "line": entry.line,
                }
            )

    if not any((ip_indexed, pin_indexed, dma_indexed, signals)) and not issues:
        return _build_input_error_report(
            safe_name,
            [_make_issue("NO_CHECKABLE_CONTENT", "error", "No IP, pin or DMA entries to check.")],
            fmt=fmt_info,
        )
    has_conflict = any(item["severity"] == "conflict" for item in issues)
    exit_code = EXIT_CONFLICT if has_conflict else EXIT_OK
    status = STATUS_CONFLICT if has_conflict else STATUS_OK

    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_NAME,
        "read_only": True,
        "status": status,
        "exit_code": exit_code,
        "input": {"filename": safe_name},
        "scope": _scope_metadata(),
        "format": fmt_info,
        "summary": {
            "issue_count": len(issues),
            "advisory_count": len(advisories),
            "known_unchecked_entry_count": known_unchecked_count,
            "unknown_entry_count": len(unknown_entries),
            "ip_declared_count": ip_declared,
            "ip_indexed_count": len(ip_indexed),
            "pin_declared_count": pin_declared,
            "pin_indexed_count": len(pin_indexed),
            "physical_pin_count": len(physical_pin_usages),
            "virtual_pin_count": len(virtual_pin_usages),
            "signal_count": len(signals),
            "dma_declared_count": dma_declared,
            "dma_indexed_count": len(dma_indexed),
        },
        "issues": issues,
        "advisories": advisories,
        "unknown_entries": unknown_entries[:20],
        "unknown_entries_truncated": len(unknown_entries) > 20,
    }


def _classify_key_recognition(
    key: str, declared_pin_map: dict[str, Any], declared_ips: dict[str, Any]
) -> str:
    if _is_recognized_key(key, declared_pin_map):
        return "checked"
    if key.startswith("Mcu.ThirdParty"):
        return "known_unchecked"
    if "." in key:
        prefix, _, _ = key.partition(".")
        if prefix in _KNOWN_STANDARD_PREFIXES or prefix in declared_ips:
            return "known_unchecked"
    return "unknown"


def _is_recognized_key(key: str, declared_pin_map: dict[str, Any]) -> bool:
    if key in _KNOWN_METADATA_KEYS or key in ("Mcu.IPNb", "Mcu.PinsNb", "Dma.RequestsNb"):
        return True
    if (
        _IP_INDEX_RE.match(key)
        or _IP_BAD_INDEX_RE.match(key)
        or _PIN_INDEX_RE.match(key)
        or _PIN_BAD_INDEX_RE.match(key)
        or _DMA_REQ_INDEX_RE.match(key)
        or _DMA_REQ_BAD_INDEX_RE.match(key)
        or _DMA_PARAM_BAD_INDEX_RE.match(key)
    ):
        return True
    m_dma = _DMA_PARAM_RE.match(key)
    if m_dma:
        return m_dma.group(3) in _KNOWN_DMA_PARAMS
    if "." in key:
        prefix, sep, attr = key.partition(".")
        if sep and prefix and "." not in attr:
            if attr == "Signal":
                return True
            if prefix in declared_pin_map and (
                attr in _KNOWN_PIN_ATTRS or attr.startswith("GPIO_")
            ):
                return True
    return False


def _seal(report: dict[str, Any]) -> dict[str, Any]:
    """Keep the standalone script compatible with schfirm.envelope.canonical_sha256."""
    body = {k: v for k, v in report.items() if k != "artifact_sha256"}
    payload = json.dumps(body, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
    report["artifact_sha256"] = hashlib.sha256(payload.encode("utf-8")).hexdigest()
    return report


def check_ioc_bytes(raw: bytes, *, filename: str = "") -> dict[str, Any]:
    """Decode raw .ioc bytes (with optional UTF-8 BOM) and run structural checks."""
    safe_name = _safe_filename(filename) if filename else ""
    if b"\x00" in raw:
        return _build_input_error_report(
            safe_name,
            [
                _make_issue(
                    code="BINARY_FILE",
                    severity="error",
                    message="Input contains NUL bytes and does not appear to be an .ioc text file.",
                )
            ],
        )

    has_utf8_bom = raw.startswith(b"\xef\xbb\xbf")
    payload = raw[3:] if has_utf8_bom else raw
    try:
        text = payload.decode("utf-8")
    except UnicodeDecodeError:
        return _build_input_error_report(
            safe_name,
            [
                _make_issue(
                    code="INVALID_UTF8",
                    severity="error",
                    message="Failed to decode input file as UTF-8.",
                )
            ],
        )

    report = check_ioc_text(text, filename=safe_name, has_utf8_bom=has_utf8_bom)
    report["upstream_hashes"] = {"candidate_ioc": hashlib.sha256(raw).hexdigest()}
    return _seal(report)


def _read_ioc(raw_path: str) -> bytes | dict[str, Any]:
    """Read once so the digest, validation and diff refer to exactly the same bytes."""
    safe_name = _safe_filename(raw_path)
    if not raw_path or not raw_path.strip():
        return _build_input_error_report(
            "",
            [
                _make_issue(
                    code="INPUT_PATH_EMPTY",
                    severity="error",
                    message="Input file path is empty.",
                )
            ],
        )

    path = Path(raw_path)
    try:
        if path.is_dir():
            return _build_input_error_report(
                safe_name,
                [
                    _make_issue(
                        code="INPUT_IS_DIRECTORY",
                        severity="error",
                        message="Input path refers to a directory, not an .ioc file.",
                    )
                ],
            )
        if not path.is_file() and path.exists():
            return _build_input_error_report(
                safe_name, [_make_issue("INPUT_NOT_REGULAR", "error", "Expected a regular file.")]
            )
        raw = path.read_bytes()
    except FileNotFoundError:
        return _build_input_error_report(
            safe_name,
            [
                _make_issue(
                    code="INPUT_NOT_FOUND",
                    severity="error",
                    message="Input file was not found.",
                )
            ],
        )
    except PermissionError:
        return _build_input_error_report(
            safe_name,
            [
                _make_issue(
                    code="INPUT_PERMISSION_DENIED",
                    severity="error",
                    message="Permission denied while reading input file.",
                )
            ],
        )
    except OSError:
        return _build_input_error_report(
            safe_name,
            [
                _make_issue(
                    code="INPUT_READ_ERROR",
                    severity="error",
                    message="Failed to read input file.",
                )
            ],
        )

    return raw


def check_ioc_file(raw_path: str) -> dict[str, Any]:
    raw = _read_ioc(raw_path)
    if isinstance(raw, dict):
        return raw
    return check_ioc_bytes(raw, filename=_safe_filename(raw_path))


class _JsonArgumentParser(argparse.ArgumentParser):
    """ArgumentParser that emits a safe JSON error report on usage failure."""

    def error(self, message: str) -> None:
        report = _build_input_error_report(
            "",
            [
                _make_issue(
                    code="CLI_USAGE_ERROR",
                    severity="error",
                    message="Invalid command-line arguments; expected a single .ioc file path.",
                )
            ],
        )
        sys.stdout.write(json.dumps(report, indent=2, ensure_ascii=True) + "\n")
        sys.exit(EXIT_INPUT_ERROR)


def _load_ioc_entries(raw_path: str) -> tuple[str, ParseResult | None, dict[str, Any] | None]:
    safe_name = _safe_filename(raw_path)
    raw = _read_ioc(raw_path)
    if isinstance(raw, dict):
        return safe_name, None, raw
    report = check_ioc_bytes(raw, filename=safe_name)
    if report["exit_code"] == EXIT_INPUT_ERROR:
        return safe_name, None, report
    has_bom = raw.startswith(b"\xef\xbb\xbf")
    text = (raw[3:] if has_bom else raw).decode("utf-8")
    return safe_name, parse_ioc_text(text, has_utf8_bom=has_bom), report


def _is_sensitive_key(key: str) -> bool:
    return key.startswith("ProjectManager.") and key.endswith(_PATH_LIKE_PM_SUFFIXES)


def diff_ioc_files(base_path: str, target_path: str) -> dict[str, Any]:
    """Compare two .ioc files structurally after validating BOTH inputs; never hide base/target duplicates."""
    base_name, base_parsed, base_rep = _load_ioc_entries(base_path)
    if base_parsed is None and base_rep is not None:
        return base_rep
    target_name, target_parsed, target_rep = _load_ioc_entries(target_path)
    if target_parsed is None and target_rep is not None:
        return target_rep
    assert base_parsed is not None and target_parsed is not None and base_rep is not None and target_rep is not None

    base_issues = [{**item, "side": "base"} for item in base_rep.get("issues", [])]
    target_issues = [{**item, "side": "target"} for item in target_rep.get("issues", [])]
    combined_issues = base_issues + target_issues
    inputs_clean = base_rep["exit_code"] == 0 and target_rep["exit_code"] == 0

    result = dict(target_rep)
    result["upstream_hashes"] = {
        "baseline_ioc": base_rep["upstream_hashes"]["candidate_ioc"],
        "candidate_ioc": target_rep["upstream_hashes"]["candidate_ioc"],
    }
    if not inputs_clean:
        result["status"] = STATUS_CONFLICT
        result["exit_code"] = EXIT_CONFLICT
        result["issues"] = combined_issues
        result["summary"] = {
            **result.get("summary", {}),
            "issue_count": len(combined_issues),
            "base_issue_count": len(base_issues),
            "target_issue_count": len(target_issues),
        }
        result["diff"] = {
            "base_filename": base_name,
            "target_filename": target_name,
            "reliable": False,
            "blocked_by_invalid_input": True,
            "base_issue_count": len(base_issues),
            "target_issue_count": len(target_issues),
            "added_keys": [],
            "removed_keys": [],
            "changed_keys": [],
            "change_count": None,
        }
        return _seal(result)

    base_map = {e.key: e.value for e in base_parsed.entries}
    target_map = {e.key: e.value for e in target_parsed.entries}
    added = sorted(k for k in target_map if k not in base_map)
    removed = sorted(k for k in base_map if k not in target_map)
    changed: list[dict[str, Any]] = []
    for k in sorted(set(base_map) & set(target_map)):
        if base_map[k] != target_map[k]:
            sensitive = _is_sensitive_key(k)
            changed.append(
                {
                    "key": k,
                    "before": "[path omitted]" if sensitive else base_map[k],
                    "after": "[path omitted]" if sensitive else target_map[k],
                }
            )
    result["diff"] = {
        "base_filename": base_name,
        "target_filename": target_name,
        "reliable": True,
        "blocked_by_invalid_input": False,
        "base_issue_count": 0,
        "target_issue_count": 0,
        "added_keys": added,
        "removed_keys": removed,
        "changed_keys": changed,
        "change_count": len(added) + len(removed) + len(changed),
    }
    return _seal(result)


def _build_parser() -> argparse.ArgumentParser:
    parser = _JsonArgumentParser(
        prog="check_ioc.py",
        description="Read-only offline structural checker for STM32CubeMX .ioc text files.",
    )
    parser.add_argument("ioc_file", help="Path to the .ioc file to inspect (or base file with --diff).")
    parser.add_argument(
        "--diff",
        dest="diff_target",
        default=None,
        help="Optional second .ioc file to compare against ioc_file (also structurally checks target).",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        if args.diff_target is not None:
            report = diff_ioc_files(args.ioc_file, args.diff_target)
        else:
            report = check_ioc_file(args.ioc_file)
    except (OSError, UnicodeDecodeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        report = {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "read_only": True,
            "status": STATUS_INPUT_ERROR,
            "exit_code": EXIT_INPUT_ERROR,
            "issues": [{"code": "UNEXPECTED_INPUT_ERROR", "severity": "error", "message": type(exc).__name__, "lines": []}],
        }

    home_forms: list[str] = []
    for k in ("USERPROFILE", "HOME"):
        v = os.environ.get(k, "").strip().strip('"')
        if v:
            home_forms.extend((v, v.replace("\\", "/")))

    path_pat = re.compile(
        r"(?i)(?:(?<![A-Za-z0-9_])[a-z]:[\\/]|(?:\\\\|(?<!:)//)[a-z0-9_.-]+[/\\]|(?:^|[\s'\"=])/(?:home|Users|mnt|opt|usr|tmp|var|etc|root|srv|private|Volumes|Applications|data|work|workspace|builds|projects|cygdrive|media|run|lib)/)"
    )

    # Values AND keys in vendor/malformed fields can contain private project directories.
    def redact(value: Any) -> Any:
        if isinstance(value, dict):
            out: dict[str, Any] = {}
            for k, v in value.items():
                sk = str(k)
                if path_pat.search(sk) or any(h and h in sk for h in home_forms):
                    sk = "[path omitted]"
                out[sk] = redact(v)
            return out
        if isinstance(value, list):
            return [redact(v) for v in value]
        if isinstance(value, str) and (
            path_pat.search(value) or any(h and h in value for h in home_forms)
        ):
            return "[path omitted]"
        return value

    print(json.dumps(_seal(redact(report)), ensure_ascii=True))
    return int(report["exit_code"])


if __name__ == "__main__":
    sys.exit(main())
