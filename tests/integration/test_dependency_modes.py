"""对最小公开副本执行真实 pytest。只改变副本的输入，不读取本机私人归档。"""

from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PACKAGING = "tests/integration/test_m1_readonly_packaging.py"
DRIVERS = "tests/unit/test_m2_dock_v2_host_c.py"
V7 = "hardware/PID_Balance_Car_3MCU_V7/验收/V7-sch.json"


def _run(root: Path, *options: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [
            sys.executable, "-m", "pytest", "-q", "-ra", "--tb=short", "--color=no",
            "-p", "no:cacheprovider", *options,
        ],
        cwd=root,
        capture_output=True,
        encoding="utf-8",
        env={
            **os.environ,
            "PYTEST_DISABLE_PLUGIN_AUTOLOAD": "1",
            "PYTEST_ADDOPTS": "",
            "PYTHONUTF8": "1",
            "PATH": "",
        },
        check=False,
    )


@pytest.fixture
def checkout(tmp_path: Path) -> Path:
    for path in ("tests/conftest.py", PACKAGING, DRIVERS, V7):
        target = tmp_path / path
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / path, target)
    return tmp_path


def test_public_checks_survive_missing_dependencies(checkout: Path) -> None:
    public = f"{PACKAGING}::test_repo_inputs_untouched_and_no_embeddedskills_created"
    optional = [
        f"{PACKAGING}::test_balance_archive_digest",
        f"{DRIVERS}::test_p0_4_dock_v2_real_c_drivers_host_suite",
        f"{DRIVERS}::test_dock_v2_elf",
    ]
    default = _run(checkout, public, *optional)
    assert default.returncode == 0 and "1 passed, 3 skipped" in default.stdout, default
    strict = _run(checkout, "--require-full", public, *optional)
    assert strict.returncode == 1 and "1 passed" in strict.stdout, strict
    for result in (default, strict):
        for name in ("PID_Project_Balance_Car.zip", "clang", "schfirm_dock_v2_f103.elf"):
            assert name in result.stdout, result
    (checkout / V7).write_bytes(b"changed")
    broken = _run(checkout, public)
    assert broken.returncode == 1 and "1 failed" in broken.stdout, broken


@pytest.mark.parametrize("args", [(), ("--require-full",)])
def test_invalid_inputs_are_never_skipped(checkout: Path, args: tuple[str, ...]) -> None:
    archive = checkout / "pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip"
    elf = checkout / "firmware/dock_v2_f103/build/schfirm_dock_v2_f103.elf"
    for path in (archive, elf):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b"not the expected artifact")
    result = _run(
        checkout, *args, f"{PACKAGING}::test_balance_archive_digest", f"{DRIVERS}::test_dock_v2_elf"
    )
    assert result.returncode == 1, result
    assert "skipped" not in result.stdout
    assert "SHA-256" in result.stdout and "ELF" in result.stdout, result

    # Correct magic, machine and a symbol are insufficient when the file is truncated.
    prefix = b"\x7fELF\x01\x01\x01".ljust(16, b"\0") + b"\x02\x00\x28\x00"
    elf.write_bytes(prefix + b"app_selftest_run\0")
    truncated = _run(checkout, *args, f"{DRIVERS}::test_dock_v2_elf")
    assert truncated.returncode == 1 and "ELF32 头" in truncated.stdout, truncated

    for phoff, shoff, reason in ((400, 84, "程序头表"), (52, 400, "节表")):
        tables = struct.pack("<5I6H", 1, 0x08000001, phoff, shoff, 0, 52, 32, 1, 40, 2, 1)
        elf.write_bytes(prefix + tables + bytes(112) + b"app_selftest_run\0")
        broken = _run(checkout, *args, f"{DRIVERS}::test_dock_v2_elf")
        assert broken.returncode == 1 and f"ELF {reason}越界" in broken.stdout, broken


def test_cubemx_e2e_marker_requires_explicit_flag_and_respects_require_full(
    checkout: Path,
) -> None:
    """P3-T6: --require-full must NOT enable cubemx_e2e; explicit flag skips or fails on missing deps."""
    e2e_probe = checkout / "tests/integration/test_e2e_gate_probe.py"
    e2e_probe.parent.mkdir(parents=True, exist_ok=True)
    e2e_probe.write_text(
        "import pytest\n\n"
        "@pytest.mark.cubemx_e2e\n"
        "def test_requires_balance_and_tools(balance_zip, arm_gcc_toolchain, gnu_make_bin):\n"
        "    assert balance_zip.exists()\n",
        encoding="utf-8",
    )
    public = f"{PACKAGING}::test_repo_inputs_untouched_and_no_embeddedskills_created"
    probe = "tests/integration/test_e2e_gate_probe.py"

    # Default run and --require-full must deselect cubemx_e2e without running or failing it.
    for extra in ((), ("--require-full",)):
        res = _run(checkout, *extra, public, probe)
        assert res.returncode == 0, res
        assert "1 passed" in res.stdout and "1 deselected" in res.stdout, res
        assert "skipped" not in res.stdout and "failed" not in res.stdout, res

    # Explicit --run-cubemx-e2e without --require-full skips when local dependencies are missing.
    opt = _run(checkout, "--run-cubemx-e2e", public, probe)
    assert opt.returncode == 0, opt
    assert "1 passed, 1 skipped" in opt.stdout, opt
    assert "PID_Project_Balance_Car.zip" in opt.stdout, opt

    # Explicit --run-cubemx-e2e --require-full fails when local dependencies are missing.
    strict = _run(checkout, "--run-cubemx-e2e", "--require-full", public, probe)
    assert strict.returncode == 1, strict
    assert "1 passed" in strict.stdout and "skipped" not in strict.stdout, strict
    assert ("1 error" in strict.stdout or "1 failed" in strict.stdout), strict
    assert "PID_Project_Balance_Car.zip" in strict.stdout, strict

def test_started_cubemx_e2e_failure_is_never_optional(checkout: Path) -> None:
    """Selecting real tests cannot turn an already-started failure into a dependency skip."""
    probe = checkout / "tests/integration/test_e2e_gate_probe.py"
    probe.parent.mkdir(parents=True, exist_ok=True)
    probe.write_text(
        "import pytest\n\n"
        "@pytest.mark.cubemx_e2e\n"
        "def test_started_generation():\n"
        "    pytest.fail('simulated failure after generator start')\n",
        encoding="utf-8",
    )
    for strict in ((), ("--require-full",)):
        result = _run(checkout, "--run-cubemx-e2e", *strict, str(probe))
        assert result.returncode == 1 and "1 failed" in result.stdout, result
        assert "simulated failure after generator start" in result.stdout
        assert "skipped" not in result.stdout, result
