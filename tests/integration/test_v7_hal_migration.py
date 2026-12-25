"""Goal F: V7 balance-car HAL migration integrity, 3-MCU build, Unicorn replay & counterexamples."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIG_DIR = ROOT / "firmware" / "migration"
V7_HAL_DIR = MIG_DIR / "v7_hal"
REPLAY_SCRIPT = ROOT / "evals" / "contest" / "v7-hal" / "replay.py"
MEASUREMENTS_PATH = ROOT / "evals" / "contest" / "v7-hal" / "measurements.json"
REPORT_PATH = ROOT / "evals" / "contest" / "v7-hal-migration.md"

LEAK_PATTERNS = (
    re.compile(r"[A-Za-z]:[/\\]Users[/\\][^/\\\s]+", re.IGNORECASE),
    re.compile(r"[A-Za-z]:\\(?:STM32|嘉立创)", re.IGNORECASE),
)
PRIVATE_CODE_DEFINITIONS = (
    re.compile(r"\bvoid\s+Smart_Car_Task\s*\("),
    re.compile(r"\bint\s+Zhili_PID\s*\("),
    re.compile(r"\bint\s+Sudu_PID\s*\("),
    re.compile(r"\bint\s+Zhuan_PID\s*\("),
    re.compile(r"\bvoid\s+Motor1_SetPWM\s*\("),
    re.compile(r"\bvoid\s+Motor2_SetPWM\s*\("),
)


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _extract_v7_sources(archive: Path, dest: Path) -> None:
    with zipfile.ZipFile(archive) as zf:
        for info in zf.infolist():
            if info.is_dir():
                continue
            normalized = info.filename.replace("\\", "/")
            rel = normalized.removeprefix("PID_Project_Balance_Car/")
            if rel.startswith(("APP/", "Lib/")):
                target = dest / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_bytes(zf.read(info))


def _configure_and_build(
    *,
    cmake: str,
    mig_root: Path,
    src_root: Path,
    build_dir: Path,
    board: str,
    sdk_dir: Path,
    core_dir: Path | None,
    env: dict[str, str],
) -> None:
    cmd = [
        cmake,
        "-G",
        "Ninja",
        "-S",
        str(mig_root / "v7_hal"),
        "-B",
        str(build_dir),
        f"-DBOARD={board}",
        f"-DV7_SRC_DIR={src_root}",
        f"-DSDK={sdk_dir}",
    ]
    if core_dir is not None:
        cmd.append(f"-DCORE={core_dir}")
    cfg = subprocess.run(cmd, capture_output=True, text=True, env=env, check=False)
    assert cfg.returncode == 0, f"cmake configure failed for {board}:\n{cfg.stdout}\n{cfg.stderr}"
    bld = subprocess.run(
        [cmake, "--build", str(build_dir)], capture_output=True, text=True, env=env, check=False
    )
    assert bld.returncode == 0, f"cmake build failed for {board}:\n{bld.stdout}\n{bld.stderr}"


def test_v7_hal_measurements_report_and_cleanliness() -> None:
    """Public check (zero private deps): validates frozen Goal F schema, report, and zero leaks."""
    assert MEASUREMENTS_PATH.is_file(), "missing Goal F measurements.json"
    assert REPORT_PATH.is_file(), "missing Goal F v7-hal-migration.md"
    assert REPLAY_SCRIPT.is_file(), "missing Goal F replay.py"

    data = json.loads(MEASUREMENTS_PATH.read_text(encoding="utf-8"))
    assert data["schema_version"] == 1
    assert "NOT_RUN" in data["verification_level"]
    assert set(data["targets"]) == {"f103", "ch32v203", "gd32f303"}
    assert set(data["known_source_defects"]) >= {"Q1", "Q2", "Q3", "dead_code"}

    for board, info in data["targets"].items():
        hw = info["hw_init"]
        assert hw == {
            "tim1_psc": 71,
            "tim1_arr": 999,
            "tim3_psc": 1,
            "tim3_arr": 3599,
            "afio_i2c_remap": 1,
            "i2c_pclk1_mhz": 36,
            "usart_diag_brr": 625,
            "usart_bt_brr": 3750,
        }, f"unexpected hw_init on {board}: {hw}"
        assert info["instruction_counts"]["c1_tick_upright"] > 0
        assert info["sections"]["flash_bytes"] > 0
        assert info["sections"]["ram_bytes"] > 0

    c1 = data["contract_cases"]["C1"]
    assert (c1["zhili_out"], c1["sudu_out"], c1["zhuan_out"]) == (-39, 0, 10)
    assert (c1["ccr1"], c1["ccr2"], c1["m1_brk"], c1["m2_brk"]) == (3451, 3431, 1, 1)

    report_text = REPORT_PATH.read_text(encoding="utf-8")
    assert "NOT_RUN" in report_text
    for pin_idx in range(1, 41):
        assert f"`U1.{pin_idx:02d}`" in report_text, f"missing U1.{pin_idx:02d} in report pin table"

    # Verify zero leaked local paths/usernames and zero committed private business implementations.
    files_to_scan = [MEASUREMENTS_PATH, REPORT_PATH, REPLAY_SCRIPT, *V7_HAL_DIR.rglob("*")]
    for path in files_to_scan:
        if not path.is_file():
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        for pat in LEAK_PATTERNS:
            assert not pat.search(text), f"local path/username leak in {path}: {pat.pattern}"
        if path.is_relative_to(V7_HAL_DIR):
            for pat in PRIVATE_CODE_DEFINITIONS:
                assert not pat.search(text), f"private V7 function definition leaked into {path}"


def test_v7_hal_three_mcu_build_replay_and_counterexamples(
    balance_zip: Path,
    cubemx_fw_f1_186: Path,
    arm_gcc_toolchain: dict[str, Path],
    missing_dependency,
    tmp_path: Path,
) -> None:
    """Full local Goal F check: builds 3 MCUs from read-only ZIP, runs Unicorn replay & 3 CEs."""
    cmake = shutil.which("cmake")
    ninja = shutil.which("ninja")
    if not cmake or not ninja:
        missing_dependency("缺少 cmake 或 ninja，无法执行 Goal F 三芯构建复现")

    wch_sdk = ROOT / "vendor_sdk" / "t07" / "wch"
    gd_sdk = ROOT / "vendor_sdk" / "t07" / "gd" / "Device"
    riscv_bin = ROOT / "vendor_sdk" / "t07" / "gcc" / "xpack-riscv-none-elf-gcc-15.2.0-1" / "bin"
    unicorn_py = ROOT / "vendor_sdk" / "t07" / "env" / "Scripts" / "python.exe"
    cmsis_core = cubemx_fw_f1_186 / "Drivers" / "CMSIS" / "Include"
    f1_dev = cubemx_fw_f1_186 / "Drivers" / "CMSIS" / "Device" / "ST" / "STM32F1xx" / "Include"

    for label, req_path in (
        ("WCH CH32V20x EVT SDK", wch_sdk),
        ("GD32F30x DFP Device SDK", gd_sdk),
        ("xPack RISC-V GCC toolchain", riscv_bin / "riscv-none-elf-gcc.exe"),
        ("Unicorn Python environment", unicorn_py),
        ("STM32F1 CMSIS Core", cmsis_core),
        ("STM32F1 CMSIS Device", f1_dev),
    ):
        if not req_path.exists():
            missing_dependency(f"缺少 Goal F 本地依赖 {label}，见 evals/contest/v7-hal-migration.md")

    # Stage sources, migration harness, and vendor SDKs inside ASCII tmp_path for xPack RISC-V compatibility.
    src_root = tmp_path / "src"
    mig_root = tmp_path / "mig"
    sdk_root = tmp_path / "sdk"
    build_root = tmp_path / "build"
    _extract_v7_sources(balance_zip, src_root)
    shutil.copytree(MIG_DIR, mig_root)
    shutil.copytree(wch_sdk, sdk_root / "wch")
    shutil.copytree(gd_sdk, sdk_root / "gd_device")

    env = dict(os.environ)
    env["PATH"] = f"{riscv_bin}{os.pathsep}{arm_gcc_toolchain['gcc'].parent}{os.pathsep}{env.get('PATH', '')}"

    frozen = json.loads(MEASUREMENTS_PATH.read_text(encoding="utf-8"))
    target_specs = (
        ("f103", f1_dev, cmsis_core),
        ("ch32v203", sdk_root / "wch", None),
        ("gd32f303", sdk_root / "gd_device", cmsis_core),
    )

    for board, sdk_dir, core_dir in target_specs:
        bdir = build_root / f"v7_hal_{board}"
        _configure_and_build(
            cmake=cmake,
            mig_root=mig_root,
            src_root=src_root,
            build_dir=bdir,
            board=board,
            sdk_dir=sdk_dir,
            core_dir=core_dir,
            env=env,
        )
        elf_path = bdir / f"v7_hal_{board}.elf"
        map_path = bdir / f"v7_hal_{board}.map"
        assert elf_path.is_file() and map_path.is_file()
        assert _sha256(elf_path) == frozen["targets"][board]["elf_sha256"], (
            f"rebuilt {board} ELF SHA-256 drifted from frozen measurements.json"
        )
        if board != "f103":
            map_text = map_path.read_text(encoding="utf-8", errors="replace")
            assert not re.search(
                r"stm32f10x|stm32f1xx|STM32F1xx_HAL_Driver", map_text, re.IGNORECASE
            ), f"STM32 vendor symbol leaked into {board} map"

    # Full 3-MCU differential Unicorn replay + --check verification.
    replay_cmd = [
        str(unicorn_py),
        str(REPLAY_SCRIPT),
        str(build_root),
        "pytest-v7-hal",
        "f103",
        "ch32v203",
        "gd32f303",
        "--src-dir",
        str(src_root),
    ]
    res = subprocess.run(replay_cmd, capture_output=True, text=True, check=False)
    assert res.returncode == 0, f"Unicorn replay failed:\n{res.stdout}\n{res.stderr}"

    chk = subprocess.run([*replay_cmd, "--check"], capture_output=True, text=True, check=False)
    assert chk.returncode == 0, f"Unicorn --check failed:\n{chk.stdout}\n{chk.stderr}"

    # Counterexample 1: mutate zhili.Kp (40.0 -> 45.0) in a disposable copy, rebuild GD32, verify C1 failure.
    mut_src = tmp_path / "src_mut_kp"
    shutil.copytree(src_root, mut_src)
    tm_path = mut_src / "APP" / "Src" / "task_main.c"
    tm_orig = tm_path.read_text(encoding="utf-8", errors="replace")
    tm_mut = re.sub(r"\.Kp\s*=\s*40\.0", ".Kp = 45.0", tm_orig, count=1)
    assert tm_mut != tm_orig
    tm_path.write_text(tm_mut, encoding="utf-8")

    mut_build = tmp_path / "build_mut"
    _configure_and_build(
        cmake=cmake,
        mig_root=mig_root,
        src_root=mut_src,
        build_dir=mut_build / "v7_hal_gd32f303",
        board="gd32f303",
        sdk_dir=sdk_root / "gd_device",
        core_dir=cmsis_core,
        env=env,
    )
    ce1 = subprocess.run(
        [str(unicorn_py), str(REPLAY_SCRIPT), str(mut_build), "ce1", "gd32f303"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ce1.returncode != 0 and "C1 divergence" in (ce1.stderr + ce1.stdout)
    assert "3446" in (ce1.stderr + ce1.stdout)

    # Counterexample 2: place F103 ELF into GD32 slot -> rejected by target identity check.
    swap_build = tmp_path / "build_swap"
    (swap_build / "v7_hal_gd32f303").mkdir(parents=True)
    shutil.copyfile(
        build_root / "v7_hal_f103" / "v7_hal_f103.elf",
        swap_build / "v7_hal_gd32f303" / "v7_hal_gd32f303.elf",
    )
    ce2 = subprocess.run(
        [str(unicorn_py), str(REPLAY_SCRIPT), str(swap_build), "ce2", "gd32f303"],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ce2.returncode != 0 and "wrong target identity" in (ce2.stderr + ce2.stdout)

    # Counterexample 3: stale run ID with --check -> rejected before replay overwrite.
    ce3 = subprocess.run(
        [
            str(unicorn_py),
            str(REPLAY_SCRIPT),
            str(build_root),
            "stale-round-id",
            "f103",
            "ch32v203",
            "gd32f303",
            "--src-dir",
            str(src_root),
            "--check",
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert ce3.returncode != 0 and "stale run" in (ce3.stderr + ce3.stdout)
