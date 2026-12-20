"""Optional local inputs for the public and full pytest profiles."""

from __future__ import annotations

import hashlib
import shutil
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
