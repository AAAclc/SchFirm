"""P0-4 & V2 host-compiled C register/driver tests and ELF verification for Dock V2 firmware."""

from __future__ import annotations

import shutil
import struct
import subprocess
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
FW_DIR = REPO_ROOT / "firmware" / "dock_v2_f103"


def test_p0_4_dock_v2_real_c_drivers_host_suite(tmp_path: Path, host_cc: str) -> None:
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
        host_cc,
        "-std=c11",
        "-Wall",
        "-Wextra",
        "-Werror",
        "-Wshadow",
        "-Wstrict-prototypes",
        "-DSCHFIRM_HOST_TEST",
        "-DSCHFIRM_EXPORT_UART_LOGS",
        f"-I{FW_DIR / 'inc'}",
        f"-I{FW_DIR / 'tests'}",
        *(str(s) for s in sources),
        "-o",
        str(exe),
    ]
    comp = subprocess.run(cmd, capture_output=True, text=True, check=False)
    assert comp.returncode == 0, f"Host C compile failed:\nSTDOUT:\n{comp.stdout}\nSTDERR:\n{comp.stderr}"
    assert comp.stderr.strip() == "", f"Unexpected host C compiler warnings:\n{comp.stderr}"

    run = subprocess.run([str(exe)], cwd=tmp_path, capture_output=True, text=True, check=False)
    assert run.returncode == 0, f"Host C test failed:\nSTDOUT:\n{run.stdout}\nSTDERR:\n{run.stderr}"
    for tag in ("P0-4a", "P0-4b", "P0-4c", "P0-4d", "P0-4e", "ALL DOCK V2 HOST C DRIVER TESTS PASSED"):
        assert tag in run.stdout
    for name in ("subset-4.txt", "subset-5.txt", "blocked.txt", "failed.txt"):
        capture = (tmp_path / name).read_bytes().replace(b"\r\n", b"\n")
        assert capture == (REPO_ROOT / "evals/contest/fixtures" / name).read_bytes()


def test_audit_r2_item_c_real_bsp_clock_fallback_and_apb1_readback(
    tmp_path: Path, host_cc: str
) -> None:
    """第二轮复核项 C：直接编译运行真实 bsp_dock_v2.c，核对 5 种时钟回退/正常情形的寄存器反算与上报 APB1."""
    exe = tmp_path / "test_dock_v2_bsp_host.exe"
    sources = [
        FW_DIR / "tests" / "test_dock_v2_bsp_host.c",
        FW_DIR / "src" / "bsp_dock_v2.c",
        FW_DIR / "src" / "drv_i2c_sht30.c",
        FW_DIR / "src" / "drv_can1.c",
    ]
    cmd = [
        host_cc,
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


def test_v2_dock_v2_linker_script() -> None:
    ld_text = (FW_DIR / "linker" / "STM32F103C8Tx_FLASH.ld").read_text(encoding="utf-8")
    assert ".init_array (READONLY)" in ld_text
    assert ".fini_array (READONLY)" in ld_text
    assert ".preinit_array (READONLY)" in ld_text

    cmake_text = (FW_DIR / "CMakeLists.txt").read_text(encoding="utf-8")
    assert "--specs=nosys.specs" not in cmake_text
    assert "--no-warn-rwx-segments" not in cmake_text
    assert "src/syscalls_minimal.c" in cmake_text


def test_dock_v2_elf(missing_dependency) -> None:
    elf_candidates = [
        FW_DIR / "build" / "f103-dock-v2-debug" / "schfirm_dock_v2_f103.elf",
        FW_DIR / "build" / "schfirm_dock_v2_f103.elf",
    ]
    elf_path = next((p for p in elf_candidates if p.exists()), None)
    if elf_path is None:
        missing_dependency("缺少 schfirm_dock_v2_f103.elf，请先构建 Dock V2")

    # Reject truncated input even when the external Arm tools are absent.
    image = elf_path.read_bytes()
    assert len(image) >= 52 and image.startswith(b"\x7fELF\x01\x01\x01"), "无效的 ELF32 头"
    assert image[16:20] == b"\x02\x00\x28\x00", "不是 ARM 可执行 ELF"
    phoff, shoff = struct.unpack_from("<II", image, 28)
    header, phsize, phnum, shsize, shnum, strtab = struct.unpack_from("<6H", image, 40)
    assert header == 52 and (phsize, shsize) == (32, 40), "ELF32 头大小异常"
    assert phnum and header <= phoff <= len(image) - phnum * phsize, "ELF 程序头表越界"
    assert 0 < strtab < shnum and header <= shoff <= len(image) - shnum * shsize, "ELF 节表越界"
    assert b"app_selftest_run\0" in image, "ELF 缺少 Dock V2 自检入口"
    readelf = shutil.which("arm-none-eabi-readelf")
    nm = shutil.which("arm-none-eabi-nm")
    if not readelf or not nm:
        missing_dependency("ELF 核验需要 arm-none-eabi-readelf 和 arm-none-eabi-nm")
    ph = subprocess.run([readelf, "-lW", elf_path], capture_output=True, text=True, check=True)
    assert "RWE" not in ph.stdout and "RWX" not in ph.stdout
    assert "R E" in ph.stdout

    syms = subprocess.run([nm, elf_path], capture_output=True, text=True, check=True)
    names = {line.split()[-1] for line in syms.stdout.splitlines() if line.strip()}
    assert {"main", "Reset_Handler", "app_selftest_run", "bsp_init", "drv_uart1_init"} <= names
    assert names.isdisjoint({"_close", "_lseek", "_read", "_write"})


def test_audit_r3_s11_can_clock_fallback_degraded_bitrate_rejected_in_selftest(
    tmp_path: Path, host_cc: str,
) -> None:
    """第三轮复核 P1 / S11：真实 BSP + CAN1 在 8 MHz / 4 MHz 时钟回退下分离报告回环与配置速率，拒绝误发 500 kbps PASS."""
    drv_dir = tmp_path / "drv"
    bsp_dir = tmp_path / "bsp"
    drv_dir.mkdir(parents=True, exist_ok=True)
    bsp_dir.mkdir(parents=True, exist_ok=True)
    test_p0_4_dock_v2_real_c_drivers_host_suite(drv_dir, host_cc)
    test_audit_r2_item_c_real_bsp_clock_fallback_and_apb1_readback(bsp_dir, host_cc)
