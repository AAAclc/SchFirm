"""Optional local inputs for the public and full pytest profiles."""

from __future__ import annotations

import hashlib
import os
import re
import shutil
import sys
from collections.abc import Callable
from pathlib import Path
from typing import Never

import pytest

ROOT = Path(__file__).resolve().parents[1]
BALANCE_ZIP = ROOT / "pid/平衡小车资料/che_pid/che_pid/PID_Project_Balance_Car.zip"
BALANCE_SHA256 = "ee20020e9f32d62a8d0faf71d1e50781718c1296696f6d8a385923cdaaf48a48"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--require-full",
        action="store_true",
        help="Fail selected tests if an optional local dependency is missing.",
    )
    parser.addoption(
        "--run-cubemx-e2e",
        action="store_true",
        help=(
            "Explicitly select real STM32CubeMX + Arm GCC balance-car E2E tests "
            "(disabled by default; --require-full does not enable them)."
        ),
    )


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "cubemx_e2e: real STM32CubeMX + Arm GCC balance-car E2E tests (require --run-cubemx-e2e).",
    )


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    if config.getoption("--run-cubemx-e2e"):
        return
    kept: list[pytest.Item] = []
    deselected: list[pytest.Item] = []
    for item in items:
        if "cubemx_e2e" in item.keywords:
            deselected.append(item)
        else:
            kept.append(item)
    if deselected:
        config.hook.pytest_deselected(items=deselected)
        items[:] = kept


@pytest.fixture
def missing_dependency(pytestconfig: pytest.Config) -> Callable[[str], Never]:
    """Only absence is optional. Invalid inputs and tool failures always fail."""
    return pytest.fail if pytestconfig.getoption("--require-full") else pytest.skip


@pytest.fixture
def balance_zip(missing_dependency) -> Path:
    if not BALANCE_ZIP.exists():
        missing_dependency("缺少授权固件 PID_Project_Balance_Car.zip，见 README 分层复测")
    digest = hashlib.sha256(BALANCE_ZIP.read_bytes()).hexdigest()
    assert digest == BALANCE_SHA256, "PID_Project_Balance_Car.zip SHA-256 不匹配"
    return BALANCE_ZIP


@pytest.fixture
def host_cc(missing_dependency) -> str:
    for name in ("clang", "gcc", "cc"):
        if compiler := shutil.which(name):
            return compiler
    missing_dependency("缺少宿主 C 编译器 clang、gcc 或 cc")


def _discover_cubemx_exe() -> Path | None:
    explicit = os.environ.get("STM32CUBEMX_EXE", "").strip()
    if explicit:
        p = Path(explicit)
        if p.is_file():
            return p
    for name in ("STM32CubeMX", "STM32CubeMX.exe"):
        found = shutil.which(name)
        if found:
            return Path(found)
    candidates: list[Path] = []
    if sys.platform == "win32":
        try:
            import winreg

            subkeys = [
                (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
                (
                    winreg.HKEY_LOCAL_MACHINE,
                    r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
                ),
                (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
            ]
            for hive, sub in subkeys:
                try:
                    root = winreg.OpenKey(hive, sub)
                except OSError:
                    continue
                with root:
                    idx = 0
                    while True:
                        try:
                            name = winreg.EnumKey(root, idx)
                        except OSError:
                            break
                        idx += 1
                        try:
                            with winreg.OpenKey(root, name) as k:
                                dname, _ = winreg.QueryValueEx(k, "DisplayName")
                                if "stm32cubemx" not in str(dname).lower():
                                    continue
                                for field in ("InstallLocation", "DisplayIcon", "UninstallString"):
                                    try:
                                        val, _ = winreg.QueryValueEx(k, field)
                                    except OSError:
                                        continue
                                    raw = str(val).strip().strip('"')
                                    m = re.search(r"([A-Za-z]:\\[^\"']+?STM32CubeMX)", raw, re.IGNORECASE)
                                    if m:
                                        base = Path(m.group(1))
                                        candidates.append(
                                            base if base.suffix.lower() == ".exe" else base / "STM32CubeMX.exe"
                                        )
                                    else:
                                        p = Path(raw.split(",")[0].strip().strip('"'))
                                        if p.suffix.lower() == ".exe" and p.name.lower() == "stm32cubemx.exe":
                                            candidates.append(p)
                                        elif p.is_dir():
                                            candidates.append(p / "STM32CubeMX.exe")
                                        elif p.parent.parent.is_dir():
                                            candidates.append(p.parent.parent / "STM32CubeMX.exe")
                        except OSError:
                            continue
        except ImportError:
            pass
        for env_var in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA"):
            base_str = os.environ.get(env_var)
            if base_str:
                candidates.append(
                    Path(base_str) / "STMicroelectronics" / "STM32Cube" / "STM32CubeMX" / "STM32CubeMX.exe"
                )
        for drive in ("C:", "D:", "E:", "F:"):
            if Path(f"{drive}\\").exists():
                for rel in (
                    "STM32\\cubeMX\\STM32CubeMX.exe",
                    "ST\\STM32CubeMX\\STM32CubeMX.exe",
                    "STM32CubeMX\\STM32CubeMX.exe",
                ):
                    candidates.append(Path(f"{drive}\\{rel}"))
    elif sys.platform == "darwin":
        candidates.append(
            Path("/Applications/STMicroelectronics/STM32CubeMX.app/Contents/MacOs/STM32CubeMX")
        )
    else:
        candidates.extend(
            [
                Path.home() / "STM32CubeMX" / "STM32CubeMX",
                Path("/opt/STM32CubeMX/STM32CubeMX"),
                Path("/usr/local/STMicroelectronics/STM32Cube/STM32CubeMX/STM32CubeMX"),
            ]
        )
    for cand in candidates:
        if cand.is_file():
            return cand
    return None


@pytest.fixture
def cubemx_bundle(missing_dependency) -> dict[str, Path]:
    exe = _discover_cubemx_exe()
    if exe is None:
        missing_dependency("缺少本机 STM32CubeMX 可执行程序（可设置 STM32CUBEMX_EXE）")
    java_name = "java.exe" if sys.platform == "win32" else "java"
    bundled_java = exe.parent / "jre" / "bin" / java_name
    if bundled_java.is_file():
        java_exe = bundled_java
    else:
        found_java = shutil.which(java_name)
        if not found_java:
            missing_dependency("缺少运行 STM32CubeMX 所需的 JRE/Java 可执行程序")
        java_exe = Path(found_java)
    return {"exe": exe, "java": java_exe, "root": exe.parent}


@pytest.fixture
def cubemx_db_150(missing_dependency) -> Path:
    db_dir = Path.home() / ".stm32cubemx" / "databases" / "DB.6.0.150"
    if not db_dir.is_dir():
        missing_dependency("缺少兼容数据库 DB.6.0.150（~/.stm32cubemx/databases/DB.6.0.150）")
    return db_dir


@pytest.fixture
def cubemx_fw_f1_186(missing_dependency) -> Path:
    override = os.environ.get("STM32CUBE_F1_186_DIR", "").strip()
    candidates = [
        *([] if not override else [Path(override)]),
        Path.home() / "STM32Cube" / "Repository" / "STM32Cube_FW_F1_V1.8.6",
    ]
    for cand in candidates:
        if cand.is_dir():
            return cand
    missing_dependency("缺少兼容固件库 STM32Cube_FW_F1_V1.8.6（可设置 STM32CUBE_F1_186_DIR）")


@pytest.fixture
def arm_gcc_toolchain(missing_dependency) -> dict[str, Path]:
    tools: dict[str, Path] = {}
    for key, name in (
        ("gcc", "arm-none-eabi-gcc"),
        ("objcopy", "arm-none-eabi-objcopy"),
        ("objdump", "arm-none-eabi-objdump"),
        ("size", "arm-none-eabi-size"),
    ):
        found = shutil.which(name)
        if not found:
            missing_dependency(f"缺少 Arm GNU 工具链组件 {name}")
        tools[key] = Path(found)
    return tools


@pytest.fixture
def gnu_make_bin(missing_dependency) -> Path:
    for name in ("make", "mingw32-make", "gmake"):
        found = shutil.which(name)
        if found:
            return Path(found)
    missing_dependency("缺少 GNU Make（make / mingw32-make / gmake）")
