"""Subprocess integration tests for standalone read-only audit_project.py (P1-T3)."""

from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPT = REPO_ROOT / "skills" / "schfirm" / "scripts" / "audit_project.py"


def _run_audit(*args: str | Path) -> tuple[int, dict[str, Any], str]:
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(SCRIPT), *(str(a) for a in args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.stdout.strip(), f"empty stdout; rc={proc.returncode}, stderr={proc.stderr!r}"
    data = json.loads(proc.stdout)
    return proc.returncode, data, proc.stdout


def _assert_no_abs_paths(raw: str, *forbidden: Path) -> None:
    for p in forbidden:
        for cand in (str(p), str(p.resolve()), p.as_posix(), p.resolve().as_posix()):
            assert cand not in raw
    assert not re.search(r"[A-Za-z]:[\\/]", raw)
    assert not re.search(r"\\\\[A-Za-z0-9_.-]+\\", raw)


def _write_minimal_project(root: Path, *, baud: int = 9600, extra_c: bool = False) -> None:
    (root / "Core" / "Src").mkdir(parents=True, exist_ok=True)
    (root / "Core" / "Inc").mkdir(parents=True, exist_ok=True)
    (root / "APP" / "Src").mkdir(parents=True, exist_ok=True)
    (root / "Debug" / "Core" / "Src").mkdir(parents=True, exist_ok=True)
    (root / "Debug" / "APP" / "Src").mkdir(parents=True, exist_ok=True)

    (root / "demo.ioc").write_text(
        "File.Version=6\n"
        "Mcu.CPN=STM32F103C8T6\n"
        "Mcu.Family=STM32F1\n"
        "Mcu.Package=LQFP48\n"
        "MxCube.Version=6.15.0\n"
        "MxDb.Version=DB.6.0.150\n"
        "ProjectManager.AskForMigrate=true\n"
        "ProjectManager.FirmwarePackage=STM32Cube FW_F1 V1.8.6\n"
        "ProjectManager.KeepUserCode=true\n"
        "ProjectManager.TargetToolchain=STM32CubeIDE\n"
        f"USART3.BaudRate={baud}\n"
        "USART3.IPParameters=BaudRate\n",
        encoding="utf-8",
    )
    (root / "Core" / "Src" / "usart.c").write_text(
        "/* USER CODE BEGIN 0 */\n"
        "uint8_t u_buf[256];\n"
        "/* USER CODE END 0 */\n"
        "void MX_USART3_UART_Init(void) {\n"
        f"  huart3.Init.BaudRate = {baud};\n"
        "}\n"
        "/* USER CODE BEGIN 1 */\n"
        "/* USER CODE END 1 */\n",
        encoding="utf-8",
    )
    (root / "Core" / "Src" / "main.c").write_text(
        "/* USER CODE BEGIN 2 */\n"
        "main_task_init();\n"
        "/* USER CODE END 2 */\n",
        encoding="utf-8",
    )
    (root / "APP" / "Src" / "task_main.c").write_text(
        "void main_task_init(void) {}\n", encoding="utf-8"
    )
    if extra_c:
        (root / "Core" / "Src" / "spi.c").write_text("void MX_SPI1_Init(void) {}\n", encoding="utf-8")

    (root / "STM32F103C8TX_FLASH.ld").write_text("MEMORY { FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 64K }\n", encoding="utf-8")
    (root / "Debug" / "sources.mk").write_text(
        "SUBDIRS := \\\nCore/Src \\\nAPP/Src \\\n", encoding="utf-8"
    )
    (root / "Debug" / "objects.list").write_text(
        '"./Core/Src/main.o"\n"./Core/Src/usart.o"\n"./APP/Src/task_main.o"\n',
        encoding="utf-8",
    )
    (root / "Debug" / "makefile").write_text(
        "RM := rm -rf\n"
        "demo.elf: $(OBJS) ../STM32F103C8TX_FLASH.ld objects.list\n"
        '\tarm-none-eabi-gcc -T"../STM32F103C8TX_FLASH.ld" @"objects.list" -o demo.elf\n',
        encoding="utf-8",
    )
    (root / "Debug" / "Core" / "Src" / "subdir.mk").write_text(
        'arm-none-eabi-gcc -I../Core/Inc -c "$<" -o "$@"\n', encoding="utf-8"
    )


def test_cubemx_log_counts_and_status(tmp_path: Path) -> None:
    """P1-01 & P1-02：合成日志 + 本地历史摘录，精确区分 18 = 16 源码/头 + 2 临时及判定顺序."""
    # 1. Clean full log -> PASS
    clean_log = tmp_path / "clean.log"
    clean_log.write_text(
        "2026-12-24 10:00:00,000 [INFO] MainFrame:149 - AppUserModelID : STM32CubeMX.6.15.0\n"
        "2026-12-24 10:00:01,000 [INFO] MicroXplorer:498 - Change Database Version : DB.6.0.150\n"
        "2026-12-24 10:00:02,000 [INFO] CodeEngine:321 - Generated code: C:\\secret\\proj\\Core\\Src\\usart.c\n"
        "2026-12-24 10:00:02,100 [INFO] CodeEngine:321 - Generated code: C:\\secret\\proj\\Core\\Inc\\usart.h\n"
        "2026-12-24 10:00:02,200 [INFO] CodeEngine:321 - Generated code: C:\\secret\\proj\\MXTmpFiles\\license.tmp\n"
        "2026-12-24 10:00:02,300 [INFO] CodeEngine:321 - Generated code: C:\\secret\\proj\\Core\\Src\\usart.c\n"
        "2026-12-24 10:00:02,400 [INFO] CodeEngine:321 - Generated code: C:\\secret\\proj\\assets\\notes.txt\n"
        "[INFO ] 2026-12-24 10:00:03,000 CubeIdeServices - End Cube IDE services\n"
        "OK\n"
        "exit\n"
        "Bye bye\n",
        encoding="utf-8",
    )
    rc, rep, raw = _run_audit("parse-cubemx-log", clean_log, "--exit-code", "0")
    assert rc == 0 and rep["status"] == "PASS"
    gen = rep["generated_records"]
    assert gen["raw_count"] == 5
    assert gen["source_header_count"] == 3
    assert gen["temp_count"] == 1
    assert gen["other_count"] == 1
    assert gen["unique_source_header_paths"] == ["Core/Inc/usart.h", "Core/Src/usart.c"]
    assert "secret" not in raw
    _assert_no_abs_paths(raw, tmp_path)

    # 2. Timed out -> BLOCKED (even if exit code 1)
    rc_to, rep_to, _ = _run_audit("parse-cubemx-log", clean_log, "--exit-code", "1", "--timed-out")
    assert rc_to == 2 and rep_to["status"] == "BLOCKED"

    # 3. Missing exit code -> BLOCKED (cannot assume success)
    rc_no_rc, rep_no_rc, _ = _run_audit("parse-cubemx-log", clean_log)
    assert rc_no_rc == 2 and rep_no_rc["status"] == "BLOCKED"

    # 4. Background AdobePublisher telemetry SocketTimeoutException -> CONDITIONAL_PASS (not BLOCKED) when run finishes cleanly
    tele_log = tmp_path / "telemetry_timeout.log"
    tele_log.write_text(
        clean_log.read_text(encoding="utf-8")
        + "2026-12-24 17:03:47,992 [ERROR] AdobePublisher:162 - Exception while opening the connection: "
        "java.net.SocketTimeoutException: Read timed out\n",
        encoding="utf-8",
    )
    rc_tl, rep_tl, _ = _run_audit("parse-cubemx-log", tele_log, "--exit-code", "0")
    assert rc_tl == 0 and rep_tl["status"] == "CONDITIONAL_PASS", rep_tl
    assert rep_tl["diagnostics"]["other_errors"] == 1
    assert rep_tl["diagnostics"]["dialog_or_timeout_signals"] == []

    # 4. Missing terminators -> FAIL
    trunc_log = tmp_path / "trunc.log"
    trunc_log.write_text(
        "2026-12-24 10:00:02,000 [INFO] CodeEngine:321 - Generated code: <test>\\Core\\Src\\main.c\n",
        encoding="utf-8",
    )
    rc_tr, rep_tr, _ = _run_audit("parse-cubemx-log", trunc_log, "--exit-code", "0")
    assert rc_tr == 1 and rep_tr["status"] == "FAIL"

    # 5. Optional historical balance car extract replay (18 = 16 src/hdr + 2 tmp, 21 opt, 10 CodeEngine)
    hist_log = (
        REPO_ROOT / "dist" / "cubemx-balance-car-9c461428" / "evidence" / "A.CubeMX-extract.log"
    )
    if hist_log.is_file():
        rc_h, rep_h, raw_h = _run_audit(
            "parse-cubemx-log", hist_log, "--exit-code", "0", "--excerpt"
        )
        assert rc_h == 0 and rep_h["status"] == "CONDITIONAL_PASS"
        assert rep_h["app_version"] == "STM32CubeMX.6.18.0-RC3"
        assert rep_h["db_trace_raw"] == ["DB.6.0.180", "DB.6.0.180", "DB.6.0.150"]
        assert rep_h["db_trace_dedup"] == ["DB.6.0.180", "DB.6.0.150"]
        assert rep_h["generated_records"]["raw_count"] == 18
        assert rep_h["generated_records"]["source_header_count"] == 16
        assert rep_h["generated_records"]["temp_count"] == 2
        assert rep_h["generated_records"]["other_count"] == 0
        opt = rep_h["diagnostics"]["optional_message_errors"]
        assert (opt["total"], opt["virtual_pin"], opt["dma_import"], opt["rcc_param"]) == (
            21,
            1,
            16,
            4,
        )
        assert rep_h["diagnostics"]["code_engine_errors"] == 10
        _assert_no_abs_paths(raw_h, hist_log)


def test_generation_modes(tmp_path: Path) -> None:
    """P0-04：change / control / repeat 三种模式的正反例，以及 USER CODE 破坏与业务目录篡改拦截."""
    proj_ref = tmp_path / "proj_ref"
    proj_a = tmp_path / "proj_a"
    proj_b = tmp_path / "proj_b"
    proj_repeat = tmp_path / "proj_repeat"
    _write_minimal_project(proj_ref, baud=9600)
    _write_minimal_project(proj_a, baud=9600)
    _write_minimal_project(proj_b, baud=57600)
    _write_minimal_project(proj_repeat, baud=57600)

    def _gen_log(name: str, mode: str, d_in: Path, d_out: Path, *, conditional: bool = False) -> Path:
        _, s_in, _ = _run_audit("snapshot", d_in)
        _, s_out, _ = _run_audit("snapshot", d_out)
        extra = "2026-12-24 10:00:02,100 [ERROR] CodeEngine:255 - [Ljava.lang.StackTraceElement;@1\n" if conditional else ""
        raw = _make_full_cubemx_log(
            tmp_path / f"{name}.log",
            generated=["Core/Src/usart.c", "Core/Src/main.c"],
            run_marker=name,
            extra_lines=extra,
        )
        rc_l, rep_l, _ = _run_audit(
            "parse-cubemx-log", raw, "--exit-code", "0",
            "--mode", mode, "--run-id", name,
            "--input-snapshot-sha256", s_in["tree_sha256"],
            "--output-snapshot-sha256", s_out["tree_sha256"],
            "--project-dir", d_out,
        )
        assert rc_l == 0, rep_l
        out_p = tmp_path / f"{name}.json"
        out_p.write_text(json.dumps(rep_l, indent=2), encoding="utf-8")
        return out_p

    log_ctrl = _gen_log("ctrl-1", "control", proj_ref, proj_a)
    log_chg_ok = _gen_log("chg-1", "change", proj_a, proj_b)
    log_chg_cond = _gen_log("chg-2", "change", proj_a, proj_b, conditional=True)
    log_rep = _gen_log("rep-1", "repeat", proj_b, proj_repeat)

    expect = tmp_path / "expect.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_ioc_keys": ["USART3.BaudRate"],
            }
        ),
        encoding="utf-8",
    )

    # 1. change mode hit -> PASS (and propagates CONDITIONAL_PASS when log is CONDITIONAL_PASS)
    rc_ch, rep_ch, raw_ch = _run_audit(
        "compare-projects", proj_a, proj_b, "--mode", "change", "--expect", expect, "--log-report", log_chg_ok
    )
    assert rc_ch == 0 and rep_ch["status"] == "PASS", rep_ch
    assert rep_ch["user_code"]["missing"] == []
    assert rep_ch["user_code"]["modified"] == []
    _assert_no_abs_paths(raw_ch, tmp_path)

    rc_ch_c, rep_ch_c, _ = _run_audit(
        "compare-projects", proj_a, proj_b, "--mode", "change", "--expect", expect, "--log-report", log_chg_cond
    )
    assert rc_ch_c == 0 and rep_ch_c["status"] == "CONDITIONAL_PASS", rep_ch_c

    # 2. change mode missing --expect -> BLOCKED
    rc_noexp, rep_noexp, _ = _run_audit(
        "compare-projects", proj_a, proj_b, "--mode", "change", "--log-report", log_chg_ok
    )
    assert rc_noexp == 2 and rep_noexp["status"] == "BLOCKED"

    # 3. change mode where change didn't take effect (distinct copy still 9600) -> FAIL
    proj_unchanged = tmp_path / "proj_unchanged"
    _write_minimal_project(proj_unchanged, baud=9600)
    log_unch = _gen_log("chg-unch", "change", proj_a, proj_unchanged)
    rc_miss, rep_miss, _ = _run_audit(
        "compare-projects", proj_a, proj_unchanged, "--mode", "change", "--expect", expect, "--log-report", log_unch
    )
    assert rc_miss == 1 and rep_miss["status"] == "FAIL"

    # 4. control mode: unchanged source -> PASS; unauthorized source drift -> FAIL
    rc_ctl_ok, rep_ctl_ok, _ = _run_audit(
        "compare-projects", proj_ref, proj_a, "--mode", "control", "--log-report", log_ctrl
    )
    assert rc_ctl_ok == 0 and rep_ctl_ok["status"] == "PASS", rep_ctl_ok
    log_ctrl_bad = _gen_log("ctrl-bad", "control", proj_a, proj_b)
    rc_ctl_bad, rep_ctl_bad, _ = _run_audit(
        "compare-projects", proj_a, proj_b, "--mode", "control", "--log-report", log_ctrl_bad
    )
    assert rc_ctl_bad == 1 and rep_ctl_bad["status"] == "FAIL"

    # 5. repeat mode: zero persistent diff + independent log -> PASS; missing log -> BLOCKED; drift -> FAIL
    rc_rep_ok, rep_rep_ok, _ = _run_audit(
        "compare-projects", proj_b, proj_repeat, "--mode", "repeat",
        "--log-report", log_rep, "--prior-log-report", log_chg_ok,
    )
    assert rc_rep_ok == 0 and rep_rep_ok["status"] == "PASS", rep_rep_ok
    rc_rep_nolog, rep_rep_nolog, _ = _run_audit(
        "compare-projects", proj_b, proj_repeat, "--mode", "repeat"
    )
    assert rc_rep_nolog == 2 and rep_rep_nolog["status"] == "BLOCKED"

    proj_drift = tmp_path / "proj_drift"
    _write_minimal_project(proj_drift, baud=57600)
    (proj_drift / "Core" / "Src" / "usart.c").write_text(
        (proj_drift / "Core" / "Src" / "usart.c").read_text(encoding="utf-8") + "\n// drift\n",
        encoding="utf-8",
    )
    log_drift = _gen_log("rep-drift", "repeat", proj_b, proj_drift)
    rc_rep_bad, rep_rep_bad, _ = _run_audit(
        "compare-projects", proj_b, proj_drift, "--mode", "repeat", "--log-report", log_drift
    )
    assert rc_rep_bad == 1 and rep_rep_bad["status"] == "FAIL"

    # 6. Deleted USER CODE block & business dir tamper -> FAIL
    proj_bad_uc = tmp_path / "proj_bad_uc"
    _write_minimal_project(proj_bad_uc, baud=57600)
    (proj_bad_uc / "Core" / "Src" / "usart.c").write_text(
        "void MX_USART3_UART_Init(void) {\n  huart3.Init.BaudRate = 57600;\n}\n",
        encoding="utf-8",
    )
    log_uc = _gen_log("chg-uc", "change", proj_a, proj_bad_uc)
    rc_uc, rep_uc, _ = _run_audit(
        "compare-projects", proj_a, proj_bad_uc, "--mode", "change", "--expect", expect, "--log-report", log_uc
    )
    assert rc_uc == 1 and rep_uc["status"] == "FAIL"
    assert rep_uc["user_code"]["missing"]

    proj_bad_app = tmp_path / "proj_bad_app"
    _write_minimal_project(proj_bad_app, baud=57600)
    (proj_bad_app / "APP" / "Src" / "task_main.c").write_text("// clobbered\n", encoding="utf-8")
    log_app = _gen_log("chg-app", "change", proj_a, proj_bad_app)
    rc_app, rep_app, _ = _run_audit(
        "compare-projects", proj_a, proj_bad_app, "--mode", "change", "--expect", expect, "--log-report", log_app
    )
    assert rc_app == 1 and rep_app["status"] == "FAIL"
    assert "APP/Src/task_main.c" in rep_app["protected_dir_changes"]


def test_unique_compile_and_link_coverage(tmp_path: Path) -> None:
    """P0-03：35 次命令仅 34 唯一映射、同名不同路径、汇编、排除项、漏链与丢弃节符号拦截."""
    expected_map = {
        **{f"Core/Src/f{i}.c": f"Core/Src/f{i}.o" for i in range(32)},
        "APP/Src/common.c": "APP/Src/common.o",
        "Lib/Src/common.c": "Lib/Src/common.o",
        "Core/Startup/startup.s": "Core/Startup/startup.o",
    }
    assert len(expected_map) == 35

    def _compile_lines(pairs: list[tuple[str, str]]) -> str:
        lines = []
        for src, obj in pairs:
            if src.endswith(".s"):
                lines.append(f'arm-none-eabi-gcc -c -x assembler-with-cpp -o "{obj}" "../{src}"')
            else:
                lines.append(f'arm-none-eabi-gcc "../{src}" -c -o "{obj}"')
        return "\n".join(lines) + "\n"

    full_pairs = list(expected_map.items())
    # 35 commands with 1 duplicate (Core/Src/f0.c twice) and 1 missing (Core/Src/f31.c absent) -> 34/35!
    dup_pairs = [p for p in full_pairs if p[0] != "Core/Src/f31.c"] + [
        ("Core/Src/f0.c", "Core/Src/f0.o")
    ]
    assert len(dup_pairs) == 35

    link_line = 'arm-none-eabi-gcc -o "demo.elf" @"objects.list" -T"../STM32F103C8TX_FLASH.ld"\n'
    ref_log = tmp_path / "ref.log"
    dup_log = tmp_path / "dup.log"
    ref_log.write_text(_compile_lines(full_pairs) + link_line, encoding="utf-8")
    dup_log.write_text(_compile_lines(dup_pairs) + link_line, encoding="utf-8")

    manifest_ok = {
        "exit_code": 0,
        "expected_mappings": expected_map,
        "excluded_sources": ["Examples/unused_demo.c"],
        "response_files": {"objects.list": list(expected_map.values())},
        "link_inputs": list(expected_map.values()),
        "preexisting_objects": [],
    }
    build_a = tmp_path / "build_a.json"
    build_b = tmp_path / "build_b.json"
    build_a.write_text(json.dumps(manifest_ok), encoding="utf-8")
    build_b.write_text(json.dumps(manifest_ok), encoding="utf-8")

    # 1. Clean 35/35 with same-basename different-dirs + asm + excluded demo -> PASS
    rc_ok, rep_ok, raw_ok = _run_audit(
        "compare-builds", ref_log, ref_log, "--build-a", build_a, "--build-b", build_b
    )
    assert rc_ok == 0 and rep_ok["status"] == "PASS"
    cov = rep_ok["new_build"]["compile_coverage"]
    assert cov["matched_count"] == 35 and cov["expected_count"] == 35
    assert cov["missing_mappings"] == [] and cov["duplicate_compilations"] == []
    _assert_no_abs_paths(raw_ok, tmp_path)

    # 2. 35 commands but only 34 unique -> FAIL, reports 34/35 + 1 dup + 1 missing
    rc_dup, rep_dup, _ = _run_audit(
        "compare-builds", ref_log, dup_log, "--build-a", build_a, "--build-b", build_b
    )
    assert rc_dup == 1 and rep_dup["status"] == "FAIL"
    cov_d = rep_dup["new_build"]["compile_coverage"]
    assert cov_d["matched_count"] == 34 and cov_d["expected_count"] == 35
    assert any("Core/Src/f31.c" in item["source"] for item in cov_d["missing_mappings"])
    assert any("Core/Src/f0.c" in item["source"] for item in cov_d["duplicate_compilations"])

    # 3. Missing link object in actual @objects.list -> FAIL
    bad_link_objs = [o for o in expected_map.values() if o != "Core/Src/f31.o"]
    bad_link_m = {
        **manifest_ok,
        "response_files": {"objects.list": bad_link_objs},
        "link_inputs": bad_link_objs,
    }
    build_bad_link = tmp_path / "build_bad_link.json"
    build_bad_link.write_text(json.dumps(bad_link_m), encoding="utf-8")
    rc_lk, rep_lk, _ = _run_audit(
        "compare-builds", ref_log, ref_log, "--build-a", build_a, "--build-b", build_bad_link
    )
    assert rc_lk == 1 and rep_lk["status"] == "FAIL"
    assert "Core/Src/f31.o" in rep_lk["new_build"]["link_coverage"]["missing_link_objects"]

    # 4. Target symbol ONLY in Discarded input sections in .map -> FAIL
    map_active = tmp_path / "active.map"
    map_discarded = tmp_path / "discarded.map"
    map_active.write_text(
        "Discarded input sections\n"
        " .text.unused_fn 0x00000000 0x10 Core/Src/f0.o\n"
        "Memory Configuration\n"
        "Linker script and memory map\n"
        " .text.MX_USART3_UART_Init\n"
        "                0x0800229c       0x54 Core/Src/usart.o\n"
        "                0x0800229c                MX_USART3_UART_Init\n",
        encoding="utf-8",
    )
    map_discarded.write_text(
        "Discarded input sections\n"
        " .text.MX_USART3_UART_Init\n"
        "                0x00000000       0x54 Core/Src/usart.o\n"
        "Memory Configuration\n"
        "Linker script and memory map\n"
        " .text.main     0x08001ab8       0x38 Core/Src/main.o\n",
        encoding="utf-8",
    )
    rc_sym_ok, rep_sym_ok, _ = _run_audit(
        "compare-builds",
        ref_log,
        ref_log,
        "--build-a",
        build_a,
        "--build-b",
        build_b,
        "--map-a",
        map_active,
        "--map-b",
        map_active,
        "--symbol",
        "MX_USART3_UART_Init",
    )
    assert rc_sym_ok == 0 and rep_sym_ok["symbol_check"]["new_status"] == "active_linked"

    rc_sym_bad, rep_sym_bad, _ = _run_audit(
        "compare-builds",
        ref_log,
        ref_log,
        "--build-a",
        build_a,
        "--build-b",
        build_b,
        "--map-a",
        map_active,
        "--map-b",
        map_discarded,
        "--symbol",
        "MX_USART3_UART_Init",
    )
    assert rc_sym_bad == 1 and rep_sym_bad["symbol_check"]["new_status"] == "discarded_only"

    # 5. Count-only hint without manifest cannot claim verified PASS
    rc_hint, rep_hint, _ = _run_audit(
        "compare-builds", ref_log, ref_log, "--expected-sources", "35"
    )
    assert rc_hint == 0 and rep_hint["status"] == "CONDITIONAL_PASS"
    assert rep_hint["new_build"]["compile_coverage"]["coverage_verified"] is False


def test_binary_snapshot_and_encoding(tmp_path: Path) -> None:
    """P1-05：PNG、ELF、非 UTF-8 文本、中文空格路径、BOM、CRLF 与同名 USER CODE 区块."""
    proj = tmp_path / "中文 测试 目录" / "含 空格 工程"
    (proj / "Core" / "Src").mkdir(parents=True)
    (proj / "Lib" / "Src").mkdir(parents=True)

    # PNG binary + ELF binary
    png_bytes = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00"
    (proj / "Lib" / "Src" / "logo.png").write_bytes(png_bytes)
    elf_bytes = b"\x7fELF\x01\x01\x01" + b"\x00" * 50
    (proj / "demo.elf").write_bytes(elf_bytes)
    # Non-UTF8 GBK text file in source
    gbk_bytes = "// \xd6\xd0\xce\xc4 GBK \xd7\xa2\xca\xcd\r\nint x = 1;\r\n".encode("latin1")
    (proj / "Lib" / "Src" / "gbk_file.c").write_bytes(gbk_bytes)
    # UTF-8 BOM + CRLF + duplicate USER CODE tag names
    src_text = (
        "/* USER CODE BEGIN 0 */\r\nint a = 1;\r\n/* USER CODE END 0 */\r\n"
        "/* USER CODE BEGIN 0 */\r\nint b = 2;\r\n/* USER CODE END 0 */\r\n"
    )
    (proj / "Core" / "Src" / "dup_tags.c").write_bytes(b"\xef\xbb\xbf" + src_text.encode("utf-8"))

    rc, rep, raw = _run_audit("snapshot", proj)
    assert rc == 0 and rep["status"] == "PASS"
    files_by_rel = {f["path"]: f for f in rep["files"]}
    assert files_by_rel["Lib/Src/logo.png"]["sha256"] == hashlib.sha256(png_bytes).hexdigest()
    assert files_by_rel["Lib/Src/logo.png"]["kind"] == "binary"
    assert files_by_rel["demo.elf"]["sha256"] == hashlib.sha256(elf_bytes).hexdigest()
    assert files_by_rel["Lib/Src/gbk_file.c"]["sha256"] == hashlib.sha256(gbk_bytes).hexdigest()
    assert files_by_rel["Lib/Src/gbk_file.c"]["decode_error"] == "invalid_utf8"
    assert files_by_rel["Core/Src/dup_tags.c"]["has_bom"] is True
    assert files_by_rel["Core/Src/dup_tags.c"]["line_ending"] == "crlf"

    blocks = [b for b in rep["user_code_blocks"] if b["path"] == "Core/Src/dup_tags.c"]
    assert [(b["tag"], b["occurrence"]) for b in blocks] == [("0", 0), ("0", 1)]
    assert blocks[0]["raw_sha256"] != blocks[1]["raw_sha256"]
    _assert_no_abs_paths(raw, tmp_path)


def test_build_hash_comparability_and_preflight(tmp_path: Path) -> None:
    """P1-04 哈希可比性 + V03/V04 preflight（含静态 objects.list 失步与 objects.list 保留为输入）."""
    ref_log = tmp_path / "b.log"
    ref_log.write_text(
        'arm-none-eabi-gcc -mcpu=cortex-m3 -O0 "../Core/Src/main.c" -c -o "Core/Src/main.o"\n'
        'arm-none-eabi-gcc -mcpu=cortex-m3 --specs=nano.specs -o "demo.elf" "Core/Src/main.o" -T"../STM32F103C8TX_FLASH.ld"\n',
        encoding="utf-8",
    )
    bin_a = tmp_path / "a.bin"
    bin_b = tmp_path / "b.bin"
    bin_c = tmp_path / "c.bin"
    bin_a.write_bytes(b"\x01\x02\x03\x04")
    bin_b.write_bytes(b"\x01\x02\x03\x04")
    bin_c.write_bytes(b"\x01\x02\x99\x04")

    fp = {
        "cubemx_version": "6.18.0-RC3",
        "db_version": "DB.6.0.150",
        "fw_version": "STM32Cube FW_F1 V1.8.6",
        "compiler_version": "13.3.1",
        "binutils_version": "2.42",
        "cflags": "-O0 -mcpu=cortex-m3",
        "ldflags": "--specs=nano.specs -mcpu=cortex-m3",
        "linker_script": "STM32F103C8TX_FLASH.ld",
        "linker_script_sha256": "1" * 64,
        "startup_files_sha256": "2" * 64,
        "input_snapshot_sha256": "3" * 64,
        "link_order": ["Core/Src/main.o"],
        "objcopy_flags": "-O binary",
        "same_functional_input": True,
    }
    base_m = {
        "exit_code": 0,
        "expected_mappings": {"Core/Src/main.c": "Core/Src/main.o"},
        "link_inputs": ["Core/Src/main.o"],
        "preexisting_objects": [],
        "toolchain_fingerprint": fp,
    }
    ma = tmp_path / "ma.json"
    mb = tmp_path / "mb.json"
    ma.write_text(json.dumps(base_m), encoding="utf-8")
    mb.write_text(json.dumps(base_m), encoding="utf-8")

    # 1. Same conditions + identical hash -> hash_comparable=True, PASS
    rc1, r1, _ = _run_audit(
        "compare-builds", ref_log, ref_log, "--build-a", ma, "--build-b", mb, "--bin-a", bin_a, "--bin-b", bin_b
    )
    assert rc1 == 0 and r1["bin_comparison"]["hash_comparable"] is True
    assert r1["bin_comparison"]["identical"] is True

    # 2. Same conditions + different hash -> FAIL!
    rc2, r2, _ = _run_audit(
        "compare-builds", ref_log, ref_log, "--build-a", ma, "--build-b", mb, "--bin-a", bin_a, "--bin-b", bin_c
    )
    assert rc2 == 1 and r2["bin_comparison"]["hash_comparable"] is True
    assert r2["bin_comparison"]["identical"] is False

    # 3. Different compiler version -> hash_comparable=False with explicit reason
    diff_m = json.loads(json.dumps(base_m))
    diff_m["toolchain_fingerprint"]["compiler_version"] = "14.2.1"
    mc = tmp_path / "mc.json"
    mc.write_text(json.dumps(diff_m), encoding="utf-8")
    rc3, r3, _ = _run_audit(
        "compare-builds", ref_log, ref_log, "--build-a", ma, "--build-b", mc, "--bin-a", bin_a, "--bin-b", bin_c
    )
    assert rc3 == 0 and r3["bin_comparison"]["hash_comparable"] is False
    assert any("compiler_version" in r for r in r3["bin_comparison"]["hash_incomparable_reasons"])

    # 4. Preflight detects STATIC_MAKEFILE_OUT_OF_SYNC, absolute path, and preserves objects.list
    proj = tmp_path / "preflight_proj"
    _write_minimal_project(proj, baud=9600, extra_c=True)  # adds Core/Src/spi.c not in objects.list
    (proj / "Debug" / "makefile").write_text(
        "RM := rm -rf\n"
        'demo.elf: C:/oldpc/STM32F103C8TX_FLASH.ld objects.list\n'
        '\tarm-none-eabi-gcc -T"C:/oldpc/STM32F103C8TX_FLASH.ld" @"objects.list" -o demo.elf\n',
        encoding="utf-8",
    )
    (proj / "Debug" / "stale.o").write_bytes(b"\x00")
    (proj / "Debug" / "demo.list").write_text("disasm\n", encoding="utf-8")
    rc_pf, rep_pf, raw_pf = _run_audit("preflight", proj)
    assert rc_pf == 1
    codes = {item["code"] for item in rep_pf["build_portability"]["issues"]}
    assert "STATIC_MAKEFILE_OUT_OF_SYNC" in codes
    assert "ABSOLUTE_PATH_IN_BUILD_FILE" in codes
    assert "STALE_BUILD_ARTIFACTS_PRESENT" in codes
    assert "Debug/objects.list" not in rep_pf["build_portability"]["stale_artifacts"]
    assert "Debug/stale.o" in rep_pf["build_portability"]["stale_artifacts"]
    assert "Debug/demo.list" in rep_pf["build_portability"]["stale_artifacts"]
    assert "oldpc" not in raw_pf
    _assert_no_abs_paths(raw_pf, tmp_path)


def test_historical_balance_car_build_logs_if_present() -> None:
    ev = REPO_ROOT / "dist" / "cubemx-balance-car-9c461428" / "evidence"
    if not (ev / "ref.build.log").is_file():
        pytest.skip("Optional local historical balance car build logs not present")
    rc, rep, raw = _run_audit(
        "compare-builds", ev / "ref.build.log", ev / "fullB.build.log", "--expected-sources", "35"
    )
    assert rc == 0 and rep["status"] == "CONDITIONAL_PASS"
    assert rep["new_build"]["compile_coverage"]["compiled_command_count"] == 35
    assert rep["diagnostics"]["preexisting_warning_count"] == 13
    assert rep["diagnostics"]["new_warning_count"] == 0
    assert rep["diagnostics"]["new_error_count"] == 0
    _assert_no_abs_paths(raw, ev)

    rc_raw, rep_raw, _ = _run_audit(
        "compare-builds", ev / "ref.build.log", ev / "rawA.build.log", "--expected-sources", "35"
    )
    assert rc_raw == 1
    assert rep_raw["diagnostics"]["portability_error_count"] >= 1


def _make_r1_p0_01_project(root: Path, *, ld_ref: str = "../STM32F103C8TX_FLASH.ld") -> Path:
    """Build a synthetic CubeIDE project mirroring nested Debug/Core/Src/subdir.mk and .cproject macros."""
    (root / "Core" / "Inc").mkdir(parents=True)
    (root / "Core" / "Inc Dir With Space").mkdir(parents=True)
    (root / "Core" / "Src").mkdir(parents=True)
    (root / "Core" / "Startup").mkdir(parents=True)
    (root / "Core" / "Examples").mkdir(parents=True)
    (root / "Drivers").mkdir(parents=True)
    (root / "Debug" / "Core" / "Src").mkdir(parents=True)
    (root / "Debug" / "Core" / "Startup").mkdir(parents=True)

    (root / "STM32F103C8TX_FLASH.ld").write_text("/* ld */\n", encoding="utf-8")
    (root / "Core" / "Inc" / "main.h").write_text("#pragma once\n", encoding="utf-8")
    (root / "Core" / "Src" / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")
    (root / "Core" / "Startup" / "startup.s").write_text(".global Reset_Handler\n", encoding="utf-8")
    # Explicitly excluded example file must NOT trigger STATIC_MAKEFILE_OUT_OF_SYNC
    (root / "Core" / "Examples" / "ignored_demo.c").write_text("void demo(void) {}\n", encoding="utf-8")

    (root / "demo.ioc").write_text(
        "MxCube.Version=6.15.0\n"
        "MxDb.Version=DB.6.0.150\n"
        "ProjectManager.FirmwarePackage=STM32Cube FW_F1 V1.8.6\n"
        "ProjectManager.KeepUserCode=true\n"
        "ProjectManager.TargetToolchain=STM32CubeIDE\n",
        encoding="utf-8",
    )
    (root / ".cproject").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        "<cproject>\n"
        '  <configuration name="Debug">\n'
        '    <builder buildPath="${workspace_loc:/demo}/Debug" />\n'
        '    <option name="Linker Script (-T)" value="${workspace_loc:/${ProjName}/STM32F103C8TX_FLASH.ld}" />\n'
        "    <sourceEntries>\n"
        '      <entry flags="VALUE_WORKSPACE_PATH" kind="sourcePath" name="Core" excluding="Examples"/>\n'
        '      <entry flags="VALUE_WORKSPACE_PATH" kind="sourcePath" name="Drivers"/>\n'
        "    </sourceEntries>\n"
        "  </configuration>\n"
        "</cproject>\n",
        encoding="utf-8",
    )
    (root / "Debug" / "sources.mk").write_text(
        "SUBDIRS := \\\nCore/Src \\\nCore/Startup \\\n",
        encoding="utf-8",
    )
    (root / "Debug" / "objects.list").write_text(
        '"./Core/Src/main.o"\n"./Core/Startup/startup.o"\n',
        encoding="utf-8",
    )
    (root / "Debug" / "Core" / "Src" / "subdir.mk").write_text(
        "C_SRCS += \\\n../Core/Src/main.c\n"
        "OBJS += \\\n./Core/Src/main.o\n"
        'Core/Src/%.o: ../Core/Src/%.c\n'
        '\tarm-none-eabi-gcc "$<" -I../Core/Inc -I"../Core/Inc Dir With Space" -c -o "$@"\n',
        encoding="utf-8",
    )
    (root / "Debug" / "Core" / "Startup" / "subdir.mk").write_text(
        "S_SRCS += \\\n../Core/Startup/startup.s\n"
        "OBJS += \\\n./Core/Startup/startup.o\n"
        'Core/Startup/%.o: ../Core/Startup/%.s\n'
        '\tarm-none-eabi-gcc -x assembler-with-cpp "$<" -c -o "$@"\n',
        encoding="utf-8",
    )
    (root / "Debug" / "makefile").write_text(
        "-include sources.mk\n"
        "-include Core/Src/subdir.mk\n"
        "-include Core/Startup/subdir.mk\n"
        f"demo.elf: $(OBJS) {ld_ref} objects.list\n"
        f'\tarm-none-eabi-gcc -o "demo.elf" @"objects.list" -T"{ld_ref}"\n',
        encoding="utf-8",
    )
    return root


def _write_valid_env_json(path: Path) -> Path:
    path.write_text(
        json.dumps(
            {
                "tools": {
                    "stm32cubemx": {
                        "status": "FOUND",
                        "state": "discoverable",
                        "binary_version": "6.15.0",
                        "registered_version": "6.15.0",
                        "bundled_db_version": "DB.6.0.150",
                        "version_mismatch": False,
                    },
                    "stm32cube_firmware": {
                        "status": "FOUND",
                        "state": "installed",
                        "databases": ["DB.6.0.150"],
                        "packages": [
                            {
                                "name": "STM32Cube_FW_F1_V1.8.6",
                                "family": "F1",
                                "version": "1.8.6",
                                "has_drivers": True,
                            }
                        ],
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    return path


def test_r1_p0_01_preflight(tmp_path: Path) -> None:
    """R1-P0-01：合法嵌套 subdir.mk 与 IDE 宏零误报；真实绝对路径、缺失 -T/-I、新目录漏登与歧义输入均拦截."""
    env_ok = _write_valid_env_json(tmp_path / "env_ok.json")

    # 1. Valid synthetic project -> PASS, 0 errors (no false positive on ${workspace_loc:/...} or -I../Core/Inc or excluded dir)
    p_ok = _make_r1_p0_01_project(tmp_path / "valid_proj")
    rc_ok, rep_ok, raw_ok = _run_audit("preflight", p_ok, "--env-json", env_ok)
    assert rc_ok == 0 and rep_ok["status"] == "PASS", rep_ok
    assert rep_ok["build_portability"]["issues"] == []
    assert rep_ok["generation_preflight"]["status"] == "PASS"
    assert rep_ok["build_existing_source_preflight"]["status"] == "PASS"
    _assert_no_abs_paths(raw_ok, tmp_path)

    # 2. Real absolute paths outside IDE macros: Windows, quoted-with-spaces, UNC, POSIX
    for label, bad_ld in (
        ("win_drive", "C:/oldpc/STM32F103C8TX_FLASH.ld"),
        ("win_quoted_space", "D:/old pc/my board/STM32F103C8TX_FLASH.ld"),
        ("unc", r"\\buildsrv\share\STM32F103C8TX_FLASH.ld"),
        ("posix", "/opt/sdk/STM32F103C8TX_FLASH.ld"),
    ):
        p_abs = _make_r1_p0_01_project(tmp_path / f"abs_{label}", ld_ref=bad_ld)
        rc_a, rep_a, raw_a = _run_audit("preflight", p_abs, "--env-json", env_ok)
        assert rc_a == 1 and rep_a["status"] == "FAIL", f"{label}: {rep_a}"
        abs_issues = [
            i for i in rep_a["build_portability"]["issues"] if i["code"] == "ABSOLUTE_PATH_IN_BUILD_FILE"
        ]
        assert len(abs_issues) >= 2 and all(i["file"] == "Debug/makefile" for i in abs_issues), abs_issues
        _assert_no_abs_paths(raw_a, tmp_path)

    # 3. Missing -T linker script and missing -I directory (with spaces)
    p_miss = _make_r1_p0_01_project(tmp_path / "missing_refs", ld_ref="../NO_SUCH.ld")
    sub_mk = p_miss / "Debug" / "Core" / "Src" / "subdir.mk"
    sub_mk.write_text(
        sub_mk.read_text(encoding="utf-8") + '\tarm-none-eabi-gcc -I"../Core/No Such Dir" -c a.c\n',
        encoding="utf-8",
    )
    rc_m, rep_m, _ = _run_audit("preflight", p_miss, "--env-json", env_ok)
    assert rc_m == 1 and rep_m["status"] == "FAIL"
    miss_codes = {i["code"] for i in rep_m["build_portability"]["issues"]}
    assert "MISSING_LINKER_SCRIPT" in miss_codes
    assert "MISSING_INCLUDE_DIR" in miss_codes

    # 4. New unindexed .c AND .s inside a brand-new subdirectory under configured source root Core/
    for ext in ("c", "s"):
        p_new = _make_r1_p0_01_project(tmp_path / f"new_dir_{ext}")
        (p_new / "Core" / "Custom").mkdir(parents=True)
        (p_new / "Core" / "Custom" / f"extra.{ext}").write_text("/* new */\n", encoding="utf-8")
        rc_n, rep_n, _ = _run_audit("preflight", p_new, "--env-json", env_ok)
        assert rc_n == 1 and rep_n["status"] == "FAIL", f"new {ext}: {rep_n}"
        codes_n = {i["code"] for i in rep_n["build_portability"]["issues"]}
        assert "STATIC_MAKEFILE_OUT_OF_SYNC" in codes_n
        assert f"Core/Custom/extra.{ext}" in rep_n["build_portability"]["static_makefile_sync"]["missing_from_objects_list"]

    # 5. Empty env JSON + missing IOC -> MUST be BLOCKED (never PASS)
    p_no_ioc = _make_r1_p0_01_project(tmp_path / "no_ioc")
    (p_no_ioc / "demo.ioc").unlink()
    empty_env = tmp_path / "empty_env.json"
    empty_env.write_text("{}", encoding="utf-8")
    rc_e, rep_e, _ = _run_audit("preflight", p_no_ioc, "--env-json", empty_env)
    assert rc_e == 2 and rep_e["status"] == "BLOCKED", rep_e
    assert rep_e["generation_preflight"]["status"] == "BLOCKED"
    assert rep_e["build_existing_source_preflight"]["status"] == "PASS"

    # 6. Multiple IOCs: safe a.ioc + KeepUserCode=false b.ioc
    p_multi = _make_r1_p0_01_project(tmp_path / "multi_ioc")
    (p_multi / "demo.ioc").rename(p_multi / "a.ioc")
    (p_multi / "b.ioc").write_text(
        (p_multi / "a.ioc").read_text(encoding="utf-8").replace(
            "ProjectManager.KeepUserCode=true", "ProjectManager.KeepUserCode=false"
        ),
        encoding="utf-8",
    )
    # Without explicit --ioc -> MUST BLOCK (do NOT default to a.ioc!)
    rc_amb, rep_amb, _ = _run_audit("preflight", p_multi, "--env-json", env_ok)
    assert rc_amb == 2 and rep_amb["status"] == "BLOCKED", rep_amb
    assert rep_amb["generation_preflight"]["status"] == "BLOCKED"

    # With explicit --ioc b.ioc (KeepUserCode=false) -> MUST FAIL!
    rc_bad_b, rep_bad_b, _ = _run_audit("preflight", p_multi, "--env-json", env_ok, "--ioc", "b.ioc")
    assert rc_bad_b == 1 and rep_bad_b["status"] == "FAIL", rep_bad_b
    assert rep_bad_b["compatibility"]["keep_user_code_disabled"] is True

    # With explicit --ioc a.ioc (safe) -> PASS!
    rc_good_a, rep_good_a, _ = _run_audit("preflight", p_multi, "--env-json", env_ok, "--ioc", "a.ioc")
    assert rc_good_a == 0 and rep_good_a["status"] == "PASS", rep_good_a


def _make_full_cubemx_log(
    path: Path,
    *,
    generated: list[str],
    include_end_cubeide: bool = True,
    include_ok_bye: bool = True,
    run_marker: str = "run-1",
    extra_lines: str = "",
) -> Path:
    lines = [
        f"2026-12-24 10:00:00,000 [INFO] MainFrame:149 - AppUserModelID : STM32CubeMX.6.15.0 ({run_marker})",
        "2026-12-24 10:00:01,000 [INFO] MicroXplorer:498 - Change Database Version : DB.6.0.150",
    ]
    for g in generated:
        lines.append(f"2026-12-24 10:00:02,000 [INFO] CodeEngine:321 - Generated code: <proj>/{g}")
    if extra_lines:
        lines.append(extra_lines.rstrip("\n"))
    if include_end_cubeide:
        lines.append("[INFO ] 2026-12-24 10:00:03,000 CubeIdeServices - End Cube IDE services")
    if include_ok_bye:
        lines.extend(["OK", "exit", "Bye bye"])
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return path


def test_r1_p0_03_generation_provenance(tmp_path: Path) -> None:
    """R1-P0-03：三模式必须绑定本轮执行证据，拦截空报告/自比/错组/复用/仅临时文件/缺 CubeIDE 终结标志/控制组漂移."""
    # 1. Temp-only generated log -> MUST FAIL (no persistent source/header files)
    tmp_only_log = _make_full_cubemx_log(
        tmp_path / "tmp_only.log", generated=["MXTmpFiles/license.tmp"]
    )
    rc_to, rep_to, _ = _run_audit("parse-cubemx-log", tmp_only_log, "--exit-code", "0")
    assert rc_to == 1 and rep_to["status"] == "FAIL", rep_to

    # 2. CubeIDE log missing "End Cube IDE services" -> MUST FAIL
    no_ide_log = _make_full_cubemx_log(
        tmp_path / "no_ide.log",
        generated=["Core/Src/usart.c", "Core/Src/main.c"],
        include_end_cubeide=False,
    )
    rc_ni, rep_ni, _ = _run_audit(
        "parse-cubemx-log", no_ide_log, "--exit-code", "0", "--toolchain", "STM32CubeIDE"
    )
    assert rc_ni == 1 and rep_ni["status"] == "FAIL", rep_ni

    # Build isolated ref, A (control), B (change), repeat copies
    proj_ref = tmp_path / "ref"
    proj_a = tmp_path / "group_A"
    proj_b = tmp_path / "group_B"
    proj_rep = tmp_path / "group_repeat"
    _write_minimal_project(proj_ref, baud=9600)
    _write_minimal_project(proj_a, baud=9600)
    # Benign CubeMX metadata normalization in A (PCC.* + FreePinsContext)
    (proj_a / "demo.ioc").write_text(
        (proj_a / "demo.ioc").read_text(encoding="utf-8")
        + "PCC.Line=STM32F103\nProjectManager.FreePinsContext=\n",
        encoding="utf-8",
    )
    (proj_ref / ".cproject").write_text(
        '<cproject><configuration name="Debug"><option name="Optimization" value="-O0"/></configuration></cproject>\n',
        encoding="utf-8",
    )
    (proj_a / ".cproject").write_text(
        '<cproject><configuration name="Debug"><option name="Optimization" value="-O0"/></configuration></cproject>\n',
        encoding="utf-8",
    )
    _write_minimal_project(proj_b, baud=57600)
    (proj_b / ".cproject").write_text(
        '<cproject><configuration name="Debug"><option name="Optimization" value="-O0"/></configuration></cproject>\n',
        encoding="utf-8",
    )
    _write_minimal_project(proj_rep, baud=57600)
    (proj_rep / ".cproject").write_text(
        '<cproject><configuration name="Debug"><option name="Optimization" value="-O0"/></configuration></cproject>\n',
        encoding="utf-8",
    )

    _, snap_ref, _ = _run_audit("snapshot", proj_ref)
    _, snap_a, _ = _run_audit("snapshot", proj_a)
    _, snap_b, _ = _run_audit("snapshot", proj_b)
    _, snap_rep, _ = _run_audit("snapshot", proj_rep)

    # Produce genuine provenance-bound log reports for A (control), B (change), repeat
    def _build_log_report(
        name: str, mode: str, run_id: str, in_snap: dict, out_snap: dict, out_dir: Path,
        *, generated: list[str] | None = None, excerpt: bool = False,
    ) -> Path:
        raw_log = _make_full_cubemx_log(
            tmp_path / f"{name}.log",
            generated=generated or ["Core/Src/usart.c", "Core/Src/main.c"],
            run_marker=run_id,
        )
        args = [
            "parse-cubemx-log", raw_log, "--exit-code", "0",
            "--toolchain", "STM32CubeIDE",
            "--mode", mode,
            "--run-id", run_id,
            "--input-snapshot-sha256", in_snap["tree_sha256"],
            "--output-snapshot-sha256", out_snap["tree_sha256"],
            "--project-dir", out_dir,
        ]
        if excerpt:
            args.append("--excerpt")
        rc_l, rep_l, _ = _run_audit(*args)
        assert rc_l == 0, rep_l
        out_json = tmp_path / f"{name}_report.json"
        out_json.write_text(json.dumps(rep_l, indent=2), encoding="utf-8")
        return out_json

    log_a = _build_log_report("run_a", "control", "run-a-001", snap_ref, snap_a, proj_a)
    log_b = _build_log_report("run_b", "change", "run-b-002", snap_a, snap_b, proj_b)
    log_rep = _build_log_report("run_rep", "repeat", "run-rep-003", snap_b, snap_rep, proj_rep)
    log_excerpt = _build_log_report("run_ex", "repeat", "run-ex-004", snap_b, snap_rep, proj_rep, excerpt=True)

    expect_b = tmp_path / "expect_b.json"
    expect_b.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_changes": {"demo.ioc": ["USART3.BaudRate"]},
            }
        ),
        encoding="utf-8",
    )

    # Positive controls for all 3 modes -> PASS!
    rc_ctl_ok, rep_ctl_ok, _ = _run_audit(
        "compare-projects", proj_ref, proj_a, "--mode", "control", "--log-report", log_a
    )
    assert rc_ctl_ok == 0 and rep_ctl_ok["status"] == "PASS", rep_ctl_ok

    rc_chg_ok, rep_chg_ok, _ = _run_audit(
        "compare-projects", proj_a, proj_b, "--mode", "change", "--expect", expect_b, "--log-report", log_b
    )
    assert rc_chg_ok == 0 and rep_chg_ok["status"] == "PASS", rep_chg_ok

    rc_rep_ok, rep_rep_ok, _ = _run_audit(
        "compare-projects", proj_b, proj_rep, "--mode", "repeat",
        "--log-report", log_rep, "--prior-log-report", log_b,
    )
    assert rc_rep_ok == 0 and rep_rep_ok["status"] == "PASS", rep_rep_ok

    # Negative controls:
    # A. Missing log report on control & change & repeat -> BLOCKED!
    for mode_arg, d1, d2, extra in (
        ("control", proj_ref, proj_a, ()),
        ("change", proj_a, proj_b, ("--expect", expect_b)),
        ("repeat", proj_b, proj_rep, ()),
    ):
        rc_nl, rep_nl, _ = _run_audit("compare-projects", d1, d2, "--mode", mode_arg, *extra)
        assert rc_nl == 2 and rep_nl["status"] == "BLOCKED", f"{mode_arg} no-log: {rep_nl}"

    # B. Empty {} or status-only {"status": "PASS"} log report -> BLOCKED!
    empty_log = tmp_path / "empty_log.json"
    empty_log.write_text("{}", encoding="utf-8")
    stat_only = tmp_path / "stat_only.json"
    stat_only.write_text('{"status": "PASS"}', encoding="utf-8")
    for bad_l in (empty_log, stat_only):
        rc_bl, rep_bl, _ = _run_audit(
            "compare-projects", proj_b, proj_rep, "--mode", "repeat", "--log-report", bad_l
        )
        assert rc_bl == 2 and rep_bl["status"] == "BLOCKED", rep_bl

    # C. Same-directory self-comparison (B vs B) -> BLOCKED!
    rc_self, rep_self, _ = _run_audit(
        "compare-projects", proj_b, proj_b, "--mode", "repeat", "--log-report", log_rep
    )
    assert rc_self == 2 and rep_self["status"] == "BLOCKED", rep_self

    # D. Excerpt log report alone cannot prove a fresh run -> BLOCKED!
    rc_ex, rep_ex, _ = _run_audit(
        "compare-projects", proj_b, proj_rep, "--mode", "repeat", "--log-report", log_excerpt
    )
    assert rc_ex == 2 and rep_ex["status"] == "BLOCKED", rep_ex

    # E. Wrong group / reused first-run log in repeat -> FAIL/BLOCKED!
    rc_wrong_grp, rep_wrong_grp, _ = _run_audit(
        "compare-projects", proj_a, proj_b, "--mode", "change", "--expect", expect_b, "--log-report", log_a
    )
    assert rc_wrong_grp != 0 and rep_wrong_grp["status"] in ("FAIL", "BLOCKED"), rep_wrong_grp

    rc_reuse, rep_reuse, _ = _run_audit(
        "compare-projects", proj_b, proj_rep, "--mode", "repeat",
        "--log-report", log_b, "--prior-log-report", log_b,
    )
    assert rc_reuse != 0 and rep_reuse["status"] in ("FAIL", "BLOCKED"), rep_reuse

    # F. Generated file recorded in log missing on disk -> FAIL!
    bad_disk_log = _make_full_cubemx_log(
        tmp_path / "missing_disk.log", generated=["Core/Src/usart.c", "Core/Src/ghost.c"], run_marker="ghost"
    )
    rc_md, rep_md, _ = _run_audit(
        "parse-cubemx-log", bad_disk_log, "--exit-code", "0", "--project-dir", proj_a
    )
    assert rc_md == 1 and rep_md["status"] == "FAIL", rep_md

    # G. Control mode functional IOC baud change -> FAIL!
    proj_ctl_baud = tmp_path / "ctl_baud_drift"
    _write_minimal_project(proj_ctl_baud, baud=9600)
    (proj_ctl_baud / ".cproject").write_text((proj_ref / ".cproject").read_text(encoding="utf-8"), encoding="utf-8")
    (proj_ctl_baud / "demo.ioc").write_text(
        (proj_ctl_baud / "demo.ioc").read_text(encoding="utf-8").replace(
            "USART3.BaudRate=9600", "USART3.BaudRate=57600"
        ),
        encoding="utf-8",
    )
    _, snap_cb, _ = _run_audit("snapshot", proj_ctl_baud)
    log_cb = _build_log_report("run_cb", "control", "run-cb-005", snap_ref, snap_cb, proj_ctl_baud)
    rc_cb, rep_cb, _ = _run_audit(
        "compare-projects", proj_ref, proj_ctl_baud, "--mode", "control", "--log-report", log_cb
    )
    assert rc_cb == 1 and rep_cb["status"] == "FAIL", rep_cb

    # H. Control mode IDE compiler option drift in .cproject -> FAIL!
    proj_ctl_ide = tmp_path / "ctl_ide_drift"
    _write_minimal_project(proj_ctl_ide, baud=9600)
    (proj_ctl_ide / ".cproject").write_text(
        '<cproject><configuration name="Debug"><option name="Optimization" value="-O2"/></configuration></cproject>\n',
        encoding="utf-8",
    )
    _, snap_ci, _ = _run_audit("snapshot", proj_ctl_ide)
    log_ci = _build_log_report("run_ci", "control", "run-ci-006", snap_ref, snap_ci, proj_ctl_ide)
    rc_ci, rep_ci, _ = _run_audit(
        "compare-projects", proj_ref, proj_ctl_ide, "--mode", "control", "--log-report", log_ci
    )
    assert rc_ci == 1 and rep_ci["status"] == "FAIL", rep_ci


def test_r1_p0_02_change_scope(tmp_path: Path) -> None:
    """R1-P0-02：纯目标修改通过；空预期、注释/字符串/#if 0 伪命中、同文件删 DMA 与跨文件漂移均拦截."""

    def _make_rich_proj(root: Path, *, baud: int = 9600) -> Path:
        _write_minimal_project(root, baud=baud)
        (root / "Core" / "Src" / "usart.c").write_text(
            "/* USER CODE BEGIN 0 */\n"
            "uint8_t u_buf[256];\n"
            "/* USER CODE END 0 */\n"
            "void MX_USART3_UART_Init(void) {\n"
            f"  huart3.Init.BaudRate = {baud};\n"
            "  __HAL_LINKDMA(uartHandle, hdmarx, hdma_usart3_rx);\n"
            "  __HAL_LINKDMA(uartHandle, hdmatx, hdma_usart3_tx);\n"
            "}\n",
            encoding="utf-8",
        )
        (root / "Core" / "Src" / "main.c").write_text(
            "/* USER CODE BEGIN 2 */\nmain_task_init();\n/* USER CODE END 2 */\n"
            "void SystemClock_Config(void) { RCC_OscInitStruct.PLL.PLLMUL = RCC_PLL_MUL9; }\n",
            encoding="utf-8",
        )
        (root / "Core" / "Src" / "dma.c").write_text("void MX_DMA_Init(void) {}\n", encoding="utf-8")
        (root / "Core" / "Src" / "stm32f1xx_it.c").write_text(
            "void DMA1_Channel2_IRQHandler(void) { HAL_DMA_IRQHandler(&hdma_usart3_tx); }\n",
            encoding="utf-8",
        )
        (root / "CustomAlgo").mkdir(parents=True, exist_ok=True)
        (root / "CustomAlgo" / "pid.c").write_text("float pid_step(float e) { return e; }\n", encoding="utf-8")
        (root / ".cproject").write_text(
            '<cproject><configuration name="Debug"><option name="Optimization" value="-O0"/></configuration></cproject>\n',
            encoding="utf-8",
        )
        return root

    def _make_log_for(
        name: str, in_dir: Path, out_dir: Path, *, conditional: bool = False
    ) -> Path:
        _, s_in, _ = _run_audit("snapshot", in_dir)
        _, s_out, _ = _run_audit("snapshot", out_dir)
        extra = "2026-12-24 10:00:02,100 [ERROR] CodeEngine:255 - [Ljava.lang.StackTraceElement;@1\n" if conditional else ""
        raw = _make_full_cubemx_log(
            tmp_path / f"{name}.log",
            generated=["Core/Src/usart.c", "Core/Src/main.c"],
            run_marker=name,
            extra_lines=extra,
        )
        rc_l, rep_l, _ = _run_audit(
            "parse-cubemx-log", raw, "--exit-code", "0",
            "--toolchain", "STM32CubeIDE", "--mode", "change", "--run-id", name,
            "--input-snapshot-sha256", s_in["tree_sha256"],
            "--output-snapshot-sha256", s_out["tree_sha256"],
            "--project-dir", out_dir,
        )
        assert rc_l == 0, rep_l
        out_p = tmp_path / f"{name}.json"
        out_p.write_text(json.dumps(rep_l, indent=2), encoding="utf-8")
        return out_p

    base = _make_rich_proj(tmp_path / "base", baud=9600)
    good = _make_rich_proj(tmp_path / "good", baud=57600)

    expect = tmp_path / "expect_good.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_ioc_keys": ["USART3.BaudRate"],
            }
        ),
        encoding="utf-8",
    )

    # Positive control: pure target change -> PASS!
    log_good = _make_log_for("good", base, good)
    rc_ok, rep_ok, _ = _run_audit(
        "compare-projects", base, good, "--mode", "change", "--expect", expect, "--log-report", log_good
    )
    assert rc_ok == 0 and rep_ok["status"] == "PASS", rep_ok

    # 1. Zero diff + empty {} expect -> MUST BLOCK (never PASS!)
    same_copy = _make_rich_proj(tmp_path / "same_copy", baud=9600)
    empty_exp = tmp_path / "empty_exp.json"
    empty_exp.write_text("{}", encoding="utf-8")
    log_same = _make_log_for("same", base, same_copy)
    rc_emp, rep_emp, _ = _run_audit(
        "compare-projects", base, same_copy, "--mode", "change", "--expect", empty_exp, "--log-report", log_same
    )
    assert rc_emp == 2 and rep_emp["status"] == "BLOCKED", rep_emp

    # 2. Comment / string literal / #if 0 dead code fake hits -> MUST FAIL!
    for label, fake_line in (
        ("block_comment", "/* huart3.Init.BaudRate = 57600; */"),
        ("line_comment", "// huart3.Init.BaudRate = 57600;"),
        ("string_lit", 'const char *note = "huart3.Init.BaudRate = 57600;";'),
        ("ifdef_zero", "#if 0\n  huart3.Init.BaudRate = 57600;\n#endif"),
    ):
        cand = _make_rich_proj(tmp_path / f"fake_{label}", baud=57600)
        (cand / "Core" / "Src" / "usart.c").write_text(
            "/* USER CODE BEGIN 0 */\n"
            "uint8_t u_buf[256];\n"
            "/* USER CODE END 0 */\n"
            "void MX_USART3_UART_Init(void) {\n"
            "  huart3.Init.BaudRate = 115200;\n"
            f"  {fake_line}\n"
            "  __HAL_LINKDMA(uartHandle, hdmarx, hdma_usart3_rx);\n"
            "  __HAL_LINKDMA(uartHandle, hdmatx, hdma_usart3_tx);\n"
            "}\n",
            encoding="utf-8",
        )
        lg = _make_log_for(f"fake_{label}", base, cand)
        rc_f, rep_f, _ = _run_audit(
            "compare-projects", base, cand, "--mode", "change", "--expect", expect, "--log-report", lg
        )
        assert rc_f == 1 and rep_f["status"] == "FAIL", f"{label}: {rep_f}"

    # 3. Deleting non-target Core/Src/dma.c -> MUST FAIL citing Core/Src/dma.c
    del_dma = _make_rich_proj(tmp_path / "del_dma", baud=57600)
    (del_dma / "Core" / "Src" / "dma.c").unlink()
    lg_del = _make_log_for("del_dma", base, del_dma)
    rc_dd, rep_dd, _ = _run_audit(
        "compare-projects", base, del_dma, "--mode", "change", "--expect", expect, "--log-report", lg_del
    )
    assert rc_dd == 1 and rep_dd["status"] == "FAIL", rep_dd
    assert any("Core/Src/dma.c" in r for r in rep_dd["failure_reasons"]), rep_dd["failure_reasons"]

    # 4. Same-file unauthorized DMA deletion in usart.c (even with CONDITIONAL_PASS log!) -> MUST FAIL!
    no_linkdma = _make_rich_proj(tmp_path / "no_linkdma", baud=57600)
    (no_linkdma / "Core" / "Src" / "usart.c").write_text(
        "/* USER CODE BEGIN 0 */\n"
        "uint8_t u_buf[256];\n"
        "/* USER CODE END 0 */\n"
        "void MX_USART3_UART_Init(void) {\n"
        "  huart3.Init.BaudRate = 57600;\n"
        "}\n",
        encoding="utf-8",
    )
    lg_nd = _make_log_for("no_linkdma", base, no_linkdma, conditional=True)
    rc_nd, rep_nd, _ = _run_audit(
        "compare-projects", base, no_linkdma, "--mode", "change", "--expect", expect, "--log-report", lg_nd
    )
    assert rc_nd == 1 and rep_nd["status"] == "FAIL", rep_nd
    assert any("Core/Src/usart.c" in r for r in rep_nd["failure_reasons"]), rep_nd["failure_reasons"]

    # 5. Cross-file clock drift in main.c (RCC_PLL_MUL9 -> RCC_PLL_MUL6, even with CONDITIONAL_PASS log) -> MUST FAIL!
    clk_drift = _make_rich_proj(tmp_path / "clk_drift", baud=57600)
    mc = clk_drift / "Core" / "Src" / "main.c"
    mc.write_text(mc.read_text(encoding="utf-8").replace("RCC_PLL_MUL9", "RCC_PLL_MUL6"), encoding="utf-8")
    lg_ck = _make_log_for("clk_drift", base, clk_drift, conditional=True)
    rc_ck, rep_ck, _ = _run_audit(
        "compare-projects", base, clk_drift, "--mode", "change", "--expect", expect, "--log-report", lg_ck
    )
    assert rc_ck == 1 and rep_ck["status"] == "FAIL", rep_ck
    assert any("Core/Src/main.c" in r for r in rep_ck["failure_reasons"]), rep_ck["failure_reasons"]

    # 6. Cross-file IRQ modification, .cproject option drift, and unlisted custom dir modification -> ALL FAIL!
    for label, rel, old, new in (
        ("irq_edit", "Core/Src/stm32f1xx_it.c", "hdma_usart3_tx", "hdma_usart3_rx"),
        ("cproj_opt", ".cproject", "-O0", "-O2"),
        ("custom_dir", "CustomAlgo/pid.c", "return e;", "return 0.0f;"),
    ):
        cand = _make_rich_proj(tmp_path / label, baud=57600)
        p = cand / rel
        p.write_text(p.read_text(encoding="utf-8").replace(old, new), encoding="utf-8")
        lg = _make_log_for(label, base, cand)
        rc_x, rep_x, _ = _run_audit(
            "compare-projects", base, cand, "--mode", "change", "--expect", expect, "--log-report", lg
        )
        assert rc_x == 1 and rep_x["status"] == "FAIL", f"{label}: {rep_x}"
        assert any(rel in r for r in rep_x["failure_reasons"]), rep_x["failure_reasons"]

    # 7. Path escape inside --expect -> MUST FAIL/BLOCKED!
    bad_exp = tmp_path / "bad_exp.json"
    bad_exp.write_text(
        json.dumps({"target_files": ["../escape.c"], "expected_snippets": {"../escape.c": ["x"]}}),
        encoding="utf-8",
    )
    rc_be, rep_be, _ = _run_audit(
        "compare-projects", base, good, "--mode", "change", "--expect", bad_exp, "--log-report", log_good
    )
    assert rc_be != 0 and rep_be["status"] in ("FAIL", "BLOCKED"), rep_be


def test_r1_p0_04_build_evidence(tmp_path: Path) -> None:
    """R1-P0-04：真实链接命令与响应文件核验、两端退出码、空预期拦截、缺失产物不静默跳过、排除交叉引用表."""
    exp_map = {
        "Core/Src/main.c": "Core/Src/main.o",
        "Core/Src/usart.c": "Core/Src/usart.o",
        "APP/Src/common.c": "APP/Src/common.o",
        "Lib/Src/common.c": "Lib/Src/common.o",
        "Core/Startup/startup.s": "Core/Startup/startup.o",
    }

    def _mk_build_dir(name: str, *, omit_obj: str | None = None, omit_rsp: bool = False) -> Path:
        bdir = tmp_path / name
        for obj in exp_map.values():
            if obj == omit_obj:
                continue
            p = bdir / obj
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(b"\x7fELF")
        if not omit_rsp:
            (bdir / "objects.list").write_text(
                "\n".join(f'"./{o}"' for o in exp_map.values()) + "\n", encoding="utf-8"
            )
        return bdir

    compile_lines = "\n".join(
        f'arm-none-eabi-gcc -c -x assembler-with-cpp -o "{o}" "../{s}"'
        if s.endswith(".s")
        else f'arm-none-eabi-gcc "../{s}" -c -o "{o}"'
        for s, o in exp_map.items()
    )
    link_line_rsp = 'arm-none-eabi-gcc -o "demo.elf" @"objects.list" -T"../STM32F103C8TX_FLASH.ld" -Wl,-Map="demo.map"'
    link_line_other = 'arm-none-eabi-gcc -o "demo.elf" "Other.o" -T"../STM32F103C8TX_FLASH.ld"'

    ok_dir = _mk_build_dir("ok_build")
    ok_log = tmp_path / "ok.log"
    ok_log.write_text(compile_lines + "\n" + link_line_rsp + "\n", encoding="utf-8")

    ok_man_data = {
        "exit_code": 0,
        "build_dir": str(ok_dir),
        "expected_mappings": exp_map,
        "link_inputs": list(exp_map.values()),
        "preexisting_objects": [],
    }
    ok_man = tmp_path / "ok_man.json"
    ok_man.write_text(json.dumps(ok_man_data), encoding="utf-8")

    # Valid .map with active section AND Cross Reference Table
    map_ok = tmp_path / "ok.map"
    map_ok.write_text(
        "Discarded input sections\n"
        " .text.unused_fn 0x00000000 0x10 Core/Src/main.o\n"
        "Memory Configuration\n"
        "Linker script and memory map\n"
        " .text.MX_USART3_UART_Init\n"
        "                0x0800229c       0x54 Core/Src/usart.o\n"
        "                0x0800229c                MX_USART3_UART_Init\n"
        "Cross Reference Table\n"
        "MX_USART3_UART_Init  Core/Src/usart.o\n"
        "                     Core/Src/main.o\n",
        encoding="utf-8",
    )

    # Discarded symbol that ALSO appears in Cross Reference Table -> MUST NOT be active_linked!
    map_disc_xref = tmp_path / "disc_xref.map"
    map_disc_xref.write_text(
        "Discarded input sections\n"
        " .text.MX_USART3_UART_Init\n"
        "                0x00000000       0x54 Core/Src/usart.o\n"
        "Memory Configuration\n"
        "Linker script and memory map\n"
        " .text.main     0x08001ab8       0x38 Core/Src/main.o\n"
        "                0x08001ab8                main\n"
        "Cross Reference Table\n"
        "Symbol                                            File\n"
        "MX_USART3_UART_Init                               Core/Src/usart.o\n",
        encoding="utf-8",
    )

    # Positive control -> PASS
    rc_ok, rep_ok, raw_ok = _run_audit(
        "compare-builds", ok_log, ok_log,
        "--build-a", ok_man, "--build-b", ok_man,
        "--map-a", map_ok, "--map-b", map_ok,
        "--symbol", "MX_USART3_UART_Init",
    )
    assert rc_ok == 0 and rep_ok["status"] == "PASS", rep_ok
    assert rep_ok["new_build"]["compile_coverage"]["coverage_verified"] is True
    assert rep_ok["new_build"]["link_coverage"]["link_verified"] is True
    assert rep_ok["symbol_check"]["new_status"] == "active_linked"
    _assert_no_abs_paths(raw_ok, tmp_path)

    # 1. No link command in log -> link_verified MUST be False & FAIL (on candidate AND on baseline!)
    nolink_log = tmp_path / "nolink.log"
    nolink_log.write_text(compile_lines + "\n", encoding="utf-8")
    rc_nl, rep_nl, _ = _run_audit(
        "compare-builds", ok_log, nolink_log, "--build-a", ok_man, "--build-b", ok_man
    )
    assert rc_nl == 1 and rep_nl["status"] == "FAIL", rep_nl
    assert rep_nl["new_build"]["link_coverage"]["link_verified"] is False

    rc_nl_ref, rep_nl_ref, _ = _run_audit(
        "compare-builds", nolink_log, ok_log, "--build-a", ok_man, "--build-b", ok_man
    )
    assert rc_nl_ref == 1 and rep_nl_ref["status"] == "FAIL", rep_nl_ref
    assert rep_nl_ref["ref_build"]["link_coverage"]["link_verified"] is False

    # 2. Link command links Other.o while manifest claims Core/Src/main.o -> FAIL!
    other_log = tmp_path / "other_link.log"
    other_log.write_text(compile_lines + "\n" + link_line_other + "\n", encoding="utf-8")
    rc_oth, rep_oth, _ = _run_audit(
        "compare-builds", ok_log, other_log, "--build-a", ok_man, "--build-b", ok_man
    )
    assert rc_oth == 1 and rep_oth["status"] == "FAIL", rep_oth
    assert rep_oth["new_build"]["link_coverage"]["link_verified"] is False

    # 3. Missing exit_code -> BLOCKED (not PASS!)
    no_rc_man = tmp_path / "no_rc.json"
    no_rc_data = dict(ok_man_data)
    no_rc_data.pop("exit_code")
    no_rc_man.write_text(json.dumps(no_rc_data), encoding="utf-8")
    rc_nrc, rep_nrc, _ = _run_audit(
        "compare-builds", ok_log, ok_log, "--build-a", ok_man, "--build-b", no_rc_man
    )
    assert rc_nrc == 2 and rep_nrc["status"] == "BLOCKED", rep_nrc

    # 4. Zero compilations + empty expected_mappings + unrelated object -> FAIL!
    empty_log = tmp_path / "empty_build.log"
    empty_log.write_text(link_line_other + "\n", encoding="utf-8")
    empty_man = tmp_path / "empty_man.json"
    empty_man.write_text(
        json.dumps({"exit_code": 0, "expected_mappings": {}, "link_inputs": ["Other.o"], "preexisting_objects": []}),
        encoding="utf-8",
    )
    rc_emp, rep_emp, _ = _run_audit(
        "compare-builds", ok_log, empty_log, "--build-a", ok_man, "--build-b", empty_man
    )
    assert rc_emp == 1 and rep_emp["status"] == "FAIL", rep_emp

    # 5. Explicitly passed nonexistent ELF / MAP / BIN -> MUST FAIL (never silently skipped!)
    missing_file = tmp_path / "does_not_exist.bin"
    for flag in ("--elf-a", "--elf-b", "--map-a", "--map-b", "--bin-a", "--bin-b"):
        rc_mf, rep_mf, _ = _run_audit(
            "compare-builds", ok_log, ok_log, "--build-a", ok_man, "--build-b", ok_man, flag, missing_file
        )
        assert rc_mf == 1 and rep_mf["status"] == "FAIL", f"{flag}: {rep_mf}"

    # 6. Discarded symbol re-appearing in Cross Reference Table -> discarded_only & FAIL!
    rc_dx, rep_dx, _ = _run_audit(
        "compare-builds", ok_log, ok_log,
        "--build-a", ok_man, "--build-b", ok_man,
        "--map-a", map_ok, "--map-b", map_disc_xref,
        "--symbol", "MX_USART3_UART_Init",
    )
    assert rc_dx == 1 and rep_dx["status"] == "FAIL", rep_dx
    assert rep_dx["symbol_check"]["new_status"] == "discarded_only", rep_dx["symbol_check"]

    # 7. Missing response file (@objects.list absent) and missing compiled .o on disk -> FAIL!
    no_rsp_dir = _mk_build_dir("no_rsp_dir", omit_rsp=True)
    no_rsp_man = tmp_path / "no_rsp_man.json"
    no_rsp_man.write_text(json.dumps({**ok_man_data, "build_dir": str(no_rsp_dir)}), encoding="utf-8")
    rc_nrsp, rep_nrsp, _ = _run_audit(
        "compare-builds", ok_log, ok_log, "--build-a", ok_man, "--build-b", no_rsp_man
    )
    assert rc_nrsp == 1 and rep_nrsp["status"] == "FAIL", rep_nrsp

    no_obj_dir = _mk_build_dir("no_obj_dir", omit_obj="Core/Src/usart.o")
    no_obj_man = tmp_path / "no_obj_man.json"
    no_obj_man.write_text(json.dumps({**ok_man_data, "build_dir": str(no_obj_dir)}), encoding="utf-8")
    rc_nobj, rep_nobj, _ = _run_audit(
        "compare-builds", ok_log, ok_log, "--build-a", ok_man, "--build-b", no_obj_man
    )
    assert rc_nobj == 1 and rep_nobj["status"] == "FAIL", rep_nobj

    # 8. Log-only mode without manifests -> still outputs counts & diagnostics, keeps verified=False, CONDITIONAL_PASS
    rc_lo, rep_lo, _ = _run_audit("compare-builds", ok_log, ok_log, "--expected-sources", "5")
    assert rc_lo == 0 and rep_lo["status"] == "CONDITIONAL_PASS"
    assert rep_lo["new_build"]["compile_coverage"]["coverage_verified"] is False
    assert rep_lo["new_build"]["link_coverage"]["link_verified"] is False


def test_r1_p1_05_required_text(tmp_path: Path) -> None:
    """R1-P1-05：必要源码（目标、USER CODE、保护文件）在前后任一端不可解码均 BLOCKED，二进制文件不误报."""
    base = tmp_path / "base"
    good = tmp_path / "good"
    _write_minimal_project(base, baud=9600)
    _write_minimal_project(good, baud=57600)
    # Binary assets (PNG/ELF) in both copies must NOT trigger text decode errors
    png = b"\x89PNG\r\n\x1a\n\x00\x01\xff\xfe"
    for d in (base, good):
        (d / "APP" / "Src" / "logo.png").write_bytes(png)

    expect = tmp_path / "expect.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_ioc_keys": ["USART3.BaudRate"],
            }
        ),
        encoding="utf-8",
    )

    def _log_for(name: str, d_in: Path, d_out: Path) -> Path:
        _, si, _ = _run_audit("snapshot", d_in)
        _, so, _ = _run_audit("snapshot", d_out)
        raw = _make_full_cubemx_log(
            tmp_path / f"{name}.log", generated=["Core/Src/usart.c", "Core/Src/main.c"], run_marker=name
        )
        rc, rep, _ = _run_audit(
            "parse-cubemx-log", raw, "--exit-code", "0",
            "--mode", "change", "--run-id", name,
            "--input-snapshot-sha256", si["tree_sha256"],
            "--output-snapshot-sha256", so["tree_sha256"],
            "--project-dir", d_out,
        )
        assert rc == 0, rep
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(rep), encoding="utf-8")
        return p

    # Positive control with binary PNG + BOM + CRLF -> PASS
    (good / "Core" / "Src" / "usart.c").write_bytes(
        b"\xef\xbb\xbf" + (good / "Core" / "Src" / "usart.c").read_text(encoding="utf-8").replace("\n", "\r\n").encode("utf-8")
    )
    lg_ok = _log_for("ok", base, good)
    rc_ok, rep_ok, _ = _run_audit(
        "compare-projects", base, good, "--mode", "change", "--expect", expect, "--log-report", lg_ok
    )
    assert rc_ok == 0 and rep_ok["status"] in ("PASS", "CONDITIONAL_PASS"), rep_ok

    # 1. Undecodable bytes in AFTER target file Core/Src/usart.c -> MUST BLOCK (not CONDITIONAL_PASS!)
    bad_after_target = tmp_path / "bad_after_target"
    _write_minimal_project(bad_after_target, baud=57600)
    (bad_after_target / "APP" / "Src" / "logo.png").write_bytes(png)
    (bad_after_target / "Core" / "Src" / "usart.c").write_bytes(
        b"/* USER CODE BEGIN 0 */\n\xff\xfe\x80\n/* USER CODE END 0 */\nhuart3.Init.BaudRate = 57600;\n"
    )
    lg1 = _log_for("bad1", base, bad_after_target)
    rc1, rep1, raw1 = _run_audit(
        "compare-projects", base, bad_after_target, "--mode", "change", "--expect", expect, "--log-report", lg1
    )
    assert rc1 == 2 and rep1["status"] == "BLOCKED", rep1
    assert any("Core/Src/usart.c" in r for r in rep1["blocked_reasons"]), rep1["blocked_reasons"]
    _assert_no_abs_paths(raw1, tmp_path)

    # 2. Undecodable bytes in BEFORE USER CODE file Core/Src/main.c -> MUST BLOCK!
    bad_before_uc = tmp_path / "bad_before_uc"
    _write_minimal_project(bad_before_uc, baud=9600)
    (bad_before_uc / "APP" / "Src" / "logo.png").write_bytes(png)
    (bad_before_uc / "Core" / "Src" / "main.c").write_bytes(b"/* USER CODE BEGIN 2 */\n\x80\xff\n/* USER CODE END 2 */\n")
    after_same_uc = tmp_path / "after_same_uc"
    _write_minimal_project(after_same_uc, baud=57600)
    (after_same_uc / "APP" / "Src" / "logo.png").write_bytes(png)
    (after_same_uc / "Core" / "Src" / "main.c").write_bytes(b"/* USER CODE BEGIN 2 */\n\x80\xff\n/* USER CODE END 2 */\n")
    lg2 = _log_for("bad2", bad_before_uc, after_same_uc)
    rc2, rep2, _ = _run_audit(
        "compare-projects", bad_before_uc, after_same_uc, "--mode", "change", "--expect", expect, "--log-report", lg2
    )
    assert rc2 == 2 and rep2["status"] == "BLOCKED", rep2
    assert any("Core/Src/main.c" in r for r in rep2["blocked_reasons"]), rep2["blocked_reasons"]

    # 3a. Untampered undecodable protected file APP/Src/task_main.c on BOTH sides -> MUST BLOCK with raw sha256!
    bad_prot_a = tmp_path / "bad_prot_a"
    bad_prot_b = tmp_path / "bad_prot_b"
    _write_minimal_project(bad_prot_a, baud=9600)
    _write_minimal_project(bad_prot_b, baud=57600)
    (bad_prot_a / "APP" / "Src" / "logo.png").write_bytes(png)
    (bad_prot_b / "APP" / "Src" / "logo.png").write_bytes(png)
    raw_bad_prot = b"\xff\xfevoid main_task_init(void) {}\n"
    (bad_prot_a / "APP" / "Src" / "task_main.c").write_bytes(raw_bad_prot)
    (bad_prot_b / "APP" / "Src" / "task_main.c").write_bytes(raw_bad_prot)
    lg3a = _log_for("bad3a", bad_prot_a, bad_prot_b)
    rc3a, rep3a, _ = _run_audit(
        "compare-projects", bad_prot_a, bad_prot_b, "--mode", "change", "--expect", expect, "--log-report", lg3a
    )
    assert rc3a == 2 and rep3a["status"] == "BLOCKED", rep3a
    assert any("APP/Src/task_main.c" in r for r in rep3a["blocked_reasons"]), rep3a["blocked_reasons"]
    assert any(
        d["path"] == "APP/Src/task_main.c" and d["sha256"] == hashlib.sha256(raw_bad_prot).hexdigest()
        for d in rep3a["decode_errors"]["after"]
    )

    # 3b. Confirmed tamper of protected file APP/Src/task_main.c -> FAIL takes precedence over BLOCKED!
    bad_prot = tmp_path / "bad_prot"
    _write_minimal_project(bad_prot, baud=57600)
    (bad_prot / "APP" / "Src" / "logo.png").write_bytes(png)
    (bad_prot / "APP" / "Src" / "task_main.c").write_bytes(raw_bad_prot)
    lg3 = _log_for("bad3", base, bad_prot)
    rc3, rep3, _ = _run_audit(
        "compare-projects", base, bad_prot, "--mode", "change", "--expect", expect, "--log-report", lg3
    )
    assert rc3 == 1 and rep3["status"] == "FAIL", rep3  # confirmed protected-dir tamper takes precedence over BLOCKED!

    # 4. Preflight MUST also BLOCK on undecodable required .ioc or Core source file (strict decode, no silent replace)
    pf_clean = tmp_path / "pf_clean"
    _write_minimal_project(pf_clean, baud=57600)
    (pf_clean / "Core" / "Inc").mkdir(parents=True, exist_ok=True)
    (pf_clean / "Debug" / "Core" / "Src" / "subdir.mk").write_text(
        "OBJS += \\\n./Core/Src/main.o \\\n./Core/Src/usart.o \n"
        'arm-none-eabi-gcc -I../Core/Inc -c "$<" -o "$@"\n',
        encoding="utf-8",
    )
    (pf_clean / "Debug" / "APP" / "Src").mkdir(parents=True, exist_ok=True)
    (pf_clean / "Debug" / "APP" / "Src" / "subdir.mk").write_text(
        "OBJS += \\\n./APP/Src/task_main.o \n",
        encoding="utf-8",
    )
    rc_pf_ok, rep_pf_ok, _ = _run_audit("preflight", pf_clean)
    assert rc_pf_ok == 0 and rep_pf_ok["build_existing_source_preflight"]["status"] == "PASS", rep_pf_ok

    (pf_clean / "Core" / "Src" / "usart.c").write_bytes(b"\xff\xfevoid broken(void) {}\n")
    rc_pf_src, rep_pf_src, _ = _run_audit("preflight", pf_clean)
    assert rc_pf_src == 2 and rep_pf_src["status"] == "BLOCKED", rep_pf_src
    assert any(d["path"] == "Core/Src/usart.c" for d in rep_pf_src["decode_errors"]), rep_pf_src

    (pf_clean / "Core" / "Src" / "usart.c").write_text("void ok(void) {}\n", encoding="utf-8")
    (pf_clean / "demo.ioc").write_bytes(b"\xff\xfeMcu.Family=STM32F1\n")
    rc_pf_ioc, rep_pf_ioc, _ = _run_audit("preflight", pf_clean)
    assert rc_pf_ioc == 2 and rep_pf_ioc["status"] == "BLOCKED", rep_pf_ioc
    assert any(d["path"] == "demo.ioc" for d in rep_pf_ioc["decode_errors"]), rep_pf_ioc


@pytest.mark.parametrize(
    "diag_line",
    [
        "C:/build/Core/Src/main.c:1:2: warning: missing return [-Wreturn-type]",
        r"C:\build\Core\Src\main.c:1:2: warning: missing return [-Wreturn-type]",
        r"\\srv\share\proj\Core\Src\main.c:1:2: warning: missing return [-Wreturn-type]",
        "/mnt/work/proj/Core/Src/main.c:1:2: warning: missing return [-Wreturn-type]",
        r"D:\中文 工程\项目A\Core\Src\main.c:1:2: warning: missing return [-Wreturn-type]",
        "../Core/Src/main.c:1:2: warning: missing return [-Wreturn-type]",
        "C:/build/Core/Src/main.c:1: warning: missing return [-Wreturn-type]",
    ],
)
def test_r1_p1_03_diagnostic_paths_parametrized(tmp_path: Path, diag_line: str) -> None:
    """R1-P1-03：盘符正反斜杠、UNC、POSIX、中文空格、相对路径与无列号新增警告均准确计 1 并 FAIL."""
    compile_base = (
        "arm-none-eabi-gcc -c ../Core/Src/main.c -o Core/Src/main.o\n"
        "arm-none-eabi-gcc -o demo.elf Core/Src/main.o\n"
    )
    ref_log = tmp_path / "ref.log"
    new_log = tmp_path / "new.log"
    ref_log.write_text(compile_base, encoding="utf-8")
    new_log.write_text(compile_base + diag_line + "\n", encoding="utf-8")

    rc, rep, raw = _run_audit("compare-builds", ref_log, new_log)
    assert rc == 1 and rep["status"] == "FAIL", rep
    assert rep["diagnostics"]["new_warning_count"] == 1, rep["diagnostics"]
    assert "new_compile_warnings_introduced" in rep["failure_reasons"]
    assert rep["diagnostics"]["new_warnings"][0]["file"] == "Core/Src/main.c"
    for leak in ("C:/build", r"C:\build", r"\\srv\share", "/mnt/work", "中文 工程"):
        assert leak not in raw


def test_r1_p1_03_diagnostic_paths(tmp_path: Path) -> None:
    """R1-P1-03：换根目录新增为 0、不同目录同名文件区分、重复出现 1->2 计新增 1、既有硬错误必 FAIL."""
    compile_base = (
        "arm-none-eabi-gcc -c ../Core/Src/main.c -o Core/Src/main.o\n"
        "arm-none-eabi-gcc -o demo.elf Core/Src/main.o\n"
    )

    # 1. Same project moved to a different root -> 0 new warnings!
    ref_mv = tmp_path / "ref_mv.log"
    new_mv = tmp_path / "new_mv.log"
    ref_mv.write_text(
        compile_base + "C:/old_root/proj/Core/Src/main.c:12:3: warning: unused variable 'x' [-Wunused-variable]\n",
        encoding="utf-8",
    )
    new_mv.write_text(
        compile_base + r"D:\新 目录\copy_b\Core\Src\main.c:12:3: warning: unused variable 'x' [-Wunused-variable]" + "\n",
        encoding="utf-8",
    )
    rc_mv, rep_mv, _ = _run_audit("compare-builds", ref_mv, new_mv)
    assert rep_mv["diagnostics"]["preexisting_warning_count"] == 1, rep_mv["diagnostics"]
    assert rep_mv["diagnostics"]["new_warning_count"] == 0, rep_mv["diagnostics"]
    assert rep_mv["diagnostics"]["resolved_warning_count"] == 0, rep_mv["diagnostics"]
    assert rc_mv == 0

    # 2. Same basename in DIFFERENT directories -> MUST remain distinct (1 resolved, 1 new -> FAIL)!
    ref_dir = tmp_path / "ref_dir.log"
    new_dir = tmp_path / "new_dir.log"
    ref_dir.write_text(
        compile_base + "C:/build/APP/Src/common.c:5:1: warning: unused variable 'v' [-Wunused-variable]\n",
        encoding="utf-8",
    )
    new_dir.write_text(
        compile_base + "C:/build/Lib/Src/common.c:5:1: warning: unused variable 'v' [-Wunused-variable]\n",
        encoding="utf-8",
    )
    rc_dir, rep_dir, _ = _run_audit("compare-builds", ref_dir, new_dir)
    assert rc_dir == 1 and rep_dir["status"] == "FAIL", rep_dir
    assert rep_dir["diagnostics"]["preexisting_warning_count"] == 0
    assert rep_dir["diagnostics"]["new_warning_count"] == 1
    assert rep_dir["diagnostics"]["resolved_warning_count"] == 1
    assert rep_dir["diagnostics"]["new_warnings"][0]["file"] == "Lib/Src/common.c"

    # 3. Duplicate occurrence 1 -> 2 must count +1 new warning and FAIL!
    ref_dup = tmp_path / "ref_dup.log"
    new_dup = tmp_path / "new_dup.log"
    wline = r"C:\build\Core\Src\main.c:20:4: warning: implicit conversion [-Wconversion]" + "\n"
    ref_dup.write_text(compile_base + wline, encoding="utf-8")
    new_dup.write_text(compile_base + wline + wline, encoding="utf-8")
    rc_dup, rep_dup, _ = _run_audit("compare-builds", ref_dup, new_dup)
    assert rc_dup == 1 and rep_dup["status"] == "FAIL"
    assert rep_dup["diagnostics"]["preexisting_warning_count"] == 1
    assert rep_dup["diagnostics"]["new_warning_count"] == 1

    # 4. Pre-existing hard error with Windows drive path -> MUST FAIL!
    ref_err = tmp_path / "ref_err.log"
    new_err = tmp_path / "new_err.log"
    eline = "C:/build/Core/Src/main.c:9:5: error: expected ';' before '}' token\n"
    ref_err.write_text(compile_base + eline, encoding="utf-8")
    new_err.write_text(compile_base + eline, encoding="utf-8")
    rc_err, rep_err, raw_err = _run_audit("compare-builds", ref_err, new_err)
    assert rc_err == 1 and rep_err["status"] == "FAIL"
    assert rep_err["diagnostics"]["preexisting_error_count"] == 1
    assert "preexisting_compile_errors_present" in rep_err["failure_reasons"]
    assert "C:/build" not in raw_err


def test_r1_p1_06_measured_fingerprint(tmp_path: Path) -> None:
    """R1-P1-06：实测编译/链接命令、输入摘要、链接脚本/启动文件摘要与链接顺序决定哈希可比性，且缓存隔离不回流."""
    # Construct two synthetic build logs with identical vs perturbed REAL commands while keeping hand-set manifest flags identical!
    log_base = (
        "arm-none-eabi-gcc -mcpu=cortex-m3 -O0 -DSTM32F103xB -c ../Core/Src/main.c -o Core/Src/main.o\n"
        "arm-none-eabi-gcc -mcpu=cortex-m3 -O0 -DSTM32F103xB -c ../Core/Src/usart.c -o Core/Src/usart.o\n"
        'arm-none-eabi-gcc -mcpu=cortex-m3 --specs=nano.specs -T"../STM32F103C8TX_FLASH.ld" '
        '@"objects.list" -Wl,-Map=demo.map -o demo.elf\n'
    )
    log_diff_opt = log_base.replace("-O0", "-O2")
    log_diff_ldflags = log_base.replace("--specs=nano.specs", "--specs=nosys.specs")

    l_a = tmp_path / "a.log"
    l_b_same = tmp_path / "b_same.log"
    l_b_opt = tmp_path / "b_opt.log"
    l_b_ld = tmp_path / "b_ld.log"
    l_a.write_text(log_base, encoding="utf-8")
    l_b_same.write_text(log_base, encoding="utf-8")
    l_b_opt.write_text(log_diff_opt, encoding="utf-8")
    l_b_ld.write_text(log_diff_ldflags, encoding="utf-8")

    bin_a = tmp_path / "a.bin"
    bin_same = tmp_path / "same.bin"
    bin_flip = tmp_path / "flip.bin"
    bin_a.write_bytes(b"\x10\x20\x30\x40")
    bin_same.write_bytes(b"\x10\x20\x30\x40")
    bin_flip.write_bytes(b"\x10\x20\x31\x40")

    map_ok = tmp_path / "ok.map"
    map_ok.write_text(
        "Linker script and memory map\n"
        ".text           0x08000000      0x100\n"
        " .text.MX_USART3_UART_Init 0x08000040 0x20 Core/Src/usart.o\n"
        "                0x08000040                MX_USART3_UART_Init\n",
        encoding="utf-8",
    )

    base_fp = {
        "cubemx_version": "6.18.0-RC3",
        "db_version": "DB.6.0.150",
        "fw_version": "STM32Cube FW_F1 V1.8.6",
        "compiler_version": "arm-none-eabi-gcc 13.3.1",
        "binutils_version": "GNU objcopy 2.42",
        "cflags": "-DSTM32F103xB -O0 -mcpu=cortex-m3",
        "ldflags": "--specs=nano.specs -Wl,-Map=<map> -mcpu=cortex-m3",
        "linker_script": "../STM32F103C8TX_FLASH.ld",
        "linker_script_sha256": "a" * 64,
        "startup_files_sha256": "b" * 64,
        "input_snapshot_sha256": "c" * 64,
        "link_order": ["Core/Src/main.o", "Core/Src/usart.o"],
        "objcopy_flags": "-O binary",
        "same_functional_input": True,
    }
    base_man = {
        "exit_code": 0,
        "expected_mappings": {
            "Core/Src/main.c": "Core/Src/main.o",
            "Core/Src/usart.c": "Core/Src/usart.o",
        },
        "response_files": {"objects.list": ["Core/Src/main.o", "Core/Src/usart.o"]},
        "link_inputs": ["Core/Src/main.o", "Core/Src/usart.o"],
        "preexisting_objects": [],
        "toolchain_fingerprint": base_fp,
    }

    def _wm(name: str, obj: dict) -> Path:
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(obj), encoding="utf-8")
        return p

    ma = _wm("ma", base_man)
    mb = _wm("mb", base_man)

    # 1. Identical measured conditions + identical BIN -> hash_comparable=True, PASS
    rc1, r1, _ = _run_audit(
        "compare-builds", l_a, l_b_same, "--build-a", ma, "--build-b", mb, "--bin-a", bin_a, "--bin-b", bin_same
    )
    assert rc1 == 0 and r1["status"] == "PASS", r1
    assert r1["bin_comparison"]["hash_comparable"] is True and r1["bin_comparison"]["identical"] is True

    # 2. Identical measured conditions + 1-byte flipped BIN -> MUST FAIL!
    rc2, r2, _ = _run_audit(
        "compare-builds", l_a, l_b_same, "--build-a", ma, "--build-b", mb, "--bin-a", bin_a, "--bin-b", bin_flip
    )
    assert rc2 == 1 and r2["status"] == "FAIL", r2
    assert r2["bin_comparison"]["hash_comparable"] is True
    assert "identical_condition_hash_mismatch" in r2["failure_reasons"]

    # 3. Real compile command changed (-O0 -> -O2) while hand-set manifest & same_functional_input=True UNCHANGED -> hash_comparable=False!
    rc3, r3, _ = _run_audit(
        "compare-builds", l_a, l_b_opt, "--build-a", ma, "--build-b", mb,
        "--bin-a", bin_a, "--bin-b", bin_flip, "--map-a", map_ok, "--map-b", map_ok, "--symbol", "MX_USART3_UART_Init",
    )
    assert rc3 == 0 and r3["bin_comparison"]["hash_comparable"] is False, r3
    assert any("measured_cflags_mismatch" in x for x in r3["bin_comparison"]["hash_incomparable_reasons"])
    assert r3["symbol_check"]["new_status"] == "active_linked"

    # 4. Real link command ldflags changed while hand-set manifest UNCHANGED -> hash_comparable=False!
    rc4, r4, _ = _run_audit(
        "compare-builds", l_a, l_b_ld, "--build-a", ma, "--build-b", mb,
        "--bin-a", bin_a, "--bin-b", bin_flip, "--map-a", map_ok, "--map-b", map_ok, "--symbol", "MX_USART3_UART_Init",
    )
    assert rc4 == 0 and r4["bin_comparison"]["hash_comparable"] is False, r4
    assert any("measured_ldflags_mismatch" in x for x in r4["bin_comparison"]["hash_incomparable_reasons"])

    # 5. Actual @objects.list link order swapped while hand-set link_order & same_functional_input=True UNCHANGED -> hash_comparable=False!
    man_swap = json.loads(json.dumps(base_man))
    man_swap["response_files"]["objects.list"] = ["Core/Src/usart.o", "Core/Src/main.o"]
    m_swap = _wm("m_swap", man_swap)
    rc5, r5, _ = _run_audit(
        "compare-builds", l_a, l_b_same, "--build-a", ma, "--build-b", m_swap,
        "--bin-a", bin_a, "--bin-b", bin_flip, "--map-a", map_ok, "--map-b", map_ok, "--symbol", "MX_USART3_UART_Init",
    )
    assert rc5 == 0 and r5["bin_comparison"]["hash_comparable"] is False, r5
    assert any("link_order" in x for x in r5["bin_comparison"]["hash_incomparable_reasons"])

    # 6. Input snapshot SHA-256 differs even with same_functional_input=True -> hash_comparable=False!
    man_diff_in = json.loads(json.dumps(base_man))
    man_diff_in["toolchain_fingerprint"]["input_snapshot_sha256"] = "d" * 64
    m_diff_in = _wm("m_diff_in", man_diff_in)
    rc6, r6, _ = _run_audit(
        "compare-builds", l_a, l_b_same, "--build-a", ma, "--build-b", m_diff_in,
        "--bin-a", bin_a, "--bin-b", bin_flip, "--map-a", map_ok, "--map-b", map_ok, "--symbol", "MX_USART3_UART_Init",
    )
    assert rc6 == 0 and r6["bin_comparison"]["hash_comparable"] is False, r6
    assert any("input_snapshot_sha256" in x for x in r6["bin_comparison"]["hash_incomparable_reasons"])

    # 7. Missing required semantic evidence (symbol requested under hash_comparable=False, but --map-b omitted) -> BLOCKED!
    rc7, r7, _ = _run_audit(
        "compare-builds", l_a, l_b_opt, "--build-a", ma, "--build-b", mb,
        "--bin-a", bin_a, "--bin-b", bin_flip, "--symbol", "MX_USART3_UART_Init",
    )
    assert rc7 == 2 and r7["status"] == "BLOCKED", r7
    assert "missing_semantic_map_evidence" in r7["blocked_reasons"]

    # 8. Exercise the shared E2E measured-fingerprint collector directly on synthetic projects
    import importlib.util as _ilu

    _spec = _ilu.spec_from_file_location(
        "_cubemx_e2e_helpers", Path(__file__).resolve().parent / "_cubemx_e2e_helpers.py"
    )
    assert _spec is not None and _spec.loader is not None
    _e2e_helpers = _ilu.module_from_spec(_spec)
    _spec.loader.exec_module(_e2e_helpers)
    collect_measured_build_fingerprint = _e2e_helpers.collect_measured_build_fingerprint
    isolated_cube_home = _e2e_helpers.isolated_cube_home
    tree_integrity_signature = _e2e_helpers.tree_integrity_signature

    p1 = tmp_path / "proj_a"
    p2 = tmp_path / "proj_b"
    _write_minimal_project(p1, baud=9600)
    _write_minimal_project(p2, baud=9600)
    fp_p1 = collect_measured_build_fingerprint(
        p1, log_base, ["Core/Src/main.o", "Core/Src/usart.o"],
        compiler_version="gcc 13.3.1", binutils_version="objcopy 2.42",
        objcopy_flags="-O binary", same_functional_input=True,
        linker_script_rel="../STM32F103C8TX_FLASH.ld",
    )
    fp_p2 = collect_measured_build_fingerprint(
        p2, log_base, ["Core/Src/main.o", "Core/Src/usart.o"],
        compiler_version="gcc 13.3.1", binutils_version="objcopy 2.42",
        objcopy_flags="-O binary", same_functional_input=True,
        linker_script_rel="../STM32F103C8TX_FLASH.ld",
    )
    assert fp_p1 == fp_p2
    assert fp_p1["db_version"] == "DB.6.0.150"
    assert fp_p1["fw_version"] == "STM32Cube FW_F1 V1.8.6"
    assert "-O0" in fp_p1["cflags"] and "--specs=nano.specs" in fp_p1["ldflags"]
    # Mutating linker script content MUST change measured linker_script_sha256 & input_snapshot_sha256!
    (p2 / "STM32F103C8TX_FLASH.ld").write_text("MEMORY { FLASH (rx) : ORIGIN = 0x08000000, LENGTH = 128K }\n", encoding="utf-8")
    fp_p2_ld = collect_measured_build_fingerprint(
        p2, log_base, ["Core/Src/main.o", "Core/Src/usart.o"],
        compiler_version="gcc 13.3.1", binutils_version="objcopy 2.42",
        objcopy_flags="-O binary", same_functional_input=True,
        linker_script_rel="../STM32F103C8TX_FLASH.ld",
    )
    assert fp_p2_ld["linker_script_sha256"] != fp_p1["linker_script_sha256"]
    assert fp_p2_ld["input_snapshot_sha256"] != fp_p1["input_snapshot_sha256"]

    # 9. Synthetic cache isolation: writes inside isolated temp home MUST NEVER flow back to source cache,
    # and temporary directories MUST be cleaned up even when an exception occurs!
    src_db = tmp_path / "src_cache" / "DB.6.0.150"
    src_fw = tmp_path / "src_cache" / "STM32Cube_FW_F1_V1.8.6"
    (src_db / "db").mkdir(parents=True)
    (src_db / "db" / "meta.xml").write_text("<db/>", encoding="utf-8")
    (src_fw / "Drivers").mkdir(parents=True)
    (src_fw / "Drivers" / "hal.h").write_text("#define HAL 1\n", encoding="utf-8")

    sig_db_before = tree_integrity_signature(src_db, hash_contents=True)
    sig_fw_before = tree_integrity_signature(src_fw, hash_contents=True)
    iso_work = tmp_path / "iso_run"
    created_home: Path | None = None
    with (
        pytest.raises(RuntimeError, match="simulated_cubemx_crash"),
        isolated_cube_home(iso_work, src_db, src_fw) as fake_home,
    ):
        created_home = fake_home
        # Mutate files inside the isolated DB and FW copies as if CubeMX wrote into them
        (fake_home / ".stm32cubemx" / "databases" / "DB.6.0.150" / "db" / "mutated.tmp").write_text("dirty", encoding="utf-8")
        (fake_home / "STM32Cube" / "Repository" / "STM32Cube_FW_F1_V1.8.6" / "Drivers" / "hal.h").write_text("CORRUPTED", encoding="utf-8")
        raise RuntimeError("simulated_cubemx_crash")

    assert created_home is not None and not created_home.exists(), "Isolated cube-user dir was not cleaned up after crash!"
    assert tree_integrity_signature(src_db, hash_contents=True) == sig_db_before
    assert tree_integrity_signature(src_fw, hash_contents=True) == sig_fw_before


def test_r1_b1_p0_02_03_04_adversarial(tmp_path: Path) -> None:
    """R1 Batch 1 复核反例：P0-02 覆盖赋值/同行夹带，P0-03 null/未知状态/错输入摘要/错前次报告/畸形前次报告，P0-04 磁盘优先与产物互校."""
    base = tmp_path / "base"
    mod = tmp_path / "mod"
    _write_minimal_project(base, baud=9600)
    _write_minimal_project(mod, baud=57600)

    exp = tmp_path / "exp.json"
    exp.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_ioc_keys": ["USART3.BaudRate"],
            }
        ),
        encoding="utf-8",
    )

    def _mk_log(name: str, mode: str, d_in: Path, d_out: Path) -> Path:
        _, si, _ = _run_audit("snapshot", d_in)
        _, so, _ = _run_audit("snapshot", d_out)
        raw = _make_full_cubemx_log(tmp_path / f"{name}.log", generated=["Core/Src/usart.c"], run_marker=name)
        rc, rep, _ = _run_audit(
            "parse-cubemx-log", raw, "--exit-code", "0", "--mode", mode, "--run-id", name,
            "--input-snapshot-sha256", si["tree_sha256"], "--output-snapshot-sha256", so["tree_sha256"],
            "--project-dir", d_out,
        )
        assert rc == 0, rep
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(rep), encoding="utf-8")
        return p

    # --- P0-02-a: Later assignment overwrites target value (57600 then 115200) -> MUST FAIL! ---
    ovw = tmp_path / "ovw"
    _write_minimal_project(ovw, baud=57600)
    u_ovw = ovw / "Core/Src/usart.c"
    u_ovw.write_text(
        u_ovw.read_text(encoding="utf-8").replace(
            "huart3.Init.BaudRate = 57600;",
            "huart3.Init.BaudRate = 57600;\n  huart3.Init.BaudRate = 115200;",
        ),
        encoding="utf-8",
    )
    rc_ovw, rep_ovw, _ = _run_audit(
        "compare-projects", base, ovw, "--mode", "change", "--expect", exp, "--log-report", _mk_log("ovw", "change", base, ovw)
    )
    assert rc_ovw == 1 and rep_ovw["status"] == "FAIL", rep_ovw

    # --- P0-02-b: Same-line extra statement (HAL_DMA_DeInit) -> MUST FAIL! ---
    pig = tmp_path / "pig"
    _write_minimal_project(pig, baud=57600)
    u_pig = pig / "Core/Src/usart.c"
    u_pig.write_text(
        u_pig.read_text(encoding="utf-8").replace(
            "huart3.Init.BaudRate = 57600;",
            "huart3.Init.BaudRate = 57600; HAL_DMA_DeInit(&hdma);",
        ),
        encoding="utf-8",
    )
    rc_pig, rep_pig, _ = _run_audit(
        "compare-projects", base, pig, "--mode", "change", "--expect", exp, "--log-report", _mk_log("pig", "change", base, pig)
    )
    assert rc_pig == 1 and rep_pig["status"] == "FAIL", rep_pig

    # --- P0-02-b2: Preexisting overwrite inside nested `if (...) { ... }` or second `HAL_UART_Init(&huart3)` -> MUST FAIL! ---
    for lbl_ov, body_tpl in (
        (
            "nested_if",
            "void MX_USART3_UART_Init(void) {{\n  huart3.Init.BaudRate = {b};\n  if (1) {{ huart3.Init.BaudRate = 115200; }}\n  HAL_UART_Init(&huart3);\n}}\n",
        ),
        (
            "double_init",
            "void MX_USART3_UART_Init(void) {{\n  huart3.Init.BaudRate = {b};\n  HAL_UART_Init(&huart3);\n  huart3.Init.BaudRate = 115200;\n  HAL_UART_Init(&huart3);\n}}\n",
        ),
    ):
        pa_o, pb_o = tmp_path / f"{lbl_ov}_a", tmp_path / f"{lbl_ov}_b"
        _write_minimal_project(pa_o, baud=9600)
        _write_minimal_project(pb_o, baud=57600)
        (pa_o / "Core/Src/usart.c").write_text(body_tpl.format(b=9600), encoding="utf-8")
        (pb_o / "Core/Src/usart.c").write_text(body_tpl.format(b=57600), encoding="utf-8")
        rc_o, rep_o, _ = _run_audit(
            "compare-projects", pa_o, pb_o, "--mode", "change", "--expect", exp, "--log-report", _mk_log(lbl_ov, "change", pa_o, pb_o)
        )
        assert rc_o == 1 and rep_o["status"] == "FAIL", (lbl_ov, rep_o)

    # --- P0-02-c: Multi-pin GPIO_InitStruct reuse AFTER HAL_GPIO_Init commit -> MUST PASS; overwrite BEFORE commit -> FAIL! ---
    g_base = tmp_path / "g_base"
    g_ok = tmp_path / "g_ok"
    _write_minimal_project(g_base, baud=9600)
    _write_minimal_project(g_ok, baud=9600)
    gpio_tpl = (
        "void MX_GPIO_Init(void) {{\n"
        "  GPIO_InitTypeDef GPIO_InitStruct = {{0}};\n"
        "  GPIO_InitStruct.Pin = LED_Pin;\n"
        "  GPIO_InitStruct.Speed = {led_spd};\n"
        "  HAL_GPIO_Init(LED_GPIO_Port, &GPIO_InitStruct);\n"
        "  GPIO_InitStruct.Pin = M1BRK_Pin;\n"
        "  GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_LOW;\n"
        "  HAL_GPIO_Init(GPIOA, &GPIO_InitStruct);\n"
        "}}\n"
    )
    (g_base / "Core/Src/gpio.c").write_text(gpio_tpl.format(led_spd="GPIO_SPEED_FREQ_LOW"), encoding="utf-8")
    (g_ok / "Core/Src/gpio.c").write_text(gpio_tpl.format(led_spd="GPIO_SPEED_FREQ_MEDIUM"), encoding="utf-8")
    exp_g = tmp_path / "exp_g.json"
    exp_g.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/gpio.c"],
                "expected_snippets": {"Core/Src/gpio.c": ["GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_MEDIUM;"]},
            }
        ),
        encoding="utf-8",
    )
    _, sgi, _ = _run_audit("snapshot", g_base)
    _, sgo, _ = _run_audit("snapshot", g_ok)
    raw_gl = _make_full_cubemx_log(tmp_path / "g_ok.log", generated=["Core/Src/gpio.c"], run_marker="g_ok")
    _, rep_gl, _ = _run_audit(
        "parse-cubemx-log", raw_gl, "--exit-code", "0", "--mode", "change", "--run-id", "g_ok",
        "--input-snapshot-sha256", sgi["tree_sha256"], "--output-snapshot-sha256", sgo["tree_sha256"],
        "--project-dir", g_ok,
    )
    lg_g = tmp_path / "g_ok.json"
    lg_g.write_text(json.dumps(rep_gl), encoding="utf-8")
    rc_gok, rep_gok, _ = _run_audit(
        "compare-projects", g_base, g_ok, "--mode", "change", "--expect", exp_g, "--log-report", lg_g
    )
    assert rc_gok == 0 and rep_gok["status"] == "PASS", rep_gok

    # --- P0-03-a: JSON null log report -> MUST BLOCK (rc=2)! ---
    null_log = tmp_path / "null_log.json"
    null_log.write_text("null\n", encoding="utf-8")
    rc_nl, rep_nl, _ = _run_audit(
        "compare-projects", base, mod, "--mode", "change", "--expect", exp, "--log-report", null_log
    )
    assert rc_nl == 2 and rep_nl["status"] == "BLOCKED", rep_nl

    # --- P0-03-b: Unknown log status NOT_RUN -> MUST BLOCK (rc=2)! ---
    good_log = _mk_log("good_b", "change", base, mod)
    not_run_log = tmp_path / "not_run.json"
    nr_data = json.loads(good_log.read_text(encoding="utf-8"))
    nr_data["status"] = "NOT_RUN"
    not_run_log.write_text(json.dumps(nr_data), encoding="utf-8")
    rc_nr, rep_nr, _ = _run_audit(
        "compare-projects", base, mod, "--mode", "change", "--expect", exp, "--log-report", not_run_log
    )
    assert rc_nr == 2 and rep_nr["status"] == "BLOCKED", rep_nr

    # --- P0-03-c: Input snapshot SHA contradicts actual project in change mode -> MUST FAIL (rc=1)! ---
    bad_in_log = tmp_path / "bad_in.json"
    bi_data = json.loads(good_log.read_text(encoding="utf-8"))
    bi_data["provenance"]["input_snapshot_sha256"] = "0" * 64
    bad_in_log.write_text(json.dumps(bi_data), encoding="utf-8")
    rc_bi, rep_bi, _ = _run_audit(
        "compare-projects", base, mod, "--mode", "change", "--expect", exp, "--log-report", bad_in_log
    )
    assert rc_bi == 1 and rep_bi["status"] == "FAIL", rep_bi

    # --- P0-03-d: Repeat mode using Group A log as prior for Group B -> MUST FAIL (rc=1)! ---
    mod_rep = tmp_path / "mod_rep"
    _write_minimal_project(mod_rep, baud=57600)
    ctrl_a = tmp_path / "ctrl_a"
    _write_minimal_project(ctrl_a, baud=9600)
    log_a = _mk_log("ctrl_a", "control", base, ctrl_a)
    log_rep = _mk_log("rep_b", "repeat", mod, mod_rep)
    rc_wrong_prior, rep_wp, _ = _run_audit(
        "compare-projects", mod, mod_rep, "--mode", "repeat", "--log-report", log_rep, "--prior-log-report", log_a
    )
    assert rc_wrong_prior == 1 and rep_wp["status"] == "FAIL", rep_wp

    # --- P0-03-e: Malformed prior_log_report field types (provenance: 123) -> clean BLOCKED JSON, empty stderr, no path leak! ---
    bad_prior = tmp_path / "bad_prior.json"
    bad_prior.write_text(json.dumps({"provenance": 123}), encoding="utf-8")
    proc_bp = subprocess.run(
        [
            sys.executable, "-I", "-B", "-S", str(SCRIPT),
            "compare-projects", str(mod), str(mod_rep), "--mode", "repeat",
            "--log-report", str(log_rep), "--prior-log-report", str(bad_prior),
        ],
        capture_output=True, text=True, encoding="utf-8", check=False,
    )
    assert proc_bp.returncode == 2 and proc_bp.stderr.strip() == "", (proc_bp.returncode, proc_bp.stdout, proc_bp.stderr)
    rep_bp = json.loads(proc_bp.stdout)
    assert rep_bp["status"] == "BLOCKED", rep_bp
    _assert_no_abs_paths(proc_bp.stdout, tmp_path)

    # --- P0-03-f: String 'false' terminator, omitted snapshot bindings, and bad prior_log (timed_out/is_excerpt/rc!=0) -> BLOCKED/FAIL! ---
    str_term = tmp_path / "str_term.json"
    st_data = json.loads(good_log.read_text(encoding="utf-8"))
    st_data["terminators"] = {"has_ok": "false", "has_bye": "false", "has_end_cubeide": "false"}
    str_term.write_text(json.dumps(st_data), encoding="utf-8")
    rc_st, rep_st, _ = _run_audit(
        "compare-projects", base, mod, "--mode", "change", "--expect", exp, "--log-report", str_term
    )
    assert rc_st == 2 and rep_st["status"] == "BLOCKED", rep_st

    no_bind = tmp_path / "no_bind.json"
    nb_data = json.loads(log_a.read_text(encoding="utf-8"))
    nb_data["provenance"]["input_snapshot_sha256"] = None
    nb_data["provenance"]["output_snapshot_sha256"] = None
    no_bind.write_text(json.dumps(nb_data), encoding="utf-8")
    rc_nb, rep_nb, _ = _run_audit(
        "compare-projects", base, ctrl_a, "--mode", "control", "--log-report", no_bind
    )
    assert rc_nb == 2 and rep_nb["status"] == "BLOCKED", rep_nb

    bad_prior_to = tmp_path / "bad_prior_to.json"
    bpt_data = json.loads(good_log.read_text(encoding="utf-8"))
    bpt_data["timed_out"] = True
    bpt_data["is_excerpt"] = True
    bpt_data["process_exit_code"] = 1
    bpt_data["status"] = "PASS"
    bad_prior_to.write_text(json.dumps(bpt_data), encoding="utf-8")
    rc_bpt, rep_bpt, _ = _run_audit(
        "compare-projects", mod, mod_rep, "--mode", "repeat", "--log-report", log_rep, "--prior-log-report", bad_prior_to
    )
    assert rc_bpt == 1 and rep_bpt["status"] == "FAIL", rep_bpt

    # --- P0-04: Disk-first objects.list, non-empty ELF .o, non-empty MAP, ELF/BIN cross-check ---
    def _valid_elf32(tag_byte: int) -> bytes:
        hdr = bytearray(52)
        hdr[0:4] = b"\x7fELF"
        hdr[4] = 1  # ELFCLASS32
        hdr[5] = 1  # ELFDATA2LSB
        hdr[6] = 1  # EV_CURRENT
        hdr[18] = 40  # EM_ARM
        hdr[51] = tag_byte
        return bytes(hdr) + bytes([tag_byte]) * 16

    def _mk_build_env(name: str, *, tag: int, bin_bytes: bytes, input_sha: str, same_in: bool) -> dict[str, Path]:
        bdir = tmp_path / f"bld_{name}"
        (bdir / "Core/Src").mkdir(parents=True)
        (bdir / "Core/Src/main.o").write_bytes(_valid_elf32(tag))
        (bdir / "Core/Src/usart.o").write_bytes(_valid_elf32(tag + 1))
        (bdir / "objects.list").write_text('"./Core/Src/main.o"\n"./Core/Src/usart.o"\n', encoding="utf-8")
        elf_p = bdir / "demo.elf"
        elf_p.write_bytes(_valid_elf32(tag + 2))
        bin_p = bdir / "demo.bin"
        bin_p.write_bytes(bin_bytes)
        map_p = bdir / "demo.map"
        map_p.write_text(
            "Linker script and memory map\n"
            ".text           0x08000000      0x100\n"
            " .text.MX_USART3_UART_Init 0x08000040 0x20 Core/Src/usart.o\n"
            "                0x08000040                MX_USART3_UART_Init\n",
            encoding="utf-8",
        )
        log_p = bdir / "build.log"
        log_p.write_text(
            "arm-none-eabi-gcc -mcpu=cortex-m3 -O0 -DSTM32F103xB -c ../Core/Src/main.c -o Core/Src/main.o\n"
            "arm-none-eabi-gcc -mcpu=cortex-m3 -O0 -DSTM32F103xB -c ../Core/Src/usart.c -o Core/Src/usart.o\n"
            'arm-none-eabi-gcc -mcpu=cortex-m3 --specs=nano.specs -T"../STM32F103C8TX_FLASH.ld" '
            '@"objects.list" -Wl,-Map=demo.map -o demo.elf\n',
            encoding="utf-8",
        )
        man_p = bdir / "manifest.json"
        man_p.write_text(
            json.dumps(
                {
                    "exit_code": 0,
                    "build_dir": str(bdir),
                    "expected_mappings": {
                        "Core/Src/main.c": "Core/Src/main.o",
                        "Core/Src/usart.c": "Core/Src/usart.o",
                    },
                    "response_files": {"objects.list": ["Core/Src/main.o", "Core/Src/usart.o"]},
                    "link_inputs": ["Core/Src/main.o", "Core/Src/usart.o"],
                    "preexisting_objects": [],
                    "toolchain_fingerprint": {
                        "cubemx_version": "STM32CubeMX.6.18.0-RC3",
                        "db_version": "DB.6.0.150",
                        "fw_version": "STM32Cube FW_F1 V1.8.6",
                        "compiler_version": "gcc 13.3.1",
                        "binutils_version": "objcopy 2.42",
                        "cflags": "-DSTM32F103xB -O0 -mcpu=cortex-m3",
                        "ldflags": "--specs=nano.specs -Wl,-Map=<map> -mcpu=cortex-m3",
                        "linker_script_sha256": "a" * 64,
                        "startup_files_sha256": "b" * 64,
                        "input_snapshot_sha256": input_sha,
                        "link_order": ["Core/Src/main.o", "Core/Src/usart.o"],
                        "objcopy_flags": "-O binary",
                        "same_functional_input": same_in,
                    },
                }
            ),
            encoding="utf-8",
        )
        return {"dir": bdir, "log": log_p, "man": man_p, "elf": elf_p, "bin": bin_p, "map": map_p}

    ref_b = _mk_build_env("ref", tag=1, bin_bytes=b"\x01\x02\x03\x04", input_sha="1" * 64, same_in=False)
    new_b = _mk_build_env("new", tag=10, bin_bytes=b"\x01\x02\x99\x04", input_sha="2" * 64, same_in=False)

    # Positive control -> PASS
    rc_p04_ok, rep_p04_ok, _ = _run_audit(
        "compare-builds", ref_b["log"], new_b["log"],
        "--build-a", ref_b["man"], "--build-b", new_b["man"],
        "--bin-a", ref_b["bin"], "--bin-b", new_b["bin"],
        "--elf-a", ref_b["elf"], "--elf-b", new_b["elf"],
        "--map-a", ref_b["map"], "--map-b", new_b["map"],
        "--symbol", "MX_USART3_UART_Init",
    )
    assert rc_p04_ok == 0 and rep_p04_ok["status"] == "PASS", rep_p04_ok

    # 1. Delete objects.list on disk (even though manifest still lists response_files) -> MUST FAIL!
    b_del_rsp = _mk_build_env("del_rsp", tag=20, bin_bytes=b"\x01\x02\x99\x04", input_sha="2" * 64, same_in=False)
    (b_del_rsp["dir"] / "objects.list").unlink()
    rc_dr, rep_dr, _ = _run_audit(
        "compare-builds", ref_b["log"], b_del_rsp["log"],
        "--build-a", ref_b["man"], "--build-b", b_del_rsp["man"],
    )
    assert rc_dr == 1 and rep_dr["status"] == "FAIL", rep_dr

    # 2. Remove main.o from objects.list on disk (contradicting manifest) -> MUST FAIL!
    b_rm_main = _mk_build_env("rm_main", tag=30, bin_bytes=b"\x01\x02\x99\x04", input_sha="2" * 64, same_in=False)
    (b_rm_main["dir"] / "objects.list").write_text('"./Core/Src/usart.o"\n', encoding="utf-8")
    rc_rm, rep_rm, _ = _run_audit(
        "compare-builds", ref_b["log"], b_rm_main["log"],
        "--build-a", ref_b["man"], "--build-b", b_rm_main["man"],
    )
    assert rc_rm == 1 and rep_rm["status"] == "FAIL", rep_rm

    # 3. Truncate main.o to 0 bytes on disk -> MUST FAIL!
    b_zero_o = _mk_build_env("zero_o", tag=40, bin_bytes=b"\x01\x02\x99\x04", input_sha="2" * 64, same_in=False)
    (b_zero_o["dir"] / "Core/Src/main.o").write_bytes(b"")
    rc_zo, rep_zo, _ = _run_audit(
        "compare-builds", ref_b["log"], b_zero_o["log"],
        "--build-a", ref_b["man"], "--build-b", b_zero_o["man"],
    )
    assert rc_zo == 1 and rep_zo["status"] == "FAIL", rep_zo

    # 4. Empty or header-only stub baseline map_a -> MUST FAIL!
    for map_lbl, map_txt in (("empty", ""), ("stub_header_only", "Linker script and memory map\n")):
        bad_map = tmp_path / f"{map_lbl}.map"
        bad_map.write_text(map_txt, encoding="utf-8")
        rc_em, rep_em, _ = _run_audit(
            "compare-builds", ref_b["log"], new_b["log"],
            "--build-a", ref_b["man"], "--build-b", new_b["man"],
            "--map-a", bad_map, "--map-b", new_b["map"], "--symbol", "MX_USART3_UART_Init",
        )
        assert rc_em == 1 and rep_em["status"] == "FAIL", (map_lbl, rep_em)

    # 5. Replace new BIN with old ref BIN on functional change -> MUST FAIL!
    rc_old_bin, rep_ob, _ = _run_audit(
        "compare-builds", ref_b["log"], new_b["log"],
        "--build-a", ref_b["man"], "--build-b", new_b["man"],
        "--bin-a", ref_b["bin"], "--bin-b", ref_b["bin"],
        "--elf-a", ref_b["elf"], "--elf-b", new_b["elf"],
        "--map-a", ref_b["map"], "--map-b", new_b["map"], "--symbol", "MX_USART3_UART_Init",
    )
    assert rc_old_bin == 1 and rep_ob["status"] == "FAIL", rep_ob

    # 6. Replace new ELF with old ref ELF on functional change -> MUST FAIL!
    rc_old_elf, rep_oe, _ = _run_audit(
        "compare-builds", ref_b["log"], new_b["log"],
        "--build-a", ref_b["man"], "--build-b", new_b["man"],
        "--bin-a", ref_b["bin"], "--bin-b", new_b["bin"],
        "--elf-a", ref_b["elf"], "--elf-b", ref_b["elf"],
        "--map-a", ref_b["map"], "--map-b", new_b["map"], "--symbol", "MX_USART3_UART_Init",
    )
    assert rc_old_elf == 1 and rep_oe["status"] == "FAIL", rep_oe


def test_r1_b2_p0_01_preflight_adversarial(tmp_path: Path) -> None:
    """R1 Batch 2 复核反例：删除 objects.list 必须判构建预检 FAIL，缺 CubeMX 或 null env-json 必须判生成预检 BLOCKED."""
    proj = tmp_path / "pf_proj"
    _write_minimal_project(proj, baud=9600)
    (proj / "Core/Inc").mkdir(parents=True, exist_ok=True)
    (proj / "Debug/Core/Src/subdir.mk").write_text(
        "OBJS += \\\n./Core/Src/main.o \\\n./Core/Src/usart.o \n"
        'arm-none-eabi-gcc -I../Core/Inc -c "$<" -o "$@"\n',
        encoding="utf-8",
    )
    (proj / "Debug/APP/Src").mkdir(parents=True, exist_ok=True)
    (proj / "Debug/APP/Src/subdir.mk").write_text(
        "OBJS += \\\n./APP/Src/task_main.o \n",
        encoding="utf-8",
    )

    # Positive control with ready env-json -> PASS
    ok_env = tmp_path / "ok_env.json"
    ok_env.write_text(
        json.dumps(
            {
                "tools": {
                    "stm32cubemx": {"status": "FOUND", "state": "executable", "binary_version": "6.15.0", "bundled_db_version": "DB.6.0.150"},
                    "stm32cube_firmware": {
                        "state": "installed",
                        "databases": ["DB.6.0.150"],
                        "packages": [{"family": "F1", "version": "1.8.6", "has_drivers": True}],
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    rc0, rep0, _ = _run_audit("preflight", proj, "--env-json", ok_env)
    assert rc0 == 0 and rep0["generation_preflight"]["status"] == "PASS", rep0
    assert rep0["build_existing_source_preflight"]["status"] == "PASS", rep0

    # 1. Missing CubeMX in --env-json -> generation_preflight MUST be BLOCKED (rc=2)!
    no_mx_env = tmp_path / "no_mx_env.json"
    no_mx_env.write_text(
        json.dumps(
            {
                "tools": {
                    "stm32cubemx": {"status": "NOT_FOUND", "state": "not_found"},
                    "stm32cube_firmware": {
                        "state": "installed",
                        "databases": ["DB.6.0.150"],
                        "packages": [{"family": "F1", "version": "1.8.6", "has_drivers": True}],
                    },
                }
            }
        ),
        encoding="utf-8",
    )
    rc_nomx, rep_nomx, _ = _run_audit("preflight", proj, "--env-json", no_mx_env)
    assert rc_nomx == 2 and rep_nomx["generation_preflight"]["status"] == "BLOCKED", rep_nomx
    assert "stm32cubemx_not_found_in_env" in rep_nomx["generation_preflight"]["reasons"]

    # 2. JSON null --env-json -> generation_preflight MUST be BLOCKED (rc=2)!
    null_env = tmp_path / "null_env.json"
    null_env.write_text("null\n", encoding="utf-8")
    rc_null, rep_null, _ = _run_audit("preflight", proj, "--env-json", null_env)
    assert rc_null == 2 and rep_null["generation_preflight"]["status"] == "BLOCKED", rep_null

    # 3. Delete Debug/objects.list referenced by Debug/makefile -> build_existing_source_preflight MUST FAIL (rc=1)!
    (proj / "Debug/objects.list").unlink()
    rc_nolist, rep_nolist, _ = _run_audit("preflight", proj, "--env-json", ok_env)
    assert rc_nolist == 1 and rep_nolist["build_existing_source_preflight"]["status"] == "FAIL", rep_nolist
    assert any(i["code"] == "MISSING_OBJECTS_LIST" for i in rep_nolist["build_portability"]["issues"])

    # 4. Failed cubemx launch_probe in --env-json -> generation_preflight MUST BLOCK; missing included subdir.mk -> FAIL!
    (proj / "Debug/objects.list").write_text('"./Core/Src/main.o"\n"./Core/Src/usart.o"\n"./APP/Src/task_main.o"\n', encoding="utf-8")
    bad_probe_env = tmp_path / "bad_probe_env.json"
    bad_probe_env.write_text(
        json.dumps(
            {
                "tools": {
                    "stm32cubemx": {
                        "status": "FOUND", "state": "discoverable",
                        "binary_version": "6.15.0", "bundled_db_version": "DB.6.0.150",
                        "launch_probe": {"attempted": True, "launched": False, "kind": "timeout"},
                    },
                    "stm32cube_firmware": {
                        "state": "installed", "databases": ["DB.6.0.150"],
                        "packages": [{"family": "F1", "version": "1.8.6", "has_drivers": True}],
                    },
                },
                "capabilities": {"cubemx_generate": {"status": "blocked"}},
            }
        ),
        encoding="utf-8",
    )
    rc_bp, rep_bp, _ = _run_audit("preflight", proj, "--env-json", bad_probe_env)
    assert rc_bp == 2 and rep_bp["generation_preflight"]["status"] == "BLOCKED", rep_bp

    mf_p = proj / "Debug/makefile"
    mf_p.write_text("-include Core/MissingDir/subdir.mk\n" + mf_p.read_text(encoding="utf-8"), encoding="utf-8")
    rc_msub, rep_msub, _ = _run_audit("preflight", proj, "--env-json", ok_env)
    assert rc_msub == 1 and rep_msub["build_existing_source_preflight"]["status"] == "FAIL", rep_msub
    assert any(i["code"] == "MISSING_SUBDIR_MK" for i in rep_msub["build_portability"]["issues"])

    # 5. NUL byte inside .ioc or Debug/makefile -> MUST BLOCK preflight!
    (proj / "demo.ioc").write_bytes(b"MxCube.Version=6.15.0\nProjectManager.KeepUserCode=true\n#bad\x00\n")
    rc_nioc, rep_nioc, _ = _run_audit("preflight", proj)
    assert rc_nioc != 0 and any(d["error"] == "contains_nul_byte" for d in rep_nioc["decode_errors"]), rep_nioc


def test_r1_b3_p1_03_05_06_adversarial(tmp_path: Path) -> None:
    """R1 Batch 3 复核反例：P1-03 同尾路径不合并、P1-05 Drivers 不可读与 NUL 字节阻断、P1-06 扩展编译标志与 app_version."""
    # --- P1-03: Different module dirs sharing same tail `Src/common.c` MUST NOT merge! ---
    compile_base = (
        "arm-none-eabi-gcc -c ../Core/Src/main.c -o Core/Src/main.o\n"
        "arm-none-eabi-gcc -o demo.elf Core/Src/main.o\n"
    )
    l_a = tmp_path / "p103_a.log"
    l_b = tmp_path / "p103_b.log"
    l_a.write_text(
        compile_base + "C:/proj/ModuleA/Src/common.c:5:1: warning: unused variable 'v' [-Wunused-variable]\n",
        encoding="utf-8",
    )
    l_b.write_text(
        compile_base + "C:/proj/ModuleB/Src/common.c:5:1: warning: unused variable 'v' [-Wunused-variable]\n",
        encoding="utf-8",
    )
    rc_103, rep_103, _ = _run_audit("compare-builds", l_a, l_b)
    assert rc_103 == 1 and rep_103["status"] == "FAIL", rep_103
    assert rep_103["diagnostics"]["new_warning_count"] == 1, rep_103["diagnostics"]
    assert rep_103["diagnostics"]["new_warnings"][0]["file"] == "ModuleB/Src/common.c"

    # --- P1-05a: Compilable Drivers/ source with invalid UTF-8 MUST BLOCK preflight! ---
    p_drv = tmp_path / "p_drv"
    _write_minimal_project(p_drv, baud=9600)
    (p_drv / "Core/Inc").mkdir(parents=True, exist_ok=True)
    (p_drv / "Drivers/STM32F1xx_HAL_Driver/Src").mkdir(parents=True, exist_ok=True)
    (p_drv / "Drivers/STM32F1xx_HAL_Driver/Src/stm32f1xx_hal.c").write_bytes(b"\xff\xfevoid HAL_Init(void) {}\n")
    (p_drv / "Debug/Core/Src/subdir.mk").write_text(
        "OBJS += \\\n./Core/Src/main.o \\\n./Core/Src/usart.o \n"
        'arm-none-eabi-gcc -I../Core/Inc -c "$<" -o "$@"\n',
        encoding="utf-8",
    )
    (p_drv / "Debug/APP/Src").mkdir(parents=True, exist_ok=True)
    (p_drv / "Debug/APP/Src/subdir.mk").write_text("OBJS += \\\n./APP/Src/task_main.o \n", encoding="utf-8")
    rc_drv, rep_drv, _ = _run_audit("preflight", p_drv)
    assert rc_drv == 2 and rep_drv["status"] == "BLOCKED", rep_drv
    assert any(d["path"] == "Drivers/STM32F1xx_HAL_Driver/Src/stm32f1xx_hal.c" for d in rep_drv["decode_errors"])

    # --- P1-05b: Source file containing NUL byte (\x00) MUST NOT be treated as binary; snapshot & preflight BLOCK! ---
    p_nul = tmp_path / "p_nul"
    _write_minimal_project(p_nul, baud=9600)
    (p_nul / "Core/Inc").mkdir(parents=True, exist_ok=True)
    (p_nul / "Debug/Core/Src/subdir.mk").write_text(
        "OBJS += \\\n./Core/Src/main.o \\\n./Core/Src/usart.o \n"
        'arm-none-eabi-gcc -I../Core/Inc -c "$<" -o "$@"\n',
        encoding="utf-8",
    )
    (p_nul / "Debug/APP/Src").mkdir(parents=True, exist_ok=True)
    (p_nul / "Debug/APP/Src/subdir.mk").write_text("OBJS += \\\n./APP/Src/task_main.o \n", encoding="utf-8")
    (p_nul / "Core/Src/usart.c").write_bytes(b"void MX_USART3_UART_Init(void) {\x00}\n")

    _, snap_nul, _ = _run_audit("snapshot", p_nul)
    usart_rec = next(f for f in snap_nul["files"] if f["path"] == "Core/Src/usart.c")
    assert usart_rec["kind"] == "text_undecodable" and usart_rec["decode_error"] == "contains_nul_byte", usart_rec
    rc_nul_pf, rep_nul_pf, _ = _run_audit("preflight", p_nul)
    assert rc_nul_pf == 2 and rep_nul_pf["status"] == "BLOCKED", rep_nul_pf

    # --- P1-06: Extra compiler flags (-g3 vs -g0, -UDEBUG, -Wall vs -Werror, asm .s flags) MUST flip hash_comparable=False! ---
    l_fp_a = tmp_path / "fp_a.log"
    l_fp_g = tmp_path / "fp_g.log"
    l_fp_u = tmp_path / "fp_u.log"
    l_fp_asm = tmp_path / "fp_asm.log"
    base_cmd = (
        "arm-none-eabi-gcc -mcpu=cortex-m3 -g3 -O0 -DDEBUG -Wall -c ../Core/Src/main.c -o Core/Src/main.o\n"
        "arm-none-eabi-gcc -mcpu=cortex-m3 -g3 -x assembler-with-cpp -c ../Core/Startup/startup.s -o Core/Startup/startup.o\n"
        'arm-none-eabi-gcc -mcpu=cortex-m3 --specs=nano.specs -T"../STM32F103C8TX_FLASH.ld" Core/Src/main.o Core/Startup/startup.o -Wl,-Map=demo.map -o demo.elf\n'
    )
    l_fp_a.write_text(base_cmd, encoding="utf-8")
    l_fp_g.write_text(base_cmd.replace("-g3", "-g0"), encoding="utf-8")
    l_fp_u.write_text(base_cmd.replace("-DDEBUG", "-DDEBUG -UUSE_HAL_DRIVER"), encoding="utf-8")
    l_fp_asm.write_text(
        base_cmd.replace("-mcpu=cortex-m3 -g3 -x assembler-with-cpp", "-mcpu=cortex-m3 -g0 -x assembler-with-cpp"),
        encoding="utf-8",
    )
    bin_1 = tmp_path / "b1.bin"
    bin_2 = tmp_path / "b2.bin"
    bin_1.write_bytes(b"\x01\x02")
    bin_2.write_bytes(b"\x01\x03")
    map_p = tmp_path / "fp.map"
    map_p.write_text("Linker script and memory map\n.text 0x08000000 0x10\n 0x08000000 main\n", encoding="utf-8")
    man = tmp_path / "fp_man.json"
    man.write_text(
        json.dumps(
            {
                "exit_code": 0,
                "expected_mappings": {
                    "Core/Src/main.c": "Core/Src/main.o",
                    "Core/Startup/startup.s": "Core/Startup/startup.o",
                },
                "link_inputs": ["Core/Src/main.o", "Core/Startup/startup.o"],
                "preexisting_objects": [],
                "toolchain_fingerprint": {
                    "cubemx_version": "STM32CubeMX.6.18.0-RC3",
                    "db_version": "DB.6.0.150",
                    "fw_version": "STM32Cube FW_F1 V1.8.6",
                    "compiler_version": "gcc 13.3.1",
                    "binutils_version": "objcopy 2.42",
                    "cflags": "-DDEBUG -O0 -Wall -g3 -mcpu=cortex-m3",
                    "ldflags": "--specs=nano.specs -Wl,-Map=<map> -mcpu=cortex-m3",
                    "linker_script_sha256": "a" * 64,
                    "startup_files_sha256": "b" * 64,
                    "input_snapshot_sha256": "c" * 64,
                    "link_order": ["Core/Src/main.o", "Core/Startup/startup.o"],
                    "objcopy_flags": "-O binary",
                    "same_functional_input": True,
                },
            }
        ),
        encoding="utf-8",
    )
    for label, mod_log in (("debug_flag", l_fp_g), ("undef_flag", l_fp_u), ("asm_flag", l_fp_asm)):
        rc_f, rep_f, _ = _run_audit(
            "compare-builds", l_fp_a, mod_log, "--build-a", man, "--build-b", man,
            "--bin-a", bin_1, "--bin-b", bin_2, "--map-a", map_p, "--map-b", map_p, "--symbol", "main",
        )
        assert rc_f == 0 and rep_f["bin_comparison"]["hash_comparable"] is False, (label, rep_f)
        assert "measured_cflags_mismatch" in rep_f["bin_comparison"]["hash_incomparable_reasons"], (label, rep_f)
