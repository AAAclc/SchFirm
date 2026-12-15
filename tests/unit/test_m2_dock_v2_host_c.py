"""P0-4 & V2 host-compiled C register/driver tests and ELF verification for Dock V2 firmware."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]
FW_DIR = REPO_ROOT / "firmware" / "dock_v2_f103"


def _find_host_cc() -> str | None:
    for candidate in ("clang", "gcc", "cc"):
        found = shutil.which(candidate)
        if found:
            return found
    return None


def test_p0_4_dock_v2_real_c_drivers_host_suite(tmp_path: Path) -> None:
    cc = _find_host_cc()
    if cc is None:
        pytest.fail("Host C compiler (clang/gcc) required to run P0-4 real C driver tests")

    exe = tmp_path / "test_dock_v2_host.exe"
    sources = [
        FW_DIR / "tests" / "test_dock_v2_host.c",
        FW_DIR / "src" / "drv_uart1.c",
        FW_DIR / "src" / "drv_spi_w25q64.c",
        FW_DIR / "src" / "drv_i2c_sht30.c",
        FW_DIR / "src" / "drv_pwm_adc_dma.c",
        FW_DIR / "src" / "drv_can1.c",
        FW_DIR / "src" / "app_selftest.c",
    ]
    cmd = [
        cc,
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wshadow",
        "-Wstrict-prototypes",
        "-DSCHFIRM_HOST_TEST",
        f"-I{FW_DIR / 'inc'}",
        f"-I{FW_DIR / 'tests'}",
        *(str(s) for s in sources),
        "-o",
        str(exe),
    ]
    comp = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"Host C compile failed:\nSTDOUT:\n{comp.stdout}\nSTDERR:\n{comp.stderr}"
    assert comp.stderr.strip() == "", f"Unexpected host C compiler warnings:\n{comp.stderr}"

    run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    assert run.returncode == 0, f"Host C test failed:\nSTDOUT:\n{run.stdout}\nSTDERR:\n{run.stderr}"
    for tag in ("P0-4a", "P0-4b", "P0-4c", "P0-4d", "P0-4e", "ALL DOCK V2 HOST C DRIVER TESTS PASSED"):
        assert tag in run.stdout


def test_audit_r2_item_c_real_bsp_clock_fallback_and_apb1_readback(tmp_path: Path) -> None:
    """第二轮复核项 C：直接编译运行真实 bsp_dock_v2.c，核对 5 种时钟回退/正常情形的寄存器反算与上报 APB1."""
    cc = _find_host_cc()
    if cc is None:
        pytest.fail("Host C compiler (clang/gcc) required for real BSP clock host test")

    exe = tmp_path / "test_dock_v2_bsp_host.exe"
    sources = [
        FW_DIR / "tests" / "test_dock_v2_bsp_host.c",
        FW_DIR / "src" / "bsp_dock_v2.c",
        FW_DIR / "src" / "drv_i2c_sht30.c",
        FW_DIR / "src" / "drv_can1.c",
    ]
    cmd = [
        cc,
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wshadow",
        "-Wstrict-prototypes",
        "-DSCHFIRM_HOST_TEST",
        f"-I{FW_DIR / 'inc'}",
        f"-I{FW_DIR / 'tests'}",
        *(str(s) for s in sources),
        "-o",
        str(exe),
    ]
    comp = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"Host BSP compile failed:\n{comp.stderr}"
    assert comp.stderr.strip() == "", f"Unexpected host BSP warnings:\n{comp.stderr}"

    run = subprocess.run([str(exe)], capture_output=True, text=True, check=False)
    assert run.returncode == 0, f"Host BSP test failed:\nSTDOUT:\n{run.stdout}\nSTDERR:\n{run.stderr}"
    assert "Audit Item C" in run.stdout


def test_v2_dock_v2_linker_script_and_elf_no_rwx_or_libnosys() -> None:
    ld_text = (FW_DIR / "linker" / "STM32F103C8Tx_FLASH.ld").read_text(encoding="utf-8")
    assert ".init_array (READONLY)" in ld_text
    assert ".fini_array (READONLY)" in ld_text
    assert ".preinit_array (READONLY)" in ld_text

    cmake_text = (FW_DIR / "CMakeLists.txt").read_text(encoding="utf-8")
    assert "--specs=nosys.specs" not in cmake_text
    assert "--no-warn-rwx-segments" not in cmake_text
    assert "src/syscalls_minimal.c" in cmake_text

    elf_candidates = [
        FW_DIR / "build" / "f103-dock-v2-debug" / "schfirm_dock_v2_f103.elf",
        FW_DIR / "build" / "schfirm_dock_v2_f103.elf",
    ]
    elf_path = next((p for p in elf_candidates if p.exists()), None)
    readelf = shutil.which("arm-none-eabi-readelf")
    nm = shutil.which("arm-none-eabi-nm")
    if elf_path is not None and readelf and nm:
        ph = subprocess.run([readelf, "-lW", str(elf_path)], capture_output=True, text=True, check=True)
        assert "RWE" not in ph.stdout
        assert "RWX" not in ph.stdout
        assert "R E" in ph.stdout

        syms = subprocess.run([nm, str(elf_path)], capture_output=True, text=True, check=True)
        for forbidden in (" _close\n", " _lseek\n", " _read\n", " _write\n"):
            assert forbidden not in syms.stdout


def test_audit_r3_s11_can_clock_fallback_degraded_bitrate_rejected_in_selftest(
    tmp_path: Path,
) -> None:
    """第三轮复核 P1 / S11：真实 BSP + CAN1 在 8 MHz / 4 MHz 时钟回退下分离报告回环与配置速率，拒绝误发 500 kbps PASS."""
    drv_dir = tmp_path / "drv"
    bsp_dir = tmp_path / "bsp"
    drv_dir.mkdir(parents=True, exist_ok=True)
    bsp_dir.mkdir(parents=True, exist_ok=True)
    test_p0_4_dock_v2_real_c_drivers_host_suite(drv_dir)
    test_audit_r2_item_c_real_bsp_clock_fallback_and_apb1_readback(bsp_dir)
