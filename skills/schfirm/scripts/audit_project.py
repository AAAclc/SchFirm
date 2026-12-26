#!/usr/bin/env python3
"""Read-only project, CubeMX log, and build auditor for standalone SchFirm.

Runs with Python 3.11+ standard library only, including ``python -I -B -S``.
Strictly read-only: outputs sanitized JSON to stdout and never writes or modifies files.
"""

from __future__ import annotations

import argparse
import difflib
import fnmatch
import hashlib
import json
import os
import re
import shlex
import shutil
import struct
import subprocess
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

SCHEMA_VERSION = "1.0"
TOOL_NAME = "audit_project"

EXIT_OK = 0
EXIT_FAIL = 1
EXIT_BLOCKED = 2

_TEXT_EXTS = frozenset(
    {
        ".c",
        ".h",
        ".s",
        ".cpp",
        ".hpp",
        ".ioc",
        ".mk",
        ".ld",
        ".xml",
        ".cproject",
        ".project",
        ".txt",
        ".json",
        ".cmake",
        ".md",
        ".ini",
        ".cfg",
    }
)
_TEXT_NAMES = frozenset({"makefile", "objects.list", "cmakelists.txt"})
_SOURCE_EXTS = frozenset({".c", ".h", ".s", ".cpp", ".hpp"})
_STALE_EXTS = frozenset({".o", ".d", ".su", ".cyclo", ".elf", ".bin", ".hex", ".map", ".launch"})
_BUILD_INPUT_NAMES = frozenset(
    {
        "makefile",
        "sources.mk",
        "objects.mk",
        "objects.list",
        "subdir.mk",
        "cmakelists.txt",
        "cmakepresets.json",
    }
)
_USER_CODE_SCAN_EXTS = frozenset({".c", ".h", ".s", ".cpp", ".hpp"})

_UC_MARKER_RE = re.compile(r"/\*\s*USER CODE (BEGIN|END)\s+([^\r\n*]+?)\s*\*/")
_IDE_MACRO_RE = re.compile(
    r"\$\{(?:workspace_loc|project_loc|ProjDirPath|ProjName|ConfigName|eclipse_home|build_artifact|stm32cubeide_[^}]*)(?::[^}]*)?\}"
)
_QUOTED_ABS_PATH_RE = re.compile(
    r'(?i)(["\'])(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^"\'\r\n]+|(?:\\\\|(?<!:)//)[A-Za-z0-9_.-]+[/\\][^"\'\r\n]+|/(?:usr|opt|home|Users|tmp|var|etc|Applications|bin|sbin|private|mnt|Volumes|root|srv|data|work|workspace|builds|projects|cygdrive|media|run|lib)/[^"\'\r\n]*)\1'
)
_ABS_PATH_RE = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/]|(?:\\\\|(?<!:)//)[A-Za-z0-9_.-]+[/\\]|(?:^|(?<=[\s'\"=(,]))/(?:usr|opt|home|Users|tmp|var|etc|Applications|bin|sbin|private|mnt|Volumes|root|srv|data|work|workspace|builds|projects|cygdrive|media|run|lib)/)(?:[^\s\"'<>|,;)}\]]+(?:\s+[^\s\"'<>|,;)}\]]*[\\/][^\s\"'<>|,;)}\]]*)*)"
)
_LINKER_SCRIPT_OPT_RE = re.compile(
    r'-T\s*(?:"([^"\r\n]+\.ld)"|\'([^\'\r\n]+\.ld)\'|([^\s"\']+\.ld))'
)
_INCLUDE_DIR_OPT_RE = re.compile(
    r'(?:^|\s)-I\s*(?:"([^"\r\n]+)"|\'([^\'\r\n]+)\'|([^\s"\']+))'
)
_FW_NORM_RE = re.compile(r"^STM32Cube[_ ]FW[_ ]([A-Za-z0-9]+)[_ ]V?([0-9]+(?:\.[0-9]+)*)$", re.IGNORECASE)

_APP_VER_RE = re.compile(r"AppUserModelID\s*:\s*(\S+)")
_DB_CHANGE_RE = re.compile(r"Change Database Version\s*:\s*(DB\.[0-9.]+)")
_DB_PATH_RE = re.compile(r"config db path:\s*.*?(DB\.[0-9.]+/db/?)")
_GEN_CODE_RE = re.compile(r"Generated code:\s*(.+?)\s*$")
_OPT_ERR_RE = re.compile(r"\(OptionalMessage_ERROR\)\s*(.+)$")
_CODE_ENGINE_ERR_RE = re.compile(r"\[ERROR\]\s*CodeEngine:\d+")
_ANY_ERROR_RE = re.compile(r"\[ERROR\]")
_FATAL_PATTERNS = (
    re.compile(r"(?i)failed to generate"),
    re.compile(r"(?i)firmware package.*(?:missing|not found)"),
    re.compile(r"(?i)database.*(?:missing|not found)"),
    re.compile(r"(?i)cannot open.*\.ioc"),
    re.compile(r"(?i)exception in thread"),
)
_DIALOG_TIMEOUT_PATTERNS = (
    re.compile(r"(?i)timed?\s*out"),
    re.compile(r"(?i)migrate.*dialog|awaiting user input|headless.*exception"),
)
_NON_BLOCKING_TELEMETRY_RE = re.compile(r"(?i)\bAdobePublisher\b|\bAnalytics\b")

_DIAG_RE = re.compile(
    r"^(?P<file>(?:[A-Za-z]:)?[^:\r\n]+?):(?P<line>\d+)(?::(?P<col>\d+))?:\s*(?P<sev>warning|error|fatal error):\s*(?P<msg>.+?)(?:\s*\[(?P<flag>-W[^\]]+)\])?\s*$"
)
_PORTABILITY_ERR_RE = re.compile(
    r"(?i)No rule to make target|cannot open linker script|cannot find.*\.ld"
)
_MAKE_NOTHING_RE = re.compile(r"(?i)Nothing to be done for")

_FINGERPRINT_REQUIRED_KEYS = (
    "cubemx_version",
    "db_version",
    "fw_version",
    "compiler_version",
    "binutils_version",
    "cflags",
    "ldflags",
    "linker_script_sha256",
    "startup_files_sha256",
    "input_snapshot_sha256",
    "link_order",
    "objcopy_flags",
    "same_functional_input",
)


def _redact_text(text: str) -> str:
    s = text
    for env_k in ("USERPROFILE", "HOME"):
        hv = os.environ.get(env_k, "").strip().strip('"')
        if hv:
            for form in (hv, hv.replace("\\", "/")):
                if form and form in s:
                    s = s.replace(form, "<path>")
    redacted = _QUOTED_ABS_PATH_RE.sub(r"\1<path>\1", s)
    return _ABS_PATH_RE.sub("<path>", redacted)


def _redact_obj(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {_redact_text(str(k)): _redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return _redact_text(obj)
    return obj


def _detect_line_ending(text: str) -> str:
    crlf = text.count("\r\n")
    no_crlf = text.replace("\r\n", "")
    lf = no_crlf.count("\n")
    cr = no_crlf.count("\r")
    kinds = [k for k, c in (("crlf", crlf), ("lf", lf), ("cr", cr)) if c > 0]
    if not kinds:
        return "none"
    return kinds[0] if len(kinds) == 1 else "mixed"


def _classify_rel_path(rel_posix: str) -> str:
    low = rel_posix.lower()
    name = low.rsplit("/", 1)[-1]
    ext = Path(name).suffix
    if ext == ".ioc":
        return "ioc"
    if name in _BUILD_INPUT_NAMES or ext == ".ld" or name.endswith(".mk"):
        return "build_input"
    if ext in _STALE_EXTS or (ext == ".list" and name != "objects.list"):
        return "build_artifact"
    if name in (".cproject", ".project") or low.startswith(".settings/"):
        return "ide_meta"
    if low.startswith("core/"):
        return "core"
    if low.startswith("drivers/"):
        return "drivers"
    if low.startswith(("app/", "lib/", "user/", "bsp/")):
        return "business"
    return "other"


def _is_text_candidate(rel_posix: str) -> bool:
    name = rel_posix.lower().rsplit("/", 1)[-1]
    ext = Path(name).suffix
    return name in _TEXT_NAMES or ext in _TEXT_EXTS


def _extract_user_code_blocks(
    rel_posix: str, text: str
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    blocks: list[dict[str, Any]] = []
    broken: list[dict[str, Any]] = []
    occ_counter: Counter[str] = Counter()
    stack: list[tuple[str, int, int]] = []  # (tag, end_of_begin_marker, line_no)

    for m in _UC_MARKER_RE.finditer(text):
        kind = m.group(1)
        tag = m.group(2).strip()
        line_no = text.count("\n", 0, m.start()) + 1
        if kind == "BEGIN":
            stack.append((tag, m.end(), line_no))
        else:
            if not stack:
                broken.append(
                    {"path": rel_posix, "code": "unpaired_end", "tag": tag, "line": line_no}
                )
                continue
            open_tag, body_start, open_line = stack.pop()
            if open_tag != tag:
                broken.append(
                    {
                        "path": rel_posix,
                        "code": "mismatched_tag",
                        "open_tag": open_tag,
                        "close_tag": tag,
                        "open_line": open_line,
                        "close_line": line_no,
                    }
                )
                continue
            body = text[body_start : m.start()]
            norm_body = body.replace("\r\n", "\n").replace("\r", "\n")
            occ = occ_counter[tag]
            occ_counter[tag] += 1
            blocks.append(
                {
                    "path": rel_posix,
                    "tag": tag,
                    "occurrence": occ,
                    "raw_sha256": hashlib.sha256(body.encode("utf-8")).hexdigest(),
                    "normalized_eol_sha256": hashlib.sha256(norm_body.encode("utf-8")).hexdigest(),
                    "non_empty": bool(norm_body.strip()),
                }
            )
    for open_tag, _pos, open_line in stack:
        broken.append(
            {"path": rel_posix, "code": "unpaired_begin", "tag": open_tag, "line": open_line}
        )
    return blocks, broken


def snapshot_project(project_dir: Path) -> dict[str, Any]:
    """P1-05: raw-byte hash every file, explicitly decode text candidates, extract USER CODE."""
    root = project_dir.resolve()
    if not root.is_dir():
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "snapshot",
            "read_only": True,
            "status": "FAIL",
            "exit_code": EXIT_FAIL,
            "error": "project directory does not exist",
        }

    files: list[dict[str, Any]] = []
    uc_blocks: list[dict[str, Any]] = []
    broken_markers: list[dict[str, Any]] = []
    decode_errors: list[dict[str, Any]] = []
    escaped_symlinks: list[str] = []
    category_counts: Counter[str] = Counter()

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in (".git", "__pycache__"))
        for fname in sorted(filenames):
            full = Path(dirpath) / fname
            rel = full.relative_to(root).as_posix()
            if full.is_symlink():
                try:
                    resolved = full.resolve()
                    if not resolved.is_relative_to(root):
                        escaped_symlinks.append(rel)
                        continue
                except OSError:
                    escaped_symlinks.append(rel)
                    continue
            raw = full.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            cat = _classify_rel_path(rel)
            category_counts[cat] += 1

            rec: dict[str, Any] = {
                "path": rel,
                "size": len(raw),
                "sha256": sha,
                "category": cat,
                "kind": "binary",
            }
            if _is_text_candidate(rel):
                if b"\x00" in raw:
                    rec["kind"] = "text_undecodable"
                    rec["decode_error"] = "contains_nul_byte"
                    decode_errors.append({"path": rel, "error": "contains_nul_byte", "sha256": sha})
                else:
                    has_bom = raw.startswith(b"\xef\xbb\xbf")
                    payload = raw[3:] if has_bom else raw
                    try:
                        text = payload.decode("utf-8")
                        rec["kind"] = "text"
                        rec["encoding"] = "utf-8-sig" if has_bom else "utf-8"
                        rec["has_bom"] = has_bom
                        rec["line_ending"] = _detect_line_ending(text)
                        if Path(rel).suffix.lower() in _USER_CODE_SCAN_EXTS:
                            b_list, b_err = _extract_user_code_blocks(rel, text)
                            uc_blocks.extend(b_list)
                            broken_markers.extend(b_err)
                    except UnicodeDecodeError:
                        rec["kind"] = "text_undecodable"
                        rec["decode_error"] = "invalid_utf8"
                        decode_errors.append({"path": rel, "error": "invalid_utf8", "sha256": sha})
            files.append(rec)

    non_empty_uc = sum(1 for b in uc_blocks if b["non_empty"])
    tree_hasher = hashlib.sha256()
    for f in files:
        if f["category"] != "build_artifact":
            tree_hasher.update(f"{f['path']}\0{f['sha256']}\n".encode())
    tree_sha256 = tree_hasher.hexdigest()

    status = "FAIL" if (broken_markers or escaped_symlinks) else "PASS"
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": TOOL_NAME,
        "command": "snapshot",
        "read_only": True,
        "status": status,
        "exit_code": EXIT_FAIL if status == "FAIL" else EXIT_OK,
        "project_name": root.name,
        "tree_sha256": tree_sha256,
        "path_flags": {
            "has_non_ascii": any(ord(ch) > 127 for ch in str(root)),
            "has_spaces": " " in str(root),
        },
        "summary": {
            "file_count": len(files),
            "category_counts": dict(sorted(category_counts.items())),
            "user_code_block_count": len(uc_blocks),
            "user_code_nonempty_count": non_empty_uc,
            "broken_user_code_marker_count": len(broken_markers),
            "decode_error_count": len(decode_errors),
            "escaped_symlink_count": len(escaped_symlinks),
        },
        "files": files,
        "user_code_blocks": uc_blocks,
        "broken_user_code_markers": broken_markers,
        "decode_errors": decode_errors,
        "escaped_symlinks": escaped_symlinks,
    }


_HEX_DIGITS = frozenset("0123456789abcdefABCDEF")


def _unescape_ioc_properties(raw: str) -> str:
    """Unescape Java .properties / STM32CubeMX escape sequences (aligned with check_ioc.py)."""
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
            elif nxt == "u" and i + 6 <= n and all(c in _HEX_DIGITS for c in raw[i + 2 : i + 6]):
                out.append(chr(int(raw[i + 2 : i + 6], 16)))
                i += 6
            else:
                out.append(nxt)
                i += 2
        else:
            out.append(ch)
            i += 1
    return "".join(out)


def _split_ioc_kv(logical_line: str) -> tuple[str, str] | None:
    """Split a logical .ioc properties line into unescaped (key, value) respecting escaped delimiters."""
    n = len(logical_line)
    i = 0
    key_tokens: list[tuple[str, bool]] = []
    sep_pos = -1
    while i < n:
        ch = logical_line[i]
        if ch == "\\" and i + 1 < n:
            if logical_line[i + 1] == "u" and i + 6 <= n and all(c in _HEX_DIGITS for c in logical_line[i + 2 : i + 6]):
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
    key = _unescape_ioc_properties(raw_key).strip()
    val = _unescape_ioc_properties(logical_line[sep_pos + 1 :].lstrip(" \t\f")).strip()
    return (key, val) if key else None


def _parse_ioc_logical(path: Path) -> tuple[dict[str, str], list[str], list[str]]:
    """Parse .ioc logical key-value pairs with continuation/escape handling and duplicate-key detection."""
    raw = path.read_bytes()
    if b"\x00" in raw:
        raise ValueError("contains_nul_byte")
    text = (raw[3:] if raw.startswith(b"\xef\xbb\xbf") else raw).decode("utf-8", errors="strict")
    lines = text.splitlines()
    out: dict[str, str] = {}
    dup_keys: list[str] = []
    dup_seen: set[str] = set()
    parse_errors: list[str] = []
    idx = 0
    total = len(lines)
    while idx < total:
        raw_ln = lines[idx]
        stripped = raw_ln.lstrip(" \t\f")
        if not stripped or stripped.startswith(("#", "!")):
            idx += 1
            continue
        start_ln = idx + 1
        buf = stripped
        while True:
            bs = 0
            j = len(buf) - 1
            while j >= 0 and buf[j] == "\\":
                bs += 1
                j -= 1
            if bs % 2 == 1 and idx + 1 < total:
                buf = buf[:-1] + lines[idx + 1].lstrip(" \t\f")
                idx += 1
            else:
                break
        kv = _split_ioc_kv(buf)
        if kv is None:
            parse_errors.append(f"line_{start_ln}_missing_delimiter")
        else:
            k, v = kv
            if k in out and k not in dup_seen:
                dup_seen.add(k)
                dup_keys.append(k)
            out[k] = v
        idx += 1
    return out, sorted(dup_keys), parse_errors


def _parse_simple_ioc(path: Path) -> dict[str, str]:
    kv, _, _ = _parse_ioc_logical(path)
    return kv


def _norm_fw_pair(raw: str) -> tuple[str, str] | None:
    m = _FW_NORM_RE.match(raw.strip().replace(" ", "_"))
    if not m:
        return None
    return m.group(1).upper(), m.group(2)


def _extract_make_subdirs(sources_mk: Path) -> list[str]:
    text = sources_mk.read_text(encoding="utf-8", errors="ignore")
    subdirs: list[str] = []
    in_block = False
    for raw_ln in text.splitlines():
        ln = raw_ln.strip()
        if ln.startswith("SUBDIRS"):
            in_block = True
            after = ln.split(":=", 1)[1] if ":=" in ln else ""
            if after.strip().rstrip("\\").strip():
                subdirs.extend(after.rstrip("\\").split())
            if not ln.endswith("\\"):
                in_block = False
            continue
        if in_block:
            cleaned = ln.rstrip("\\").strip()
            if cleaned:
                subdirs.extend(cleaned.split())
            if not ln.endswith("\\"):
                in_block = False
    return [d.strip().strip("/").replace("\\", "/") for d in subdirs if d.strip()]


def _extract_cproject_source_entries(
    cproject: Path, *, build_config: str = "Debug"
) -> tuple[list[tuple[str, list[str]]], bool]:
    """Parse .cproject <sourceEntries> for the target configuration, returning ([(root, exclusions)], parsed)."""
    if not cproject.is_file():
        return [], False
    try:
        tree = ET.fromstring(cproject.read_text(encoding="utf-8", errors="ignore"))
    except ET.ParseError:
        # Fallback regex extraction if XML is partial
        exclusions: list[str] = []
        for m in re.finditer(r'excluding="([^"]+)"', cproject.read_text(encoding="utf-8", errors="ignore")):
            exclusions.extend(p.strip().strip("/").replace("\\", "/") for p in m.group(1).split("|") if p.strip())
        return [], False

    target_entries: list[tuple[str, list[str]]] = []
    fallback_entries: list[tuple[str, list[str]]] = []

    def _read_entries(parent: ET.Element) -> list[tuple[str, list[str]]]:
        found: list[tuple[str, list[str]]] = []
        for se in parent.findall(".//sourceEntries"):
            for ent in se.findall("entry"):
                if ent.attrib.get("kind") != "sourcePath":
                    continue
                name = ent.attrib.get("name", "").strip().strip("/").replace("\\", "/")
                raw_ex = ent.attrib.get("excluding", "")
                ex_list = [
                    p.strip().strip("/").replace("\\", "/")
                    for p in raw_ex.split("|")
                    if p.strip()
                ]
                found.append((name, ex_list))
        return found

    for cfg in tree.findall(".//configuration"):
        cname = cfg.attrib.get("name", "")
        entries = _read_entries(cfg)
        if not entries:
            continue
        if cname.lower() == build_config.lower():
            target_entries = entries
            break
        if not fallback_entries:
            fallback_entries = entries

    if target_entries:
        return target_entries, True
    if fallback_entries:
        return fallback_entries, True
    all_entries = _read_entries(tree)
    return all_entries, bool(all_entries)


def _is_source_excluded(rel_src: str, entry_root: str, exclusions: list[str]) -> bool:
    rel_under = rel_src[len(entry_root) + 1 :] if entry_root and rel_src.startswith(entry_root + "/") else rel_src
    for pattern in exclusions:
        pat = pattern.strip().strip("/")
        if not pat:
            continue
        # Match against entry-relative path and project-relative path (exact, directory prefix, or glob)
        for candidate in (rel_under, rel_src):
            if candidate == pat or candidate.startswith(pat + "/"):
                return True
            if fnmatch.fnmatch(candidate, pat) or fnmatch.fnmatch(candidate, pat + "/*"):
                return True
    return False


def _extract_subdir_mk_objects(config_dir: Path) -> tuple[set[str], bool]:
    """Parse OBJS += entries from Debug/**/subdir.mk."""
    subdir_files = sorted(config_dir.rglob("subdir.mk"))
    if not subdir_files:
        return set(), False
    objs: set[str] = set()
    for sf in subdir_files:
        text = sf.read_text(encoding="utf-8", errors="ignore")
        in_objs = False
        for raw_ln in text.splitlines():
            ln = raw_ln.strip()
            if ln.startswith("OBJS"):
                in_objs = True
                after = ln.split("+=", 1)[1] if "+=" in ln else (ln.split(":=", 1)[1] if ":=" in ln else "")
                for tok in after.rstrip("\\").split():
                    t = tok.strip().strip('"').strip("'").replace("\\", "/").removeprefix("./")
                    if t.endswith(".o"):
                        objs.add(t)
                if not ln.endswith("\\"):
                    in_objs = False
                continue
            if in_objs:
                cleaned = ln.rstrip("\\").strip()
                if cleaned:
                    for tok in cleaned.split():
                        t = tok.strip().strip('"').strip("'").replace("\\", "/").removeprefix("./")
                        if t.endswith(".o"):
                            objs.add(t)
                if not ln.endswith("\\"):
                    in_objs = False
    return objs, True


def preflight_project(
    project_dir: Path,
    *,
    env_json: Path | None = None,
    ioc_name: str | None = None,
    build_config: str = "Debug",
) -> dict[str, Any]:
    """V03 & V04 preflight: CubeMX compatibility + build portability & independent makefile sync."""
    root = project_dir.resolve()
    if not root.is_dir():
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "preflight",
            "read_only": True,
            "status": "FAIL",
            "exit_code": EXIT_FAIL,
            "error": "project directory does not exist",
        }

    ioc_files = sorted(root.glob("*.ioc"))
    ioc_meta: dict[str, Any] = {}
    compat_flags: dict[str, Any] = {
        "env_check_status": "unknown",
        "version_drift_detected": False,
        "migration_dialog_risk": False,
        "missing_matching_db": None,
        "missing_matching_firmware": None,
        "upgrade_or_download_required": None,
        "unreviewed_generation_hooks": [],
        "keep_user_code_disabled": False,
        "drivers_present_in_project": (root / "Drivers").is_dir(),
        "notes": [],
    }

    gen_reasons: list[str] = []
    gen_hard_blocked = False
    gen_failed = False
    selected_ioc: Path | None = None

    if ioc_name is not None:
        raw_ioc = Path(ioc_name)
        if raw_ioc.is_absolute() or ".." in raw_ioc.parts:
            gen_failed = True
            gen_reasons.append("invalid_ioc_path_outside_project")
        else:
            cand = root / raw_ioc
            try:
                resolved_cand = cand.resolve()
                if not resolved_cand.is_relative_to(root):
                    gen_failed = True
                    gen_reasons.append("ioc_symlink_escape")
                elif not resolved_cand.is_file():
                    gen_hard_blocked = True
                    gen_reasons.append("specified_ioc_not_found")
                else:
                    selected_ioc = resolved_cand
            except OSError:
                gen_failed = True
                gen_reasons.append("specified_ioc_unreadable")
    elif len(ioc_files) == 0:
        gen_hard_blocked = True
        gen_reasons.append("missing_ioc_file")
    elif len(ioc_files) > 1:
        gen_hard_blocked = True
        gen_reasons.append(
            f"ambiguous_multiple_ioc_files:{','.join(p.name for p in ioc_files)}"
        )
    else:
        selected_ioc = ioc_files[0]

    decode_errors: list[dict[str, Any]] = []
    build_hard_blocked = False

    if selected_ioc is not None:
        try:
            kv = _parse_simple_ioc(selected_ioc)
        except (UnicodeDecodeError, ValueError) as exc:
            raw_ioc = selected_ioc.read_bytes()
            err_kind = "contains_nul_byte" if isinstance(exc, ValueError) else "invalid_utf8"
            decode_errors.append(
                {
                    "path": selected_ioc.relative_to(root).as_posix(),
                    "error": err_kind,
                    "sha256": hashlib.sha256(raw_ioc).hexdigest(),
                }
            )
            gen_hard_blocked = True
            gen_reasons.append(f"required_text_undecodable:{selected_ioc.relative_to(root).as_posix()}")
            kv = {}
        except OSError as exc:
            gen_failed = True
            gen_reasons.append(f"ioc_decode_or_read_error:{type(exc).__name__}")
            kv = {}
        if kv:
            ioc_meta = {
                "ioc_filename": selected_ioc.name,
                "mxcube_version": kv.get("MxCube.Version") or None,
                "mxdb_version": kv.get("MxDb.Version") or None,
                "firmware_package": kv.get("ProjectManager.FirmwarePackage") or None,
                "target_toolchain": kv.get("ProjectManager.TargetToolchain") or None,
                "ask_for_migrate": kv.get("ProjectManager.AskForMigrate", "").lower() == "true",
                "keep_user_code": kv.get("ProjectManager.KeepUserCode", "").lower() != "false",
                "library_copy": kv.get("ProjectManager.LibraryCopy") or None,
                "delete_previous": kv.get("ProjectManager.DeletePrevious") or None,
            }
            compat_flags["keep_user_code_disabled"] = not ioc_meta["keep_user_code"]
            if compat_flags["keep_user_code_disabled"]:
                gen_failed = True
                gen_reasons.append("keep_user_code_disabled")
            for hook_key in ("ProjectManager.UAScriptBeforePath", "ProjectManager.UAScriptAfterPath"):
                if kv.get(hook_key, "").strip():
                    compat_flags["unreviewed_generation_hooks"].append(hook_key)
        elif not gen_failed and not gen_hard_blocked:
            gen_failed = True
            gen_reasons.append("ioc_empty_or_no_entries")

    if env_json is not None:
        env_data: Any = _JSON_LOAD_ERR
        if not env_json.is_file():
            compat_flags["env_check_status"] = "invalid"
            gen_hard_blocked = True
            gen_reasons.append("env_json_not_found")
        else:
            try:
                env_data = json.loads(env_json.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                compat_flags["env_check_status"] = "invalid"
                gen_hard_blocked = True
                gen_reasons.append("env_json_invalid_json")
        if env_data is not _JSON_LOAD_ERR:
            if not isinstance(env_data, dict):
                compat_flags["env_check_status"] = "invalid"
                gen_hard_blocked = True
                gen_reasons.append("invalid_or_empty_env_json")
            else:
                tools = env_data.get("tools")
                if (
                    not isinstance(tools, dict)
                    or not isinstance(tools.get("stm32cubemx"), dict)
                    or not isinstance(tools.get("stm32cube_firmware"), dict)
                ):
                    compat_flags["env_check_status"] = "invalid"
                    gen_hard_blocked = True
                    gen_reasons.append("invalid_or_empty_env_json")
                else:
                    mx = tools["stm32cubemx"]
                    fw = tools["stm32cube_firmware"]
                    raw_dbs = fw.get("databases")
                    raw_pkgs = fw.get("packages")
                    if (raw_dbs is not None and not isinstance(raw_dbs, list)) or (
                        raw_pkgs is not None
                        and (not isinstance(raw_pkgs, list) or not all(isinstance(p, dict) for p in raw_pkgs))
                    ):
                        compat_flags["env_check_status"] = "invalid"
                        gen_hard_blocked = True
                        gen_reasons.append("invalid_env_json_field_types")
                    else:
                        compat_flags["env_check_status"] = "evaluated"
                        mx_state = str(mx.get("state") or "").lower()
                        mx_status = str(mx.get("status") or "").upper()
                        mx_probe = mx.get("launch_probe")
                        caps_obj = env_data.get("capabilities")
                        cap_mx = (
                            caps_obj.get("cubemx_generate")
                            if isinstance(caps_obj, dict) and isinstance(caps_obj.get("cubemx_generate"), dict)
                            else None
                        )
                        if mx_state == "not_found" or mx_status == "NOT_FOUND":
                            gen_hard_blocked = True
                            gen_reasons.append("stm32cubemx_not_found_in_env")
                        elif (
                            isinstance(mx_probe, dict)
                            and mx_probe.get("attempted") is True
                            and mx_probe.get("kind") != "ok"
                        ):
                            gen_hard_blocked = True
                            gen_reasons.append(f"stm32cubemx_probe_failed:{mx_probe.get('kind')}")
                        elif cap_mx is not None and str(cap_mx.get("status") or "").lower() in ("blocked", "missing"):
                            gen_hard_blocked = True
                            gen_reasons.append("cubemx_generate_capability_unavailable")
                        bin_ver = mx.get("binary_version")
                        reg_ver = mx.get("registered_version")
                        bundled_db = mx.get("bundled_db_version")
                        avail_dbs = {str(x) for x in (raw_dbs or []) if isinstance(x, str)}
                        if isinstance(bundled_db, str) and bundled_db:
                            avail_dbs.add(bundled_db)
                        avail_pkgs = list(raw_pkgs or [])

                        if mx.get("version_mismatch") or (bin_ver and "-RC" in str(bin_ver).upper()):
                            compat_flags["version_drift_detected"] = True
                        ioc_ver = ioc_meta.get("mxcube_version")
                        actual_mx_ver = bin_ver or reg_ver
                        if ioc_ver and actual_mx_ver and str(actual_mx_ver) != str(ioc_ver):
                            compat_flags["version_drift_detected"] = True
                            compat_flags["migration_dialog_risk"] = True
                        ioc_db = ioc_meta.get("mxdb_version")
                        if ioc_db:
                            compat_flags["missing_matching_db"] = ioc_db not in avail_dbs
                        ioc_fw = ioc_meta.get("firmware_package")
                        if ioc_fw:
                            want = _norm_fw_pair(ioc_fw)
                            matched_fw = any(
                                want is not None
                                and str(p.get("family", "")).upper() == want[0]
                                and p.get("version") == want[1]
                                and p.get("has_drivers")
                                for p in avail_pkgs
                            )
                            compat_flags["missing_matching_firmware"] = not matched_fw
                            if not matched_fw and compat_flags["drivers_present_in_project"]:
                                compat_flags["notes"].append(
                                    "In-project Drivers/ may suffice to build existing source, but does not prove CubeMX regeneration support."
                                )
                        compat_flags["upgrade_or_download_required"] = bool(
                            compat_flags["missing_matching_db"]
                            or compat_flags["missing_matching_firmware"]
                        )
                        for key in ("missing_matching_db", "missing_matching_firmware"):
                            if compat_flags[key]:
                                gen_hard_blocked = True
                                gen_reasons.append(key)
    else:
        compat_flags["notes"].append(
            "No --env-json provided; local CubeMX/DB/FW compatibility remains unknown."
        )
        gen_reasons.append("env_json_not_provided")

    # V04 Build portability checks
    build_issues: list[dict[str, Any]] = []
    stale_artifacts: list[str] = []
    uses_unix_rm = False

    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in (".git", "__pycache__"))
        for fname in sorted(filenames):
            full = Path(dirpath) / fname
            rel = full.relative_to(root).as_posix()
            cat = _classify_rel_path(rel)
            if cat == "build_artifact":
                stale_artifacts.append(rel)
            elif (
                rel.startswith(("Core/", "Drivers/", "Middlewares/", "APP/", "Lib/", "User/", "Bsp/"))
                and full.suffix.lower() in _USER_CODE_SCAN_EXTS
            ):
                try:
                    raw_src = full.read_bytes()
                    if b"\x00" in raw_src:
                        decode_errors.append(
                            {
                                "path": rel,
                                "error": "contains_nul_byte",
                                "sha256": hashlib.sha256(raw_src).hexdigest(),
                            }
                        )
                        gen_hard_blocked = True
                        build_hard_blocked = True
                        gen_reasons.append(f"required_text_undecodable:{rel}")
                    else:
                        payload_src = raw_src[3:] if raw_src.startswith(b"\xef\xbb\xbf") else raw_src
                        payload_src.decode("utf-8", errors="strict")
                except UnicodeDecodeError:
                    decode_errors.append(
                        {
                            "path": rel,
                            "error": "invalid_utf8",
                            "sha256": hashlib.sha256(raw_src).hexdigest(),
                        }
                    )
                    gen_hard_blocked = True
                    build_hard_blocked = True
                    gen_reasons.append(f"required_text_undecodable:{rel}")
                except OSError:
                    pass

    if stale_artifacts:
        build_issues.append(
            {
                "code": "STALE_BUILD_ARTIFACTS_PRESENT",
                "severity": "warning",
                "detail": f"Found {len(stale_artifacts)} pre-existing build artifacts; clean before building.",
            }
        )

    config_dir = root / build_config
    scan_files: list[Path] = []
    for pattern in (
        f"{build_config}/makefile",
        f"{build_config}/objects.list",
        "Makefile",
        "CMakeLists.txt",
        "CMakePresets.json",
        ".cproject",
    ):
        cand = root / pattern
        if cand.is_file():
            scan_files.append(cand)
    if config_dir.is_dir():
        scan_files.extend(sorted(config_dir.rglob("subdir.mk")))

    has_build_config = any(
        (root / rel).is_file()
        for rel in (f"{build_config}/makefile", "Makefile", "CMakeLists.txt")
    )

    makefile_refs_objects_list = False
    included_subdir_mks: list[str] = []
    for bfile in scan_files:
        rel = bfile.relative_to(root).as_posix()
        try:
            raw_bf = bfile.read_bytes()
            if b"\x00" in raw_bf:
                raise ValueError("contains_nul_byte")
            payload_bf = raw_bf[3:] if raw_bf.startswith(b"\xef\xbb\xbf") else raw_bf
            text = payload_bf.decode("utf-8", errors="strict")
        except (UnicodeDecodeError, ValueError) as exc:
            err_kind = "contains_nul_byte" if isinstance(exc, ValueError) else "invalid_utf8"
            decode_errors.append(
                {
                    "path": rel,
                    "error": err_kind,
                    "sha256": hashlib.sha256(raw_bf).hexdigest(),
                }
            )
            build_hard_blocked = True
            build_issues.append(
                {
                    "code": "REQUIRED_TEXT_UNDECODABLE",
                    "severity": "blocked",
                    "file": rel,
                    "detail": "Build configuration file is not valid UTF-8 text.",
                }
            )
            continue
        except OSError:
            continue
        if rel.lower().endswith("makefile"):
            if "objects.list" in text:
                makefile_refs_objects_list = True
            for inc_m in re.finditer(r"(?m)^\s*-?include\s+([^\r\n#]+subdir\.mk)\s*$", text):
                inc_rel = inc_m.group(1).strip().strip('"').strip("'").replace("\\", "/")
                if inc_rel and not _ABS_PATH_RE.search(inc_rel):
                    included_subdir_mks.append(inc_rel)
        # Resolve relative paths from the build configuration's actual working directory (e.g. Debug/ for Debug/**/subdir.mk)
        work_dir = config_dir if rel.startswith(f"{build_config}/") else bfile.parent
        for idx, ln in enumerate(text.splitlines(), start=1):
            if "RM := rm -rf" in ln or "RM:=rm -rf" in ln:
                uses_unix_rm = True
            # Strip recognized Eclipse/CubeIDE macros (e.g., ${workspace_loc:/proj}/Debug) before absolute-path scan
            macro_stripped = _IDE_MACRO_RE.sub("", ln)
            if _ABS_PATH_RE.search(macro_stripped):
                build_issues.append(
                    {
                        "code": "ABSOLUTE_PATH_IN_BUILD_FILE",
                        "severity": "error",
                        "file": rel,
                        "line": idx,
                        "detail": "Build configuration contains a machine-specific absolute path.",
                    }
                )
            for m_ld in _LINKER_SCRIPT_OPT_RE.finditer(ln):
                ld_ref = m_ld.group(1) or m_ld.group(2) or m_ld.group(3) or ""
                if not ld_ref or "${" in ld_ref or "$(" in ld_ref:
                    continue
                if not _ABS_PATH_RE.search(ld_ref) and not (work_dir / ld_ref).is_file():
                    build_issues.append(
                        {
                            "code": "MISSING_LINKER_SCRIPT",
                            "severity": "error",
                            "file": rel,
                            "line": idx,
                            "detail": f"Referenced linker script '{ld_ref}' does not exist relative to {work_dir.name}/.",
                        }
                    )
            for m_inc in _INCLUDE_DIR_OPT_RE.finditer(ln):
                inc_ref = m_inc.group(1) or m_inc.group(2) or m_inc.group(3) or ""
                if not inc_ref or "${" in inc_ref or "$(" in inc_ref:
                    continue
                if not _ABS_PATH_RE.search(inc_ref) and not (work_dir / inc_ref).is_dir():
                    build_issues.append(
                        {
                            "code": "MISSING_INCLUDE_DIR",
                            "severity": "error",
                            "file": rel,
                            "line": idx,
                            "detail": f"Referenced include path '{inc_ref}' does not exist relative to {work_dir.name}/.",
                        }
                    )

    # Independent expected source set vs objects.list AND subdir.mk (R1-P0-01)
    sync_info: dict[str, Any] = {
        "checked": False,
        "source_basis": None,
        "out_of_sync": False,
        "missing_from_objects_list": [],
        "dangling_in_objects_list": [],
        "missing_from_subdir_mk": [],
        "dangling_in_subdir_mk": [],
    }
    sources_mk = config_dir / "sources.mk"
    objects_list = config_dir / "objects.list"
    if makefile_refs_objects_list and not objects_list.is_file():
        build_issues.append(
            {
                "code": "MISSING_OBJECTS_LIST",
                "severity": "error",
                "file": f"{build_config}/objects.list",
                "detail": f"Makefile references objects.list but {build_config}/objects.list is missing.",
            }
        )
    for inc_rel in sorted(set(included_subdir_mks)):
        if not (config_dir / inc_rel).is_file():
            build_issues.append(
                {
                    "code": "MISSING_SUBDIR_MK",
                    "severity": "error",
                    "file": f"{build_config}/{inc_rel}",
                    "detail": f"Makefile includes '{inc_rel}' but {build_config}/{inc_rel} is missing.",
                }
            )
    if objects_list.is_file() and (sources_mk.is_file() or (root / ".cproject").is_file()):
        sync_info["checked"] = True
        cproj_entries, has_cproj_entries = _extract_cproject_source_entries(
            root / ".cproject", build_config=build_config
        )
        expected_objs: dict[str, str] = {}
        compilable_exts = {".c", ".s", ".cpp"}

        if has_cproj_entries:
            sync_info["source_basis"] = "cproject_source_entries"
            for entry_root, exclusions in cproj_entries:
                scan_root = root / entry_root if entry_root else root
                if not scan_root.is_dir():
                    continue
                for dp, dns, fns in os.walk(scan_root):
                    dns[:] = sorted(
                        d
                        for d in dns
                        if d not in (".git", "__pycache__", build_config, "Release", "Debug")
                    )
                    for fn in sorted(fns):
                        p = Path(dp) / fn
                        if p.suffix.lower() not in compilable_exts:
                            continue
                        rel_src = p.relative_to(root).as_posix()
                        if _is_source_excluded(rel_src, entry_root, exclusions):
                            continue
                        obj_rel = p.with_suffix(".o").relative_to(root).as_posix()
                        expected_objs[obj_rel] = rel_src
        elif sources_mk.is_file():
            sync_info["source_basis"] = "sources_mk_subdirs"
            subdirs = _extract_make_subdirs(sources_mk)
            # Walk both listed subdirs and any nested non-excluded subdirs under top-level source roots
            walk_roots: set[str] = set()
            for sub in subdirs:
                top = sub.split("/", 1)[0]
                if top in ("Core", "APP", "Lib", "User", "Bsp", "Src"):
                    walk_roots.add(top)
                else:
                    walk_roots.add(sub)
            for wr in sorted(walk_roots):
                sdir = root / wr
                if not sdir.is_dir():
                    continue
                for dp, dns, fns in os.walk(sdir):
                    dns[:] = sorted(d for d in dns if d not in (".git", "__pycache__", build_config, "Release", "Debug"))
                    for fn in sorted(fns):
                        p = Path(dp) / fn
                        if p.suffix.lower() not in compilable_exts:
                            continue
                        rel_src = p.relative_to(root).as_posix()
                        obj_rel = p.with_suffix(".o").relative_to(root).as_posix()
                        expected_objs[obj_rel] = rel_src

        listed_objs: set[str] = set()
        for ln in objects_list.read_text(encoding="utf-8", errors="ignore").splitlines():
            tok = ln.strip().strip('"').strip("'").replace("\\", "/").removeprefix("./")
            if tok:
                listed_objs.add(tok)

        missing_objs = sorted(obj for obj in expected_objs if obj not in listed_objs)
        dangling_objs = sorted(obj for obj in listed_objs if obj not in expected_objs)
        sync_info["missing_from_objects_list"] = [expected_objs[o] for o in missing_objs]
        sync_info["dangling_in_objects_list"] = dangling_objs

        subdir_objs, has_subdir_mk = _extract_subdir_mk_objects(config_dir)
        missing_sub: list[str] = []
        dangling_sub: list[str] = []
        if has_subdir_mk:
            missing_sub = sorted(obj for obj in expected_objs if obj not in subdir_objs)
            dangling_sub = sorted(obj for obj in subdir_objs if obj not in expected_objs)
            sync_info["missing_from_subdir_mk"] = [expected_objs[o] for o in missing_sub]
            sync_info["dangling_in_subdir_mk"] = dangling_sub

        if missing_objs or dangling_objs or missing_sub or dangling_sub:
            sync_info["out_of_sync"] = True
            build_issues.append(
                {
                    "code": "STATIC_MAKEFILE_OUT_OF_SYNC",
                    "severity": "error",
                    "detail": (
                        f"Static build rules out of sync with source tree "
                        f"(missing_objects_list={len(missing_objs)}, dangling_objects_list={len(dangling_objs)}, "
                        f"missing_subdir_mk={len(missing_sub)}, dangling_subdir_mk={len(dangling_sub)})."
                    ),
                }
            )

    # Separate generation vs existing-source build verdicts
    if gen_failed:
        gen_status = "FAIL"
    elif gen_hard_blocked or compat_flags["env_check_status"] == "unknown":
        gen_status = "BLOCKED"
    elif compat_flags["unreviewed_generation_hooks"] or compat_flags["migration_dialog_risk"]:
        gen_status = "CONDITIONAL_PASS"
        if compat_flags["unreviewed_generation_hooks"]:
            gen_reasons.append("unreviewed_generation_hooks")
        if compat_flags["migration_dialog_risk"]:
            gen_reasons.append("migration_dialog_risk")
    else:
        gen_status = "PASS"

    build_reasons: list[str] = []
    has_build_error = any(i["severity"] == "error" for i in build_issues)
    has_build_warn = any(i["severity"] == "warning" for i in build_issues)
    if has_build_error:
        build_status = "FAIL"
        build_reasons.extend(sorted({i["code"] for i in build_issues if i["severity"] == "error"}))
    elif build_hard_blocked:
        build_status = "BLOCKED"
        build_reasons.extend(
            sorted({f"required_text_undecodable:{d['path']}" for d in decode_errors})
            or ["required_text_undecodable"]
        )
    elif not has_build_config:
        build_status = "BLOCKED"
        build_reasons.append("no_build_configuration_found")
    elif has_build_warn:
        build_status = "CONDITIONAL_PASS"
        build_reasons.extend(sorted({i["code"] for i in build_issues if i["severity"] == "warning"}))
    else:
        build_status = "PASS"

    # Top-level verdict combining both dimensions cleanly
    if gen_status == "FAIL" or build_status == "FAIL":
        status = "FAIL"
        out_rc = EXIT_FAIL
    elif gen_hard_blocked or build_hard_blocked:
        status = "BLOCKED"
        out_rc = EXIT_BLOCKED
    elif gen_status in ("BLOCKED", "CONDITIONAL_PASS") or build_status in ("BLOCKED", "CONDITIONAL_PASS"):
        status = "CONDITIONAL_PASS"
        out_rc = EXIT_OK
    else:
        status = "PASS"
        out_rc = EXIT_OK

    return _redact_obj(
        {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "preflight",
            "read_only": True,
            "status": status,
            "exit_code": out_rc,
            "project_name": root.name,
            "path_flags": {
                "has_non_ascii": any(ord(ch) > 127 for ch in str(root)),
                "has_spaces": " " in str(root),
            },
            "generation_preflight": {"status": gen_status, "reasons": gen_reasons},
            "build_existing_source_preflight": {"status": build_status, "reasons": build_reasons},
            "ioc_metadata": ioc_meta,
            "compatibility": compat_flags,
            "decode_errors": decode_errors,
            "build_portability": {
                "uses_unix_rm_clean": uses_unix_rm,
                "stale_artifacts": stale_artifacts,
                "static_makefile_sync": sync_info,
                "issues": build_issues,
            },
        }
    )


_PLACEHOLDER_PREFIX_RE = re.compile(r"^<[^<>]+>[\\/]+")


def _resolve_gen_rel_path(
    raw_target: str, project_dir: Path | None
) -> tuple[str | None, str | None]:
    """D3: Verify generated-file ownership relative to project_dir BEFORE redacting to a safe relative path."""
    raw_s = raw_target.strip().strip('"').strip("'")
    if not raw_s:
        return None, "empty_generated_path"

    # Synthetic placeholder prefix such as `<proj>/Core/Src/usart.c` or `<test>\Core\Src\main.c`
    m_ph = _PLACEHOLDER_PREFIX_RE.match(raw_s)
    if m_ph:
        rest = raw_s[m_ph.end() :].replace("\\", "/")
        if project_dir is not None and project_dir.is_dir():
            rel_ok, err = _validate_safe_rel_path(rest, project_dir.resolve())
            if err or rel_ok is None:
                return None, f"unsafe_generated_path:{err}"
            return rel_ok, None
        parts = [p for p in rest.split("/") if p and p != "."]
        if not parts or rest.startswith("/") or re.match(r"^[A-Za-z]:", rest) or any(p == ".." for p in parts):
            return None, "unsafe_generated_path"
        return "/".join(parts), None

    is_abs = (
        raw_s.startswith(("/", "\\"))
        or bool(re.match(r"^[A-Za-z]:[\\/]", raw_s))
    )
    if is_abs:
        if project_dir is not None and project_dir.is_dir():
            proj_res = project_dir.resolve()
            # Normalize UNC / drive paths consistently on Windows & POSIX without touching external files
            cand_path = Path(raw_s)
            try:
                cand_res = cand_path.resolve(strict=False)
            except OSError:
                return None, "outside_project_root"
            norm_proj = os.path.normcase(str(proj_res)).rstrip("\\/")
            norm_cand = os.path.normcase(str(cand_res))
            sep_char = os.sep
            if norm_cand == norm_proj or not norm_cand.startswith(norm_proj + sep_char):
                return None, "outside_project_root"
            tail_raw = str(cand_res)[len(str(proj_res).rstrip("\\/")) + 1 :]
            rel_posix = tail_raw.replace("\\", "/")
            rel_ok, err = _validate_safe_rel_path(rel_posix, proj_res)
            if err or rel_ok is None:
                return None, f"unsafe_generated_path:{err}"
            return rel_ok, None
        # Standalone log parsing without --project-dir retains redacted relative fallback
        return _sanitize_gen_rel_path(raw_s), None

    # Plain relative path
    norm_rel = raw_s.replace("\\", "/")
    if project_dir is not None and project_dir.is_dir():
        rel_ok, err = _validate_safe_rel_path(norm_rel, project_dir.resolve())
        if err or rel_ok is None:
            return None, f"unsafe_generated_path:{err}"
        return rel_ok, None
    parts = [p for p in norm_rel.split("/") if p and p != "."]
    if not parts or any(p == ".." for p in parts):
        return None, "unsafe_generated_path"
    return "/".join(parts), None


def _sanitize_gen_rel_path(raw_target: str) -> str:
    norm = raw_target.strip().replace("\\", "/")
    for anchor in (
        "Core/",
        "Drivers/",
        "Middlewares/",
        "MXTmpFiles/",
        "FATFS/",
        "USB_DEVICE/",
        "USB_HOST/",
        "LWIP/",
        "TouchGFX/",
        "APP/",
        "Lib/",
    ):
        idx = norm.find(anchor)
        if idx != -1:
            return norm[idx:]
    parts = [p for p in norm.split("/") if p and not re.match(r"^[A-Za-z]:$", p)]
    if len(parts) >= 2:
        return "/".join(parts[-2:])
    return parts[-1] if parts else ""


def _cproject_functional_signature(path: Path) -> dict[str, Any] | None:
    """Extract build-affecting options/sourceEntries from .cproject, ignoring benign CubeMX Defaults metadata."""
    try:
        tree = ET.fromstring(path.read_text(encoding="utf-8", errors="strict"))
    except (OSError, UnicodeDecodeError, ET.ParseError):
        return None
    options: list[tuple[str, str, str, tuple[str, ...]]] = []
    for opt in tree.findall(".//option"):
        name = opt.attrib.get("name", "")
        sc = opt.attrib.get("superClass", "")
        # CubeMX refreshes its benign generator "Defaults" option string without altering build flags
        if name == "Defaults" or sc.endswith(".option.defaults"):
            continue
        val = opt.attrib.get("value", "")
        list_vals = tuple(
            sorted(lv.attrib.get("value", "") for lv in opt.findall("listOptionValue"))
        )
        options.append((name, sc, val, list_vals))
    src_entries: list[tuple[str, str]] = []
    for ent in tree.findall(".//sourceEntries/entry"):
        src_entries.append((ent.attrib.get("name", ""), ent.attrib.get("excluding", "")))
    builders = sorted(b.attrib.get("buildPath", "") for b in tree.findall(".//builder"))
    return {
        "options": sorted(options),
        "source_entries": sorted(src_entries),
        "builders": builders,
    }


def _benign_control_ioc_key(key: str, extra_allowed: set[str]) -> bool:
    if key in extra_allowed:
        return True
    if key.startswith("PCC."):
        return True
    return key in {"ProjectManager.FreePinsContext", "isbadioc"}


def _validate_safe_rel_path(raw: Any, root: Path) -> tuple[str | None, str | None]:
    """Validate that a manifest path is a non-empty relative path contained inside root."""
    if not isinstance(raw, str) or not raw.strip():
        return None, "empty_or_non_string_path"
    norm = raw.strip().replace("\\", "/")
    if norm.startswith("/") or re.match(r"^[A-Za-z]:", norm):
        return None, "absolute_path_forbidden"
    parts = [pt for pt in norm.split("/") if pt and pt != "."]
    if not parts or any(pt == ".." for pt in parts):
        return None, "path_traversal_forbidden"
    rel = "/".join(parts)
    cand = root / rel
    try:
        resolved = cand.resolve()
        if not resolved.is_relative_to(root.resolve()):
            return None, "symlink_escape_forbidden"
    except OSError:
        return None, "path_resolution_error"
    return rel, None


def _strip_c_comments_strings_and_dead_if0(text: str) -> tuple[str, list[str]]:
    """Strip C/C++ comments, string/char literals, and #if 0 dead blocks while preserving line structure."""
    out: list[str] = []
    n = len(text)
    i = 0
    while i < n:
        ch = text[i]
        nxt = text[i + 1] if i + 1 < n else ""
        if ch == "/" and nxt == "*":
            i += 2
            while i < n:
                if text[i] == "*" and i + 1 < n and text[i + 1] == "/":
                    i += 2
                    break
                if text[i] == "\n":
                    out.append("\n")
                i += 1
            out.append(" ")
            continue
        if ch == "/" and nxt == "/":
            i += 2
            while i < n and text[i] != "\n":
                i += 1
            continue
        if ch in ('"', "'"):
            quote = ch
            out.append(quote)
            i += 1
            while i < n:
                c = text[i]
                if c == "\\" and i + 1 < n:
                    i += 2
                    continue
                if c == quote:
                    out.append(quote)
                    i += 1
                    break
                if c == "\n":
                    out.append("\n")
                i += 1
            continue
        out.append(ch)
        i += 1

    cleaned = "".join(out)
    active_lines: list[str] = []
    cond_notes: list[str] = []
    # Track preprocessor conditional stack: each item is (is_dead_branch, branch_taken, condition_label)
    stack: list[list[Any]] = []
    for raw_ln in cleaned.splitlines():
        s = raw_ln.strip()
        m_if = re.match(r"^#\s*if\s+(.+)$", s)
        m_ifdef = re.match(r"^#\s*if(?:n)?def\s+(.+)$", s)
        m_elif = re.match(r"^#\s*elif\s+(.+)$", s)
        m_else = re.match(r"^#\s*else\b", s)
        m_endif = re.match(r"^#\s*endif\b", s)
        if m_if:
            expr = m_if.group(1).strip()
            parent_dead = any(frame[0] for frame in stack)
            is_zero = expr in ("0", "(0)", "0U", "0L")
            stack.append([parent_dead or is_zero, not is_zero, expr])
            if not is_zero and expr not in ("1", "(1)"):
                cond_notes.append(f"#if {expr}")
            active_lines.append("")
            continue
        if m_ifdef:
            parent_dead = any(frame[0] for frame in stack)
            stack.append([parent_dead, True, s])
            cond_notes.append(s)
            active_lines.append("")
            continue
        if m_elif and stack:
            expr = m_elif.group(1).strip()
            parent_dead = any(frame[0] for frame in stack[:-1])
            already_taken = stack[-1][1]
            is_zero = expr in ("0", "(0)", "0U", "0L")
            dead = parent_dead or already_taken or is_zero
            stack[-1][0] = dead
            if not dead:
                stack[-1][1] = True
            active_lines.append("")
            continue
        if m_else and stack:
            parent_dead = any(frame[0] for frame in stack[:-1])
            already_taken = stack[-1][1]
            # If the #if was literally #if 0 (already_taken=False), #else becomes active; otherwise keep reviewable
            stack[-1][0] = parent_dead or (already_taken and stack[-1][2] in ("1", "(1)"))
            active_lines.append("")
            continue
        if m_endif and stack:
            stack.pop()
            active_lines.append("")
            continue
        if any(frame[0] for frame in stack):
            active_lines.append("")
        else:
            active_lines.append(raw_ln)

    return "\n".join(active_lines), sorted(set(cond_notes))


def _snippet_lhs_prefix(snippet: str) -> str | None:
    s = snippet.strip()
    if "=" in s and not s.startswith("#"):
        lhs = s.split("=", 1)[0].strip()
        if lhs:
            return lhs + " ="
    # Function call with multiple args (e.g., HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, GPIO_PIN_SET))
    m_call = re.match(r"^([A-Za-z_]\w*\s*\([^,)]+(?:,\s*[^,)]+)*,)", s)
    if m_call:
        return m_call.group(1).strip()
    return None


def _strip_inline_c_comments(line: str) -> str:
    no_blk = re.sub(r"/\*.*?\*/", "", line)
    return re.sub(r"//.*$", "", no_blk).strip()


def _split_c_statements(line: str) -> list[str]:
    clean = _strip_inline_c_comments(line)
    if not clean:
        return []
    if clean.startswith("#"):
        return [re.sub(r"\s+", " ", clean)]
    parts = clean.split(";")
    stmts: list[str] = []
    for idx, part in enumerate(parts):
        p = part.strip()
        if not p:
            continue
        suffix = ";" if idx < len(parts) - 1 else ""
        stmts.append(re.sub(r"\s+", " ", p + suffix))
    return stmts


def _line_authorized_for_target(
    line: str,
    *,
    snippets: list[str],
    prefixes: list[str],
    allowed: list[str],
    is_after: bool,
) -> bool:
    stmts = _split_c_statements(line)
    if not stmts:
        return True
    exact_allowed = {
        re.sub(r"\s+", " ", _strip_inline_c_comments(tok))
        for tok in (*snippets, *allowed)
        if _strip_inline_c_comments(tok)
    }
    norm_prefixes = [re.sub(r"\s+", " ", p.strip()) for p in prefixes if p.strip()]
    for st in stmts:
        if st in exact_allowed:
            continue
        if is_after:
            # Added/modified lines in AFTER must match an exact declared expectation/allowed statement
            # (never allow an overwriting RHS or piggybacked extra statement on the same line!).
            return False
        # Removed lines in BEFORE may match a single-statement replacement of a declared LHS/call head
        if len(stmts) == 1 and any(st.startswith(pref) for pref in norm_prefixes):
            continue
        return False
    return True


def _check_target_file_diff_scope(
    before_text: str,
    after_text: str,
    *,
    expected_snippets: list[str],
    forbidden_snippets: list[str],
    allowed_lines: list[str],
) -> list[str]:
    """Ensure every changed statement in a target C/H file corresponds to declared expectations or allowed lines."""
    lines_a = before_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    lines_b = after_text.replace("\r\n", "\n").replace("\r", "\n").splitlines()
    prefixes = [
        p
        for snip in (*expected_snippets, *forbidden_snippets, *allowed_lines)
        if (p := _snippet_lhs_prefix(snip)) is not None
    ]
    unauthorized: list[str] = []
    sm = difflib.SequenceMatcher(None, lines_a, lines_b)
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            continue
        for ln in lines_a[i1:i2]:
            if not _line_authorized_for_target(
                ln,
                snippets=forbidden_snippets,
                prefixes=prefixes,
                allowed=allowed_lines,
                is_after=False,
            ):
                unauthorized.append(f"removed:{ln.strip()[:80]}")
        for ln in lines_b[j1:j2]:
            if not _line_authorized_for_target(
                ln,
                snippets=expected_snippets,
                prefixes=prefixes,
                allowed=allowed_lines,
                is_after=True,
            ):
                unauthorized.append(f"added:{ln.strip()[:80]}")
    return unauthorized


def _check_effective_assignment_overwrites(active_text: str, snippets: list[str]) -> list[str]:
    """Fail if an expected `lhs = rhs;` assignment is overwritten before a multi-arg struct commit or enclosing block end."""
    overwrites: list[str] = []
    for snip in snippets:
        clean = _strip_inline_c_comments(snip)
        m = re.match(r"^([A-Za-z_][A-Za-z0-9_.\->\[\]]*)\s*=\s*([^;]+);?$", clean)
        if not m:
            continue
        lhs = m.group(1).strip()
        want_rhs = re.sub(r"\s+", " ", m.group(2).strip())
        root_var = re.split(r"[.\[\-]", lhs, maxsplit=1)[0]
        assign_pat = re.compile(rf"(?<![A-Za-z0-9_.\->]){re.escape(lhs)}\s*=\s*([^;\r\n]+);")
        # Multi-argument commit calls (e.g. HAL_GPIO_Init(port, &GPIO_InitStruct)) isolate reusable InitStruct windows;
        # single-handle calls (e.g. HAL_UART_Init(&huart3)) do NOT prevent a later re-init in the same function from overwriting.
        multi_arg_commit_pat = re.compile(
            rf"\b[A-Za-z_]\w*\s*\([^;\r\n]*,\s*&\s*{re.escape(root_var)}\b[^;\r\n]*\)"
        )

        want_hits = [mm for mm in assign_pat.finditer(active_text) if re.sub(r"\s+", " ", mm.group(1).strip()) == want_rhs]
        if not want_hits:
            continue
        has_unoverwritten = False
        last_bad_rhs = ""
        for hit in want_hits:
            tail = active_text[hit.end() :]
            # Track brace depth so nested `if (...) { lhs = bad; }` stays inside scope while exiting enclosing `}` stops scan.
            depth = 0
            end_pos = len(tail)
            for idx, ch in enumerate(tail):
                if ch == "{":
                    depth += 1
                elif ch == "}":
                    depth -= 1
                    if depth < 0:
                        end_pos = idx
                        break
            scope_tail = tail[:end_pos]
            m_commit = multi_arg_commit_pat.search(scope_tail)
            window = scope_tail[: m_commit.start()] if m_commit else scope_tail
            later = [re.sub(r"\s+", " ", lm.group(1).strip()) for lm in assign_pat.finditer(window)]
            if not later or later[-1] == want_rhs:
                has_unoverwritten = True
                break
            last_bad_rhs = later[-1]
        if not has_unoverwritten:
            overwrites.append(f"{lhs}={last_bad_rhs[:40]}")
    return overwrites


def parse_cubemx_log(
    log_path: Path,
    *,
    exit_code: int | None = None,
    timed_out: bool = False,
    excerpt: bool = False,
    toolchain: str | None = None,
    mode: str | None = None,
    run_id: str | None = None,
    input_ioc_sha256: str | None = None,
    input_snapshot_sha256: str | None = None,
    output_snapshot_sha256: str | None = None,
    project_dir: Path | None = None,
) -> dict[str, Any]:
    """P1-01, P1-02 & R1-P0-03: Parse CubeMX log with provenance, persistent-file and CubeIDE checks."""
    if not log_path.is_file():
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "parse-cubemx-log",
            "read_only": True,
            "status": "FAIL",
            "exit_code": EXIT_FAIL,
            "error": "log file not found",
        }
    raw_bytes = log_path.read_bytes()
    log_sha256 = hashlib.sha256(raw_bytes).hexdigest()
    text = raw_bytes.decode("utf-8", errors="replace")
    lines = text.splitlines()

    app_version: str | None = None
    db_trace_raw: list[str] = []
    generation_dbs: set[str] = set()
    config_db_rel: str | None = None
    raw_gen_records: list[str] = []
    src_hdr_records: list[str] = []
    tmp_records: list[str] = []
    other_records: list[str] = []
    outside_project_count = 0
    unsafe_path_count = 0

    opt_virtual = 0
    opt_dma = 0
    opt_rcc = 0
    opt_other = 0
    code_engine_errors = 0
    other_errors = 0
    fatal_hits: list[str] = []
    dialog_hits: list[str] = []

    has_ok = False
    has_bye = False
    has_end_cubeide = False
    mentions_cubeide = False

    for ln in lines:
        s = ln.strip()
        if s == "OK":
            has_ok = True
        elif s == "Bye bye":
            has_bye = True
        if "End Cube IDE services" in s:
            has_end_cubeide = True
        if "CubeIdeServices" in s or "STM32CubeIDE" in s:
            mentions_cubeide = True

        m_app = _APP_VER_RE.search(s)
        if m_app:
            app_version = m_app.group(1)
        m_db = _DB_CHANGE_RE.search(s)
        if m_db:
            db_trace_raw.append(m_db.group(1))
        m_dbp = _DB_PATH_RE.search(s)
        if m_dbp:
            config_db_rel = m_dbp.group(1)

        m_gen = _GEN_CODE_RE.search(s)
        if m_gen:
            rel, rel_err = _resolve_gen_rel_path(m_gen.group(1), project_dir)
            if rel_err or rel is None:
                if rel_err == "outside_project_root":
                    outside_project_count += 1
                else:
                    unsafe_path_count += 1
            else:
                # Startup can load a different DB. Sample only at actual generation records.
                if db_trace_raw:
                    generation_dbs.add(db_trace_raw[-1])
                raw_gen_records.append(rel)
                ext = Path(rel).suffix.lower()
                if ext in _SOURCE_EXTS:
                    src_hdr_records.append(rel)
                elif ext == ".tmp":
                    tmp_records.append(rel)
                else:
                    other_records.append(rel)

        m_opt = _OPT_ERR_RE.search(s)
        if m_opt:
            msg = m_opt.group(1)
            if "VP_" in msg or msg.startswith("Pin"):
                opt_virtual += 1
            elif "IP (DMA)" in msg:
                opt_dma += 1
            elif "IP (RCC)" in msg:
                opt_rcc += 1
            else:
                opt_other += 1
        elif _CODE_ENGINE_ERR_RE.search(s):
            code_engine_errors += 1
        elif _ANY_ERROR_RE.search(s):
            other_errors += 1

        for pat in _FATAL_PATTERNS:
            if pat.search(s):
                fatal_hits.append(_redact_text(s)[:160])
        for pat in _DIALOG_TIMEOUT_PATTERNS:
            if pat.search(s) and not _NON_BLOCKING_TELEMETRY_RE.search(s):
                dialog_hits.append(_redact_text(s)[:160])

    db_trace_dedup: list[str] = []
    for db in db_trace_raw:
        if not db_trace_dedup or db_trace_dedup[-1] != db:
            db_trace_dedup.append(db)

    resolved_toolchain = toolchain
    if not resolved_toolchain and (
        (project_dir is not None and (project_dir / ".cproject").is_file()) or mentions_cubeide
    ):
        resolved_toolchain = "STM32CubeIDE"

    cubeide_required = (resolved_toolchain or "").lower() == "stm32cubeide"
    persistent_gen_count = len(src_hdr_records) + len(other_records)
    missing_on_disk: list[str] = []
    project_snapshot_sha256 = None
    if project_dir is not None and project_dir.is_dir():
        proj_root = project_dir.resolve()
        # Never promote redacted fallback paths from a standalone log to proof of ownership.
        project_snapshot_sha256 = snapshot_project(proj_root).get("tree_sha256")
        for rel in sorted(set(src_hdr_records)):
            cand = proj_root / rel
            if not cand.is_file():
                missing_on_disk.append(rel)

    opt_total = opt_virtual + opt_dma + opt_rcc + opt_other
    unresolved: list[str] = []
    failure_reasons: list[str] = []
    if excerpt:
        unresolved.append("log_is_excerpt_not_full_raw_log")
    if code_engine_errors:
        unresolved.append(f"unexplained_code_engine_errors:{code_engine_errors}")
    if opt_total:
        unresolved.append(f"optional_message_errors:{opt_total}")
    if other_errors:
        unresolved.append(f"other_error_lines:{other_errors}")
    if outside_project_count:
        unresolved.append(f"outside_project_generated_paths:{outside_project_count}")
    if unsafe_path_count:
        unresolved.append(f"unsafe_generated_paths:{unsafe_path_count}")

    ownership_blocked = (persistent_gen_count == 0) and (outside_project_count > 0 or unsafe_path_count > 0)
    if exit_code is not None and exit_code != 0:
        failure_reasons.append(f"nonzero_exit_code:{exit_code}")
    if fatal_hits:
        failure_reasons.append("fatal_errors_in_log")
    if persistent_gen_count == 0 and not ownership_blocked:
        failure_reasons.append("no_persistent_generated_files")
    if not (has_ok and has_bye):
        failure_reasons.append("missing_cli_terminators_ok_or_bye")
    if cubeide_required and not has_end_cubeide:
        failure_reasons.append("missing_cubeide_service_terminator")
    if missing_on_disk:
        failure_reasons.append(f"generated_files_missing_on_disk:{','.join(missing_on_disk[:5])}")

    # Strict verdict order (§4.4 & §1.2)
    if timed_out or dialog_hits:
        status = "BLOCKED"
        out_rc = EXIT_BLOCKED
        unresolved.append("timed_out_or_dialog_blocked")
    elif exit_code is None:
        status = "BLOCKED"
        out_rc = EXIT_BLOCKED
        unresolved.append("missing_process_exit_code")
    elif failure_reasons:
        status = "FAIL"
        out_rc = EXIT_FAIL
    elif ownership_blocked:
        status = "BLOCKED"
        out_rc = EXIT_BLOCKED
        unresolved.append("generated_path_ownership_unverified")
    elif unresolved:
        status = "CONDITIONAL_PASS"
        out_rc = EXIT_OK
    else:
        status = "PASS"
        out_rc = EXIT_OK

    return _redact_obj(
        {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "parse-cubemx-log",
            "read_only": True,
            "status": status,
            "exit_code": out_rc,
            "process_exit_code": exit_code,
            "timed_out": timed_out,
            "is_excerpt": excerpt,
            "app_version": app_version,
            "db_trace_raw": db_trace_raw,
            "db_trace_dedup": db_trace_dedup,
            "generation_dbs": sorted(generation_dbs),
            "config_db_path": config_db_rel,
            "provenance": {
                "mode": mode,
                "run_id": run_id,
                "log_sha256": log_sha256,
                "project_snapshot_sha256": project_snapshot_sha256,
                "toolchain": resolved_toolchain,
                "input_ioc_sha256": input_ioc_sha256,
                "input_snapshot_sha256": input_snapshot_sha256,
                "output_snapshot_sha256": output_snapshot_sha256,
            },
            "terminators": {
                "has_ok": has_ok,
                "has_bye": has_bye,
                "has_end_cubeide": has_end_cubeide,
                "cubeide_required": cubeide_required,
            },
            "generated_records": {
                "raw_count": len(raw_gen_records),
                "source_header_count": len(src_hdr_records),
                "temp_count": len(tmp_records),
                "other_count": len(other_records),
                "outside_project_count": outside_project_count,
                "unsafe_path_count": unsafe_path_count,
                "unique_source_header_paths": sorted(set(src_hdr_records)),
                "temp_records": tmp_records,
                "other_records": other_records,
                "missing_on_disk": missing_on_disk,
            },
            "diagnostics": {
                "optional_message_errors": {
                    "total": opt_total,
                    "virtual_pin": opt_virtual,
                    "dma_import": opt_dma,
                    "rcc_param": opt_rcc,
                    "other": opt_other,
                },
                "code_engine_errors": code_engine_errors,
                "other_errors": other_errors,
                "fatal_errors": fatal_hits,
                "dialog_or_timeout_signals": dialog_hits,
            },
            "failure_reasons": failure_reasons,
            "unresolved_items": unresolved,
        }
    )


_VALID_LOG_STATUSES = frozenset({"PASS", "CONDITIONAL_PASS", "FAIL", "BLOCKED"})
_VALID_RUN_MODES = frozenset({"control", "change", "repeat"})
_SHA256_HEX_RE = re.compile(r"^[0-9a-fA-F]{64}$")
_JSON_LOAD_ERR = object()


def _is_valid_sha256_hex(val: Any) -> bool:
    return isinstance(val, str) and bool(_SHA256_HEX_RE.match(val.strip()))


def _validate_log_provenance_identity(
    prov: dict[str, Any], *, expected_mode: str | None, prefix: str = ""
) -> tuple[list[str], list[str]]:
    """D2: Strictly validate provenance.run_id and provenance.mode on primary or prior reports."""
    fails: list[str] = []
    blocked: list[str] = []
    raw_run_id = prov.get("run_id")
    if not isinstance(raw_run_id, str) or not raw_run_id.strip():
        blocked.append(f"{prefix}missing_run_id")
    raw_mode = prov.get("mode")
    if not isinstance(raw_mode, str) or not raw_mode.strip():
        blocked.append(f"{prefix}invalid_run_mode:missing")
    else:
        norm_mode = raw_mode.strip()
        if norm_mode not in _VALID_RUN_MODES:
            blocked.append(f"{prefix}invalid_run_mode:{norm_mode[:30]}")
        elif expected_mode is not None and norm_mode != expected_mode:
            fails.append(f"log_mode_mismatch:{norm_mode}!={expected_mode}")
    return fails, blocked


def _select_ioc_rel_path(
    snap: dict[str, Any],
    root: Path,
    *,
    explicit_ioc: str | None = None,
    target_files: list[str] | None = None,
) -> tuple[str | None, str | None, bool]:
    """Select the single authoritative .ioc relative path inside root; never default to first on ambiguity.

    Returns (rel_path, error_code, is_hard_fail).
    """
    ioc_files = sorted(f["path"] for f in snap.get("files", []) if f.get("category") == "ioc")
    ioc_set = set(ioc_files)
    if explicit_ioc is not None:
        rel_ok, err = _validate_safe_rel_path(explicit_ioc, root)
        if err or rel_ok is None:
            return None, f"unsafe_ioc_path:{err}", True
        if rel_ok not in ioc_set:
            return None, f"selected_ioc_not_found:{rel_ok}", False
        return rel_ok, None, False
    target_iocs = sorted({tf for tf in (target_files or []) if tf.lower().endswith(".ioc")})
    if len(target_iocs) == 1:
        if target_iocs[0] not in ioc_set:
            return None, f"selected_ioc_not_found:{target_iocs[0]}", False
        return target_iocs[0], None, False
    if len(target_iocs) > 1:
        return None, f"ambiguous_multiple_ioc_files:{','.join(target_iocs[:5])}", False
    if len(ioc_files) == 1:
        return ioc_files[0], None, False
    if not ioc_files:
        return None, "no_ioc_file_found", False
    return None, f"ambiguous_multiple_ioc_files:{','.join(ioc_files[:5])}", False


def _validate_log_report_dict(obj: Any) -> tuple[dict[str, Any] | None, str | None]:
    """Validate structure and field types of a parse-cubemx-log JSON report."""
    if not isinstance(obj, dict):
        return None, "invalid_or_incomplete_log_report"
    gen_obj = obj.get("generated_records")
    prov = obj.get("provenance")
    terms = obj.get("terminators")
    rc_val = obj.get("process_exit_code")
    st_val = obj.get("status")
    if (
        obj.get("tool") != TOOL_NAME
        or obj.get("command") != "parse-cubemx-log"
        or not isinstance(st_val, str)
        or not isinstance(rc_val, int)
        or isinstance(rc_val, bool)
        or not isinstance(terms, dict)
        or not isinstance(gen_obj, dict)
        or not isinstance(prov, dict)
    ):
        return None, "invalid_or_incomplete_log_report"
    digest = prov.get("log_sha256")
    if not isinstance(digest, str) or not _SHA256_HEX_RE.fullmatch(digest):
        return None, "invalid_log_sha256"
    for field in ("unique_source_header_paths", "other_records"):
        paths = gen_obj.get(field)
        if not isinstance(paths, list) or not all(isinstance(p, str) for p in paths):
            return None, "invalid_generated_records"
    for field in ("outside_project_count", "unsafe_path_count", "other_count", "source_header_count"):
        count = gen_obj.get(field)
        if type(count) is not int or count < 0:
            return None, "invalid_generated_records"
    if gen_obj["other_count"] != len(gen_obj["other_records"]) or not (
        len(gen_obj["unique_source_header_paths"]) <= gen_obj["source_header_count"]
        and bool(gen_obj["unique_source_header_paths"]) == bool(gen_obj["source_header_count"])
    ):
        return None, "invalid_generated_records"
    for bkey in ("timed_out", "is_excerpt"):
        bv = obj.get(bkey)
        if bv is not None and not isinstance(bv, bool):
            return None, "invalid_or_incomplete_log_report"
    for tkey in ("has_ok", "has_bye", "has_end_cubeide"):
        tv = terms.get(tkey)
        if tv is not None and not isinstance(tv, bool):
            return None, "invalid_or_incomplete_log_report"
    st_up = st_val.upper()
    if st_up not in _VALID_LOG_STATUSES:
        return None, f"unknown_log_status:{st_up[:40]}"
    return obj, None


def _check_generation_evidence(
    report: dict[str, Any],
    root: Path,
    tree_sha256: str,
    failures: list[str],
    blocked: list[str],
    *,
    prior: bool = False,
) -> set[str] | None:
    """Check both runs against their own output. None means coverage cannot be decided."""
    prefix = "prior_" if prior else ""
    status = report["status"].upper()
    records = report["generated_records"]
    terms = report["terminators"]
    diagnostics = report.get("diagnostics")
    diag = diagnostics if isinstance(diagnostics, dict) else {}
    interrupted = status == "BLOCKED" and (
        report.get("timed_out") or diag.get("dialog_or_timeout_signals")
    )
    if status == "FAIL" or diag.get("fatal_errors") or (
        report["process_exit_code"] != 0 and not interrupted
    ):
        failures.append(f"prior_log_failed:{status}" if prior else "generation_log_failed")
    if status == "BLOCKED" or report.get("timed_out"):
        blocked.append("prior_log_blocked_or_timed_out" if prior else "generation_log_blocked")
    if report.get("is_excerpt"):
        blocked.append("prior_log_is_excerpt" if prior else "excerpt_cannot_prove_fresh_run")

    measured = report["provenance"].get("project_snapshot_sha256")
    bound = _is_valid_sha256_hex(measured)
    if not bound:
        blocked.append(f"{prefix}generated_path_ownership_unverified")
    elif measured.strip().lower() != tree_sha256.lower():
        failures.append(f"{prefix}generated_project_snapshot_mismatch")
        bound = False

    # A stopped process or a partial log cannot prove that the remaining files were omitted.
    if interrupted or report.get("is_excerpt"):
        return None
    if not (terms.get("has_ok") is True and terms.get("has_bye") is True):
        failures.append("prior_log_missing_terminators" if prior else "missing_cli_terminators_ok_or_bye")
    if (root / ".cproject").is_file() and terms.get("has_end_cubeide") is not True:
        failures.append("prior_log_missing_cubeide_service_terminator" if prior else "missing_cubeide_service_terminator")

    sources = records["unique_source_header_paths"]
    other = records["other_records"]
    uncertain = records["outside_project_count"] or records["unsafe_path_count"]
    if not sources and not other:
        if uncertain or not bound:
            if bound:
                blocked.append(f"{prefix}generated_path_ownership_unverified")
            return None
        failures.append("prior_log_no_persistent_generated_files" if prior else "no_persistent_generated_files")
    if not bound:
        return None
    verified: set[str] = set()
    for paths, is_source in ((sources, True), (other, False)):
        for path in paths:
            rel, err = _validate_safe_rel_path(path, root)
            if rel is None:
                blocked.append(f"{prefix}invalid_generated_path_in_log:{err}")
                continue
            ext = Path(rel).suffix.lower()
            if (ext in _SOURCE_EXTS) != is_source or ext == ".tmp":
                blocked.append(f"{prefix}invalid_generated_path_in_log:wrong_category")
            elif not (root / rel).is_file():
                failures.append(f"{prefix}generated_file_missing_on_disk:{rel}")
            elif is_source:
                verified.add(rel)
    if uncertain and not verified:
        blocked.append(f"{prefix}generated_path_ownership_unverified")
        return None
    return verified



_VERSION_KEYS = ("MxCube.Version", "MxDb.Version", "ProjectManager.FirmwarePackage")


def _check_generation_db(
    report: dict[str, Any], expected: str | None, blocked: list[str], prefix: str = ""
) -> None:
    observed = report.get("generation_dbs")
    if observed is None and report.get("db_trace_raw"):
        blocked.append(prefix + "missing_generation_db_evidence")
    elif observed is not None:
        if not isinstance(observed, list) or not all(isinstance(db, str) and db for db in observed):
            blocked.append(prefix + "invalid_generation_db_evidence")
        elif expected and any(db != expected for db in observed):
            blocked.append(prefix + "generation_db_conflict")


def compare_projects(
    before_dir: Path,
    after_dir: Path,
    *,
    mode: str,
    expect_path: Path | None = None,
    log_report_path: Path | None = None,
    prior_log_report_path: Path | None = None,
    pre_gen_dir: Path | None = None,
    ioc_name: str | None = None,
) -> dict[str, Any]:
    """P0-04, R1-P0-03 & R1.4 (D1-D5): Compare before/after project copies with strict run provenance."""
    snap_a = snapshot_project(before_dir)
    snap_b = snapshot_project(after_dir)
    if snap_a.get("error") or snap_b.get("error"):
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "compare-projects",
            "read_only": True,
            "status": "FAIL",
            "exit_code": EXIT_FAIL,
            "error": snap_a.get("error") or snap_b.get("error"),
        }

    reasons: list[str] = []
    blocked_reasons: list[str] = []

    before_root = before_dir.resolve()
    after_root = after_dir.resolve()
    if before_root == after_root:
        blocked_reasons.append("same_directory_self_comparison")
    if snap_a.get("escaped_symlinks"):
        reasons.append("escaped_symlink_in_before_dir")
    if snap_b.get("escaped_symlinks"):
        reasons.append("escaped_symlink_in_after_dir")

    # Pre-load expect manifest early so explicit IOC selection (ioc_file / target_files) is available to D1 & D4
    protected_prefixes = ("APP/", "Lib/", "User/", "Bsp/")
    expect_data: dict[str, Any] = {}
    if expect_path is not None:
        if not expect_path.is_file():
            blocked_reasons.append("expect_file_not_found")
        else:
            try:
                loaded_exp = json.loads(expect_path.read_text(encoding="utf-8"))
                if not isinstance(loaded_exp, dict):
                    blocked_reasons.append("invalid_expect_manifest_type")
                else:
                    expect_data = loaded_exp
                    if "protected_dirs" in expect_data and isinstance(expect_data["protected_dirs"], list):
                        protected_prefixes = tuple(str(x) for x in expect_data["protected_dirs"])
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                blocked_reasons.append("invalid_expect_manifest_json")

    # The CLI, manifest and approved targets must identify the same IOC.
    raw_expect_targets = expect_data.get("target_files")
    safe_expect_target_iocs: list[str] = []
    if isinstance(raw_expect_targets, list):
        for item in raw_expect_targets:
            if isinstance(item, str) and item.strip().lower().endswith(".ioc"):
                rel_ok, _ = _validate_safe_rel_path(item, after_root)
                if rel_ok is not None:
                    safe_expect_target_iocs.append(rel_ok)
    selectors = set(safe_expect_target_iocs)
    hints = [ioc_name] if ioc_name is not None else []
    if "ioc_file" in expect_data:
        hints.append(expect_data["ioc_file"])
    for hint in hints:
        rel_ok, err = _validate_safe_rel_path(hint, after_root)
        if rel_ok is None:
            reasons.append(f"unsafe_ioc_path:{err}")
        else:
            selectors.add(rel_ok)
    conflict = len(selectors) > 1
    if conflict:
        blocked_reasons.append("conflicting_ioc_selection")
    explicit_ioc_hint = next(iter(selectors)) if len(selectors) == 1 else None

    # Resolve true generation input directory & snapshot by mode (D1: no hypothetical swapped-IOC bypass!)
    real_in_root: Path | None = None
    real_in_snap: dict[str, Any] | None = None
    if mode in ("control", "repeat"):
        real_in_root = before_root
        real_in_snap = snap_a
    elif mode == "change":
        if pre_gen_dir is None:
            blocked_reasons.append("change_mode_requires_pre_gen_dir")
        else:
            pre_root = pre_gen_dir.resolve()
            if pre_root == after_root:
                blocked_reasons.append("pre_gen_dir_same_as_after_dir")
            else:
                snap_pre = snapshot_project(pre_gen_dir)
                if snap_pre.get("error"):
                    blocked_reasons.append("pre_gen_dir_unreadable")
                else:
                    real_in_root = pre_root
                    real_in_snap = snap_pre
                    if snap_pre.get("escaped_symlinks"):
                        reasons.append("escaped_symlink_in_pre_gen_dir")

    # Strict run log provenance validation across ALL 3 modes (control, change, repeat)
    log_status: str | None = None
    prior_log_status: str | None = None
    log_data: dict[str, Any] | None = None
    if log_report_path is None:
        blocked_reasons.append("missing_run_log_evidence")
    elif not log_report_path.is_file():
        blocked_reasons.append("log_report_file_not_found")
    else:
        try:
            loaded: Any = json.loads(log_report_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            blocked_reasons.append("invalid_log_report_json")
            loaded = _JSON_LOAD_ERR
        if loaded is not _JSON_LOAD_ERR:
            valid_log, log_err = _validate_log_report_dict(loaded)
            if log_err is not None or valid_log is None:
                blocked_reasons.append(log_err or "invalid_or_incomplete_log_report")
            else:
                log_data = valid_log
                log_status = str(valid_log["status"]).upper()

    expected_db: str | None = None
    verified_gen_paths: set[str] | None = None
    if log_data is not None:
        prov = log_data["provenance"]
        verified_gen_paths = _check_generation_evidence(
            log_data, after_root, snap_b["tree_sha256"], reasons, blocked_reasons
        )

        # D2: Require valid non-empty run_id and mode across ALL 3 modes
        id_fails, id_blocked = _validate_log_provenance_identity(prov, expected_mode=mode)
        reasons.extend(id_fails)
        blocked_reasons.extend(id_blocked)

        # Output & input tree snapshot binding across ALL 3 modes
        out_sha = prov.get("output_snapshot_sha256")
        if not isinstance(out_sha, str) or not out_sha.strip():
            blocked_reasons.append("log_missing_output_snapshot_binding")
        elif not _is_valid_sha256_hex(out_sha):
            blocked_reasons.append("log_invalid_output_snapshot_format")
        elif out_sha.strip().lower() != snap_b["tree_sha256"].lower():
            reasons.append("log_output_snapshot_mismatch")

        in_sha = prov.get("input_snapshot_sha256")
        if not isinstance(in_sha, str) or not in_sha.strip():
            blocked_reasons.append("log_missing_input_snapshot_binding")
        elif not _is_valid_sha256_hex(in_sha):
            blocked_reasons.append("log_invalid_input_snapshot_format")
        elif real_in_snap is not None and in_sha.strip().lower() != real_in_snap["tree_sha256"].lower():
            reasons.append("log_input_snapshot_mismatch")

        # D1: Independently verify raw-byte SHA-256 of the real input .ioc fed to CubeMX
        in_ioc_sha = prov.get("input_ioc_sha256")
        if not isinstance(in_ioc_sha, str) or not in_ioc_sha.strip():
            blocked_reasons.append("log_missing_input_ioc_sha256")
        elif not _is_valid_sha256_hex(in_ioc_sha):
            blocked_reasons.append("log_invalid_input_ioc_sha256_format")
        elif not conflict and real_in_snap is not None and real_in_root is not None:
            ioc_rel, ioc_err, ioc_hard = _select_ioc_rel_path(
                real_in_snap,
                real_in_root,
                explicit_ioc=explicit_ioc_hint,
                target_files=safe_expect_target_iocs,
            )
            if ioc_err or ioc_rel is None:
                if ioc_hard:
                    reasons.append(ioc_err or "unsafe_ioc_path")
                else:
                    blocked_reasons.append(ioc_err or "input_ioc_selection_failed")
            else:
                in_file_map = {f["path"]: f["sha256"] for f in real_in_snap["files"]}
                actual_ioc_sha = in_file_map.get(ioc_rel)
                if actual_ioc_sha is None:
                    try:
                        actual_ioc_sha = hashlib.sha256((real_in_root / ioc_rel).read_bytes()).hexdigest()
                    except OSError:
                        blocked_reasons.append(f"unreadable_input_ioc:{ioc_rel}")
                        actual_ioc_sha = None
                if actual_ioc_sha is not None and in_ioc_sha.strip().lower() != actual_ioc_sha.lower():
                    reasons.append(f"input_ioc_digest_mismatch:{ioc_rel}")

                # The expected functional delta must never silently authorize a toolchain migration.
                # Check both sides against the actual input, even when A and B migrated identically.
                try:
                    source, _, _ = _parse_ioc_logical(real_in_root / ioc_rel)
                    expected_db = source.get("MxDb.Version")
                    _check_generation_db(log_data, expected_db, blocked_reasons)
                    for root, snap in ((before_root, snap_a), (after_root, snap_b)):
                        if root == real_in_root or not any(f["path"] == ioc_rel for f in snap["files"]):
                            continue
                        other, _, _ = _parse_ioc_logical(root / ioc_rel)
                        for key in _VERSION_KEYS:
                            if source.get(key) != other.get(key):
                                reasons.append(f"version_drift:{ioc_rel}:{key}")
                except (OSError, UnicodeDecodeError, ValueError):
                    blocked_reasons.append(f"unreadable_ioc_versions:{ioc_rel}")

    # D5: Repeat mode MUST supply an independent, valid --prior-log-report
    if mode == "repeat":
        if prior_log_report_path is None:
            blocked_reasons.append("missing_prior_log_report")
        elif not prior_log_report_path.is_file():
            blocked_reasons.append("prior_log_report_not_found")
        else:
            if (
                log_report_path is not None
                and log_report_path.is_file()
                and prior_log_report_path.resolve() == log_report_path.resolve()
            ):
                blocked_reasons.append("repeat_self_compared_log_report")
            try:
                prior_raw: Any = json.loads(prior_log_report_path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError):
                prior_raw = _JSON_LOAD_ERR
                blocked_reasons.append("invalid_prior_log_report_json")
            if prior_raw is not _JSON_LOAD_ERR:
                prior_data, prior_err = _validate_log_report_dict(prior_raw)
                if prior_err is not None or prior_data is None:
                    blocked_reasons.append(f"invalid_prior_log_report:{prior_err}")
                else:
                    prior_prov = prior_data["provenance"]
                    prior_st = str(prior_data["status"]).upper()
                    prior_log_status = prior_st
                    _check_generation_db(prior_data, expected_db, blocked_reasons, "prior_")

                    p_id_fails, p_id_blocked = _validate_log_provenance_identity(
                        prior_prov, expected_mode=None, prefix="prior_"
                    )
                    reasons.extend(p_id_fails)
                    blocked_reasons.extend(p_id_blocked)

                    _check_generation_evidence(
                        prior_data, before_root, snap_a["tree_sha256"], reasons, blocked_reasons, prior=True
                    )

                    prior_out_sha = prior_prov.get("output_snapshot_sha256")
                    if not isinstance(prior_out_sha, str) or not prior_out_sha.strip():
                        blocked_reasons.append("prior_log_missing_output_snapshot")
                    elif not _is_valid_sha256_hex(prior_out_sha):
                        blocked_reasons.append("prior_log_invalid_output_snapshot_format")
                    elif prior_out_sha.strip().lower() != snap_a["tree_sha256"].lower():
                        reasons.append("prior_log_output_snapshot_mismatch")

                    prior_in_sha = prior_prov.get("input_snapshot_sha256")
                    if not isinstance(prior_in_sha, str) or not prior_in_sha.strip():
                        blocked_reasons.append("prior_log_missing_input_snapshot")
                    elif not _is_valid_sha256_hex(prior_in_sha):
                        blocked_reasons.append("prior_log_invalid_input_snapshot_format")

                    prior_in_ioc = prior_prov.get("input_ioc_sha256")
                    if not isinstance(prior_in_ioc, str) or not prior_in_ioc.strip():
                        blocked_reasons.append("prior_log_missing_input_ioc_sha256")
                    elif not _is_valid_sha256_hex(prior_in_ioc):
                        blocked_reasons.append("prior_log_invalid_input_ioc_sha256_format")

                    if log_data is not None:
                        cur_prov = log_data["provenance"]
                        p_rid = prior_prov.get("run_id")
                        c_rid = cur_prov.get("run_id")
                        if isinstance(p_rid, str) and isinstance(c_rid, str) and p_rid.strip() and p_rid.strip() == c_rid.strip():
                            blocked_reasons.append("repeat_reused_prior_run_id")
                        if prior_prov["log_sha256"].lower() == cur_prov["log_sha256"].lower():
                            blocked_reasons.append("repeat_reused_prior_log_content")

    files_a = {f["path"]: f for f in snap_a["files"]}
    files_b = {f["path"]: f for f in snap_b["files"]}
    added = sorted(p for p in files_b if p not in files_a)
    removed = sorted(p for p in files_a if p not in files_b)
    changed = sorted(
        p for p in (set(files_a) & set(files_b)) if files_a[p]["sha256"] != files_b[p]["sha256"]
    )

    persistent_changes = [
        p
        for p in sorted(set(added) | set(removed) | set(changed))
        if (files_b.get(p) or files_a.get(p))["category"] != "build_artifact"
    ]

    # USER CODE comparison by (path, tag, occurrence)
    decode_err_paths_a = {d["path"] for d in snap_a.get("decode_errors", [])}
    decode_err_paths_b = {d["path"] for d in snap_b.get("decode_errors", [])}
    decode_err_paths_all = decode_err_paths_a | decode_err_paths_b

    uc_a = {(b["path"], b["tag"], b["occurrence"]): b for b in snap_a["user_code_blocks"]}
    uc_b = {(b["path"], b["tag"], b["occurrence"]): b for b in snap_b["user_code_blocks"]}
    uc_preserved_exact: list[str] = []
    uc_preserved_eol: list[str] = []
    uc_modified: list[str] = []
    uc_missing: list[str] = []
    uc_added: list[str] = []

    for key, blk_a in sorted(uc_a.items()):
        if key[0] in decode_err_paths_all:
            # File failed strict decoding on at least one side; handled as required_text_undecodable BLOCKED
            continue
        label = f"{key[0]}::{key[1]}#{key[2]}"
        blk_b = uc_b.get(key)
        if blk_b is None:
            uc_missing.append(label)
        elif blk_a["raw_sha256"] == blk_b["raw_sha256"]:
            uc_preserved_exact.append(label)
        elif blk_a["normalized_eol_sha256"] == blk_b["normalized_eol_sha256"]:
            uc_preserved_eol.append(label)
        else:
            uc_modified.append(label)
    for key in sorted(set(uc_b) - set(uc_a)):
        if key[0] in decode_err_paths_all:
            continue
        uc_added.append(f"{key[0]}::{key[1]}#{key[2]}")

    if snap_b["broken_user_code_markers"]:
        reasons.append("broken_user_code_markers_in_after")
    if uc_missing:
        reasons.append(f"user_code_blocks_missing:{len(uc_missing)}")
    if uc_modified:
        reasons.append(f"user_code_blocks_modified:{len(uc_modified)}")

    protected_changes = [
        p for p in persistent_changes if p.startswith(protected_prefixes)
    ]
    if protected_changes:
        reasons.append(f"protected_dir_modified:{','.join(protected_changes[:5])}")

    # Mode-specific checks (R1-P0-02, R1-P0-03 & R1.4 D3/D4)
    conditional_review_notes: list[str] = []
    gen_target_coverage: dict[str, Any] | None = None
    if mode == "change":
        if expect_path is None:
            blocked_reasons.append("change_mode_requires_expect_manifest")
        elif not expect_data:
            blocked_reasons.append("invalid_or_empty_expect_manifest")
        else:
            raw_targets = expect_data.get("target_files")
            raw_exp_snips = expect_data.get("expected_snippets") or {}
            raw_forb_snips = expect_data.get("forbidden_snippets") or {}
            raw_allowed_changes = expect_data.get("allowed_changes") or {}
            raw_allowed_adds = expect_data.get("allowed_additions") or []
            raw_allowed_dels = expect_data.get("allowed_deletions") or []
            raw_allowed_ioc_keys = expect_data.get("allowed_ioc_keys")
            raw_exp_ioc_values = expect_data.get("expected_ioc_values")

            if not isinstance(raw_targets, list) or not raw_targets:
                blocked_reasons.append("expect_manifest_missing_target_files")
            if not isinstance(raw_exp_snips, dict) or not raw_exp_snips:
                blocked_reasons.append("expect_manifest_missing_expected_snippets")
            if not isinstance(raw_forb_snips, dict):
                blocked_reasons.append("expect_manifest_invalid_forbidden_snippets")
            if not isinstance(raw_allowed_changes, dict):
                blocked_reasons.append("expect_manifest_invalid_allowed_changes")
            if not isinstance(raw_allowed_adds, list) or not isinstance(raw_allowed_dels, list):
                blocked_reasons.append("expect_manifest_invalid_add_del_lists")

            target_files: list[str] = []
            expected_snippets: dict[str, list[str]] = {}
            forbidden_snippets: dict[str, list[str]] = {}
            allowed_changes: dict[str, list[str]] = {}
            allowed_adds: set[str] = set()
            allowed_dels: set[str] = set()

            if isinstance(raw_targets, list):
                for item in raw_targets:
                    rel_ok, err_code = _validate_safe_rel_path(item, after_root)
                    if err_code or rel_ok is None:
                        reasons.append(f"unsafe_path_in_expect_manifest:target_files:{err_code}")
                    else:
                        target_files.append(rel_ok)
            if isinstance(raw_exp_snips, dict):
                for raw_p, snips in raw_exp_snips.items():
                    rel_ok, err_code = _validate_safe_rel_path(raw_p, after_root)
                    if err_code or rel_ok is None:
                        reasons.append(f"unsafe_path_in_expect_manifest:expected_snippets:{err_code}")
                    elif not isinstance(snips, list) or not all(isinstance(s, str) and s.strip() for s in snips):
                        blocked_reasons.append(f"invalid_expected_snippets_for:{rel_ok}")
                    else:
                        expected_snippets[rel_ok] = list(snips)
            if isinstance(raw_forb_snips, dict):
                for raw_p, snips in raw_forb_snips.items():
                    rel_ok, err_code = _validate_safe_rel_path(raw_p, after_root)
                    if err_code or rel_ok is None:
                        reasons.append(f"unsafe_path_in_expect_manifest:forbidden_snippets:{err_code}")
                    elif isinstance(snips, list):
                        forbidden_snippets[rel_ok] = [str(s) for s in snips]
            if isinstance(raw_allowed_changes, dict):
                for raw_p, vals in raw_allowed_changes.items():
                    rel_ok, err_code = _validate_safe_rel_path(raw_p, after_root)
                    if err_code or rel_ok is None:
                        reasons.append(f"unsafe_path_in_expect_manifest:allowed_changes:{err_code}")
                    elif isinstance(vals, list):
                        allowed_changes[rel_ok] = [str(v) for v in vals]
            if isinstance(raw_allowed_adds, list):
                for raw_p in raw_allowed_adds:
                    rel_ok, err_code = _validate_safe_rel_path(raw_p, after_root)
                    if err_code or rel_ok is None:
                        reasons.append(f"unsafe_path_in_expect_manifest:allowed_additions:{err_code}")
                    else:
                        allowed_adds.add(rel_ok)
            if isinstance(raw_allowed_dels, list):
                for raw_p in raw_allowed_dels:
                    rel_ok, err_code = _validate_safe_rel_path(raw_p, after_root)
                    if err_code or rel_ok is None:
                        reasons.append(f"unsafe_path_in_expect_manifest:allowed_deletions:{err_code}")
                    else:
                        allowed_dels.add(rel_ok)

            ioc_out_rel, ioc_out_err, ioc_out_hard = _select_ioc_rel_path(
                snap_b, after_root, explicit_ioc=explicit_ioc_hint, target_files=target_files
            )
            # A file-scoped key list is an alternative to allowed_ioc_keys, never a
            # global allowance for every IOC with the same property name.
            allowed_ioc_keys: set[str] = set()
            key_lists = [raw_allowed_ioc_keys] if "allowed_ioc_keys" in expect_data else []
            if isinstance(raw_allowed_changes, dict):
                for raw_file, vals in raw_allowed_changes.items():
                    if not raw_file.strip().lower().endswith(".ioc"):
                        continue
                    rel_k, _ = _validate_safe_rel_path(raw_file, after_root)
                    if rel_k != ioc_out_rel:
                        blocked_reasons.append("conflicting_ioc_selection")
                    else:
                        key_lists.append(vals)
            for keys in key_lists:
                if not isinstance(keys, list) or not keys or not all(
                    isinstance(key, str) and key.strip() for key in keys
                ):
                    blocked_reasons.append("invalid_or_missing_ioc_scope")
                else:
                    allowed_ioc_keys.update(key.strip() for key in keys)

            # D3: Every source/header file in approved target_files MUST appear in this run's verified generated paths
            req_gen_sources = sorted({tf for tf in target_files if Path(tf).suffix.lower() in _SOURCE_EXTS})
            if not req_gen_sources:
                blocked_reasons.append("missing_generated_source_target")
            for target in req_gen_sources:
                if not expected_snippets.get(target):
                    blocked_reasons.append(f"missing_target_assertion:{target}")
            if log_data is not None and req_gen_sources:
                verified = verified_gen_paths or set()
                missing_gen_targets = sorted(set(req_gen_sources) - verified)
                gen_target_coverage = {
                    "required_targets": req_gen_sources,
                    "matched_in_log": sorted(set(req_gen_sources) & verified),
                    "missing_in_log": missing_gen_targets,
                }
                if missing_gen_targets and verified_gen_paths is not None:
                    reasons.append(f"required_generated_file_missing:{','.join(missing_gen_targets)}")

            # D4: Validate expected_ioc_values schema and enforce BOTH pre-gen (B_pre) and output (B) IOC values
            def ioc_hashes(snap: dict[str, Any]) -> dict[str, str]:
                return {f["path"]: f["sha256"] for f in snap["files"] if f["category"] == "ioc"}

            baseline_iocs = ioc_hashes(snap_a)
            pre_iocs = ioc_hashes(real_in_snap) if real_in_snap is not None else baseline_iocs
            output_iocs = ioc_hashes(snap_b)
            ioc_mod_in_scope = bool(
                safe_expect_target_iocs or key_lists or raw_exp_ioc_values is not None
                or baseline_iocs != pre_iocs or baseline_iocs != output_iocs
            )
            if ioc_mod_in_scope and not key_lists:
                blocked_reasons.append("invalid_or_missing_ioc_scope")
            if ioc_out_rel is not None and not conflict:
                for path in sorted(baseline_iocs.keys() | pre_iocs.keys() | output_iocs.keys()):
                    if path != ioc_out_rel and not (
                        baseline_iocs.get(path) == pre_iocs.get(path) == output_iocs.get(path)
                    ):
                        reasons.append(f"unauthorized_ioc_change:{path}")
            expected_ioc_spec: dict[str, tuple[tuple[str, ...], tuple[str, ...]]] = {}
            if raw_exp_ioc_values is None:
                if ioc_mod_in_scope:
                    blocked_reasons.append("expect_manifest_missing_expected_ioc_values")
            elif not isinstance(raw_exp_ioc_values, dict) or not raw_exp_ioc_values:
                blocked_reasons.append("expect_manifest_invalid_expected_ioc_values")
            else:
                def _parse_val_list(raw_v: Any) -> tuple[str, ...] | None:
                    if isinstance(raw_v, str) and raw_v.strip():
                        return (raw_v.strip(),)
                    if isinstance(raw_v, list) and raw_v and all(isinstance(x, str) and x.strip() for x in raw_v):
                        return tuple(x.strip() for x in raw_v)
                    return None

                for raw_k, raw_v in raw_exp_ioc_values.items():
                    if not isinstance(raw_k, str) or not raw_k.strip():
                        blocked_reasons.append("invalid_expected_ioc_key")
                        continue
                    k_clean = raw_k.strip()
                    if k_clean in expected_ioc_spec:
                        blocked_reasons.append(f"ambiguous_expected_ioc_value:{k_clean}")
                        continue
                    if isinstance(raw_v, str):
                        if not raw_v.strip():
                            blocked_reasons.append(f"ambiguous_expected_ioc_value:{k_clean}")
                        else:
                            expected_ioc_spec[k_clean] = ((raw_v.strip(),), (raw_v.strip(),))
                    elif isinstance(raw_v, dict):
                        pre_opts = _parse_val_list(raw_v.get("pre"))
                        post_opts = _parse_val_list(raw_v.get("post"))
                        reason_txt = raw_v.get("reason")
                        if pre_opts is None or post_opts is None or not isinstance(reason_txt, str) or not reason_txt.strip():
                            blocked_reasons.append(f"invalid_expected_ioc_value_spec:{k_clean}")
                        else:
                            expected_ioc_spec[k_clean] = (pre_opts, post_opts)
                    else:
                        blocked_reasons.append(f"invalid_expected_ioc_value_type:{k_clean}")

                uncovered_keys = sorted(k for k in allowed_ioc_keys if k not in expected_ioc_spec)
                if uncovered_keys:
                    blocked_reasons.append(
                        f"expect_manifest_uncovered_ioc_keys:{','.join(uncovered_keys[:5])}"
                    )

            if expected_ioc_spec:
                # 1. Verify B_pre (input) IOC matches expected pre-generation values without duplicate keys
                if real_in_snap is not None and real_in_root is not None:
                    ioc_pre_rel, ioc_pre_err, ioc_pre_hard = _select_ioc_rel_path(
                        real_in_snap,
                        real_in_root,
                        explicit_ioc=ioc_out_rel or explicit_ioc_hint,
                        target_files=target_files,
                    )
                    if ioc_pre_err or ioc_pre_rel is None:
                        (reasons if ioc_pre_hard else blocked_reasons).append(
                            ioc_pre_err or "pre_gen_ioc_selection_failed"
                        )
                    else:
                        try:
                            kv_pre, dup_pre, perr_pre = _parse_ioc_logical(real_in_root / ioc_pre_rel)
                        except (OSError, UnicodeDecodeError, ValueError):
                            blocked_reasons.append(f"unreadable_pre_gen_ioc:{ioc_pre_rel}")
                            kv_pre, dup_pre, perr_pre = None, [], []
                        if kv_pre is not None:
                            if perr_pre:
                                blocked_reasons.append(f"malformed_pre_gen_ioc:{ioc_pre_rel}")
                            if dup_pre:
                                reasons.append(f"duplicate_ioc_keys_in_pre_gen:{ioc_pre_rel}:{','.join(dup_pre[:5])}")
                            for k_exp, (want_pre, _want_post) in sorted(expected_ioc_spec.items()):
                                if k_exp not in kv_pre:
                                    reasons.append(f"input_ioc_key_missing:{k_exp}")
                                elif kv_pre[k_exp] not in want_pre:
                                    reasons.append(
                                        f"input_ioc_value_mismatch:{k_exp}:expected={'|'.join(want_pre)}:actual={kv_pre[k_exp]}"
                                    )
                            # Check before_root vs pre_gen_root for unauthorized IOC edits before generation
                            if allowed_ioc_keys and (before_root / ioc_pre_rel).is_file():
                                try:
                                    kv_bef, _, _ = _parse_ioc_logical(before_root / ioc_pre_rel)
                                    diff_pre = sorted(
                                        k for k in (set(kv_bef) | set(kv_pre)) if kv_bef.get(k) != kv_pre.get(k)
                                    )
                                    bad_pre = [
                                        k for k in diff_pre if not _benign_control_ioc_key(k, allowed_ioc_keys)
                                    ]
                                    if bad_pre:
                                        reasons.append(
                                            f"unauthorized_pre_gen_ioc_key_change:{ioc_pre_rel}:{','.join(bad_pre[:5])}"
                                        )
                                except (OSError, UnicodeDecodeError, ValueError):
                                    pass

                # 2. Verify B (output) IOC matches expected post-generation values without duplicate keys
                if ioc_out_err or ioc_out_rel is None:
                    (reasons if ioc_out_hard else blocked_reasons).append(
                        ioc_out_err or "output_ioc_selection_failed"
                    )
                else:
                    try:
                        kv_out, dup_out, perr_out = _parse_ioc_logical(after_root / ioc_out_rel)
                    except (OSError, UnicodeDecodeError, ValueError):
                        blocked_reasons.append(f"unreadable_output_ioc:{ioc_out_rel}")
                        kv_out, dup_out, perr_out = None, [], []
                    if kv_out is not None:
                        if perr_out:
                            blocked_reasons.append(f"malformed_output_ioc:{ioc_out_rel}")
                        if dup_out:
                            reasons.append(f"duplicate_ioc_keys_in_output:{ioc_out_rel}:{','.join(dup_out[:5])}")
                        for k_exp, (_want_pre, want_post) in sorted(expected_ioc_spec.items()):
                            if k_exp not in kv_out:
                                reasons.append(f"output_ioc_key_missing:{k_exp}")
                            elif kv_out[k_exp] not in want_post:
                                reasons.append(
                                    f"output_ioc_value_mismatch:{k_exp}:expected={'|'.join(want_post)}:actual={kv_out[k_exp]}"
                                )

            # 1. Cross-file unauthorized addition / deletion / modification guard
            target_set = set(target_files)
            for p in removed:
                if (files_a.get(p) or {}).get("category") == "build_artifact":
                    continue
                if p not in allowed_dels:
                    reasons.append(f"unauthorized_file_deleted:{p}")
            for p in added:
                if (files_b.get(p) or {}).get("category") == "build_artifact":
                    continue
                if p not in target_set and p not in allowed_adds:
                    reasons.append(f"unauthorized_file_added:{p}")
            for p in changed:
                cat = (files_b.get(p) or files_a.get(p))["category"]
                if cat == "build_artifact":
                    continue
                if cat == "ioc":
                    if p == ioc_out_rel:
                        try:
                            kv_a, _dup_a, perr_a = _parse_ioc_logical(before_root / p)
                            kv_b, dup_b, perr_b = _parse_ioc_logical(after_root / p)
                        except (OSError, UnicodeDecodeError, ValueError):
                            reasons.append(f"unreadable_ioc:{p}")
                            continue
                        if perr_a or perr_b:
                            blocked_reasons.append(f"malformed_ioc:{p}")
                        if dup_b and not any(r.startswith(f"duplicate_ioc_keys_in_output:{p}:") for r in reasons):
                            reasons.append(f"duplicate_ioc_keys_in_output:{p}:{','.join(dup_b[:5])}")
                        if allowed_ioc_keys:
                            diff_keys = sorted(
                                k for k in (set(kv_a) | set(kv_b)) if kv_a.get(k) != kv_b.get(k)
                            )
                            bad_keys = [
                                k for k in diff_keys if not _benign_control_ioc_key(k, allowed_ioc_keys)
                            ]
                            if bad_keys:
                                reasons.append(
                                    f"unauthorized_ioc_key_change:{p}:{','.join(bad_keys[:5])}"
                                )
                elif p == ".cproject":
                    if p not in target_set and p not in allowed_changes:
                        sig_a = _cproject_functional_signature(before_root / p)
                        sig_b = _cproject_functional_signature(after_root / p)
                        if sig_a is None or sig_b is None or sig_a != sig_b:
                            reasons.append("unauthorized_ide_build_option_drift:.cproject")
                elif p in (".settings/language.settings.xml", ".mxproject"):
                    continue
                elif p in target_set:
                    if Path(p).suffix.lower() in _SOURCE_EXTS:
                        try:
                            txt_a = (before_root / p).read_text(encoding="utf-8-sig", errors="strict")
                            txt_b = (after_root / p).read_text(encoding="utf-8-sig", errors="strict")
                        except (OSError, UnicodeDecodeError):
                            blocked_reasons.append(f"unreadable_target_file:{p}")
                            continue
                        unauth = _check_target_file_diff_scope(
                            txt_a,
                            txt_b,
                            expected_snippets=expected_snippets.get(p, []),
                            forbidden_snippets=forbidden_snippets.get(p, []),
                            allowed_lines=allowed_changes.get(p, []),
                        )
                        if unauth:
                            reasons.append(
                                f"unauthorized_change_inside_target_file:{p}:{unauth[0]}"
                            )
                elif p in allowed_changes:
                    if Path(p).suffix.lower() in _SOURCE_EXTS:
                        try:
                            txt_a = (before_root / p).read_text(encoding="utf-8-sig", errors="strict")
                            txt_b = (after_root / p).read_text(encoding="utf-8-sig", errors="strict")
                        except (OSError, UnicodeDecodeError):
                            blocked_reasons.append(f"unreadable_allowed_file:{p}")
                            continue
                        unauth = _check_target_file_diff_scope(
                            txt_a,
                            txt_b,
                            expected_snippets=expected_snippets.get(p, []),
                            forbidden_snippets=forbidden_snippets.get(p, []),
                            allowed_lines=allowed_changes.get(p, []),
                        )
                        if unauth:
                            reasons.append(
                                f"unauthorized_change_inside_allowed_file:{p}:{unauth[0]}"
                            )
                else:
                    reasons.append(f"unauthorized_file_modified:{p}")

            # 2. Target file presence & active-code snippet checks (resisting comments, strings, #if 0)
            for tf in target_files:
                if tf not in changed and tf not in added:
                    reasons.append(f"expected_target_file_unchanged:{tf}")
            for rel_f, snippets in expected_snippets.items():
                p = after_root / rel_f
                if not p.is_file():
                    reasons.append(f"expected_file_missing:{rel_f}")
                    continue
                try:
                    raw_txt = p.read_text(encoding="utf-8-sig", errors="strict")
                except (OSError, UnicodeDecodeError):
                    blocked_reasons.append(f"unreadable_expected_file:{rel_f}")
                    continue
                if Path(rel_f).suffix.lower() in _SOURCE_EXTS:
                    active_txt, cnotes = _strip_c_comments_strings_and_dead_if0(raw_txt)
                    if cnotes:
                        conditional_review_notes.append(f"{rel_f}:{','.join(cnotes[:3])}")
                elif rel_f.endswith(".ioc"):
                    active_txt = "\n".join(
                        ln for ln in raw_txt.splitlines() if not ln.lstrip().startswith(("#", "!"))
                    )
                else:
                    active_txt = raw_txt
                for snip in snippets:
                    if snip not in active_txt:
                        reasons.append(f"expected_active_code_missing:{rel_f}")
                if Path(rel_f).suffix.lower() in _SOURCE_EXTS:
                    for ovw in _check_effective_assignment_overwrites(active_txt, snippets):
                        reasons.append(f"expected_assignment_overwritten:{rel_f}:{ovw}")
            for rel_f, snippets in forbidden_snippets.items():
                p = after_root / rel_f
                if not p.is_file():
                    continue
                try:
                    raw_txt = p.read_text(encoding="utf-8-sig", errors="strict")
                except (OSError, UnicodeDecodeError):
                    blocked_reasons.append(f"unreadable_forbidden_check_file:{rel_f}")
                    continue
                if Path(rel_f).suffix.lower() in _SOURCE_EXTS:
                    active_txt, _ = _strip_c_comments_strings_and_dead_if0(raw_txt)
                else:
                    active_txt = raw_txt
                for snip in snippets:
                    if snip in active_txt:
                        reasons.append(f"forbidden_snippet_still_present:{rel_f}")
    elif mode == "control":
        extra_allowed_ioc = set(expect_data.get("allowed_ioc_keys") or [])
        for p in persistent_changes:
            cat = (files_b.get(p) or files_a.get(p))["category"]
            if cat == "ioc" and p in changed:
                try:
                    kv_a, _, perr_a = _parse_ioc_logical(before_root / p)
                    kv_b, dup_b, perr_b = _parse_ioc_logical(after_root / p)
                except (OSError, UnicodeDecodeError, ValueError):
                    reasons.append(f"control_mode_unreadable_ioc:{p}")
                    continue
                if perr_a or perr_b:
                    blocked_reasons.append(f"control_mode_malformed_ioc:{p}")
                if dup_b:
                    reasons.append(f"control_mode_duplicate_ioc_keys:{p}:{','.join(dup_b[:5])}")
                diff_keys = sorted(
                    k for k in (set(kv_a) | set(kv_b)) if kv_a.get(k) != kv_b.get(k)
                )
                bad_keys = [k for k in diff_keys if not _benign_control_ioc_key(k, extra_allowed_ioc)]
                if bad_keys:
                    reasons.append(f"control_mode_functional_ioc_change:{','.join(bad_keys[:5])}")
            elif p == ".cproject" and p in changed:
                sig_a = _cproject_functional_signature(before_root / p)
                sig_b = _cproject_functional_signature(after_root / p)
                if sig_a is None or sig_b is None or sig_a != sig_b:
                    reasons.append("control_mode_ide_build_option_drift:.cproject")
            elif p == ".settings/language.settings.xml" or p == ".mxproject":
                # Known benign CubeIDE language-settings / metadata refresh in control regeneration
                continue
            else:
                reasons.append(f"control_mode_unauthorized_change:{p}")
    elif mode == "repeat" and persistent_changes:
        reasons.append(f"repeat_mode_persistent_drift:{','.join(persistent_changes[:5])}")

    # R1-P1-05: Undecodable required source/IOC/USER-CODE/protected files on EITHER side MUST BLOCK
    # (unless a confirmed hard failure already takes precedence).
    for rel_dec in sorted(decode_err_paths_all):
        is_required = (
            rel_dec.endswith(".ioc")
            or rel_dec.startswith(("Core/", "Drivers/", "Middlewares/", *protected_prefixes))
            or rel_dec in set(persistent_changes)
        )
        if is_required:
            tag = f"required_text_undecodable:{rel_dec}"
            if tag not in blocked_reasons:
                blocked_reasons.append(tag)

    if reasons:
        status = "FAIL"
        out_rc = EXIT_FAIL
    elif blocked_reasons:
        status = "BLOCKED"
        out_rc = EXIT_BLOCKED
    elif (
        log_status == "CONDITIONAL_PASS"
        or prior_log_status == "CONDITIONAL_PASS"
        or uc_preserved_eol
        or snap_b["decode_errors"]
    ):
        status = "CONDITIONAL_PASS"
        out_rc = EXIT_OK
    else:
        status = "PASS"
        out_rc = EXIT_OK

    return _redact_obj(
        {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "compare-projects",
            "read_only": True,
            "mode": mode,
            "status": status,
            "exit_code": out_rc,
            "log_status": log_status,
            "file_diff": {
                "added": added,
                "removed": removed,
                "changed": changed,
                "persistent_change_count": len(persistent_changes),
            },
            "protected_dir_changes": protected_changes,
            "decode_errors": {
                "before": snap_a.get("decode_errors", []),
                "after": snap_b.get("decode_errors", []),
            },
            "user_code": {
                "before_count": len(uc_a),
                "after_count": len(uc_b),
                "preserved_exact_count": len(uc_preserved_exact),
                "preserved_eol_only": uc_preserved_eol,
                "modified": uc_modified,
                "missing": uc_missing,
                "added": uc_added,
                "broken_markers": snap_b["broken_user_code_markers"],
            },
            "generated_target_coverage": gen_target_coverage,
            "failure_reasons": reasons,
            "blocked_reasons": blocked_reasons,
        }
    )


_PROJECT_PRIMARY_ANCHORS = (
    "Core/",
    "Drivers/",
    "Middlewares/",
    "APP/",
    "Lib/",
    "Bsp/",
    "BSP/",
    "FATFS/",
    "USB_DEVICE/",
    "USB_HOST/",
    "LWIP/",
    "Startup/",
    "startup/",
)
_PROJECT_SECONDARY_ANCHORS = ("User/",)


def _norm_build_rel(raw_path: str) -> str:
    p = raw_path.strip().strip('"').strip("'").replace("\\", "/")
    while p.startswith(("../", "./")):
        p = p[3:] if p.startswith("../") else p[2:]
    return p


def _norm_diag_file(raw_path: str, *, project_root: Path | None = None) -> str:
    """Normalize Windows/UNC/POSIX/Chinese/relative diagnostic paths to project-relative identity before redaction."""
    p = raw_path.strip().strip('"').strip("'").replace("\\", "/")
    if project_root is not None:
        pr = project_root.resolve().as_posix().rstrip("/")
        if p.lower().startswith(pr.lower() + "/"):
            return _redact_text(p[len(pr) + 1 :])

    is_unc = p.startswith("//")
    if is_unc:
        parts_unc = [seg for seg in p.lstrip("/").split("/") if seg]
        tail = "/".join(parts_unc[2:]) if len(parts_unc) > 2 else "/".join(parts_unc[-1:])
        p_search = "/" + tail
    else:
        p_search = p

    for anchor_group in (_PROJECT_PRIMARY_ANCHORS, _PROJECT_SECONDARY_ANCHORS):
        best_idx = -1
        for anchor in anchor_group:
            if p_search.startswith(anchor):
                return _redact_text(p_search)
            needle = "/" + anchor
            idx = p_search.rfind(needle)
            if idx != -1 and idx > best_idx:
                best_idx = idx
        if best_idx != -1:
            return _redact_text(p_search[best_idx + 1 :])

    rel = p
    while rel.startswith(("../", "./")):
        rel = rel[3:] if rel.startswith("../") else rel[2:]

    if is_unc or re.match(r"^[A-Za-z]:/", rel) or rel.startswith("/"):
        cleaned = re.sub(r"^[A-Za-z]:/", "", rel)
        segs = [seg for seg in cleaned.lstrip("/").split("/") if seg]
        if is_unc:
            segs = segs[2:]
        if len(segs) >= 3:
            rel = "/".join(segs[-3:])
        elif segs:
            rel = "/".join(segs)
        else:
            rel = "<file>"

    return _redact_text(rel)


def _parse_build_log(log_path: Path, *, project_root: Path | None = None) -> dict[str, Any]:
    text = log_path.read_text(encoding="utf-8", errors="replace")
    compiled_records: list[dict[str, str]] = []
    link_commands: list[dict[str, Any]] = []
    observed_cflags: list[str] = []
    warnings_counter: Counter[tuple[str, str, str, str]] = Counter()
    errors_counter: Counter[tuple[str, str, str, str]] = Counter()
    portability_errors: list[str] = []
    nothing_to_do = False

    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if _MAKE_NOTHING_RE.search(s):
            nothing_to_do = True
        if _PORTABILITY_ERR_RE.search(s):
            portability_errors.append(_redact_text(s)[:200])

        # Parse compiler (-c) or linker invocation
        if any(tool in s.lower() for tool in ("gcc", "g++", "clang", "ld")):
            try:
                tokens = shlex.split(s, posix=True)
            except ValueError:
                tokens = s.split()
            if tokens and any(
                Path(tokens[0]).stem.lower().endswith(sfx)
                for sfx in ("gcc", "g++", "clang", "clang++", "ld")
            ):
                if "-c" in tokens[1:]:
                    src_file: str | None = None
                    obj_file: str | None = None
                    is_asm = False
                    cflags_here: list[str] = []
                    i = 1
                    while i < len(tokens):
                        tok = tokens[i]
                        if tok == "-o" and i + 1 < len(tokens):
                            obj_file = _norm_build_rel(tokens[i + 1])
                            i += 2
                            continue
                        if tok == "-x" and i + 1 < len(tokens):
                            if "assembler" in tokens[i + 1].lower():
                                is_asm = True
                            cflags_here.append(f"-x {tokens[i + 1]}")
                            i += 2
                            continue
                        if tok in ("-MF", "-MT", "-MQ", "-I", "-isystem") and i + 1 < len(tokens):
                            i += 2
                            continue
                        if tok == "-include" and i + 1 < len(tokens):
                            cflags_here.append(f"-include {Path(tokens[i + 1]).name}")
                            i += 2
                            continue
                        if tok in ("-D", "-U") and i + 1 < len(tokens):
                            cflags_here.append(f"{tok}{tokens[i + 1]}")
                            i += 2
                            continue
                        if tok.startswith(
                            ("-m", "-O", "-g", "-std=", "-D", "-U", "-f", "-W", "--specs=", "-specs=", "-nostd", "-Wa,", "-Wp,")
                        ):
                            cflags_here.append(tok)
                        elif not tok.startswith("-"):
                            ext = Path(tok).suffix.lower()
                            if ext in (".c", ".s", ".cpp"):
                                src_file = _norm_build_rel(tok)
                                if ext == ".s":
                                    is_asm = True
                        i += 1
                    if src_file:
                        compiled_records.append(
                            {
                                "source": src_file,
                                "object": obj_file or str(Path(src_file).with_suffix(".o").as_posix()),
                                "kind": "asm" if is_asm else "c",
                            }
                        )
                        if cflags_here:
                            prefix = "asm:" if is_asm else "c:"
                            observed_cflags.append(prefix + " ".join(sorted(set(cflags_here))))
                else:
                    # Linker invocation detection
                    out_target: str | None = None
                    map_target: str | None = None
                    ld_script: str | None = None
                    direct_objs: list[str] = []
                    rsp_files: list[str] = []
                    ldflags_here: list[str] = []
                    i = 1
                    while i < len(tokens):
                        tok = tokens[i]
                        if tok == "-o" and i + 1 < len(tokens):
                            out_target = _norm_build_rel(tokens[i + 1])
                            i += 2
                            continue
                        if tok == "-T" and i + 1 < len(tokens):
                            ld_script = tokens[i + 1].strip('"').strip("'")
                            i += 2
                            continue
                        if tok.startswith("-T") and len(tok) > 2:
                            ld_script = tok[2:].strip('"').strip("'")
                            i += 1
                            continue
                        if tok.startswith("-Wl,-Map="):
                            map_target = _norm_build_rel(tok.split("=", 1)[1])
                            ldflags_here.append("-Wl,-Map=<map>")
                            i += 1
                            continue
                        if tok.startswith("@") and len(tok) > 1:
                            rsp_files.append(tok[1:].strip('"').strip("'"))
                            i += 1
                            continue
                        if tok.startswith(("-m", "--specs=", "-Wl,", "-static", "-u")):
                            if tok == "-u" and i + 1 < len(tokens):
                                ldflags_here.append(f"-u {tokens[i + 1]}")
                                i += 2
                                continue
                            ldflags_here.append(tok)
                            i += 1
                            continue
                        if not tok.startswith("-") and tok.lower().endswith(".o"):
                            direct_objs.append(_norm_build_rel(tok))
                        i += 1
                    is_link = bool(
                        out_target
                        and (
                            out_target.lower().endswith((".elf", ".axf", ".out"))
                            or map_target
                            or ld_script
                            or rsp_files
                            or direct_objs
                        )
                    )
                    if is_link:
                        link_commands.append(
                            {
                                "output": out_target,
                                "map_file": map_target,
                                "linker_script": _redact_text(ld_script) if ld_script else None,
                                "direct_objects": direct_objs,
                                "response_files": rsp_files,
                                "ldflags": " ".join(sorted(set(ldflags_here))),
                            }
                        )

        m_diag = _DIAG_RE.match(s)
        if m_diag:
            rel_f = _norm_diag_file(m_diag.group("file"), project_root=project_root)
            sev = m_diag.group("sev")
            flag = m_diag.group("flag") or ""
            msg = _redact_text(m_diag.group("msg")).strip()
            key = (rel_f, sev, flag, msg)
            if sev == "warning":
                warnings_counter[key] += 1
            else:
                errors_counter[key] += 1

    return {
        "compiled_records": compiled_records,
        "link_commands": link_commands,
        "observed_cflags": sorted(set(observed_cflags)),
        "observed_ldflags": sorted({lc["ldflags"] for lc in link_commands if lc.get("ldflags")}),
        "warnings": warnings_counter,
        "errors": errors_counter,
        "portability_errors": portability_errors,
        "nothing_to_do": nothing_to_do,
    }


def _read_response_file_objects(rsp_path: Path) -> list[str]:
    text = rsp_path.read_text(encoding="utf-8", errors="ignore")
    try:
        tokens = shlex.split(text, posix=True)
    except ValueError:
        tokens = text.split()
    return [_norm_build_rel(t) for t in tokens if t.strip().strip('"').lower().endswith(".o")]


def _evaluate_single_build(
    parsed_log: dict[str, Any],
    manifest: dict[str, Any] | None,
    expected_hint: int | None,
) -> dict[str, Any]:
    records = parsed_log["compiled_records"]
    pair_counts: Counter[tuple[str, str]] = Counter((r["source"], r["object"]) for r in records)
    obj_to_srcs: dict[str, set[str]] = defaultdict(set)
    for r in records:
        obj_to_srcs[r["object"]].add(r["source"])
    collisions = [
        {"object": obj, "sources": sorted(srcs)}
        for obj, srcs in sorted(obj_to_srcs.items())
        if len(srcs) > 1
    ]
    duplicates = [
        {"source": src, "object": obj, "count": cnt}
        for (src, obj), cnt in sorted(pair_counts.items())
        if cnt > 1
    ]
    unique_pairs = set(pair_counts.keys())
    compiled_objs = {obj for _, obj in unique_pairs}

    if manifest is not None:
        raw_exp = manifest.get("expected_mappings")
        has_valid_exp = (
            isinstance(raw_exp, dict)
            and len(raw_exp) > 0
            and all(isinstance(k, str) and isinstance(v, str) for k, v in raw_exp.items())
        )
        exp_pairs = (
            {(_norm_build_rel(k), _norm_build_rel(v)) for k, v in raw_exp.items()}
            if has_valid_exp
            else set()
        )
        matched = exp_pairs & unique_pairs
        missing = sorted(exp_pairs - unique_pairs)
        extra = sorted(unique_pairs - exp_pairs)
        preexisting_objs = list(manifest.get("preexisting_objects") or [])
        expected_objs = {obj for _, obj in exp_pairs}
        build_rc = manifest.get("exit_code")
        missing_exit_code = build_rc is None or not isinstance(build_rc, int) or isinstance(build_rc, bool)

        build_dir_raw = manifest.get("build_dir")
        build_dir_path = Path(str(build_dir_raw)) if build_dir_raw else None
        missing_objs_on_disk: list[str] = []
        invalid_objs_on_disk: list[str] = []
        if build_dir_path is not None and has_valid_exp:
            for obj in sorted(expected_objs):
                obj_p = build_dir_path / obj
                if not obj_p.is_file():
                    missing_objs_on_disk.append(obj)
                else:
                    try:
                        head = obj_p.read_bytes()[:4]
                    except OSError:
                        head = b""
                    if len(head) < 4 or head != b"\x7fELF":
                        invalid_objs_on_disk.append(obj)

        cov_ok = (
            has_valid_exp
            and not missing_exit_code
            and build_rc == 0
            and len(matched) == len(exp_pairs)
            and not missing
            and not extra
            and not duplicates
            and not collisions
            and not preexisting_objs
            and not missing_objs_on_disk
            and not invalid_objs_on_disk
            and not parsed_log["nothing_to_do"]
        )

        # Real link evidence verification: ALWAYS prefer on-disk @response_files over manifest claims!
        link_cmds = parsed_log["link_commands"]
        rsp_map = manifest.get("response_files") if isinstance(manifest.get("response_files"), dict) else {}
        actual_linked_order: list[str] = []
        missing_rsp_files: list[str] = []
        unresolved_rsp_files: list[str] = []
        rsp_contradicts_manifest = False

        for lcmd in link_cmds:
            actual_linked_order.extend(lcmd["direct_objects"])
            for rsp_name in lcmd["response_files"]:
                rsp_key = Path(rsp_name).name
                manifest_rsp = (
                    rsp_map.get(rsp_name)
                    if isinstance(rsp_map.get(rsp_name), list)
                    else (rsp_map.get(rsp_key) if isinstance(rsp_map.get(rsp_key), list) else None)
                )
                if build_dir_path is not None:
                    rsp_p = build_dir_path / rsp_name
                    if not rsp_p.is_file():
                        missing_rsp_files.append(rsp_key)
                    else:
                        disk_objs = _read_response_file_objects(rsp_p)
                        actual_linked_order.extend(disk_objs)
                        if manifest_rsp is not None:
                            decl_objs = [_norm_build_rel(str(x)) for x in manifest_rsp]
                            if decl_objs != disk_objs:
                                rsp_contradicts_manifest = True
                elif manifest_rsp is not None:
                    actual_linked_order.extend(_norm_build_rel(str(x)) for x in manifest_rsp)
                else:
                    unresolved_rsp_files.append(rsp_key)

        actual_linked_set = set(actual_linked_order)
        declared_link_inputs = (
            {_norm_build_rel(str(o)) for o in manifest.get("link_inputs")}
            if isinstance(manifest.get("link_inputs"), list)
            else None
        )
        user_objs = {_norm_build_rel(str(o)) for o in (manifest.get("user_objs") or [])}
        link_manifest_contradiction = bool(
            rsp_contradicts_manifest
            or (
                link_cmds
                and not missing_rsp_files
                and not unresolved_rsp_files
                and declared_link_inputs is not None
                and declared_link_inputs != actual_linked_set
            )
        )
        missing_links = sorted(expected_objs - actual_linked_set) if link_cmds else sorted(expected_objs)
        uncompiled_linked = sorted(actual_linked_set - compiled_objs - user_objs)

        if not link_cmds:
            link_status = "missing_link_command"
        elif missing_rsp_files:
            link_status = "missing_response_file"
        elif unresolved_rsp_files:
            link_status = "unresolved_response_file"
        elif link_manifest_contradiction:
            link_status = "link_command_contradicts_manifest"
        elif missing_links or uncompiled_linked or invalid_objs_on_disk:
            link_status = "link_inputs_mismatch"
        elif not has_valid_exp or missing_exit_code or build_rc != 0:
            link_status = "build_unverified_or_failed"
        else:
            link_status = "verified_from_link_command"

        link_ok = link_status == "verified_from_link_command" and bool(actual_linked_set)
        return {
            "manifest_provided": True,
            "build_exit_code": None if missing_exit_code else build_rc,
            "missing_exit_code": missing_exit_code,
            "empty_expected_mappings": not has_valid_exp,
            "compile_coverage": {
                "coverage_verified": cov_ok,
                "coverage_basis": "manifest_unique_mapping",
                "compiled_command_count": len(records),
                "unique_compiled_count": len(unique_pairs),
                "expected_count": len(exp_pairs),
                "matched_count": len(matched),
                "missing_mappings": [{"source": s, "object": o} for s, o in missing],
                "extra_mappings": [{"source": s, "object": o} for s, o in extra],
                "duplicate_compilations": duplicates,
                "object_path_collisions": collisions,
                "preexisting_objects": preexisting_objs,
                "missing_objects_on_disk": missing_objs_on_disk,
                "invalid_objects_on_disk": invalid_objs_on_disk,
                "nothing_to_do": parsed_log["nothing_to_do"],
            },
            "link_coverage": {
                "link_verified": link_ok,
                "link_evidence_status": link_status,
                "link_command_count": len(link_cmds),
                "expected_object_count": len(expected_objs),
                "linked_object_count": len(actual_linked_set),
                "actual_link_order": actual_linked_order,
                "missing_link_objects": missing_links,
                "uncompiled_linked_objects": uncompiled_linked,
                "missing_response_files": missing_rsp_files,
                "unresolved_response_files": unresolved_rsp_files,
                "manifest_contradiction": link_manifest_contradiction,
            },
        }

    return {
        "manifest_provided": False,
        "build_exit_code": None,
        "missing_exit_code": True,
        "empty_expected_mappings": False,
        "compile_coverage": {
            "coverage_verified": False,
            "coverage_basis": "count_hint_only",
            "compiled_command_count": len(records),
            "unique_compiled_count": len(unique_pairs),
            "expected_count": expected_hint,
            "matched_count": None,
            "duplicate_compilations": duplicates,
            "object_path_collisions": collisions,
            "nothing_to_do": parsed_log["nothing_to_do"],
        },
        "link_coverage": {
            "link_verified": False,
            "link_evidence_status": "manifest_not_provided",
            "link_command_count": len(parsed_log["link_commands"]),
            "missing_link_objects": [],
        },
    }


def _check_map_symbol(map_path: Path, symbol: str) -> str:
    """Strictly check GNU ld .map sections, excluding Discarded, Debug/Comment, and Cross Reference Table."""
    text = map_path.read_text(encoding="utf-8", errors="replace")
    section = "header"
    current_out_sec = ""
    in_discarded = False
    in_active = False
    in_xref = False
    sym_re = re.compile(
        rf"(?:^|[\s.])\.?(?:text|rodata|data|bss)\.{re.escape(symbol)}(?:\s|$)|\b{re.escape(symbol)}\b"
    )
    addr_sym_re = re.compile(rf"^\s*0x[0-9a-fA-F]+\s+{re.escape(symbol)}(?:\s|$)")
    sec_sym_re = re.compile(rf"^\s*\.(?:text|rodata|data|bss)\.{re.escape(symbol)}(?:\s|$)")
    non_alloc_prefixes = (".debug", ".comment", ".ARM.attributes", ".stab", ".note")

    for ln in text.splitlines():
        s = ln.strip()
        if not s:
            continue
        if s.startswith("Discarded input sections"):
            section = "discarded"
            continue
        if s.startswith("Memory Configuration"):
            section = "mem_config"
            continue
        if s.startswith("Linker script and memory map"):
            section = "active"
            current_out_sec = ""
            continue
        if s.startswith("Cross Reference Table"):
            section = "xref"
            continue

        if section == "discarded":
            if sym_re.search(s):
                in_discarded = True
        elif section == "active":
            # Track top-level output section headers (column 0 starting with '.')
            if ln and not ln[0].isspace() and s.startswith("."):
                current_out_sec = s.split()[0]
            if any(current_out_sec.startswith(p) for p in non_alloc_prefixes):
                continue
            if s.startswith(("LOAD ", "OUTPUT(", "START GROUP", "END GROUP")):
                continue
            if addr_sym_re.match(ln) or sec_sym_re.match(ln):
                in_active = True
        elif section == "xref" and sym_re.search(s):
            in_xref = True

    if in_active:
        return "active_linked"
    if in_discarded:
        return "discarded_only"
    if in_xref:
        return "xref_only"
    return "not_found"


def _inspect_elf_basic(elf_path: Path, symbol: str | None) -> dict[str, Any]:
    raw = elf_path.read_bytes()
    valid = False
    if len(raw) >= 52 and raw[:4] == b"\x7fELF" and raw[4] == 1 and struct.unpack_from("<H", raw, 18)[0] == 40:
        phoff, shoff = struct.unpack_from("<II", raw, 28)
        phentsize, phnum, shentsize, shnum = struct.unpack_from("<HHHH", raw, 42)
        ph_ok = phnum == 0 or (phoff + phnum * phentsize <= len(raw))
        sh_ok = shnum == 0 or (shoff + shnum * shentsize <= len(raw))
        valid = ph_ok and sh_ok
    info: dict[str, Any] = {"valid_arm_elf32": valid, "size_bytes": len(raw)}
    if not valid:
        return info
    size_bin = shutil.which("arm-none-eabi-size")
    if size_bin:
        proc = subprocess.run(
            [size_bin, str(elf_path)],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode == 0 and len(proc.stdout.splitlines()) >= 2:
            parts = proc.stdout.splitlines()[1].split()
            if len(parts) >= 4:
                info["sections"] = {"text": int(parts[0]), "data": int(parts[1]), "bss": int(parts[2])}
    if symbol:
        objdump_bin = shutil.which("arm-none-eabi-objdump")
        if objdump_bin:
            proc = subprocess.run(
                [objdump_bin, "-d", f"--disassemble={symbol}", str(elf_path)],
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                check=False,
            )
            if proc.returncode == 0 and symbol in proc.stdout:
                info["disasm_lines"] = [
                    _redact_text(ln) for ln in proc.stdout.splitlines() if ln.strip()
                ][:80]
    return info


def _eval_hash_comparability(
    manifest_a: dict[str, Any] | None,
    manifest_b: dict[str, Any] | None,
    parsed_a: dict[str, Any],
    parsed_b: dict[str, Any],
    eval_a: dict[str, Any],
    eval_b: dict[str, Any],
) -> tuple[bool, list[str], bool]:
    reasons: list[str] = []
    if not manifest_a or not manifest_b:
        return False, ["missing_build_manifest_metadata"], False
    fp_a = manifest_a.get("toolchain_fingerprint")
    fp_b = manifest_b.get("toolchain_fingerprint")
    if not isinstance(fp_a, dict) or not isinstance(fp_b, dict):
        return False, ["missing_build_fingerprint_metadata"], False
    for key in _FINGERPRINT_REQUIRED_KEYS:
        if key not in fp_a or key not in fp_b or fp_a[key] in (None, "") or fp_b[key] in (None, ""):
            reasons.append(f"missing_fingerprint_field:{key}")
        elif key != "same_functional_input" and fp_a[key] != fp_b[key]:
            reasons.append(f"fingerprint_mismatch:{key}")

    # R1-P1-06: Cross-check measured build-log & link-order evidence so hand-filled manifest flags cannot hide real diffs!
    obs_cf_a = parsed_a.get("observed_cflags") or []
    obs_cf_b = parsed_b.get("observed_cflags") or []
    if not obs_cf_a or not obs_cf_b:
        reasons.append("missing_measured_compile_flags")
    elif obs_cf_a != obs_cf_b:
        reasons.append("measured_cflags_mismatch")

    obs_lf_a = parsed_a.get("observed_ldflags") or []
    obs_lf_b = parsed_b.get("observed_ldflags") or []
    if not parsed_a.get("link_commands") or not parsed_b.get("link_commands"):
        reasons.append("missing_measured_link_commands")
    elif obs_lf_a != obs_lf_b:
        reasons.append("measured_ldflags_mismatch")

    act_lo_a = eval_a.get("link_coverage", {}).get("actual_link_order") or []
    act_lo_b = eval_b.get("link_coverage", {}).get("actual_link_order") or []
    if not act_lo_a or not act_lo_b:
        reasons.append("missing_measured_link_order")
    else:
        if act_lo_a != act_lo_b:
            reasons.append("measured_link_order_mismatch")
        decl_lo_a = [_norm_build_rel(str(x)) for x in (fp_a.get("link_order") or [])] if isinstance(fp_a.get("link_order"), list) else []
        decl_lo_b = [_norm_build_rel(str(x)) for x in (fp_b.get("link_order") or [])] if isinstance(fp_b.get("link_order"), list) else []
        if decl_lo_a and decl_lo_a != act_lo_a:
            reasons.append("measured_contradicts_manifest:ref_link_order")
        if decl_lo_b and decl_lo_b != act_lo_b:
            reasons.append("measured_contradicts_manifest:new_link_order")

    same_input = bool(fp_a.get("same_functional_input")) and bool(fp_b.get("same_functional_input"))
    if not same_input and not reasons:
        reasons.append("functional_inputs_differ_by_design")
    return len(reasons) == 0, reasons, same_input


def compare_builds(
    ref_log: Path,
    new_log: Path,
    *,
    build_a: Path | None = None,
    build_b: Path | None = None,
    expected_sources: int | None = None,
    bin_a: Path | None = None,
    bin_b: Path | None = None,
    elf_a: Path | None = None,
    elf_b: Path | None = None,
    map_a: Path | None = None,
    map_b: Path | None = None,
    symbol: str | None = None,
) -> dict[str, Any]:
    """P0-03, P1-04 & R1-P0-04: Compare build coverage, real link inputs, diagnostics, BIN/ELF/MAP."""
    if not ref_log.is_file() or not new_log.is_file():
        return {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "compare-builds",
            "read_only": True,
            "status": "FAIL",
            "exit_code": EXIT_FAIL,
            "error": "build log file not found",
        }
    failure_reasons: list[str] = []
    blocked_reasons: list[str] = []
    cond_reasons: list[str] = []

    def _load_manifest(path: Path | None, label: str) -> dict[str, Any] | None:
        if path is None:
            return None
        if not path.is_file():
            failure_reasons.append(f"explicit_artifact_missing:{label}")
            return None
        try:
            loaded = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            blocked_reasons.append(f"invalid_build_manifest_json:{label}")
            return None
        if not isinstance(loaded, dict):
            blocked_reasons.append(f"invalid_build_manifest_type:{label}")
            return None
        return loaded

    man_a = _load_manifest(build_a, "build_a")
    man_b = _load_manifest(build_b, "build_b")
    root_a = Path(str(man_a["build_dir"])).parent if isinstance(man_a, dict) and man_a.get("build_dir") else None
    root_b = Path(str(man_b["build_dir"])).parent if isinstance(man_b, dict) and man_b.get("build_dir") else None
    p_ref = _parse_build_log(ref_log, project_root=root_a)
    p_new = _parse_build_log(new_log, project_root=root_b)

    # Explicitly passed artifacts MUST exist (never silently skipped!)
    for label, art_path in (
        ("bin_a", bin_a),
        ("bin_b", bin_b),
        ("elf_a", elf_a),
        ("elf_b", elf_b),
        ("map_a", map_a),
        ("map_b", map_b),
    ):
        if art_path is not None and not art_path.is_file():
            failure_reasons.append(f"explicit_artifact_missing:{label}")

    eval_ref = _evaluate_single_build(p_ref, man_a, expected_sources)
    eval_new = _evaluate_single_build(p_new, man_b, expected_sources)

    # Multiset diagnostic attribution
    pre_w = p_ref["warnings"] & p_new["warnings"]
    new_w = p_new["warnings"] - p_ref["warnings"]
    res_w = p_ref["warnings"] - p_new["warnings"]
    pre_e = p_ref["errors"] & p_new["errors"]
    new_e = p_new["errors"] - p_ref["errors"]

    def _fmt_counter(c: Counter[tuple[str, str, str, str]]) -> list[dict[str, Any]]:
        return [
            {"file": k[0], "severity": k[1], "flag": k[2], "message": k[3], "count": cnt}
            for k, cnt in sorted(c.items())
        ]

    # Gate BOTH baseline (ref) and candidate (new) manifests symmetrically
    for side, man, ev in (("ref", man_a, eval_ref), ("new", man_b, eval_new)):
        if man is None:
            continue
        if ev["missing_exit_code"]:
            blocked_reasons.append(f"{side}_missing_build_exit_code")
        elif ev["build_exit_code"] != 0:
            failure_reasons.append(f"{side}_build_nonzero_exit:{ev['build_exit_code']}")
        if ev["empty_expected_mappings"]:
            failure_reasons.append(f"{side}_empty_expected_mappings")
        if not ev["compile_coverage"]["coverage_verified"] and not ev["missing_exit_code"]:
            failure_reasons.append(
                "compile_coverage_incomplete_or_duplicate"
                if side == "new"
                else "ref_compile_coverage_incomplete_or_duplicate"
            )
        lstat = ev["link_coverage"]["link_evidence_status"]
        if lstat == "unresolved_response_file":
            blocked_reasons.append(f"{side}_unresolved_response_file")
        elif not ev["link_coverage"]["link_verified"] and not ev["missing_exit_code"]:
            failure_reasons.append(
                "link_coverage_incomplete" if side == "new" else "ref_link_coverage_incomplete"
            )

    if man_b is None and build_b is None:
        cond_reasons.append("compile_and_link_coverage_unverified_without_build_manifest")
        if expected_sources is not None and p_new["compiled_records"] and len(
            {(r["source"], r["object"]) for r in p_new["compiled_records"]}
        ) < expected_sources:
            failure_reasons.append("unique_compiled_count_below_expected_hint")

    if p_new["nothing_to_do"]:
        failure_reasons.append("incremental_noop_build_detected")
    if p_new["portability_errors"]:
        failure_reasons.append("build_portability_error")
    if sum(new_e.values()) > 0:
        failure_reasons.append("new_compile_errors_introduced")
    if sum(pre_e.values()) > 0:
        failure_reasons.append("preexisting_compile_errors_present")
    if sum(new_w.values()) > 0:
        failure_reasons.append("new_compile_warnings_introduced")

    # Symbol / MAP verification (reject empty, header-only stub, or non-GNU-ld map on EITHER side!)
    for side_lbl, mp, man_side, plog_side in (
        ("ref", map_a, man_a, p_ref),
        ("new", map_b, man_b, p_new),
    ):
        if mp is not None and mp.is_file():
            mp_txt = mp.read_text(encoding="utf-8", errors="replace")
            has_map_hdr = (
                "Linker script and memory map" in mp_txt
                or "Discarded input sections" in mp_txt
            )
            has_hex_addr = bool(re.search(r"\b0x[0-9a-fA-F]{4,}\b", mp_txt))
            if not mp_txt.strip() or not has_map_hdr or not has_hex_addr:
                failure_reasons.append(f"invalid_or_empty_map_file:{side_lbl}")
            if isinstance(man_side, dict) and man_side.get("build_dir") and plog_side["link_commands"]:
                map_name = plog_side["link_commands"][-1].get("map_file")
                if map_name:
                    disk_map = Path(str(man_side["build_dir"])) / map_name
                    if (
                        disk_map.is_file()
                        and disk_map.resolve() != mp.resolve()
                        and hashlib.sha256(disk_map.read_bytes()).hexdigest()
                        != hashlib.sha256(mp.read_bytes()).hexdigest()
                    ):
                        failure_reasons.append(f"map_contradicts_build_dir:{side_lbl}")

    sym_report: dict[str, Any] | None = None
    if symbol and (map_a or map_b):
        sym_a = _check_map_symbol(map_a, symbol) if map_a and map_a.is_file() else None
        sym_b = _check_map_symbol(map_b, symbol) if map_b and map_b.is_file() else None
        sym_report = {"symbol": symbol, "ref_status": sym_a, "new_status": sym_b}
        if sym_b in ("discarded_only", "xref_only", "not_found"):
            failure_reasons.append(f"target_symbol_not_active_linked:{sym_b}")

    fp_a_dict = man_a.get("toolchain_fingerprint") if isinstance(man_a, dict) and isinstance(man_a.get("toolchain_fingerprint"), dict) else None
    fp_b_dict = man_b.get("toolchain_fingerprint") if isinstance(man_b, dict) and isinstance(man_b.get("toolchain_fingerprint"), dict) else None
    functional_input_changed = bool(
        fp_a_dict
        and fp_b_dict
        and (not fp_a_dict.get("same_functional_input") or not fp_b_dict.get("same_functional_input"))
        and fp_a_dict.get("input_snapshot_sha256")
        and fp_b_dict.get("input_snapshot_sha256")
        and fp_a_dict.get("input_snapshot_sha256") != fp_b_dict.get("input_snapshot_sha256")
    )

    # BIN comparison & P1-04 hash comparability
    bin_report: dict[str, Any] | None = None
    sha_bin_a: str | None = None
    sha_bin_b: str | None = None
    if bin_a and bin_b and bin_a.is_file() and bin_b.is_file():
        ba = bin_a.read_bytes()
        bb = bin_b.read_bytes()
        sha_a = hashlib.sha256(ba).hexdigest()
        sha_b = hashlib.sha256(bb).hexdigest()
        sha_bin_a, sha_bin_b = sha_a, sha_b
        min_len = min(len(ba), len(bb))
        diffs: list[dict[str, str]] = []
        diff_total = abs(len(ba) - len(bb))
        for idx in range(min_len):
            if ba[idx] != bb[idx]:
                diff_total += 1
                if len(diffs) < 32:
                    diffs.append(
                        {"offset": hex(idx), "a": f"0x{ba[idx]:02x}", "b": f"0x{bb[idx]:02x}"}
                    )
        hash_comp, incomp_reasons, same_input = _eval_hash_comparability(
            man_a, man_b, p_ref, p_new, eval_ref, eval_new
        )
        identical = sha_a == sha_b
        bin_report = {
            "ref_bytes": len(ba),
            "new_bytes": len(bb),
            "ref_sha256": sha_a,
            "new_sha256": sha_b,
            "identical": identical,
            "diff_byte_count": diff_total,
            "diff_sample": diffs,
            "hash_comparable": hash_comp,
            "hash_incomparable_reasons": incomp_reasons,
        }
        if hash_comp and same_input and not identical:
            failure_reasons.append("identical_condition_hash_mismatch")
        if functional_input_changed and identical:
            failure_reasons.append("unexpected_identical_bin_after_functional_change")
        for side_lbl, bp, b_sha, man_side, plog_side in (
            ("ref", bin_a, sha_a, man_a, p_ref),
            ("new", bin_b, sha_b, man_b, p_new),
        ):
            if isinstance(man_side, dict) and man_side.get("build_dir") and plog_side["link_commands"]:
                out_elf_name = plog_side["link_commands"][-1].get("output")
                if out_elf_name:
                    disk_bin = Path(str(man_side["build_dir"])) / Path(out_elf_name).with_suffix(".bin")
                    if (
                        disk_bin.is_file()
                        and disk_bin.resolve() != bp.resolve()
                        and hashlib.sha256(disk_bin.read_bytes()).hexdigest() != b_sha
                    ):
                        failure_reasons.append(f"bin_contradicts_build_dir:{side_lbl}")
        if symbol and not hash_comp and (map_b is None or not map_b.is_file()):
            blocked_reasons.append("missing_semantic_map_evidence")

    elf_report: dict[str, Any] | None = None
    if elf_a or elf_b:
        elf_report = {
            "debug_artifact_warning": "Raw ELF/MAP/LIST files may contain local build paths; keep local and do not publish unredacted.",
            "ref": _inspect_elf_basic(elf_a, symbol) if elf_a and elf_a.is_file() else None,
            "new": _inspect_elf_basic(elf_b, symbol) if elf_b and elf_b.is_file() else None,
        }
        if elf_report["ref"] and not elf_report["ref"]["valid_arm_elf32"]:
            failure_reasons.append("invalid_ref_elf")
        if elf_report["new"] and not elf_report["new"]["valid_arm_elf32"]:
            failure_reasons.append("invalid_new_elf")

        # Cross-verify ELF <-> BIN via objcopy on real linked ELFs & check ELF identity on functional change
        objcopy_bin = shutil.which("arm-none-eabi-objcopy")
        for side_lbl, ep, bp_sha, man_side, plog_side in (
            ("ref", elf_a, sha_bin_a, man_a, p_ref),
            ("new", elf_b, sha_bin_b, man_b, p_new),
        ):
            if ep is None or not ep.is_file():
                continue
            raw_e = ep.read_bytes()
            if len(raw_e) >= 52 and raw_e[:4] == b"\x7fELF":
                phnum = struct.unpack_from("<H", raw_e, 44)[0]
                shnum = struct.unpack_from("<H", raw_e, 48)[0]
                if bp_sha and (phnum > 0 or shnum > 0):
                    if objcopy_bin:
                        import tempfile

                        with tempfile.TemporaryDirectory(prefix="schfirm_objcopy_") as td:
                            tmp_bin = Path(td) / "check.bin"
                            p_oc = subprocess.run(
                                [objcopy_bin, "-O", "binary", str(ep), str(tmp_bin)],
                                capture_output=True,
                                check=False,
                            )
                            if p_oc.returncode != 0 or not tmp_bin.is_file():
                                failure_reasons.append(f"elf_objcopy_failed:{side_lbl}")
                            else:
                                exp_sha = hashlib.sha256(tmp_bin.read_bytes()).hexdigest()
                                if exp_sha != bp_sha:
                                    failure_reasons.append(f"elf_bin_digest_mismatch:{side_lbl}")
                    elif "elf_bin_cross_check_unverified_no_objcopy" not in cond_reasons:
                        cond_reasons.append("elf_bin_cross_check_unverified_no_objcopy")
            if isinstance(man_side, dict) and man_side.get("build_dir") and plog_side["link_commands"]:
                bdir = Path(str(man_side["build_dir"]))
                out_elf_name = plog_side["link_commands"][-1].get("output")
                if out_elf_name:
                    disk_elf = bdir / out_elf_name
                    if (
                        disk_elf.is_file()
                        and disk_elf.resolve() != ep.resolve()
                        and hashlib.sha256(disk_elf.read_bytes()).hexdigest()
                        != hashlib.sha256(raw_e).hexdigest()
                    ):
                        failure_reasons.append(f"elf_contradicts_build_dir:{side_lbl}")

        if (
            functional_input_changed
            and elf_a
            and elf_b
            and elf_a.is_file()
            and elf_b.is_file()
            and hashlib.sha256(elf_a.read_bytes()).hexdigest()
            == hashlib.sha256(elf_b.read_bytes()).hexdigest()
        ):
            failure_reasons.append("unexpected_identical_elf_after_functional_change")

    if failure_reasons:
        status = "FAIL"
        out_rc = EXIT_FAIL
    elif blocked_reasons:
        status = "BLOCKED"
        out_rc = EXIT_BLOCKED
    elif cond_reasons:
        status = "CONDITIONAL_PASS"
        out_rc = EXIT_OK
    else:
        status = "PASS"
        out_rc = EXIT_OK

    return _redact_obj(
        {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "command": "compare-builds",
            "read_only": True,
            "status": status,
            "exit_code": out_rc,
            "ref_build": eval_ref,
            "new_build": eval_new,
            "diagnostics": {
                "preexisting_warning_count": sum(pre_w.values()),
                "new_warning_count": sum(new_w.values()),
                "resolved_warning_count": sum(res_w.values()),
                "preexisting_error_count": sum(pre_e.values()),
                "new_error_count": sum(new_e.values()),
                "portability_error_count": len(p_new["portability_errors"]),
                "preexisting_warnings": _fmt_counter(pre_w),
                "new_warnings": _fmt_counter(new_w),
                "preexisting_errors": _fmt_counter(pre_e),
                "new_errors": _fmt_counter(new_e),
                "portability_errors": p_new["portability_errors"],
            },
            "symbol_check": sym_report,
            "bin_comparison": bin_report,
            "elf_comparison": elf_report,
            "failure_reasons": failure_reasons,
            "blocked_reasons": blocked_reasons,
            "conditional_reasons": cond_reasons,
        }
    )


class _JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        rep = _redact_obj(
            {
                "schema_version": SCHEMA_VERSION,
                "tool": TOOL_NAME,
                "read_only": True,
                "status": "FAIL",
                "exit_code": EXIT_BLOCKED,
                "error": f"cli_argument_error:{message}",
            }
        )
        print(json.dumps(rep, indent=2, ensure_ascii=True))
        raise SystemExit(EXIT_BLOCKED)


def _build_parser() -> argparse.ArgumentParser:
    p = _JsonArgumentParser(
        prog="audit_project.py",
        description="Read-only STM32CubeMX project, log, and build auditor (stdlib only).",
    )
    sub = p.add_subparsers(dest="subcmd", required=True)

    p_snap = sub.add_parser("snapshot", help="Raw-byte file snapshot and USER CODE block index.")
    p_snap.add_argument("project_dir", type=Path)

    p_pre = sub.add_parser("preflight", help="CubeMX compatibility and build portability preflight.")
    p_pre.add_argument("project_dir", type=Path)
    p_pre.add_argument("--env-json", type=Path, default=None)
    p_pre.add_argument("--ioc", dest="ioc_name", default=None, help="Explicit .ioc filename/relative path when multiple exist.")
    p_pre.add_argument("--build-config", default="Debug", help="Target CubeIDE build configuration directory (default: Debug).")

    p_log = sub.add_parser("parse-cubemx-log", help="Structured CubeMX log parser and gate.")
    p_log.add_argument("log_file", type=Path)
    p_log.add_argument("--exit-code", type=int, default=None)
    p_log.add_argument("--timed-out", action="store_true")
    p_log.add_argument("--excerpt", action="store_true")
    p_log.add_argument("--toolchain", default=None)
    p_log.add_argument("--mode", choices=("change", "control", "repeat"), default=None)
    p_log.add_argument("--run-id", default=None)
    p_log.add_argument("--input-ioc-sha256", default=None)
    p_log.add_argument("--input-snapshot-sha256", default=None)
    p_log.add_argument("--output-snapshot-sha256", default=None)
    p_log.add_argument("--project-dir", type=Path, default=None)

    p_cmp = sub.add_parser("compare-projects", help="Compare before/after project copies by mode.")
    p_cmp.add_argument("before_dir", type=Path)
    p_cmp.add_argument("after_dir", type=Path)
    p_cmp.add_argument("--mode", choices=("change", "control", "repeat"), required=True)
    p_cmp.add_argument("--expect", type=Path, default=None)
    p_cmp.add_argument("--log-report", type=Path, default=None)
    p_cmp.add_argument("--prior-log-report", type=Path, default=None)
    p_cmp.add_argument("--pre-gen-dir", type=Path, default=None)
    p_cmp.add_argument("--ioc", dest="ioc_name", default=None, help="Explicit .ioc relative path when multiple exist.")

    p_bld = sub.add_parser("compare-builds", help="Compare build coverage, diagnostics, BIN/ELF/MAP.")
    p_bld.add_argument("ref_log", type=Path)
    p_bld.add_argument("new_log", type=Path)
    p_bld.add_argument("--build-a", type=Path, default=None)
    p_bld.add_argument("--build-b", type=Path, default=None)
    p_bld.add_argument("--expected-sources", type=int, default=None)
    p_bld.add_argument("--bin-a", type=Path, default=None)
    p_bld.add_argument("--bin-b", type=Path, default=None)
    p_bld.add_argument("--elf-a", type=Path, default=None)
    p_bld.add_argument("--elf-b", type=Path, default=None)
    p_bld.add_argument("--map-a", type=Path, default=None)
    p_bld.add_argument("--map-b", type=Path, default=None)
    p_bld.add_argument("--symbol", default=None)

    return p


def main(argv: list[str] | None = None) -> int:
    try:
        args = _build_parser().parse_args(argv)
        if args.subcmd == "snapshot":
            res = snapshot_project(args.project_dir)
        elif args.subcmd == "preflight":
            res = preflight_project(
                args.project_dir,
                env_json=args.env_json,
                ioc_name=args.ioc_name,
                build_config=args.build_config,
            )
        elif args.subcmd == "parse-cubemx-log":
            res = parse_cubemx_log(
                args.log_file,
                exit_code=args.exit_code,
                timed_out=args.timed_out,
                excerpt=args.excerpt,
                toolchain=args.toolchain,
                mode=args.mode,
                run_id=args.run_id,
                input_ioc_sha256=args.input_ioc_sha256,
                input_snapshot_sha256=args.input_snapshot_sha256,
                output_snapshot_sha256=args.output_snapshot_sha256,
                project_dir=args.project_dir,
            )
        elif args.subcmd == "compare-projects":
            res = compare_projects(
                args.before_dir,
                args.after_dir,
                mode=args.mode,
                expect_path=args.expect,
                log_report_path=args.log_report,
                prior_log_report_path=args.prior_log_report,
                pre_gen_dir=args.pre_gen_dir,
                ioc_name=args.ioc_name,
            )
        else:
            res = compare_builds(
                args.ref_log,
                args.new_log,
                build_a=args.build_a,
                build_b=args.build_b,
                expected_sources=args.expected_sources,
                bin_a=args.bin_a,
                bin_b=args.bin_b,
                elf_a=args.elf_a,
                elf_b=args.elf_b,
                map_a=args.map_a,
                map_b=args.map_b,
                symbol=args.symbol,
            )
    except (
        OSError,
        UnicodeDecodeError,
        TypeError,
        ValueError,
        KeyError,
        AttributeError,
        json.JSONDecodeError,
    ) as exc:
        res = {
            "schema_version": SCHEMA_VERSION,
            "tool": TOOL_NAME,
            "read_only": True,
            "status": "FAIL",
            "exit_code": EXIT_FAIL,
            "error": _redact_text(type(exc).__name__),
        }
    print(json.dumps(_redact_obj(res), indent=2, ensure_ascii=True))
    return int(res.get("exit_code", EXIT_FAIL))


if __name__ == "__main__":
    raise SystemExit(main())
