"""Vendor-tool-free offline integration tests for CubeMX validation (P3-T5: C06-C09, C11, C12)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import runpy
import shlex
import struct
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from schfirm.resource_check import evaluate_pre_generation_gate

REPO_ROOT = Path(__file__).resolve().parents[2]
SCRIPTS_DIR = REPO_ROOT / "skills" / "schfirm" / "scripts"
CHECK_ENV = SCRIPTS_DIR / "check_env.py"
CHECK_IOC = SCRIPTS_DIR / "check_ioc.py"
AUDIT_PROJ = SCRIPTS_DIR / "audit_project.py"

_BASE_F103_IOC = """\
#MicroXplorer Configuration settings - do not modify
Dma.Request0=USART3_RX
Dma.Request1=USART3_TX
Dma.RequestsNb=2
Dma.USART3_RX.0.Instance=DMA1_Channel3
Dma.USART3_TX.1.Instance=DMA1_Channel2
File.Version=6
I2C1.I2C_Mode=I2C_Fast
I2C1.IPParameters=I2C_Mode
Mcu.CPN=STM32F103C8T6
Mcu.Family=STM32F1
Mcu.IP0=DMA
Mcu.IP1=I2C1
Mcu.IP2=NVIC
Mcu.IP3=RCC
Mcu.IP4=SYS
Mcu.IP5=USART3
Mcu.IPNb=6
Mcu.Name=STM32F103C(8-B)Tx
Mcu.Package=LQFP48
Mcu.Pin0=PA13
Mcu.Pin1=PA14
Mcu.Pin2=PB8
Mcu.Pin3=PB9
Mcu.Pin4=PB10
Mcu.Pin5=PB11
Mcu.Pin6=PC13-TAMPER-RTC
Mcu.PinsNb=7
Mcu.UserName=STM32F103C8Tx
MxCube.Version=6.15.0
MxDb.Version=DB.6.0.150
PA13.Signal=SYS_JTMS-SWDIO
PA14.Signal=SYS_JTCK-SWCLK
PB8.Signal=I2C1_SCL
PB9.Signal=I2C1_SDA
PB10.Signal=USART3_TX
PB11.Signal=USART3_RX
PC13-TAMPER-RTC.Signal=GPIO_Output
ProjectManager.AskForMigrate=true
ProjectManager.FirmwarePackage=STM32Cube FW_F1 V1.8.6
ProjectManager.KeepUserCode=true
ProjectManager.TargetToolchain=STM32CubeIDE
USART3.BaudRate=9600
USART3.IPParameters=BaudRate
"""


def _run_py(
    script: Path, *args: str | Path, env: dict[str, str] | None = None, cwd: Path | None = None
) -> tuple[int, dict[str, Any], str]:
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(script), *(str(a) for a in args)],
        cwd=str(cwd) if cwd else None,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.stdout.strip(), f"empty stdout rc={proc.returncode} stderr={proc.stderr!r}"
    return proc.returncode, json.loads(proc.stdout), proc.stdout


def _run_schfirm(*args: str | Path) -> tuple[int, dict[str, Any], str]:
    proc = subprocess.run(
        [sys.executable, "-m", "schfirm.cli", *(str(a) for a in args)],
        cwd=str(REPO_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.stdout.strip(), f"empty stdout rc={proc.returncode} stderr={proc.stderr!r}"
    return proc.returncode, json.loads(proc.stdout), proc.stdout


def _isolated_env(path_val: str = "", **extra: str) -> dict[str, str]:
    env: dict[str, str] = {}
    if os.name == "nt" and "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    env["PATH"] = path_val
    env.update(extra)
    return env


def _make_stub_exe(directory: Path, name: str, stdout_line: str, exit_code: int = 0) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        fname = name if name.lower().endswith((".cmd", ".bat", ".exe", ".com")) else f"{name}.cmd"
        p = directory / fname
        p.write_text(f"@echo off\r\necho {stdout_line}\r\nexit /b {exit_code}\r\n", encoding="utf-8")
    else:
        p = directory / name
        p.write_text(
            f"#!/bin/sh\nprintf '%s\\n' {shlex.quote(stdout_line)}\nexit {exit_code}\n",
            encoding="utf-8",
        )
        p.chmod(0o755)
    return p


def _assert_no_abs_paths(raw: str, *forbidden: Path) -> None:
    for p in forbidden:
        for cand in (str(p), str(p.resolve()), p.as_posix(), p.resolve().as_posix()):
            assert cand not in raw
    assert not re.search(r"[A-Za-z]:[\\/]", raw)
    assert not re.search(r"\\\\[A-Za-z0-9_.-]+\\", raw)


def test_c06_single_defect_conflicts_and_blocked_halt_generation(tmp_path: Path) -> None:
    """C06：每类冲突单独构造单缺陷样本并与正对照比较，验证在调用生成器前即阻断."""
    base = tmp_path / "base.ioc"
    base.write_text(_BASE_F103_IOC, encoding="utf-8")

    calls: list[str] = []

    # Positive control: valid baud rate edit -> zero conflicts, allowed to proceed
    good_baud = tmp_path / "good_baud.ioc"
    good_baud.write_text(
        _BASE_F103_IOC.replace("USART3.BaudRate=9600", "USART3.BaudRate=57600"), encoding="utf-8"
    )
    rc_s, rep_s, _ = _run_py(CHECK_IOC, base, "--diff", good_baud)
    assert rc_s == 0 and rep_s["diff"]["change_count"] == 1
    def _gate_allows_generation(cand: Path, use_base: bool = True) -> tuple[bool, set[str], str]:
        c_args = [base, "--diff", cand] if use_base else [cand]
        c_rc, c_rep, _ = _run_py(CHECK_IOC, *c_args)
        r_args = ["check-resources", "--from-ioc", cand]
        if use_base:
            r_args.extend(["--baseline-ioc", base])
        r_rc, r_rep, _ = _run_schfirm(*r_args)
        codes = {i["code"] for i in c_rep.get("issues", [])} | {
            f["code"]
            for f in r_rep["data"].get("findings", [])
            if f.get("severity") != "advisory"
        }
        gate = evaluate_pre_generation_gate(
            c_rc, c_rep, r_rc, r_rep, require_baseline=use_base,
            candidate_path=cand, baseline_path=base if use_base else None,
        )
        if gate["allowed"]:
            calls.append(cand.name)
        return gate["allowed"], codes, r_rep["status"]

    allowed, good_codes, _ = _gate_allows_generation(good_baud)
    assert allowed and good_codes <= {"missing_boot0_config"}

    # 1. Single defect: PA13 SWD reassigned -> protected_pin_reassigned
    c_pa13 = tmp_path / "c_pa13.ioc"
    c_pa13.write_text(
        _BASE_F103_IOC.replace("PA13.Signal=SYS_JTMS-SWDIO", "PA13.Signal=GPIO_Output"),
        encoding="utf-8",
    )
    ok, codes, st = _gate_allows_generation(c_pa13)
    assert not ok and st == "FAIL" and "protected_pin_reassigned" in codes

    # 2. Single defect: PB8 replaced from I2C1_SCL -> required_signal_removed
    c_pb8 = tmp_path / "c_pb8.ioc"
    c_pb8.write_text(
        _BASE_F103_IOC.replace("PB8.Signal=I2C1_SCL", "PB8.Signal=GPIO_Output"),
        encoding="utf-8",
    )
    ok, codes, st = _gate_allows_generation(c_pb8)
    assert not ok and st == "FAIL" and "required_signal_removed" in codes

    # Positive control: legal full-group migration PB8/PB9 -> PB6/PB7 freeing PB8 -> allowed!
    c_legal_mig = tmp_path / "c_legal_mig.ioc"
    c_legal_mig.write_text(
        _BASE_F103_IOC.replace("Mcu.Pin2=PB8\nMcu.Pin3=PB9\n", "Mcu.Pin2=PB6\nMcu.Pin3=PB7\n")
        .replace("Mcu.PinsNb=7", "Mcu.PinsNb=8\nMcu.Pin7=PB8")
        .replace(
            "PB8.Signal=I2C1_SCL\nPB9.Signal=I2C1_SDA",
            "PB6.Signal=I2C1_SCL\nPB7.Signal=I2C1_SDA\nPB8.Signal=GPIO_Output",
        ),
        encoding="utf-8",
    )
    ok_mig, codes_mig, _ = _gate_allows_generation(c_legal_mig)
    assert ok_mig and codes_mig <= {"missing_boot0_config"}

    # 3. Single defect: I2C1 mixed remap PB6 + PB9 -> illegal_peripheral_remap_group
    c_remap = tmp_path / "c_remap.ioc"
    c_remap.write_text(
        _BASE_F103_IOC.replace("Mcu.Pin2=PB8", "Mcu.Pin2=PB6").replace(
            "PB8.Signal=I2C1_SCL", "PB6.Signal=I2C1_SCL"
        ),
        encoding="utf-8",
    )
    ok, codes, st = _gate_allows_generation(c_remap)
    assert not ok and st == "FAIL" and "illegal_peripheral_remap_group" in codes

    # 4. Single defect: DMA single-request channel mismatch (USART3_RX -> idle DMA1_Channel5)
    c_dma_mis = tmp_path / "c_dma_mis.ioc"
    c_dma_mis.write_text(
        _BASE_F103_IOC.replace(
            "Dma.USART3_RX.0.Instance=DMA1_Channel3", "Dma.USART3_RX.0.Instance=DMA1_Channel5"
        ),
        encoding="utf-8",
    )
    ok, codes, st = _gate_allows_generation(c_dma_mis)
    assert not ok and st == "FAIL" and "dma_instance_mismatch" in codes

    # 5. Single defect: DMA channel contention (USART3_RX & USART3_TX both on DMA1_Channel2)
    c_dma_dup = tmp_path / "c_dma_dup.ioc"
    c_dma_dup.write_text(
        _BASE_F103_IOC.replace(
            "Dma.USART3_RX.0.Instance=DMA1_Channel3", "Dma.USART3_RX.0.Instance=DMA1_Channel2"
        ),
        encoding="utf-8",
    )
    ok, codes, st = _gate_allows_generation(c_dma_dup)
    assert not ok and st == "FAIL" and "DMA_INSTANCE_CONFLICT" in codes and "dma_channel_conflict" in codes

    # 6. Single defect: same-line EXTI conflict across ports (PA5 + PB5 -> EXTI5)
    c_exti = tmp_path / "c_exti.ioc"
    c_exti.write_text(
        _BASE_F103_IOC.replace("Mcu.PinsNb=7", "Mcu.PinsNb=9\nMcu.Pin7=PA5\nMcu.Pin8=PB5")
        + "PA5.Signal=GPIO_EXTI5\nPB5.Signal=GPIO_EXTI5\n",
        encoding="utf-8",
    )
    ok, codes, st = _gate_allows_generation(c_exti)
    assert not ok and st == "FAIL" and "EXTI_LINE_CONFLICT" in codes and "exti_line_conflict" in codes
    c_independent_exti = tmp_path / "c_independent_exti.ioc"
    c_independent_exti.write_text(
        c_exti.read_text(encoding="utf-8").replace("Mcu.Pin8=PB5", "Mcu.Pin8=PB0")
        .replace("PB5.Signal=GPIO_EXTI5", "PB0.Signal=GPIO_EXTI0"),
        encoding="utf-8",
    )
    ok, codes, _ = _gate_allows_generation(c_independent_exti)
    assert ok and codes <= {"missing_boot0_config"}

    # 7. Unverified MCU (STM32H743VIT6) -> BLOCKED also halts generation!
    c_unk = tmp_path / "c_unk.ioc"
    c_unk.write_text(
        "Mcu.CPN=STM32H743VIT6\nMcu.Family=STM32H7\nMcu.Package=LQFP100\n"
        "Mcu.IP0=SYS\nMcu.IPNb=1\nMcu.Pin0=PA13\nMcu.PinsNb=1\nPA13.Signal=SYS_JTMS-SWDIO\n",
        encoding="utf-8",
    )
    ok, _, st = _gate_allows_generation(c_unk, use_base=False)
    assert not ok and st == "BLOCKED"
    assert calls == [good_baud.name, c_legal_mig.name, c_independent_exti.name]


def test_c07_and_c08_degradation_and_mixed_environments(tmp_path: Path) -> None:
    """C07/C08：T1 无外部工具、有编译链无 CubeMX、假 CubeMX、缺 DB/FW、T2 及无 Python 文档依据."""
    # C07a: Pure Python T1 -> no CubeMX, no compiler; static diff + check + preflight still work
    rc_t1, rep_t1, raw_t1 = _run_py(
        CHECK_ENV, "--path-only", env=_isolated_env(""), cwd=tmp_path
    )
    assert rc_t1 == 0 and rep_t1["capability_tier"] == "T1"
    assert rep_t1["tools"]["stm32cubemx"]["state"] == "not_found"
    assert rep_t1["capabilities"]["static_check"]["status"] == "ready"
    assert rep_t1["capabilities"]["cubemx_generate"]["status"] == "missing"
    assert rep_t1["capabilities"]["build_existing_source"]["status"] == "missing"
    _assert_no_abs_paths(raw_t1, tmp_path)

    # Exercise the actual static operations in the same no-tool environment.
    proj = tmp_path / "portable"
    proj.mkdir()
    original = tmp_path / "ref.ioc"
    original.write_text(_BASE_F103_IOC, encoding="utf-8")
    edited = proj / "portable.ioc"
    edited.write_text(
        _BASE_F103_IOC.replace("USART3.BaudRate=9600", "USART3.BaudRate=57600"),
        encoding="utf-8",
    )
    before = {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in (original, edited)}
    no_tools = _isolated_env("")
    r, diff, _ = _run_py(CHECK_IOC, original, "--diff", edited, env=no_tools, cwd=tmp_path)
    assert r == 0 and diff["diff"]["change_count"] == 1
    r, check, _ = _run_py(CHECK_IOC, edited, env=no_tools, cwd=tmp_path)
    assert r == 0 and check["status"] == "no_structural_issues"
    env_t1 = tmp_path / "t1.json"
    env_t1.write_text(raw_t1, encoding="utf-8")
    _, pf, _ = _run_py(AUDIT_PROJ, "preflight", proj, "--env-json", env_t1, env=no_tools, cwd=tmp_path)
    assert pf["generation_preflight"]["status"] == "BLOCKED"
    assert "stm32cubemx_not_found_in_env" in pf["generation_preflight"]["reasons"]
    assert rep_t1["capabilities"]["artifact_inspect"]["status"] == "missing"
    assert rep_t1["capabilities"]["hardware_ops"]["status"] == "missing"
    assert rep_t1["hardware_enumerated"] is False
    assert before == {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in before}

    # C07b: Mixed (compiler + make executable, NO CubeMX) -> build_existing_source=ready!
    bld_bin = tmp_path / "bld_bin"
    _make_stub_exe(bld_bin, "arm-none-eabi-gcc", "arm-none-eabi-gcc (GNU) 13.3.1")
    _make_stub_exe(bld_bin, "mingw32-make", "GNU Make 4.4.1")
    rc_mix, rep_mix, _ = _run_py(
        CHECK_ENV, "--path-only", "--verify-launch", env=_isolated_env(str(bld_bin)), cwd=tmp_path
    )
    assert rc_mix == 0 and rep_mix["capability_tier"] == "mixed"
    assert rep_mix["capabilities"]["cubemx_generate"]["status"] == "missing"
    assert rep_mix["capabilities"]["build_existing_source"]["status"] == "ready"
    assert rep_mix["tools"]["arm-none-eabi-gcc"]["end_to_end_verified"] is False

    # C08a: Fake CubeMX candidate (unlaunched) -> NOT T2
    mx_dir = tmp_path / "mx_stub"
    mx_exe = _make_stub_exe(mx_dir, "STM32CubeMX", "STM32CubeMX 6.18.0")
    _, rep_cand, _ = _run_py(
        CHECK_ENV, "--path-only", "--cubemx", str(mx_exe), env=_isolated_env(""), cwd=tmp_path
    )
    assert rep_cand["capability_tier"] == "mixed"
    assert rep_cand["capabilities"]["cubemx_generate"]["status"] == "candidate"

    # C08b: CubeMX discovered but required DB/FW missing -> blocked
    _, rep_blk, _ = _run_py(
        CHECK_ENV,
        "--path-only",
        "--cubemx",
        str(mx_exe),
        "--target-db",
        "DB.6.0.150",
        "--target-fw",
        "STM32Cube FW_F1 V1.8.6",
        env=_isolated_env(""),
        cwd=tmp_path,
    )
    assert rep_blk["capabilities"]["cubemx_generate"]["status"] == "blocked"
    assert rep_blk["capability_tier"] == "mixed"

    # C08c: Verified CubeMX + matching DB/FW with NO build toolchain -> T2!
    (mx_dir / "db").mkdir(parents=True, exist_ok=True)
    (mx_dir / "db" / "package.xml").write_text(
        '<Package><PackDescription Release="DB.6.0.150"/></Package>\n', encoding="utf-8"
    )
    fw_dir = tmp_path / "fw_repo" / "STM32Cube_FW_F1_V1.8.6"
    (fw_dir / "Drivers" / "STM32F1xx_HAL_Driver" / "Inc").mkdir(parents=True)
    (fw_dir / "Drivers" / "STM32F1xx_HAL_Driver" / "Inc" / "stm32f1xx_hal.h").write_text("/* HAL */\n", encoding="utf-8")
    _, rep_t2, raw_t2 = _run_py(
        CHECK_ENV,
        "--path-only",
        "--verify-launch",
        "--probe-gui",
        "--cubemx",
        str(mx_exe),
        "--fw-dir",
        str(fw_dir.parent),
        "--target-db",
        "DB.6.0.150",
        "--target-fw",
        "STM32Cube FW_F1 V1.8.6",
        env=_isolated_env(""),
        cwd=tmp_path,
    )
    assert rep_t2["capability_tier"] == "T2"
    assert rep_t2["capabilities"]["cubemx_generate"]["status"] == "ready"
    assert rep_t2["capabilities"]["build_existing_source"]["status"] == "missing"
    assert rep_t2["tools"]["stm32cubemx"]["end_to_end_verified"] is False
    assert rep_t2["capabilities"]["artifact_inspect"]["status"] == "missing"
    assert rep_t2["capabilities"]["hardware_ops"]["status"] == "missing"
    assert rep_t2["hardware_enumerated"] is False
    _assert_no_abs_paths(raw_t2, tmp_path)

    # A failed launch must stay blocked even when the package and DB are present.
    bad_mx = _make_stub_exe(mx_dir, "STM32CubeMX-failed", "could not launch", exit_code=1)
    _, dead, _ = _run_py(
        CHECK_ENV, "--path-only", "--verify-launch", "--probe-gui", "--cubemx", bad_mx,
        "--fw-dir", fw_dir, "--target-db", "DB.6.0.150", "--target-fw", "STM32Cube FW_F1 V1.8.6",
        env=no_tools, cwd=tmp_path,
    )
    failed_launch = dead["capabilities"]["cubemx_generate"]
    assert dead["capability_tier"] == "mixed" and failed_launch["status"] == "blocked"
    assert any(r.startswith("cubemx_probe_failed:") for r in failed_launch["reasons"])

    # C08d: Static manual no-Python instructions exist in Skill docs (not pretending a host run)
    tools_doc = (REPO_ROOT / "skills/schfirm/references/tools.md").read_text(encoding="utf-8")
    ioc_doc = (REPO_ROOT / "skills/schfirm/references/ioc-editing.md").read_text(encoding="utf-8")
    assert "没有 Python" in tools_doc and "无 Python" in ioc_doc
    assert "静态结构 / 代码生成 / 干净编译 / 产物核验 / 实板验证" in tools_doc


def test_c09_legacy_ioc_preflight_and_conditional_pass_propagation(tmp_path: Path) -> None:
    """C09：旧版 IOC 兼容预检（版本漂移/弹窗/缺 DB/缺 FW）及三模式与 CONDITIONAL_PASS 传递."""
    proj = tmp_path / "legacy_proj"
    (proj / "Core" / "Src").mkdir(parents=True)
    (proj / "Drivers").mkdir(parents=True)
    (proj / "demo.ioc").write_text(_BASE_F103_IOC, encoding="utf-8")
    (proj / "Core" / "Src" / "usart.c").write_text(
        "/* USER CODE BEGIN 0 */\n/* USER CODE END 0 */\n  huart3.Init.BaudRate = 9600;\n",
        encoding="utf-8",
    )

    env_json = tmp_path / "env.json"
    env_json.write_text(
        json.dumps(
            {
                "tools": {
                    "stm32cubemx": {
                        "state": "discoverable",
                        "registered_version": "6.15.0",
                        "binary_version": "6.18.0-RC3",
                        "bundled_db_version": "DB.6.0.180",
                        "version_mismatch": True,
                    },
                    "stm32cube_firmware": {"packages": [], "databases": ["DB.6.0.180"]},
                }
            }
        ),
        encoding="utf-8",
    )
    rc_pf, rep_pf, raw_pf = _run_py(AUDIT_PROJ, "preflight", proj, "--env-json", env_json)
    assert rc_pf == 2 and rep_pf["generation_preflight"]["status"] == "BLOCKED"
    comp = rep_pf["compatibility"]
    assert rep_pf["ioc_metadata"]["ask_for_migrate"] is True
    assert comp["version_drift_detected"] is True
    assert comp["migration_dialog_risk"] is True
    assert comp["missing_matching_db"] is True
    assert comp["missing_matching_firmware"] is True
    assert comp["upgrade_or_download_required"] is True
    assert any("Drivers/" in note for note in comp["notes"])
    _assert_no_abs_paths(raw_pf, tmp_path)

    # rc=0 with unexplained [ERROR] -> CONDITIONAL_PASS propagated into compare-projects
    pre = tmp_path / "legacy_pre"
    (pre / "Core" / "Src").mkdir(parents=True)
    (pre / "Drivers").mkdir(parents=True)
    (pre / "demo.ioc").write_text(
        _BASE_F103_IOC.replace("USART3.BaudRate=9600", "USART3.BaudRate=57600"), encoding="utf-8"
    )
    (pre / "Core" / "Src" / "usart.c").write_text(
        "/* USER CODE BEGIN 0 */\n/* USER CODE END 0 */\n  huart3.Init.BaudRate = 9600;\n",
        encoding="utf-8",
    )
    after = tmp_path / "legacy_after"
    (after / "Core" / "Src").mkdir(parents=True)
    (after / "Drivers").mkdir(parents=True)
    (after / "demo.ioc").write_text(
        _BASE_F103_IOC.replace("USART3.BaudRate=9600", "USART3.BaudRate=57600"), encoding="utf-8"
    )
    (after / "Core" / "Src" / "usart.c").write_text(
        "/* USER CODE BEGIN 0 */\n/* USER CODE END 0 */\n  huart3.Init.BaudRate = 57600;\n",
        encoding="utf-8",
    )
    _, sn_before, _ = _run_py(AUDIT_PROJ, "snapshot", pre)
    _, sn_after, _ = _run_py(AUDIT_PROJ, "snapshot", after)
    ioc_sha = hashlib.sha256((pre / "demo.ioc").read_bytes()).hexdigest()
    warn_log = tmp_path / "mx_err.log"
    warn_log.write_text(
        "AppUserModelID : STM32CubeMX.6.18.0-RC3\n"
        "Change Database Version : DB.6.0.150\n"
        "[ERROR] CodeEngine:255 - [Ljava.lang.StackTraceElement;@1234\n"
        f"Generated code: {(after / 'Core' / 'Src' / 'usart.c').resolve()}\n"
        "OK\nBye bye\n",
        encoding="utf-8",
    )
    rc_lg, rep_lg, _ = _run_py(
        AUDIT_PROJ,
        "parse-cubemx-log",
        warn_log,
        "--exit-code",
        "0",
        "--mode",
        "change",
        "--run-id",
        "c09-warn",
        "--input-ioc-sha256",
        ioc_sha,
        "--input-snapshot-sha256",
        sn_before["tree_sha256"],
        "--output-snapshot-sha256",
        sn_after["tree_sha256"],
        "--project-dir",
        after,
    )
    assert rc_lg == 0 and rep_lg["status"] == "CONDITIONAL_PASS"
    log_json = tmp_path / "log_report.json"
    log_json.write_text(json.dumps(rep_lg), encoding="utf-8")
    exp = tmp_path / "exp.json"
    exp.write_text(
        json.dumps(
            {
                "target_files": ["demo.ioc", "Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_ioc_keys": ["USART3.BaudRate"],
                "expected_ioc_values": {"USART3.BaudRate": "57600"},
            }
        ),
        encoding="utf-8",
    )
    rc_cp, rep_cp, _ = _run_py(
        AUDIT_PROJ,
        "compare-projects",
        proj,
        after,
        "--mode",
        "change",
        "--expect",
        exp,
        "--log-report",
        log_json,
        "--pre-gen-dir",
        pre,
    )
    assert rc_cp == 0 and rep_cp["status"] == "CONDITIONAL_PASS"

    # The same success footer must not turn an explicit fatal error into a pass.
    fatal = tmp_path / "mx_fatal.log"
    fatal.write_text(
        warn_log.read_text(encoding="utf-8").replace("OK\nBye bye", "Failed to generate\nOK\nBye bye"),
        encoding="utf-8",
    )
    fatal_rc, fatal_report, _ = _run_py(
        AUDIT_PROJ, "parse-cubemx-log", fatal, "--exit-code", "0", "--project-dir", after,
    )
    assert fatal_rc == 1 and fatal_report["status"] == "FAIL"
    assert "fatal_errors_in_log" in fatal_report["failure_reasons"]

    timeout = tmp_path / "mx_dialog_timeout.log"
    timeout.write_text("Migrate dialog awaiting user input\n", encoding="utf-8")
    timeout_rc, timeout_report, _ = _run_py(
        AUDIT_PROJ, "parse-cubemx-log", timeout, "--timed-out", "--project-dir", after,
    )
    assert timeout_rc == 2 and timeout_report["status"] == "BLOCKED"
    assert timeout_report["diagnostics"]["dialog_or_timeout_signals"]


def test_c11_chinese_and_space_paths_offline_chain(tmp_path: Path) -> None:
    """C11：中文及空格目录下的 check_ioc、snapshot、preflight 与 compare-projects 全链路."""
    base_dir = tmp_path / "中文 验证 目录" / "原始 副本 01"
    mod_dir = tmp_path / "中文 验证 目录" / "修改 副本 02"
    for d, baud in ((base_dir, 9600), (mod_dir, 57600)):
        (d / "Core" / "Src").mkdir(parents=True)
        (d / "Lib" / "Src").mkdir(parents=True)
        (d / "工程 配置.ioc").write_bytes(
            b"\xef\xbb\xbf"
            + _BASE_F103_IOC.replace("USART3.BaudRate=9600", f"USART3.BaudRate={baud}")
            .replace("\n", "\r\n")
            .encode("utf-8")
        )
        (d / "Core" / "Src" / "usart.c").write_bytes(
            f"/* USER CODE BEGIN 0 */\r\n/* USER CODE END 0 */\r\nhuart3.Init.BaudRate = {baud};\r\n".encode()
        )
        (d / "Lib" / "Src" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01")

    rc_ioc, rep_ioc, raw_ioc = _run_py(
        CHECK_IOC, base_dir / "工程 配置.ioc", "--diff", mod_dir / "工程 配置.ioc"
    )
    assert rc_ioc == 0 and rep_ioc["diff"]["change_count"] == 1
    _assert_no_abs_paths(raw_ioc, tmp_path)

    rc_sn, rep_sn, raw_sn = _run_py(AUDIT_PROJ, "snapshot", mod_dir)
    assert rc_sn == 0 and rep_sn["path_flags"] == {"has_non_ascii": True, "has_spaces": True}
    png_rec = next(f for f in rep_sn["files"] if f["path"] == "Lib/Src/icon.png")
    assert png_rec["sha256"] == hashlib.sha256(b"\x89PNG\r\n\x1a\n\x00\x01").hexdigest()
    ioc = mod_dir / "工程 配置.ioc"
    ioc_bytes = ioc.read_bytes()
    assert ioc_bytes.startswith(b"\xef\xbb\xbf") and b"\r\n" in ioc_bytes
    rec = next(f for f in rep_sn["files"] if f["path"] == ioc.name)
    assert rec["sha256"] == hashlib.sha256(ioc_bytes).hexdigest()
    _assert_no_abs_paths(raw_sn, tmp_path)

    rc_pf, rep_pf, raw_pf = _run_py(AUDIT_PROJ, "preflight", mod_dir)
    assert rc_pf == 0 and rep_pf["path_flags"] == {"has_non_ascii": True, "has_spaces": True}
    _assert_no_abs_paths(raw_pf, tmp_path)

    pre_dir = tmp_path / "中文 路径 测试 00" / "工程 改前 副本"
    (pre_dir / "Core" / "Src").mkdir(parents=True)
    (pre_dir / "Lib" / "Src").mkdir(parents=True)
    (pre_dir / "工程 配置.ioc").write_bytes(
        _BASE_F103_IOC.replace("USART3.BaudRate=9600", "USART3.BaudRate=57600")
        .replace("\n", "\r\n")
        .encode("utf-8")
    )
    (pre_dir / "Core" / "Src" / "usart.c").write_bytes(
        b"/* USER CODE BEGIN 0 */\r\n/* USER CODE END 0 */\r\nhuart3.Init.BaudRate = 9600;\r\n"
    )
    (pre_dir / "Lib" / "Src" / "icon.png").write_bytes(b"\x89PNG\r\n\x1a\n\x00\x01")

    exp = tmp_path / "c11_exp.json"
    exp.write_text(
        json.dumps(
            {
                "target_files": ["工程 配置.ioc", "Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_ioc_keys": ["USART3.BaudRate"],
                "expected_ioc_values": {"USART3.BaudRate": "57600"},
            }
        ),
        encoding="utf-8",
    )
    c11_log = tmp_path / "c11_gen.log"
    c11_log.write_text(
        "AppUserModelID : STM32CubeMX.6.15.0\n"
        "Change Database Version : DB.6.0.150\n"
        f"Generated code: {mod_dir / 'Core' / 'Src' / 'usart.c'}\n"
        "OK\nBye bye\n",
        encoding="utf-8",
    )
    _, sn_pre, _ = _run_py(AUDIT_PROJ, "snapshot", pre_dir)
    rc_lg, rep_lg, _ = _run_py(
        AUDIT_PROJ, "parse-cubemx-log", c11_log, "--exit-code", "0",
        "--mode", "change", "--run-id", "c11-run-1",
        "--input-ioc-sha256", hashlib.sha256((pre_dir / "工程 配置.ioc").read_bytes()).hexdigest(),
        "--input-snapshot-sha256", sn_pre["tree_sha256"],
        "--output-snapshot-sha256", rep_sn["tree_sha256"],
        "--project-dir", mod_dir,
    )
    assert rc_lg == 0 and rep_lg["status"] == "PASS"
    c11_log_json = tmp_path / "c11_log_rep.json"
    c11_log_json.write_text(json.dumps(rep_lg), encoding="utf-8")

    rc_cp, rep_cp, raw_cp = _run_py(
        AUDIT_PROJ, "compare-projects", base_dir, mod_dir,
        "--mode", "change", "--expect", exp, "--log-report", c11_log_json, "--pre-gen-dir", pre_dir,
    )
    assert rc_cp == 0 and rep_cp["status"] == "PASS", rep_cp
    _assert_no_abs_paths(raw_cp, tmp_path)



def test_c11_elf_reports_use_utf8_on_non_utf8_hosts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Exercise the binutils text boundary without requiring real Arm tools."""
    path = tmp_path / "中 路径" / "示例.elf"
    path.parent.mkdir()
    header = bytearray(52)
    header[:5] = b"\x7fELF\x01"
    struct.pack_into("<H", header, 18, 40)
    path.write_bytes(header)
    inspect = runpy.run_path(str(AUDIT_PROJ))["_inspect_elf_basic"]

    def fake_binutils(cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess[str]:
        if cmd[0] == "arm-none-eabi-size":
            out = f"text data bss dec hex filename\n94 12 34 140 8c {path}\n"
        else:
            out = f"{path}: file format elf32-littlearm\n\n08002000 <sample>:\n 8002000: bx lr\n"
        # Simulate a Windows host codec and use genuine UTF-8 for tool output.
        codec = kwargs.get("encoding") or "gbk"
        errors = kwargs.get("errors") or "strict"
        return subprocess.CompletedProcess(
            cmd, 0, out.encode("utf-8").decode(codec, errors), b"\xff".decode(codec, errors)
        )

    monkeypatch.setitem(inspect.__globals__, "shutil", SimpleNamespace(which=lambda tool: tool))
    monkeypatch.setitem(inspect.__globals__, "subprocess", SimpleNamespace(run=fake_binutils))
    info = inspect(path, "sample")
    assert info["sections"] == {"text": 94, "data": 12, "bss": 34}
    assert any("<sample>" in line for line in info["disasm_lines"])
    _assert_no_abs_paths("\n".join(info["disasm_lines"]), tmp_path)


def test_c12_defect_attribution_and_pseudo_build_guards(tmp_path: Path) -> None:
    """C12：既有警告/既有错误/新增错误/伪编译/未同步 Makefile/哈希不可比五类归因与防伪."""
    compile_line = (
        'arm-none-eabi-gcc "../Core/Src/main.c" -c -o "Core/Src/main.o"\n'
        'arm-none-eabi-gcc -o "demo.elf" "Core/Src/main.o" -T"../STM32F103C8TX_FLASH.ld"\n'
    )
    w_pre = "../APP/Src/task_main.c:75:13: warning: 'return' with no value [-Wreturn-type]\n"
    w_new = "../Core/Src/usart.c:44:5: warning: overflow in conversion [-Woverflow]\n"
    e_pre = "../APP/Src/task_main.c:70:12: error: implicit declaration of function 'fabs'\n"
    e_new = "../Core/Src/usart.c:44:25: error: 'BAD_BAUD' undeclared\n"

    manifest = {
        "exit_code": 0,
        "expected_mappings": {"Core/Src/main.c": "Core/Src/main.o"},
        "link_inputs": ["Core/Src/main.o"],
        "preexisting_objects": [],
    }
    m_ok = tmp_path / "m_ok.json"
    m_ok.write_text(json.dumps(manifest), encoding="utf-8")

    # 1. Preexisting warning only (Δ=0) -> PASS with preexisting=1, new=0
    l_ref = tmp_path / "ref.log"
    l_ref.write_text(compile_line + w_pre, encoding="utf-8")
    rc1, r1, _ = _run_py(AUDIT_PROJ, "compare-builds", l_ref, l_ref, "--build-a", m_ok, "--build-b", m_ok)
    assert rc1 == 0 and r1["diagnostics"]["preexisting_warning_count"] == 1
    assert r1["diagnostics"]["new_warning_count"] == 0

    # 2. Preexisting compile error -> attributed to preexisting, build STILL FAILS!
    l_err_pre = tmp_path / "err_pre.log"
    l_err_pre.write_text(compile_line + e_pre, encoding="utf-8")
    m_fail = tmp_path / "m_fail.json"
    m_fail.write_text(json.dumps({**manifest, "exit_code": 2}), encoding="utf-8")
    rc2, r2, _ = _run_py(
        AUDIT_PROJ, "compare-builds", l_err_pre, l_err_pre, "--build-a", m_fail, "--build-b", m_fail
    )
    assert rc2 == 1 and r2["status"] == "FAIL"
    assert r2["diagnostics"]["preexisting_error_count"] == 1
    assert r2["diagnostics"]["new_error_count"] == 0

    # 3. Newly introduced warning & error -> attributed to new, FAILS!
    l_new_bad = tmp_path / "new_bad.log"
    l_new_bad.write_text(compile_line + w_pre + w_new + e_new, encoding="utf-8")
    rc3, r3, _ = _run_py(
        AUDIT_PROJ, "compare-builds", l_ref, l_new_bad, "--build-a", m_ok, "--build-b", m_fail
    )
    assert rc3 == 1 and r3["status"] == "FAIL"
    assert r3["diagnostics"]["new_warning_count"] == 1
    assert r3["diagnostics"]["new_error_count"] == 1

    # A successful compiler process still fails the no-new-warnings audit.
    warn_only = tmp_path / "new_warning.log"
    warn_only.write_text(compile_line + w_pre + w_new, encoding="utf-8")
    rc_warn, rep_warn, _ = _run_py(
        AUDIT_PROJ, "compare-builds", l_ref, warn_only, "--build-a", m_ok, "--build-b", m_ok,
    )
    assert rc_warn == 1 and rep_warn["failure_reasons"] == ["new_compile_warnings_introduced"]
    assert rep_warn["diagnostics"]["new_error_count"] == 0

    # 4. Incremental no-op ("Nothing to be done") or preexisting stale objects -> FAILS!
    l_noop = tmp_path / "noop.log"
    l_noop.write_text("mingw32-make: Nothing to be done for 'all'.\n", encoding="utf-8")
    m_dirty = tmp_path / "m_dirty.json"
    m_dirty.write_text(json.dumps({**manifest, "preexisting_objects": ["Core/Src/main.o"]}), encoding="utf-8")
    rc4, r4, _ = _run_py(
        AUDIT_PROJ, "compare-builds", l_ref, l_noop, "--build-a", m_ok, "--build-b", m_dirty
    )
    assert rc4 == 1 and r4["status"] == "FAIL"
    assert "incremental_noop_build_detected" in r4["failure_reasons"]
    assert "compile_coverage_incomplete_or_duplicate" in r4["failure_reasons"]

    # 5. Missing fingerprint metadata -> hash_comparable=False (never falsely asserts comparability)
    ba = tmp_path / "a.bin"
    bb = tmp_path / "b.bin"
    ba.write_bytes(b"\x10\x20")
    bb.write_bytes(b"\x10\x30")
    rc5, r5, _ = _run_py(
        AUDIT_PROJ,
        "compare-builds",
        l_ref,
        l_ref,
        "--build-a",
        m_ok,
        "--build-b",
        m_ok,
        "--bin-a",
        ba,
        "--bin-b",
        bb,
    )
    assert rc5 == 0 and r5["bin_comparison"]["hash_comparable"] is False
    assert "missing_build_fingerprint_metadata" in r5["bin_comparison"]["hash_incomparable_reasons"]


def test_r1_p0_05_stop_before_generate(tmp_path: Path) -> None:
    """R1-P0-05：复用真实 E2E 门禁逻辑，用替身生成器验证 BLOCKED/FAIL/缺状态/覆盖缺口时零调用."""

    base, cand = tmp_path / "ref.ioc", tmp_path / "demo.ioc"
    base.write_text(_BASE_F103_IOC, encoding="utf-8")
    cand.write_text(_BASE_F103_IOC.replace("BaudRate=9600", "BaudRate=57600"), encoding="utf-8")
    ci_rc, clean_ioc, _ = _run_py(CHECK_IOC, base, "--diff", cand)
    cr_rc, clean_res, _ = _run_schfirm("check-resources", "--from-ioc", cand, "--baseline-ioc", base)
    assert ci_rc == cr_rc == 0 and clean_ioc["diff"]["change_count"] == 1
    calls: list[str] = []

    def _run_with_gate(
        label: str, ioc_rc: int, ioc_rep: dict | None, res_rc: int, res_rep: dict | None
    ) -> dict:
        gate = evaluate_pre_generation_gate(
            ioc_rc, ioc_rep, res_rc, res_rep, candidate_path=cand, baseline_path=base,
        )
        if gate["allowed"]:
            calls.append(label)
        return gate

    # 1. rc=0, conflict_count=0, status=BLOCKED -> MUST NOT invoke generator (calls == 0)
    g_blk = _run_with_gate(
        "blocked",
        0,
        clean_ioc,
        0,
        {
            "status": "BLOCKED",
            "data": {
                "verified_profile": False,
                "conflict_count": 0,
                "baseline_compared": False,
                "coverage_gaps": ["unverified_mcu"],
                "findings": [],
            },
        },
    )
    assert g_blk["allowed"] is False and g_blk["decision"] == "BLOCK" and len(calls) == 0

    # 2. FAIL -> 0 calls
    g_fail = _run_with_gate(
        "fail",
        0,
        clean_ioc,
        1,
        {
            "status": "FAIL",
            "data": {
                "verified_profile": True,
                "conflict_count": 1,
                "baseline_compared": True,
                "coverage_gaps": [],
                "findings": [{"code": "protected_pin_removed", "severity": "conflict"}],
            },
        },
    )
    assert g_fail["allowed"] is False and g_fail["decision"] == "FAIL" and len(calls) == 0

    # 3. Missing status -> 0 calls
    g_nostat = _run_with_gate(
        "missing_status",
        0,
        clean_ioc,
        0,
        {
            "data": {
                "verified_profile": True,
                "conflict_count": 0,
                "baseline_compared": True,
                "coverage_gaps": [],
                "findings": [],
            },
        },
    )
    assert g_nostat["allowed"] is False and len(calls) == 0

    # 4. Non-empty coverage_gaps -> 0 calls
    g_gap = _run_with_gate(
        "coverage_gap",
        0,
        clean_ioc,
        0,
        {
            "status": "CONDITIONAL_PASS",
            "data": {
                "verified_profile": True,
                "conflict_count": 0,
                "baseline_compared": True,
                "coverage_gaps": ["DMA request not verified"],
                "findings": [],
            },
        },
    )
    assert g_gap["allowed"] is False and g_gap["decision"] == "BLOCK" and len(calls) == 0

    # 5. Legal positive control (only unrelated missing_boot0_config unknown) -> invokes spy ONCE,
    #    lists missing_boot0_config separately, and explicitly keeps board_verified=False.
    g_ok = _run_with_gate("legal_control", ci_rc, clean_ioc, cr_rc, clean_res)
    assert g_ok["allowed"] is True and calls == ["legal_control"]
    assert g_ok["non_blocking_unknowns"] == ["missing_boot0_config"]
    assert g_ok["board_verified"] is False


def test_r1_p0_03_three_modes_offline_table(tmp_path: Path) -> None:
    """R1-P0-03 §3 离线三模式对照表：control / change / repeat 逐组正对照与拦截矩阵."""

    def _mk(root: Path, baud: int, *, add_pcc: bool = False, opt: str = "-O0") -> Path:
        (root / "Core" / "Src").mkdir(parents=True)
        ioc_txt = _BASE_F103_IOC.replace("USART3.BaudRate=9600", f"USART3.BaudRate={baud}")
        if add_pcc:
            ioc_txt += "PCC.Line=STM32F103\nProjectManager.FreePinsContext=\n"
        (root / "demo.ioc").write_text(ioc_txt, encoding="utf-8")
        (root / "Core" / "Src" / "usart.c").write_text(
            f"/* USER CODE BEGIN 0 */\n/* USER CODE END 0 */\nhuart3.Init.BaudRate = {baud};\n",
            encoding="utf-8",
        )
        (root / ".cproject").write_text(
            f'<cproject><configuration name="Debug"><option name="Optimization" value="{opt}"/></configuration></cproject>\n',
            encoding="utf-8",
        )
        return root

    def _mk_log(name: str, mode: str, d_in: Path, d_out: Path) -> Path:
        _, s_in, _ = _run_py(AUDIT_PROJ, "snapshot", d_in)
        _, s_out, _ = _run_py(AUDIT_PROJ, "snapshot", d_out)
        in_ioc_sha = hashlib.sha256((d_in / "demo.ioc").read_bytes()).hexdigest()
        raw = tmp_path / f"{name}.log"
        raw.write_text(
            f"AppUserModelID : STM32CubeMX.6.15.0 ({name})\n"
            "Change Database Version : DB.6.0.150\n"
            "Generated code: <proj>/Core/Src/usart.c\n"
            "CubeIdeServices - End Cube IDE services\n"
            "OK\nBye bye\n",
            encoding="utf-8",
        )
        rc, rep, _ = _run_py(
            AUDIT_PROJ, "parse-cubemx-log", raw, "--exit-code", "0",
            "--toolchain", "STM32CubeIDE", "--mode", mode, "--run-id", name,
            "--input-ioc-sha256", in_ioc_sha,
            "--input-snapshot-sha256", s_in["tree_sha256"],
            "--output-snapshot-sha256", s_out["tree_sha256"],
            "--project-dir", d_out,
        )
        assert rc == 0 and rep["status"] == "PASS", rep
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps(rep), encoding="utf-8")
        return p

    ref = _mk(tmp_path / "ref", 9600)
    a_ok = _mk(tmp_path / "a_ok", 9600, add_pcc=True)
    b_pre = _mk(tmp_path / "b_pre", 9600)
    (b_pre / "demo.ioc").write_text(
        (b_pre / "demo.ioc").read_text(encoding="utf-8").replace("USART3.BaudRate=9600", "USART3.BaudRate=57600"),
        encoding="utf-8",
    )
    b_ok = _mk(tmp_path / "b_ok", 57600, add_pcc=True)
    rep_ok = _mk(tmp_path / "rep_ok", 57600, add_pcc=True)

    l_a = _mk_log("run-a", "control", ref, a_ok)
    l_b = _mk_log("run-b", "change", b_pre, b_ok)
    l_rep = _mk_log("run-rep", "repeat", b_ok, rep_ok)

    exp_b = tmp_path / "exp_b.json"
    exp_b.write_text(
        json.dumps(
            {
                "target_files": ["demo.ioc", "Core/Src/usart.c"],
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
                "allowed_ioc_keys": ["USART3.BaudRate"],
                "expected_ioc_values": {"USART3.BaudRate": "57600"},
            }
        ),
        encoding="utf-8",
    )

    # 1. control: positive passes; baud change & IDE option drift fail
    assert _run_py(AUDIT_PROJ, "compare-projects", ref, a_ok, "--mode", "control", "--log-report", l_a)[0] == 0
    a_bad_opt = _mk(tmp_path / "a_bad_opt", 9600, add_pcc=True, opt="-O2")
    l_a_opt = _mk_log("run-a-opt", "control", ref, a_bad_opt)
    assert _run_py(AUDIT_PROJ, "compare-projects", ref, a_bad_opt, "--mode", "control", "--log-report", l_a_opt)[0] == 1

    # 2. change: positive passes; A log masquerading as B fails
    assert _run_py(
        AUDIT_PROJ, "compare-projects", a_ok, b_ok, "--mode", "change", "--expect", exp_b,
        "--log-report", l_b, "--pre-gen-dir", b_pre,
    )[0] == 0
    assert _run_py(
        AUDIT_PROJ, "compare-projects", a_ok, b_ok, "--mode", "change", "--expect", exp_b,
        "--log-report", l_a, "--pre-gen-dir", b_pre,
    )[0] == 1

    # 3. repeat: independent run passes; reused first-run log & persistent drift fail/block
    rc_r, rep_r, _ = _run_py(
        AUDIT_PROJ, "compare-projects", b_ok, rep_ok, "--mode", "repeat",
        "--log-report", l_rep, "--prior-log-report", l_b,
    )
    assert rc_r == 0 and rep_r["status"] == "PASS"
    rc_re, rep_re, _ = _run_py(
        AUDIT_PROJ, "compare-projects", b_ok, rep_ok, "--mode", "repeat",
        "--log-report", l_b, "--prior-log-report", l_b,
    )
    assert rc_re != 0 and rep_re["status"] in ("FAIL", "BLOCKED")


def test_r1_p1_04_failure_redaction(tmp_path: Path) -> None:
    """R1-P1-04：跨全部机器接口的异常/畸形数据均返回单一可解析 JSON、空 stderr、零哨兵与绝对路径泄露."""
    import re

    sentinels = (
        "SENTINEL_DRV_01",
        "SENTINEL_UNC_02",
        "SENTINEL_HOME_03",
        "SENTINEL_POSIX_04",
        "SENTINEL_KEY_05",
        "SENTINEL_NEST_06",
        "SENTINEL_SPACE_07",
    )
    abs_re = re.compile(
        r"(?i)(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/]|\\\\[A-Za-z0-9_.-]+\\|/(?:home|Users|mnt|opt|usr|tmp|var|etc|root|srv)/)"
    )

    def _run_raw(cmd: list[str], env: dict[str, str] | None = None) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            env=env,
            check=False,
        )

    def _walk_strings(obj: object) -> list[str]:
        out: list[str] = []
        if isinstance(obj, dict):
            for k, v in obj.items():
                out.append(str(k))
                out.extend(_walk_strings(v))
        elif isinstance(obj, list):
            for item in obj:
                out.extend(_walk_strings(item))
        elif isinstance(obj, str):
            out.append(obj)
        return out

    def _assert_clean_json(
        proc: subprocess.CompletedProcess[str],
        label: str,
        *,
        expect_nonzero: bool = True,
    ) -> dict:
        assert "Traceback" not in proc.stderr, f"[{label}] traceback on stderr:\n{proc.stderr}"
        assert proc.stderr.strip() == "", f"[{label}] unexpected stderr:\n{proc.stderr}"
        if expect_nonzero:
            assert proc.returncode != 0, f"[{label}] expected nonzero exit code, got 0: {proc.stdout}"
        try:
            parsed = json.loads(proc.stdout)
        except json.JSONDecodeError as exc:
            raise AssertionError(f"[{label}] stdout not valid single JSON ({exc}):\n{proc.stdout}") from exc
        assert isinstance(parsed, dict), f"[{label}] expected dict JSON, got {type(parsed)}"

        # Check raw stdout AND every decoded key/value for sentinels or absolute paths
        for s in sentinels:
            assert s not in proc.stdout, f"[{label}] sentinel {s} leaked in raw stdout:\n{proc.stdout}"
        for text in _walk_strings(parsed):
            for s in sentinels:
                assert s not in text, f"[{label}] sentinel {s} leaked in decoded JSON field: {text!r}"
            # Strip recognized Eclipse macros before checking absolute paths
            stripped = re.sub(r"\$\{[A-Za-z0-9_]+:[^}]*\}", "", text)
            assert not abs_re.search(stripped), f"[{label}] absolute path leaked in decoded JSON: {text!r}"
        return parsed

    fake_home = tmp_path / "SENTINEL_HOME_03"
    fake_home.mkdir()
    iso_env = dict(os.environ)
    iso_env["HOME"] = str(fake_home)
    iso_env["USERPROFILE"] = str(fake_home)
    iso_env["PATH"] = ""

    # 1. check_env.py: path sentinels in --target-fw, --target-db, --fw-dir, --cubemx
    p_env = _run_raw(
        [
            sys.executable, "-I", "-B", "-S", str(CHECK_ENV),
            "--path-only",
            "--cubemx", r"Z:\SENTINEL_DRV_01\CubeMX.exe",
            "--fw-dir", r"\\SENTINEL_UNC_02\share\fw",
            "--target-fw", r"Z:\SENTINEL_DRV_01\STM32Cube FW_F1 V1.8.6",
            "--target-db", r"C:\Users\SENTINEL_SPACE_07 dir\DB.6.0.150",
        ],
        env=iso_env,
    )
    _assert_clean_json(p_env, "check_env_path_targets", expect_nonzero=False)

    p_env_posix = _run_raw(
        [
            sys.executable, "-I", "-B", "-S", str(CHECK_ENV),
            "--path-only",
            "--target-fw", "/home/SENTINEL_POSIX_04/STM32Cube_FW_F1",
            "--target-db", r"\\SENTINEL_UNC_02\share\DB.6.0.150",
        ],
        env=iso_env,
    )
    _assert_clean_json(p_env_posix, "check_env_posix_unc_targets", expect_nonzero=False)

    # 2. check_ioc.py: sentinels in unknown key, value, diff, missing file, directory input
    ioc_sent_dir = tmp_path / "SENTINEL_DRV_01_parent" / "subdir"
    ioc_sent_dir.mkdir(parents=True)
    ioc_sent = ioc_sent_dir / "bad.ioc"
    ioc_sent.write_text(
        "File.Version=6\n"
        "Mcu.Family=STM32F1\n"
        "Mcu.Name=STM32F103C(8-B)Tx\n"
        r"Z:\SENTINEL_KEY_05\badkey=1" + "\n"
        r"Foo.Path1=\\SENTINEL_UNC_02\share\secret" + "\n"
        "Foo.Path2=/home/SENTINEL_POSIX_04/secret\n"
        r"Foo.Path3=C:\Users\SENTINEL_SPACE_07 dir\file.txt" + "\n",
        encoding="utf-8",
    )
    ioc_clean = tmp_path / "clean.ioc"
    ioc_clean.write_text("File.Version=6\nMcu.Family=STM32F1\nMcu.Name=STM32F103C(8-B)Tx\n", encoding="utf-8")
    _assert_clean_json(
        _run_raw([sys.executable, "-I", "-B", "-S", str(CHECK_IOC), str(ioc_sent)]),
        "check_ioc_single_sentinels",
        expect_nonzero=False,
    )
    _assert_clean_json(
        _run_raw([sys.executable, "-I", "-B", "-S", str(CHECK_IOC), str(ioc_clean), "--diff", str(ioc_sent)]),
        "check_ioc_diff_sentinels",
        expect_nonzero=False,
    )
    _assert_clean_json(
        _run_raw([sys.executable, "-I", "-B", "-S", str(CHECK_IOC), r"Z:\SENTINEL_DRV_01\nonexistent.ioc"]),
        "check_ioc_missing_sentinel",
    )
    _assert_clean_json(
        _run_raw([sys.executable, "-I", "-B", "-S", str(CHECK_IOC), str(ioc_sent_dir)]),
        "check_ioc_dir_as_file",
    )

    # 3. schfirm check-resources (JSON & --from-ioc): missing paths, truncated JSON, wrong types, path in Mcu.CPN / signal
    bad_json_trunc = tmp_path / "trunc.json"
    bad_json_trunc.write_text('{"mcu": "Z:\\\\SENTINEL_DRV_01\\\\F103"', encoding="utf-8")
    bad_json_list = tmp_path / "list.json"
    bad_json_list.write_text('["Z:\\\\SENTINEL_NEST_06\\\\x"]', encoding="utf-8")
    bad_json_mcu = tmp_path / "mcu_path.json"
    bad_json_mcu.write_text(
        json.dumps({"mcu": r"C:\Users\SENTINEL_SPACE_07 dir\F103", "peripherals": []}), encoding="utf-8"
    )
    bad_ioc_cpn = tmp_path / "cpn_path.ioc"
    bad_ioc_cpn.write_text(
        "File.Version=6\n"
        "Mcu.Family=STM32F1\n"
        "Mcu.Package=LQFP48\n"
        r"Mcu.CPN=Z:\SENTINEL_DRV_01\STM32F103C8T6" + "\n"
        r"Mcu.UserName=\\SENTINEL_UNC_02\share\F103" + "\n"
        "Mcu.Name=/home/SENTINEL_POSIX_04/F103\n"
        r"PA0.Signal=C:\Users\SENTINEL_SPACE_07 dir\SIG" + "\n",
        encoding="utf-8",
    )
    cli_env = dict(os.environ)
    cli_env["HOME"] = str(fake_home)
    cli_env["USERPROFILE"] = str(fake_home)
    for lbl, cli_args, exp_nz in [
        ("res_missing_json", ["check-resources", r"Z:\SENTINEL_DRV_01\missing.json"], True),
        ("res_trunc_json", ["check-resources", str(bad_json_trunc)], True),
        ("res_list_json", ["check-resources", str(bad_json_list)], True),
        ("res_mcu_path_json", ["check-resources", str(bad_json_mcu)], False),
        ("res_ioc_cpn_path", ["check-resources", "--from-ioc", str(bad_ioc_cpn)], False),
        ("res_ioc_missing", ["check-resources", "--from-ioc", r"Z:\SENTINEL_DRV_01\nope.ioc"], False),
        ("res_ioc_dir", ["check-resources", "--from-ioc", str(ioc_sent.parent)], False),
    ]:
        proc = _run_raw([sys.executable, "-m", "schfirm.cli", *cli_args], env=cli_env)
        rep = _assert_clean_json(proc, lbl, expect_nonzero=exp_nz)
        if not exp_nz:
            assert rep["status"] in ("BLOCKED", "FAIL"), rep

    # 4. audit_project.py: truncated JSON, wrong types, nested bad types, unreadable/dir inputs across subcommands
    proj = tmp_path / "proj_clean"
    (proj / "Core" / "Src").mkdir(parents=True)
    (proj / "demo.ioc").write_text("File.Version=6\nMcu.Family=STM32F1\n", encoding="utf-8")
    (proj / "Core" / "Src" / "main.c").write_text("int main(void) { return 0; }\n", encoding="utf-8")

    trunc_f = tmp_path / "truncated.json"
    trunc_f.write_text('{"tools": {"stm32cubemx": ', encoding="utf-8")
    wrong_env = tmp_path / "wrong_env.json"
    wrong_env.write_text(
        json.dumps(
            {
                "tools": {
                    "stm32cubemx": {"bundled_db_version": r"Z:\SENTINEL_NEST_06\db"},
                    "stm32cube_firmware": {"packages": "not_a_list", "databases": 123},
                }
            }
        ),
        encoding="utf-8",
    )
    wrong_log_rep = tmp_path / "wrong_log_rep.json"
    wrong_log_rep.write_text(
        json.dumps(
            {
                "tool": "audit_project",
                "command": "parse-cubemx-log",
                "status": "PASS",
                "process_exit_code": 0,
                "terminators": {"has_ok": True, "has_bye": True},
                "generated_records": {
                    "unique_source_header_paths": 12345,
                    "other_count": "not_an_int",
                },
                "provenance": {"log_sha256": "abc"},
            }
        ),
        encoding="utf-8",
    )
    bad_expect = tmp_path / "bad_expect.json"
    bad_expect.write_text(
        json.dumps(
            {
                "target_files": [r"Z:\SENTINEL_NEST_06\Core\Src\usart.c"],
                "expected_snippets": {r"\\SENTINEL_UNC_02\share\usart.c": ["x"]},
            }
        ),
        encoding="utf-8",
    )
    wrong_build_man = tmp_path / "wrong_build_man.json"
    wrong_build_man.write_text(
        json.dumps(
            {
                "exit_code": 0,
                "expected_mappings": {r"Z:\SENTINEL_NEST_06\a.c": 12345},
                "toolchain_fingerprint": "not_a_dict",
            }
        ),
        encoding="utf-8",
    )
    dummy_log = tmp_path / "dummy.log"
    dummy_log.write_text("arm-none-eabi-gcc -c ../Core/Src/main.c -o Core/Src/main.o\n", encoding="utf-8")

    audit_cases = [
        ("audit_preflight_trunc_env", ["preflight", str(proj), "--env-json", str(trunc_f)]),
        ("audit_preflight_wrong_env", ["preflight", str(proj), "--env-json", str(wrong_env)]),
        ("audit_preflight_dir_env", ["preflight", str(proj), "--env-json", str(ioc_sent.parent)]),
        ("audit_cmp_trunc_log", ["compare-projects", str(proj), str(proj), "--mode", "control", "--log-report", str(trunc_f)]),
        ("audit_cmp_wrong_log", ["compare-projects", str(proj), str(proj), "--mode", "control", "--log-report", str(wrong_log_rep)]),
        ("audit_cmp_bad_expect", ["compare-projects", str(proj), str(proj), "--mode", "change", "--expect", str(bad_expect), "--log-report", str(trunc_f)]),
        ("audit_bld_trunc_man", ["compare-builds", str(dummy_log), str(dummy_log), "--build-a", str(trunc_f)]),
        ("audit_bld_wrong_man", ["compare-builds", str(dummy_log), str(dummy_log), "--build-a", str(wrong_build_man)]),
        ("audit_bld_dir_log", ["compare-builds", str(ioc_sent.parent), str(dummy_log)]),
    ]
    for lbl, a_args in audit_cases:
        proc = _run_raw([sys.executable, "-I", "-B", "-S", str(AUDIT_PROJ), *a_args])
        rep = _assert_clean_json(proc, lbl, expect_nonzero=True)
        assert rep["status"] in ("FAIL", "BLOCKED"), rep

    # 5. doctor default MUST redact home/paths; --show-paths is opt-in and never expands other commands
    p_doc_def = _run_raw([sys.executable, "-m", "schfirm.cli", "doctor", "--task", "build"], env=cli_env)
    _assert_clean_json(p_doc_def, "doctor_default_redacted", expect_nonzero=False)


def test_r1_b2_p1_04_extra_paths_and_cli_errors(tmp_path: Path) -> None:
    """R1 Batch 2 P1-04：/data/ 与正斜杠 UNC //srv/share 脱敏，以及无效 CLI 参数也返回单一 JSON 且无堆栈."""
    sentinels = ("SENTINEL_DATA_01", "SENTINEL_FWDUNC_02", "SENTINEL_WORK_03")

    def _run_raw(cmd: list[str]) -> subprocess.CompletedProcess[str]:
        return subprocess.run(cmd, capture_output=True, text=True, encoding="utf-8", errors="replace", check=False)

    def _check(proc: subprocess.CompletedProcess[str], label: str) -> dict:
        assert "Traceback" not in proc.stderr, f"[{label}] traceback: {proc.stderr}"
        assert proc.stderr.strip() == "", f"[{label}] stderr not empty: {proc.stderr}"
        parsed = json.loads(proc.stdout)
        assert isinstance(parsed, dict)
        for s in sentinels:
            assert s not in proc.stdout, f"[{label}] leaked {s}: {proc.stdout}"
        assert "//srv_" not in proc.stdout and "/data/" not in proc.stdout and "/work/" not in proc.stdout
        return parsed

    # 1. /data/ and //srv/share in check_env.py, check_ioc.py, schfirm check-resources
    _check(
        _run_raw([
            sys.executable, "-I", "-B", "-S", str(CHECK_ENV), "--path-only",
            "--target-fw", "/data/SENTINEL_DATA_01/fw",
            "--target-db", "//srv_sentinel_02/SENTINEL_FWDUNC_02/DB.6.0.150",
        ]),
        "env_data_fwdunc",
    )
    ioc_p = tmp_path / "extra_paths.ioc"
    ioc_p.write_text(
        "File.Version=6\nMcu.Family=STM32F1\nMcu.Name=STM32F103C(8-B)Tx\n"
        "Foo.Data=/data/SENTINEL_DATA_01/file.txt\n"
        "Foo.Unc=//srv_sentinel_02/SENTINEL_FWDUNC_02/file.txt\n"
        "Foo.Work=/work/SENTINEL_WORK_03/file.txt\n",
        encoding="utf-8",
    )
    _check(_run_raw([sys.executable, "-I", "-B", "-S", str(CHECK_IOC), str(ioc_p)]), "ioc_data_fwdunc")

    res_json = tmp_path / "res_extra.json"
    res_json.write_text(json.dumps({"mcu": "/data/SENTINEL_DATA_01/F103", "peripherals": []}), encoding="utf-8")
    _check(_run_raw([sys.executable, "-m", "schfirm.cli", "check-resources", str(res_json)]), "res_data")
    _check(
        _run_raw([sys.executable, "-m", "schfirm.cli", "check-resources", "//srv_sentinel_02/SENTINEL_FWDUNC_02/x.json"]),
        "res_fwdunc_missing",
    )

    # 2. Invalid CLI flag on audit_project.py & check_env.py -> single parseable JSON on stdout, empty stderr
    p_bad_audit = _run_raw([sys.executable, "-I", "-B", "-S", str(AUDIT_PROJ), "preflight", "--no-such-flag", "/data/SENTINEL_DATA_01/x"])
    assert p_bad_audit.returncode != 0
    _check(p_bad_audit, "audit_bad_cli_flag")

    p_bad_env = _run_raw([sys.executable, "-I", "-B", "-S", str(CHECK_ENV), "--no-such-flag", "//srv_sentinel_02/SENTINEL_FWDUNC_02/x"])
    assert p_bad_env.returncode != 0
    _check(p_bad_env, "env_bad_cli_flag")

    # 3. Missing file on schfirm inspect-v3 -> clean redacted JSON, empty stderr, no traceback or UNC leak
    p_v3 = _run_raw([sys.executable, "-m", "schfirm.cli", "inspect-v3", "//srv_sentinel_02/SENTINEL_FWDUNC_02/missing.esch2"])
    assert p_v3.returncode == 1
    _check(p_v3, "cli_inspect_v3_missing_unc")


def test_r14_cli_three_modes_and_redaction_chain(tmp_path: Path) -> None:
    """R1.4 CLI 全链路串接：三模式正例、状态传递、路径脱敏、输入不变与 D1-D5 命令行退出码核验."""
    work = tmp_path / "SENTINEL_R14_ROOT" / "中文 链路"

    def _mk(name: str, ioc_baud: int, src_baud: int, *, add_pcc: bool = False) -> Path:
        root = work / name
        (root / "Core" / "Src").mkdir(parents=True)
        (root / "APP" / "Src").mkdir(parents=True)
        ioc_txt = _BASE_F103_IOC.replace("USART3.BaudRate=9600", f"USART3.BaudRate={ioc_baud}")
        if add_pcc:
            ioc_txt += "PCC.Line=STM32F103\n"
        (root / "demo.ioc").write_text(ioc_txt, encoding="utf-8")
        (root / "Core" / "Src" / "usart.c").write_text(
            f"/* USER CODE BEGIN 0 */\n/* USER CODE END 0 */\nhuart3.Init.BaudRate = {src_baud};\n",
            encoding="utf-8",
        )
        (root / "Core" / "Src" / "dma.c").write_text("void MX_DMA_Init(void) {}\n", encoding="utf-8")
        (root / "APP" / "Src" / "task_main.c").write_text("void main_task_init(void) {}\n", encoding="utf-8")
        (root / ".cproject").write_text(
            '<cproject><configuration name="Debug"><option name="Optimization" value="-O0"/></configuration></cproject>\n',
            encoding="utf-8",
        )
        return root

    ref = _mk("ref", 9600, 9600)
    proj_a = _mk("A", 9600, 9600, add_pcc=True)
    b_pre = _mk("B_pre", 57600, 9600)
    proj_b = _mk("B", 57600, 57600, add_pcc=True)
    b_rep = _mk("B_repeat", 57600, 57600, add_pcc=True)

    # Record pre-command tree digests to prove read-only immutability
    before_hashes = {
        d.name: _run_py(AUDIT_PROJ, "snapshot", d)[1]["tree_sha256"]
        for d in (ref, proj_a, b_pre, proj_b, b_rep)
    }

    def _parse(name: str, mode: str, d_in: Path, d_out: Path, *, gen_paths: list[str] | None = None, conditional: bool = False) -> Path:
        _, s_in, _ = _run_py(AUDIT_PROJ, "snapshot", d_in)
        _, s_out, _ = _run_py(AUDIT_PROJ, "snapshot", d_out)
        ioc_sha = hashlib.sha256((d_in / "demo.ioc").read_bytes()).hexdigest()
        gen = gen_paths if gen_paths is not None else [str(d_out / "Core" / "Src" / "usart.c"), str(d_out / "Core" / "Src" / "dma.c")]
        extra = "2026-12-26 10:00:02,100 [ERROR] CodeEngine:255 - [Ljava.lang.StackTraceElement;@1\n" if conditional else ""
        lf = tmp_path / f"{name}.log"
        lf.write_text(
            f"AppUserModelID : STM32CubeMX.6.15.0 ({name})\n"
            "Change Database Version : DB.6.0.150\n"
            + "".join(f"Generated code: {g}\n" for g in gen)
            + extra
            + "CubeIdeServices - End Cube IDE services\nOK\nBye bye\n",
            encoding="utf-8",
        )
        rc, rep, raw = _run_py(
            AUDIT_PROJ, "parse-cubemx-log", lf, "--exit-code", "0",
            "--toolchain", "STM32CubeIDE", "--mode", mode, "--run-id", name,
            "--input-ioc-sha256", ioc_sha,
            "--input-snapshot-sha256", s_in["tree_sha256"],
            "--output-snapshot-sha256", s_out["tree_sha256"],
            "--project-dir", d_out,
        )
        assert rc == 0
        assert "SENTINEL_R14_ROOT" not in raw
        _assert_no_abs_paths(raw, tmp_path)
        rp = tmp_path / f"{name}.json"
        rp.write_text(json.dumps(rep), encoding="utf-8")
        return rp

    exp = tmp_path / "exp_chain.json"
    exp.write_text(
        json.dumps(
            {
                "target_files": ["demo.ioc", "Core/Src/usart.c"],
                "allowed_ioc_keys": ["USART3.BaudRate"],
                "expected_ioc_values": {"USART3.BaudRate": "57600"},
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
            }
        ),
        encoding="utf-8",
    )

    log_a = _parse("chain-a", "control", ref, proj_a)
    log_b = _parse("chain-b", "change", b_pre, proj_b, conditional=True)
    log_r = _parse("chain-rep", "repeat", proj_b, b_rep)

    # 1. control -> PASS; change (with CodeEngine:255) -> CONDITIONAL_PASS; repeat (prior CONDITIONAL_PASS) -> CONDITIONAL_PASS
    rc1, rep1, raw1 = _run_py(AUDIT_PROJ, "compare-projects", ref, proj_a, "--mode", "control", "--log-report", log_a)
    assert rc1 == 0 and rep1["status"] == "PASS"
    assert "SENTINEL_R14_ROOT" not in raw1
    _assert_no_abs_paths(raw1, tmp_path)

    rc2, rep2, raw2 = _run_py(
        AUDIT_PROJ, "compare-projects", proj_a, proj_b, "--mode", "change",
        "--expect", exp, "--log-report", log_b, "--pre-gen-dir", b_pre,
    )
    assert rc2 == 0 and rep2["status"] == "CONDITIONAL_PASS"
    assert "SENTINEL_R14_ROOT" not in raw2
    _assert_no_abs_paths(raw2, tmp_path)

    rc3, rep3, raw3 = _run_py(
        AUDIT_PROJ, "compare-projects", proj_b, b_rep, "--mode", "repeat",
        "--log-report", log_r, "--prior-log-report", log_b,
    )
    assert rc3 == 0 and rep3["status"] == "CONDITIONAL_PASS"
    assert "SENTINEL_R14_ROOT" not in raw3
    _assert_no_abs_paths(raw3, tmp_path)

    # 2. Repeat omitting --prior-log-report -> BLOCKED (rc=2) with zero path leaks
    rc_d5, rep_d5, raw_d5 = _run_py(AUDIT_PROJ, "compare-projects", proj_b, b_rep, "--mode", "repeat", "--log-report", log_r)
    assert rc_d5 == 2 and rep_d5["status"] == "BLOCKED" and "missing_prior_log_report" in rep_d5["blocked_reasons"]
    assert "SENTINEL_R14_ROOT" not in raw_d5
    _assert_no_abs_paths(raw_d5, tmp_path)

    # 3. Verify all 5 input/output project directories remain byte-for-byte immutable
    after_hashes = {
        d.name: _run_py(AUDIT_PROJ, "snapshot", d)[1]["tree_sha256"]
        for d in (ref, proj_a, b_pre, proj_b, b_rep)
    }
    assert after_hashes == before_hashes
