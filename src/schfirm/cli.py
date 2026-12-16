"""图码直通 (SchFirm) CLI 入口：环境自检、网表只读解析与本机 Skill 发现."""

from __future__ import annotations

import argparse
import json
import shutil
import sys
from collections import Counter
from pathlib import Path
from typing import Any

from schfirm.compact import compact_component
from schfirm.envelope import StageStatus, build_envelope, write_stage_artifact
from schfirm.native_sch import (
    compare_netlists,
    read_native_eprj3_project,
    read_native_esch2_file,
)
from schfirm.netlist import (
    ExportedNetlist,
    NetlistFormatError,
    read_exported_netlist_file,
    trace_component,
    trace_endpoint,
    trace_net,
)
from schfirm.resource_check import check_mcu_resources_file
from schfirm.skills_bridge import (
    discover_workspace_readonly,
    inspect_companion_skills,
)
from schfirm.v3_log import parse_v3_log_file

KNOWN_TOOL_FALLBACKS: dict[str, list[str]] = {
    "lceda-pro": [
        "C:/Program Files/lceda-pro/lceda-pro.exe",
        "D:/嘉立创EDA/lceda-pro/lceda-pro.exe",
    ],
    "UV4": [
        "C:/Keil_v5/UV4/UV4.exe",
        "D:/Keil_v5/UV4/UV4.exe",
        "D:/keil/UV4/UV4.exe",
    ],
    "JLink": [
        "C:/Program Files/SEGGER/JLink/JLink.exe",
        "C:/Program Files (x86)/SEGGER/JLink/JLink.exe",
    ],
    "WCHISPTool": [
        "C:/WCHISPTool/WCHISPTool.exe",
        "D:/WCHISPTool/WCHISPTool.exe",
    ],
    "riscv-none-embed-gcc": [
        "C:/MounRiver/MounRiver_Studio/toolchain/RISC-V Embedded GCC/bin/riscv-none-embed-gcc.exe",
        "D:/MounRiver/MounRiver_Studio/toolchain/RISC-V Embedded GCC/bin/riscv-none-embed-gcc.exe",
        "D:/MRS_Community/toolchain/RISC-V Embedded GCC/bin/riscv-none-embed-gcc.exe",
    ],
    "riscv-none-elf-gcc": [
        "C:/MounRiver/MounRiver_Studio2/resources/app/resources/win32/components/WCH/Toolchain/RISC-V Embedded GCC12/bin/riscv-none-elf-gcc.exe",
        "D:/MounRiver/MounRiver_Studio2/resources/app/resources/win32/components/WCH/Toolchain/RISC-V Embedded GCC12/bin/riscv-none-elf-gcc.exe",
    ],
}

TASK_TOOL_PROBES: dict[str, list[str]] = {
    "schematic": ["lceda-pro", "easyeda"],
    "build": [
        "arm-none-eabi-gcc",
        "riscv-none-embed-gcc",
        "riscv-none-elf-gcc",
        "cmake",
        "ninja",
        "mingw32-make",
        "UV4",
        "unify_builder",
        "cppcheck",
    ],
    "debug": [
        "STM32_Programmer_CLI",
        "ST-LINK_gdbserver",
        "arm-none-eabi-gdb",
        "pyocd",
        "openocd",
        "probe-rs",
        "JLink",
        "WCHISPTool",
        "embedded-debugger-mcp",
    ],
}


def _locate_binary(name: str) -> str | None:
    on_path = shutil.which(name)
    if on_path:
        return Path(on_path).as_posix()

    if name == "embedded-debugger-mcp":
        cargo_bin = Path.home() / ".cargo" / "bin" / "embedded-debugger-mcp.exe"
        if cargo_bin.exists():
            return cargo_bin.as_posix()

    if name == "ST-LINK_gdbserver":
        prog = shutil.which("STM32_Programmer_CLI")
        if prog:
            clt_root = Path(prog).resolve().parents[2]
            candidate = clt_root / "STLink-gdb-server" / "bin" / "ST-LINK_gdbserver.exe"
            if candidate.exists():
                return candidate.as_posix()

    for candidate_str in KNOWN_TOOL_FALLBACKS.get(name, []):
        p = Path(candidate_str)
        if p.exists():
            return p.as_posix()
    return None


def cmd_doctor(args: argparse.Namespace) -> int:
    task = args.task
    core_probes = [
        "lceda-pro",
        "easyeda",
        "arm-none-eabi-gcc",
        "arm-none-eabi-gdb",
        "riscv-none-embed-gcc",
        "riscv-none-elf-gcc",
        "cmake",
        "ninja",
        "mingw32-make",
        "UV4",
        "unify_builder",
        "cppcheck",
        "STM32_Programmer_CLI",
        "ST-LINK_gdbserver",
        "pyocd",
        "openocd",
        "probe-rs",
        "JLink",
        "WCHISPTool",
        "embedded-debugger-mcp",
    ]
    probes = core_probes if task == "all" else TASK_TOOL_PROBES[task]
    found: dict[str, str | None] = {name: _locate_binary(name) for name in probes}

    warnings: list[str] = []
    if task in ("all", "schematic") and not found.get("lceda-pro") and not found.get("easyeda"):
        warnings.append(
            "未检出 lceda-pro 或 easyeda 客户端（离线导出网表 JSON 与 .eprj3/.esch2 只读解析仍可运行）"
        )
    if task in ("all", "build"):
        if not found.get("arm-none-eabi-gcc"):
            warnings.append("未检出 arm-none-eabi-gcc（STM32F103 / GD32F303 GCC 构建需要安装）")
        if not (found.get("riscv-none-embed-gcc") or found.get("riscv-none-elf-gcc")):
            warnings.append(
                "尚未检出沁恒 RISC-V GCC 工具链（CH32V203 交叉编译需在 M2/M3 阶段前安装 MounRiver Studio 或 xpack-riscv-none-elf-gcc）"
            )
        if not found.get("cppcheck"):
            warnings.append("尚未检出 cppcheck（可选静态检查，M2 阶段前建议安装）")

    companion_summary: dict[str, Any] | None = None
    manifest_ok = True
    try:
        companion_info = inspect_companion_skills(redact_home=True)
        companion_summary = {
            "manifest_source": companion_info["manifest_source"],
            "discovery_mode": companion_info["discovery_mode"],
            "total_manifest_skills": companion_info["total_manifest_skills"],
            "available_count": companion_info["available_count"],
            "available_skills": companion_info["available_skills"],
        }
    except (FileNotFoundError, ValueError) as exc:
        manifest_ok = False
        warnings.append(f"未能读取受信配套 Skill 清单: {exc}")

    if not manifest_ok:
        status: StageStatus = "CONDITIONAL_PASS"
    elif task == "schematic":
        status = "PASS"
    elif task == "debug":
        has_any_probe_cli = any(found.get(k) for k in TASK_TOOL_PROBES["debug"])
        status = "PASS" if has_any_probe_cli else "CONDITIONAL_PASS"
    else:
        ready_for_arm = bool(found.get("arm-none-eabi-gcc"))
        status = "PASS" if ready_for_arm else "CONDITIONAL_PASS"

    envelope = build_envelope(
        stage="doctor",
        tier="hard_fact",
        status=status,
        warnings=warnings,
        data={
            "task_scope": task,
            "python_version": sys.version.split()[0],
            "tools": found,
            "m0_ready": bool(found.get("arm-none-eabi-gcc")) if task != "schematic" else True,
            "m2_riscv_ready": bool(
                found.get("riscv-none-embed-gcc") or found.get("riscv-none-elf-gcc")
            ),
            "companion_skills": companion_summary,
        },
    )
    if args.out:
        write_stage_artifact(Path(args.out), envelope)
    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return 0


def cmd_inspect_v3(args: argparse.Namespace) -> int:
    target = Path(args.path)
    doc = parse_v3_log_file(target)
    counts = Counter(rec.record_type for rec in doc.active_records.values())
    data: dict[str, Any] = {
        "source_path": target.as_posix(),
        "doc_type": doc.doc_type,
        "doc_id": doc.doc_id,
        "header_client": doc.header_client,
        "is_deleted": doc.is_deleted,
        "total_lines": doc.total_lines,
        "active_record_count": len(doc.active_records),
        "record_type_counts": dict(sorted(counts.items())),
    }
    envelope = build_envelope(
        stage="inspect_v3",
        tier="hard_fact",
        status="PASS" if not doc.is_deleted else "BLOCKED",
        data=data,
    )
    if args.out:
        write_stage_artifact(Path(args.out), envelope)
    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return 0


def _load_any_netlist(path: Path, *, pcb_only: bool = False) -> ExportedNetlist:
    suffix = path.suffix.lower()
    if suffix == ".eprj3":
        return read_native_eprj3_project(path, pcb_only=pcb_only)
    if suffix == ".esch2":
        return read_native_esch2_file(path, pcb_only=pcb_only)
    return read_exported_netlist_file(path)


def cmd_read_netlist(args: argparse.Namespace) -> int:
    target = Path(args.path)
    try:
        netlist = _load_any_netlist(target, pcb_only=args.pcb_only)
    except NetlistFormatError as exc:
        envelope = build_envelope(
            stage="read_netlist",
            tier="hard_fact",
            status="FAIL",
            warnings=[str(exc)],
            data={
                "source_path": target.as_posix(),
                "error_type": exc.error_type,
                "subject": exc.subject,
                "error": str(exc),
            },
        )
        if args.out:
            write_stage_artifact(Path(args.out), envelope)
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
        return 1

    if args.compare:
        ref_path = Path(args.compare)
        try:
            ref_netlist = _load_any_netlist(ref_path, pcb_only=args.pcb_only)
        except NetlistFormatError as exc:
            envelope = build_envelope(
                stage="read_netlist",
                tier="hard_fact",
                status="FAIL",
                warnings=[str(exc)],
                data={"source_path": ref_path.as_posix(), "error": str(exc)},
            )
            print(json.dumps(envelope, ensure_ascii=False, indent=2))
            return 1
        diff = compare_netlists(netlist, ref_netlist)
        comp_status = diff["comparable_status"]
        comp_warnings: list[str] = []
        if comp_status == "exact_match":
            status: StageStatus = "PASS"
            rc_out = 0
        elif comp_status == "mismatch":
            status = "FAIL"
            rc_out = 1
            comp_warnings.append(
                f"原生与对照网表存在明确差异: missing_comps={len(diff['missing_components_in_native'])}, "
                f"extra_comps={len(diff['extra_components_in_native'])}, "
                f"pin_diffs={diff['pin_diff_count']}, attr_diffs={diff['component_attr_diff_count']}"
            )
            if diff["uncomparable_count"]:
                comp_warnings.append(f"另有 {diff['uncomparable_count']} 项因歧义或缺失无法完整比较")
        elif comp_status == "uncomparable":
            status = "BLOCKED"
            rc_out = 2
            comp_warnings.append(
                f"存在 {diff['uncomparable_count']} 项元件、针脚或连接信息不完整或有歧义，无法确认零差异"
            )
        elif comp_status == "partial_coverage_match":
            status = "CONDITIONAL_PASS"
            rc_out = 0
            comp_warnings.append(
                f"已解析引脚一致（matched_pins={diff['matched_pin_count']}），仍有 "
                f"{diff['coverage_gap_count']} 项解析缺口，无法确认全部连接一致"
            )
        else:
            status = "CONDITIONAL_PASS"
            rc_out = 0
            comp_warnings.append("两侧网表均不含任何有效元件（empty_inputs），无法证明连通一致性")

        envelope = build_envelope(
            stage="read_netlist",
            tier="hard_fact",
            status=status,
            warnings=comp_warnings,
            data={
                "source_path": netlist.source_path,
                "reference_path": ref_netlist.source_path,
                "format": netlist.format_name,
                "comparison": diff,
            },
        )
        if args.out:
            write_stage_artifact(Path(args.out), envelope)
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
        return rc_out

    warnings: list[str] = []
    if netlist.duplicate_designators:
        warnings.append(
            f"检测到重复位号: {', '.join(netlist.duplicate_designators)}（相关端点需消歧，不可静默任取首项）"
        )
    if netlist.missing_pin_map_components:
        warnings.append(f"存在 {netlist.missing_pin_map_components} 个元件缺失 pinInfoMap 字段")
    if netlist.missing_net_pins:
        warnings.append(f"存在 {netlist.missing_net_pins} 个引脚的连接状态未知（missing_field）")
    if netlist.deleted_components:
        warnings.append(f"跳过 {len(netlist.deleted_components)} 个已删除元件记录")

    schema_coverage_gaps = [gap.to_dict() for gap in netlist.coverage_gaps]
    if schema_coverage_gaps:
        warnings.append(
            f"原理图存在 {len(schema_coverage_gaps)} 项解析缺口，无法确认完整连通性。"
            "请查阅 coverage_gaps 中的页面、图元和原因。"
        )

    if args.endpoint:
        try:
            query_result = trace_endpoint(netlist, args.endpoint)
        except ValueError as exc:
            envelope = build_envelope(
                stage="read_netlist",
                tier="hard_fact",
                status="FAIL",
                warnings=[str(exc)],
                data={"source_path": netlist.source_path, "error": str(exc)},
            )
            print(json.dumps(envelope, ensure_ascii=False, indent=2))
            return 2

        reason = query_result["reason"]
        if reason in (
            "ambiguous_designator",
            "ambiguous_pin",
            "missing_pin_map",
            "missing_pin_net_field",
            "incomplete_wire_connectivity",
        ):
            status: StageStatus = "BLOCKED"
            warnings.append(f"端点 '{args.endpoint}' 无法唯一判定连接状态 (reason={reason})")
        elif reason in ("component_not_found", "pin_not_found"):
            status = "CONDITIONAL_PASS"
            warnings.append(f"在已解析网表中未找到目标端点 '{args.endpoint}' (reason={reason})")
        elif schema_coverage_gaps:
            status = "CONDITIONAL_PASS"
        else:
            status = "PASS"

        data: dict[str, Any] = {
            "source_path": netlist.source_path,
            "source_sha256": netlist.source_sha256,
            "format": netlist.format_name,
            "format_version": netlist.format_version,
            "project_id": netlist.project_id,
            "parse_status": "ok",
            "query_mode": "endpoint",
            "query_result": query_result,
            "coverage_gaps": schema_coverage_gaps,
            "summary": netlist.summary_dict(),
        }
    elif args.component:
        query_result = trace_component(netlist, args.component)
        reason = query_result["reason"]
        if reason in (
            "ambiguous_designator",
            "duplicate_pin_number",
            "missing_pin_map",
            "empty_pin_map",
        ):
            status = "BLOCKED"
            warnings.append(
                f"位号 '{args.component}' 存在结构歧义、重复针号或缺失/空针表 (reason={reason})"
            )
        elif reason == "incomplete_wire_connectivity":
            status = "BLOCKED"
            warnings.append(f"位号 '{args.component}' 所在页的线段信息不完整，无法确认全部引脚连接")
        elif reason == "component_not_found":
            status = "CONDITIONAL_PASS"
            warnings.append(f"在已解析网表中未找到位号 '{args.component}'")
        else:
            has_missing_pin = any(
                p["connection_status"] == "missing_field"
                for m in query_result["matches"]
                for p in m["pins"]
            )
            status = "CONDITIONAL_PASS" if (has_missing_pin or schema_coverage_gaps) else "PASS"

        data = {
            "source_path": netlist.source_path,
            "source_sha256": netlist.source_sha256,
            "format": netlist.format_name,
            "format_version": netlist.format_version,
            "project_id": netlist.project_id,
            "parse_status": "ok",
            "query_mode": "component",
            "query_result": query_result,
            "coverage_gaps": schema_coverage_gaps,
            "summary": netlist.summary_dict(),
        }
    elif args.net:
        query_result = trace_net(netlist, args.net)
        if not query_result["found"]:
            status = "CONDITIONAL_PASS"
            warnings.append(f"在已解析网表中未找到网络 '{args.net}'")
        else:
            status = "CONDITIONAL_PASS" if netlist.has_structural_gaps else "PASS"

        data = {
            "source_path": netlist.source_path,
            "source_sha256": netlist.source_sha256,
            "format": netlist.format_name,
            "format_version": netlist.format_version,
            "project_id": netlist.project_id,
            "parse_status": "ok",
            "query_mode": "net",
            "query_result": query_result,
            "coverage_gaps": schema_coverage_gaps,
            "summary": netlist.summary_dict(),
        }
    else:
        status = "CONDITIONAL_PASS" if netlist.has_structural_gaps else "PASS"
        data = netlist.to_dict(summary_only=args.summary_only)

    if args.compact and args.component:
        if status != "PASS":
            fallback = reason if reason != "ok" else status
        elif netlist.duplicate_designators:
            fallback = "duplicate_designators"
        else:
            data, fallback = compact_component(data)
        if fallback:
            warnings.append(f"compact_fallback: {fallback}")

    envelope = build_envelope(
        stage="read_netlist",
        tier="hard_fact",
        status=status,
        warnings=warnings,
        data=data,
    )
    if args.out:
        write_stage_artifact(Path(args.out), envelope)
    if args.compact:
        print(json.dumps(envelope, ensure_ascii=False, separators=(",", ":")))
    else:
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return 0


def cmd_tools(args: argparse.Namespace) -> int:
    manifest_path = Path(args.manifest) if args.manifest else None
    try:
        catalog = inspect_companion_skills(
            manifest_path=manifest_path,
            category=args.category,
            redact_home=not args.show_paths,
        )
    except (FileNotFoundError, ValueError) as exc:
        envelope = build_envelope(
            stage="tools",
            tier="hard_fact",
            status="FAIL",
            warnings=[str(exc)],
            data={"error": str(exc)},
        )
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
        return 1

    warnings: list[str] = []
    status: StageStatus = "PASS"
    exit_code = 0

    mismatched = [
        s["id"] for s in catalog["skills"] if s["skill_md_digest_matches_manifest"] is False
    ]
    unverified_scripts = [
        s["id"] for s in catalog["skills"] if s.get("all_read_only_scripts_verified") is False
    ]
    if mismatched:
        warnings.append(
            f"以下本机 Skill 的 SKILL.md 摘要与清单记录不一致（已升级或被改动）: {', '.join(mismatched)}"
        )
    if unverified_scripts:
        warnings.append(
            f"以下本机 Skill 的只读脚本或本地依赖未通过执行前核验: {', '.join(unverified_scripts)}"
        )

    data: dict[str, Any] = {
        "catalog_status": "ok",
        "catalog": catalog,
        "discovery_scope": "none",
    }

    if args.discover_workspace:
        if args.category:
            warnings.append(
                f"--category={args.category} 仅过滤清单列表；工作区发现始终按标准只读扫描集（workflow/keil/gcc/eide{' + serial' if args.include_ports else ''}）执行并强制执行前核验"
            )
        try:
            disc = discover_workspace_readonly(
                Path(args.discover_workspace),
                manifest_path=manifest_path,
                include_ports=args.include_ports,
                allow_fallback=not args.no_fallback,
                script_timeout=args.timeout,
            )
        except FileNotFoundError as exc:
            envelope = build_envelope(
                stage="tools",
                tier="hard_fact",
                status="FAIL",
                warnings=[str(exc)],
                data={"catalog": catalog, "error": str(exc)},
            )
            print(json.dumps(envelope, ensure_ascii=False, indent=2))
            return 1

        data["discovery_scope"] = "workspace_readonly"
        data["workspace_discovery"] = disc
        summary = disc["summary"]
        for fb in summary["failed_backends"]:
            fb_note = (
                "已执行原生只读回退"
                if fb["fallback_executed"] and fb["fallback_ok"]
                else "未回退或回退亦失败"
            )
            verb = (
                "执行前核验阻断（未执行）"
                if fb["failure_kind"] == "pre_exec_verification_failed"
                else "执行失败"
            )
            warnings.append(
                f"配套后端 '{fb['skill']}' {verb} ({fb['failure_kind']}: {fb['diagnostic']})；{fb_note}"
            )

        if summary["unresolved_failures"] > 0:
            if summary.get("unresolved_pre_exec_blocks", 0) == summary["unresolved_failures"]:
                status = "BLOCKED"
                exit_code = 2
            else:
                status = "FAIL"
                exit_code = 1
        elif summary["companion_failed"] > 0 or mismatched or unverified_scripts:
            status = "CONDITIONAL_PASS"
        else:
            status = "PASS"
    elif mismatched or unverified_scripts:
        status = "CONDITIONAL_PASS"

    envelope = build_envelope(
        stage="tools",
        tier="hard_fact",
        status=status,
        warnings=warnings,
        data=data,
    )
    if args.out:
        write_stage_artifact(Path(args.out), envelope)
    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return exit_code


def cmd_check_resources(args: argparse.Namespace) -> int:
    target = Path(args.path)
    try:
        result = check_mcu_resources_file(target)
    except (OSError, TypeError, ValueError, json.JSONDecodeError) as exc:
        envelope = build_envelope(
            stage="check_resources",
            tier="hard_fact",
            status="FAIL",
            warnings=[str(exc)],
            data={"source_path": target.as_posix(), "error": str(exc)},
        )
        print(json.dumps(envelope, ensure_ascii=False, indent=2))
        return 1

    if not result.verified_profile:
        status: StageStatus = "BLOCKED"
        warnings = list(result.coverage_gaps)
    elif result.conflict_count > 0:
        status = "FAIL"
        warnings = [f"检测到 {result.conflict_count} 项资源冲突"]
    elif result.unknown_count > 0 or result.coverage_gaps:
        status = "CONDITIONAL_PASS"
        warnings = [
            f"无确定性硬冲突，但存在 {result.unknown_count} 项未知项与 {len(result.coverage_gaps)} 项覆盖缺口"
        ]
    else:
        status = "PASS"
        warnings = []

    envelope = build_envelope(
        stage="check_resources",
        tier="hard_fact",
        status=status,
        warnings=warnings,
        data={
            "source_path": target.as_posix(),
            **result.to_dict(),
        },
    )
    if args.out:
        write_stage_artifact(Path(args.out), envelope)
    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return 1 if status == "FAIL" else 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="schfirm",
        description="图码直通 (SchFirm) —— 原理图与源码协同的嵌入式开发 AI 助手工具集",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_doc = sub.add_parser("doctor", help="按任务只读检查本机 EDA、编译器、探针与配套 Skill 状态")
    p_doc.add_argument(
        "--task",
        choices=("all", "schematic", "build", "debug"),
        default="all",
        help="按任务范围收敛工具检查项（默认 all）",
    )
    p_doc.add_argument("--out", help="可选落盘 JSON 产物路径（默认仅输出到 stdout）")
    p_doc.set_defaults(func=cmd_doctor)

    p_v3 = sub.add_parser("inspect-v3", help="只读归并解析单个嘉立创EDA V3 日志文件 (.esch2/.epcb2)")
    p_v3.add_argument("path", help="V3 日志文件路径")
    p_v3.add_argument("--out", help="可选落盘 JSON 产物路径")
    p_v3.set_defaults(func=cmd_inspect_v3)

    p_net = sub.add_parser(
        "read-netlist",
        help="只读解析导出的网表 JSON 或原生 .eprj3/.esch2 工程，支持端点追踪与逐针核对",
    )
    p_net.add_argument("path", help="导出网表 JSON 或原生 .eprj3/.esch2 路径")
    query_group = p_net.add_mutually_exclusive_group()
    query_group.add_argument("--component", help="按位号追踪该器件所有引脚及对端（如 J6）")
    query_group.add_argument("--endpoint", help="按 '位号.针号' 追踪单针及同网对端（如 J6.3）")
    query_group.add_argument("--net", help="按网络名列出连接的全部端点")
    query_group.add_argument(
        "--compare",
        help="与另一份对照网表（如导出 V7-sch.json）做逐针零差异比对",
    )
    # Preserve the previously unambiguous argparse prefix shared with --compact.
    query_group.add_argument("--compa", dest="compare", help=argparse.SUPPRESS)
    p_net.add_argument(
        "--pcb-only",
        action="store_true",
        help="仅保留 Convert to PCB != no 的器件（排除纯原理图参考符号）",
    )
    p_net.add_argument("--summary-only", action="store_true", help="仅输出统计与不确定项摘要")
    p_net.add_argument(
        "--compact",
        action="store_true",
        help="仅用于 --component（紧凑针脚表）或 --endpoint（原结构单行 JSON）",
    )
    p_net.add_argument("--out", help="可选落盘 JSON 产物路径")
    p_net.set_defaults(func=cmd_read_netlist)

    p_tools = sub.add_parser(
        "tools",
        help="只读盘点 manifest.json 中的 18 项配套 Skill，并可对指定工作区做零写入发现",
    )
    p_tools.add_argument(
        "--category",
        choices=(
            "methodology",
            "review",
            "orchestration",
            "build",
            "debug_flash",
            "observe_io",
            "rtos",
            "eda",
        ),
        help="按能力分类过滤清单输出（不影响 --discover-workspace 的标准扫描集）",
    )
    p_tools.add_argument(
        "--discover-workspace",
        help="对指定工作区执行严格零写入发现（优先复用本机已安装 Skill，失败或缺失时默认回退原生扫描）",
    )
    p_tools.add_argument(
        "--include-ports",
        action="store_true",
        help="配合 --discover-workspace 时额外只读枚举系统串口（不打开串口）",
    )
    p_tools.add_argument(
        "--no-fallback",
        action="store_true",
        help="配套脚本失败时不自动回退原生扫描，直接返回 FAIL（用于故障定位与严格验证）",
    )
    p_tools.add_argument(
        "--timeout",
        type=int,
        default=20,
        help="配套只读脚本单次执行超时秒数（默认 20）",
    )
    p_tools.add_argument("--manifest", help="显式指定 manifest.json 路径")
    p_tools.add_argument(
        "--show-paths",
        action="store_true",
        help="显示本机完整路径（默认将用户主目录脱敏为 ~/）",
    )
    p_tools.add_argument("--out", help="可选落盘 JSON 产物路径")
    p_tools.set_defaults(func=cmd_tools)

    p_res = sub.add_parser(
        "check-resources",
        help="按已核验芯片规则只读核查整组复用、DMA 固定通道、EXTI 与 BOOT0 资源冲突",
    )
    p_res.add_argument("path", help="显式资源分配 JSON 路径")
    p_res.add_argument("--out", help="可选落盘 JSON 产物路径")
    p_res.set_defaults(func=cmd_check_resources)

    return parser


def _configure_utf8_stdio() -> None:
    """统一 CLI 标准输出/错误编码为 UTF-8，避免中文 Windows 默认 CP936 管道导致 JSON 解码失败."""
    for stream in (sys.stdout, sys.stderr):
        reconfig = getattr(stream, "reconfigure", None)
        if callable(reconfig):
            try:
                reconfig(encoding="utf-8", errors="replace")
            except (AttributeError, OSError, ValueError):
                pass


def main(argv: list[str] | None = None) -> int:
    _configure_utf8_stdio()
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "compact", False):
        target = args.component or args.endpoint
        if args.summary_only or not target or not target.strip():
            parser.error("--compact 仅支持非空 --component 或 --endpoint，不能与 --summary-only 合用")
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
