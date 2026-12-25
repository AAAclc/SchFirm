"""Subprocess integration tests for SchFirm read-only capability probing."""

from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[2] / "skills" / "schfirm" / "scripts" / "check_env.py"
CORE_TOOLS = ("schfirm", "stm32cubemx", "arm-none-eabi-gcc", "cmake", "ninja", "openocd")


def _base_env(path_value: str | None = "", **extra: str) -> dict[str, str]:
    env: dict[str, str] = {}
    if os.name == "nt" and "SYSTEMROOT" in os.environ:
        env["SYSTEMROOT"] = os.environ["SYSTEMROOT"]
    if path_value is not None:
        env["PATH"] = path_value
    env.update(extra)
    return env


def _make_fake_tool(directory: Path, name: str, marker: Path) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        filename = (
            name if name.lower().endswith((".cmd", ".bat", ".exe", ".com")) else f"{name}.cmd"
        )
        tool = directory / filename
        tool.write_text(
            f'@echo off\r\necho executed>"{marker}"\r\nexit /b 99\r\n', encoding="utf-8"
        )
    else:
        tool = directory / name
        tool.write_text(
            f"#!/bin/sh\nprintf 'executed\\n' > {shlex.quote(str(marker))}\nexit 99\n",
            encoding="utf-8",
        )
        tool.chmod(0o755)
    return tool


def _run_probe(
    *args: str, env: dict[str, str], cwd: Path
) -> tuple[subprocess.CompletedProcess[str], dict]:
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(SCRIPT), *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"stderr={proc.stderr!r}\nstdout={proc.stdout!r}"
    assert proc.stderr == ""
    data = json.loads(proc.stdout)
    assert isinstance(data, dict)
    return proc, data


def _assert_no_abs_paths(raw: str, *forbidden: str | Path) -> None:
    for item in forbidden:
        assert str(item) not in raw
        if isinstance(item, Path):
            assert item.as_posix() not in raw
    assert not re.search(r"[A-Za-z]:[\\/]", raw)
    assert not re.search(r"\\\\[A-Za-z0-9_.-]+\\", raw)
    assert not re.search(
        r'(?:^|[\s"\'])/(?:usr|opt|home|Users|tmp|var|etc|Applications|bin|sbin|private|mnt)\b',
        raw,
    )


@pytest.mark.parametrize("path_value", ["", None])
def test_empty_and_unset_path_isolated(tmp_path: Path, path_value: str | None) -> None:
    proc, data = _run_probe("--path-only", env=_base_env(path_value), cwd=tmp_path)

    assert data["standalone"] is True
    assert data["read_only"] is True
    assert data["hardware_enumerated"] is False
    assert data["probe_mode"] == "path_only"
    assert data["verified"] == {"tool_launch": False, "sdk_and_packs": False, "hardware": False}
    assert "unverified" in data["status_semantics"]["FOUND"].lower()

    for name in CORE_TOOLS:
        info = data["tools"][name]
        assert info["status"] == "NOT_FOUND"
        assert info["source"] is None
        assert info["launch_verified"] is False
        assert info["fallback"]
        assert info["optional_install"]

    assert data["summary"]["found"] == []
    assert set(CORE_TOOLS).issubset(set(data["summary"]["missing"]))
    assert data["companions_required"] is False
    _assert_no_abs_paths(proc.stdout, tmp_path, SCRIPT, SCRIPT.parent)


def test_cwd_fake_tools_never_counted_as_in_path(tmp_path: Path) -> None:
    marker = tmp_path / "cwd_ran.marker"
    for cmd in ("schfirm", "STM32CubeMX", "arm-none-eabi-gcc", "cmake", "ninja", "openocd"):
        _make_fake_tool(tmp_path, cmd, marker)

    other_empty = tmp_path / "empty_bin"
    other_empty.mkdir()

    for path_value in ("", ".", str(other_empty)):
        proc, data = _run_probe("--path-only", env=_base_env(path_value), cwd=tmp_path)
        for name in CORE_TOOLS:
            assert data["tools"][name]["status"] == "NOT_FOUND"
            assert data["tools"][name]["source"] is None
        assert not marker.exists()
        _assert_no_abs_paths(proc.stdout, tmp_path, other_empty)


def test_fake_tools_on_path_found_without_execution(tmp_path: Path) -> None:
    fake_bin = tmp_path / "tools with spaces"
    marker = tmp_path / "path_ran.marker"
    present = ("schfirm", "arm-none-eabi-gcc", "cmake", "ninja", "openocd")
    for cmd in present:
        _make_fake_tool(fake_bin, cmd, marker)

    proc, data = _run_probe("--path-only", env=_base_env(str(fake_bin)), cwd=tmp_path)

    for name in present:
        info = data["tools"][name]
        assert info["status"] == "FOUND"
        assert info["source"] == "path"
        assert info["launch_verified"] is False

    assert data["tools"]["stm32cubemx"]["status"] == "NOT_FOUND"
    assert data["verified"] == {"tool_launch": False, "sdk_and_packs": False, "hardware": False}
    assert not marker.exists()
    _assert_no_abs_paths(proc.stdout, tmp_path, fake_bin, "tools with spaces")


def test_explicit_cubemx_with_spaces_found_without_execution_or_path_leak(tmp_path: Path) -> None:
    cubemx_dir = tmp_path / "STM32 Cube MX" / "bin dir"
    marker = tmp_path / "cubemx_ran.marker"
    fake_cubemx = _make_fake_tool(cubemx_dir, "STM32CubeMX", marker)

    for target in (fake_cubemx, cubemx_dir):
        proc, data = _run_probe(
            "--path-only",
            "--cubemx",
            str(target),
            env=_base_env(""),
            cwd=tmp_path,
        )
        assert data["options"] == {"path_only": True, "cubemx_explicit": True}
        assert data["tools"]["stm32cubemx"]["status"] == "FOUND"
        assert data["tools"]["stm32cubemx"]["source"] == "explicit"
        assert data["tools"]["stm32cubemx"]["launch_verified"] is False
        for name in CORE_TOOLS:
            if name != "stm32cubemx":
                assert data["tools"][name]["status"] == "NOT_FOUND"
        assert not marker.exists()
        _assert_no_abs_paths(proc.stdout, tmp_path, cubemx_dir, fake_cubemx, "STM32 Cube MX")


def test_explicit_cubemx_missing_path_with_spaces_not_leaked(tmp_path: Path) -> None:
    missing = tmp_path / "missing cube mx dir" / "STM32CubeMX.exe"
    proc, data = _run_probe(
        "--path-only", "--cubemx", str(missing), env=_base_env(""), cwd=tmp_path
    )

    info = data["tools"]["stm32cubemx"]
    assert info["status"] == "NOT_FOUND"
    assert info["source"] is None
    assert "note" in info
    _assert_no_abs_paths(proc.stdout, tmp_path, missing, "missing cube mx dir")


def test_non_executable_files_and_directories_are_ignored(tmp_path: Path) -> None:
    fake_bin = tmp_path / "bin"
    fake_bin.mkdir()
    (fake_bin / ("cmake.exe" if os.name == "nt" else "cmake")).mkdir()
    if os.name == "nt":
        (fake_bin / "ninja.txt").write_text("not executable", encoding="utf-8")
    else:
        non_exec = fake_bin / "ninja"
        non_exec.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
        non_exec.chmod(0o644)

    _, data = _run_probe("--path-only", env=_base_env(str(fake_bin)), cwd=tmp_path)
    assert data["tools"]["cmake"]["status"] == "NOT_FOUND"
    assert data["tools"]["ninja"]["status"] == "NOT_FOUND"


def test_common_location_discovery_respects_path_only(tmp_path: Path) -> None:
    if os.name == "nt":
        pf = tmp_path / "Program Files Custom"
        fake = pf / "STMicroelectronics" / "STM32Cube" / "STM32CubeMX" / "STM32CubeMX.exe"
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_bytes(b"fake-binary-never-run")
        env = _base_env("", ProgramFiles=str(pf))
        forbidden = (tmp_path, pf, fake)
    elif sys.platform == "darwin":
        home = tmp_path / "Home Dir"
        fake = (
            home
            / "Applications"
            / "STMicroelectronics"
            / "STM32CubeMX.app"
            / "Contents"
            / "MacOs"
            / "STM32CubeMX"
        )
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
        fake.chmod(0o755)
        env = _base_env("", HOME=str(home))
        forbidden = (tmp_path, home, fake)
    else:
        home = tmp_path / "Home Dir"
        fake = home / "STM32CubeMX" / "STM32CubeMX"
        fake.parent.mkdir(parents=True, exist_ok=True)
        fake.write_text("#!/bin/sh\nexit 99\n", encoding="utf-8")
        fake.chmod(0o755)
        env = _base_env("", HOME=str(home))
        forbidden = (tmp_path, home, fake)

    proc_std, data_std = _run_probe(env=env, cwd=tmp_path)
    assert data_std["probe_mode"] == "standard"
    assert data_std["tools"]["stm32cubemx"]["status"] == "FOUND"
    assert data_std["tools"]["stm32cubemx"]["source"] == "common_location"
    assert data_std["tools"]["stm32cubemx"]["launch_verified"] is False
    _assert_no_abs_paths(proc_std.stdout, *forbidden)

    proc_iso, data_iso = _run_probe("--path-only", env=env, cwd=tmp_path)
    assert data_iso["probe_mode"] == "path_only"
    assert data_iso["tools"]["stm32cubemx"]["status"] == "NOT_FOUND"
    assert data_iso["tools"]["stm32cubemx"]["source"] is None
    _assert_no_abs_paths(proc_iso.stdout, *forbidden)


def _make_version_tool(
    directory: Path, name: str, marker: Path, *, stdout_line: str = "", exit_code: int = 0
) -> Path:
    directory.mkdir(parents=True, exist_ok=True)
    if os.name == "nt":
        filename = (
            name if name.lower().endswith((".cmd", ".bat", ".exe", ".com")) else f"{name}.cmd"
        )
        tool = directory / filename
        lines = [
            "@echo off",
            f'echo run>>"{marker}"',
        ]
        if stdout_line:
            lines.append(f"echo {stdout_line}")
        lines.append(f"exit /b {exit_code}")
        tool.write_text("\r\n".join(lines) + "\r\n", encoding="utf-8")
    else:
        tool = directory / name
        lines = [
            "#!/bin/sh",
            f"printf 'run\\n' >> {shlex.quote(str(marker))}",
        ]
        if stdout_line:
            lines.append(f"printf '%s\\n' {shlex.quote(stdout_line)}")
        lines.append(f"exit {exit_code}")
        tool.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tool.chmod(0o755)
    return tool


def test_mingw32_make_and_gcc_companions_detected_with_states(tmp_path: Path) -> None:
    fake_bin = tmp_path / "toolchain bin"
    marker = tmp_path / "never_run.marker"
    for cmd in (
        "mingw32-make",
        "arm-none-eabi-gcc",
        "arm-none-eabi-objcopy",
        "arm-none-eabi-objdump",
        "arm-none-eabi-size",
    ):
        _make_fake_tool(fake_bin, cmd, marker)

    proc, data = _run_probe("--path-only", env=_base_env(str(fake_bin)), cwd=tmp_path)
    assert not marker.exists()

    make_info = data["tools"]["make"]
    assert make_info["status"] == "FOUND"
    assert make_info["state"] == "discoverable"
    assert make_info["source"] == "path"
    assert make_info["matched_command"] == "mingw32-make"
    assert make_info["end_to_end_verified"] is False

    gcc_info = data["tools"]["arm-none-eabi-gcc"]
    assert gcc_info["status"] == "FOUND"
    assert gcc_info["state"] == "discoverable"
    assert gcc_info["companions"] == {
        "objcopy": True,
        "objdump": True,
        "size": True,
        "readelf": False,
    }
    assert gcc_info["end_to_end_verified"] is False
    _assert_no_abs_paths(proc.stdout, tmp_path, fake_bin)


def test_clt_ide_and_firmware_discovery_respects_path_only(tmp_path: Path) -> None:
    clt_root = tmp_path / "ST" / "STM32CubeCLT_1.18.0"
    gcc_bin = clt_root / "GNU-tools-for-STM32" / "bin"
    marker = tmp_path / "bundle_never_run.marker"
    _make_fake_tool(gcc_bin, "arm-none-eabi-gcc", marker)
    _make_fake_tool(gcc_bin, "arm-none-eabi-objcopy", marker)

    home = tmp_path / "user home"
    fw_pkg = home / "STM32Cube" / "Repository" / "STM32Cube_FW_F1_V1.8.6"
    (fw_pkg / "Drivers" / "CMSIS").mkdir(parents=True)
    (fw_pkg / "Drivers" / "CMSIS" / "cmsis_version.h").write_text("#define __CMSIS_VERSION 5\n", encoding="utf-8")
    db_dir = home / ".stm32cubemx" / "databases" / "DB.6.0.150"
    db_dir.mkdir(parents=True)

    env_home = {"USERPROFILE": str(home)} if os.name == "nt" else {"HOME": str(home)}
    env = _base_env("", STM32CUBECLT_DIR=str(clt_root), **env_home)

    proc_std, data_std = _run_probe(env=env, cwd=tmp_path)
    assert not marker.exists()
    assert data_std["tools"]["stm32cubeclt"]["status"] == "FOUND"
    assert data_std["tools"]["stm32cubeclt"]["state"] == "installed"
    assert data_std["tools"]["arm-none-eabi-gcc"]["status"] == "FOUND"
    assert data_std["tools"]["arm-none-eabi-gcc"]["state"] == "discoverable"
    assert data_std["tools"]["arm-none-eabi-gcc"]["source"] == "clt_bundle"

    fw_info = data_std["tools"]["stm32cube_firmware"]
    assert fw_info["status"] == "FOUND"
    assert fw_info["state"] == "installed"
    assert fw_info["end_to_end_verified"] is False
    assert any(
        p["family"] == "F1" and p["version"] == "1.8.6" and p["has_drivers"] is True
        for p in fw_info["packages"]
    )
    assert "DB.6.0.150" in fw_info["databases"]
    _assert_no_abs_paths(proc_std.stdout, tmp_path, clt_root, home)

    # --path-only must skip system install locations and home repositories.
    proc_iso, data_iso = _run_probe("--path-only", env=_base_env("", **env_home), cwd=tmp_path)
    assert data_iso["tools"]["stm32cubeclt"]["state"] == "not_found"
    assert data_iso["tools"]["stm32cube_firmware"]["state"] == "not_found"
    assert data_iso["tools"]["stm32cubeide"]["state"] == "not_found"
    _assert_no_abs_paths(proc_iso.stdout, tmp_path, home)


def test_cubemx_version_mismatch_detection_without_execution(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import importlib.util

    monkeypatch.setattr(sys, "dont_write_bytecode", True)
    spec = importlib.util.spec_from_file_location("schfirm_check_env", SCRIPT)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    mx_dir = tmp_path / "STM32CubeMX"
    (mx_dir / "db").mkdir(parents=True)
    (mx_dir / "db" / "package.xml").write_text(
        '<Package DBVersion="2.0"><PackDescription Release="DB.6.0.180"/></Package>\n',
        encoding="utf-8",
    )
    marker = tmp_path / "mx_ran.marker"
    mx_exe = _make_fake_tool(mx_dir, "STM32CubeMX", marker)

    monkeypatch.setattr(mod, "_read_binary_version", lambda p: "6.18.0-RC3")
    monkeypatch.setattr(
        mod,
        "_read_windows_uninstall_entries",
        lambda: [
            {
                "key": "STM32CubeMX",
                "display_name": "STM32CubeMX",
                "display_version": "6.15.0",
                "install_location": str(mx_dir),
                "display_icon": str(mx_exe),
            }
        ],
    )
    report = mod.probe(cubemx=str(mx_exe), path_only=False)
    mx = report["tools"]["stm32cubemx"]
    assert not marker.exists()
    assert mx["state"] == "discoverable"
    assert mx["registered_version"] == "6.15.0"
    assert mx["binary_version"] == "6.18.0-RC3"
    assert mx["bundled_db_version"] == "DB.6.0.180"
    assert mx["version_mismatch"] is True
    assert mx["end_to_end_verified"] is False
    _assert_no_abs_paths(json.dumps(report), tmp_path, mx_dir, mx_exe)


def test_verify_launch_cli_ok_vs_failed_and_gui_never_launched_by_default(tmp_path: Path) -> None:
    fake_bin = tmp_path / "probe bin"
    gcc_marker = tmp_path / "gcc.log"
    bad_marker = tmp_path / "bad_cmake.log"
    mx_marker = tmp_path / "mx.log"

    _make_version_tool(
        fake_bin,
        "arm-none-eabi-gcc",
        gcc_marker,
        stdout_line="arm-none-eabi-gcc (GNU Arm) 13.3.1 20240614",
        exit_code=0,
    )
    _make_version_tool(
        fake_bin,
        "mingw32-make",
        gcc_marker,
        stdout_line="GNU Make 4.4.1",
        exit_code=0,
    )
    _make_version_tool(
        fake_bin,
        "cmake",
        bad_marker,
        stdout_line="fatal error",
        exit_code=99,
    )
    mx_exe = _make_version_tool(
        tmp_path / "mx dir",
        "STM32CubeMX",
        mx_marker,
        stdout_line="6.18.0",
        exit_code=0,
    )

    proc, data = _run_probe(
        "--path-only",
        "--verify-launch",
        "--cubemx",
        str(mx_exe),
        env=_base_env(str(fake_bin)),
        cwd=tmp_path,
    )
    # CLI tools verified; GUI tool NOT launched without --probe-gui
    assert not mx_marker.exists()
    assert data["tools"]["stm32cubemx"]["state"] == "discoverable"
    assert data["tools"]["stm32cubemx"]["launch_verified"] is False

    assert data["tools"]["arm-none-eabi-gcc"]["state"] == "executable"
    assert data["tools"]["arm-none-eabi-gcc"]["launch_verified"] is True
    assert data["tools"]["arm-none-eabi-gcc"]["end_to_end_verified"] is False
    assert data["tools"]["arm-none-eabi-gcc"]["launch_probe"]["kind"] == "ok"

    assert data["tools"]["make"]["state"] == "executable"
    assert data["tools"]["make"]["launch_verified"] is True

    # Failed probe keeps discoverable state and runs exactly once (no retry storm)
    assert data["tools"]["cmake"]["state"] == "discoverable"
    assert data["tools"]["cmake"]["launch_verified"] is False
    assert data["tools"]["cmake"]["launch_probe"]["attempted"] is True
    assert len(bad_marker.read_text(encoding="utf-8").splitlines()) == 1
    _assert_no_abs_paths(proc.stdout, tmp_path, fake_bin, mx_exe)


def test_mixed_capabilities_do_not_imply_execution(tmp_path: Path) -> None:
    # 1. All external tools missing -> T1
    _, data_t1 = _run_probe("--path-only", env=_base_env(""), cwd=tmp_path)
    assert data_t1["capability_tier"] == "T1"
    assert data_t1["capabilities"]["static_check"]["status"] == "ready"
    assert data_t1["capabilities"]["cubemx_generate"]["status"] == "missing"
    assert data_t1["capabilities"]["build_existing_source"]["status"] == "missing"
    assert data_t1["capabilities"]["hardware_ops"]["status"] != "ready"

    # 2. Fake CubeMX candidate only (unlaunched, no DB/FW) -> NOT ready, NOT T2!
    mx_marker = tmp_path / "mx_only.marker"
    mx_exe = _make_fake_tool(tmp_path / "fake_mx", "STM32CubeMX", mx_marker)
    _, data_fake_mx = _run_probe(
        "--path-only",
        "--cubemx",
        str(mx_exe),
        env=_base_env(""),
        cwd=tmp_path,
    )
    assert not mx_marker.exists()
    assert data_fake_mx["capabilities"]["cubemx_generate"]["status"] != "ready"
    assert data_fake_mx["capability_tier"] == "mixed"

    # 3. Working build toolchain WITHOUT CubeMX -> mixed, build_existing_source is ready!
    build_bin = tmp_path / "build_only"
    build_marker = tmp_path / "build.log"
    _make_version_tool(
        build_bin, "arm-none-eabi-gcc", build_marker, stdout_line="arm-none-eabi-gcc 13.3.1"
    )
    _make_version_tool(build_bin, "mingw32-make", build_marker, stdout_line="GNU Make 4.4.1")
    _, data_build = _run_probe(
        "--path-only", "--verify-launch", env=_base_env(str(build_bin)), cwd=tmp_path
    )
    assert data_build["capabilities"]["cubemx_generate"]["status"] == "missing"
    assert data_build["capabilities"]["build_existing_source"]["status"] == "ready"
    assert data_build["capability_tier"] == "mixed"

    # 4. CubeMX discovered but required DB/FW missing -> cubemx_generate blocked!
    _, data_missing_db = _run_probe(
        "--path-only",
        "--cubemx",
        str(mx_exe),
        "--target-db",
        "DB.6.0.150",
        "--target-fw",
        "STM32Cube FW_F1 V1.8.6",
        env=_base_env(""),
        cwd=tmp_path,
    )
    assert data_missing_db["capabilities"]["cubemx_generate"]["status"] == "blocked"
    reasons = " ".join(data_missing_db["capabilities"]["cubemx_generate"]["reasons"])
    assert "missing_matching_db" in reasons
    assert "missing_matching_firmware" in reasons
    assert data_missing_db["capability_tier"] == "mixed"


def test_r1_p1_01_probe_evidence(tmp_path: Path) -> None:
    """R1-P1-01：空输出假 CubeMX、缺 Drivers/ 的空固件目录、退出码 7 配套工具均不得抬高能力等级."""
    # 1. Fake CubeMX exiting 0 with EMPTY stdout + empty FW dir (missing Drivers/) -> NOT executable, NOT ready, NOT T2!
    mx_dir = tmp_path / "empty_mx"
    mx_marker = tmp_path / "empty_mx.log"
    mx_exe = _make_version_tool(mx_dir, "STM32CubeMX", mx_marker, stdout_line="", exit_code=0)
    fw_root = tmp_path / "fw_repo"
    (fw_root / "STM32Cube_FW_F1_V1.8.6").mkdir(parents=True)  # NO Drivers/ directory!

    _, d_empty = _run_probe(
        "--path-only",
        "--cubemx",
        str(mx_exe),
        "--fw-dir",
        str(fw_root),
        "--verify-launch",
        "--probe-gui",
        env=_base_env(""),
        cwd=tmp_path,
    )
    assert mx_marker.exists()
    assert d_empty["tools"]["stm32cubemx"]["state"] != "executable", d_empty["tools"]["stm32cubemx"]
    assert d_empty["tools"]["stm32cubemx"]["launch_verified"] is False
    assert d_empty["capabilities"]["cubemx_generate"]["status"] != "ready", d_empty["capabilities"]
    assert d_empty["capability_tier"] != "T2"
    assert d_empty["tools"]["stm32cubemx"]["end_to_end_verified"] is False

    # 2. Fake CubeMX printing unrelated output ("hello world") -> unexpected_output, NOT executable!
    mx_wrong_marker = tmp_path / "wrong_mx.log"
    mx_wrong = _make_version_tool(
        tmp_path / "wrong_mx", "STM32CubeMX", mx_wrong_marker, stdout_line="hello world", exit_code=0
    )
    _, d_wrong = _run_probe(
        "--path-only",
        "--cubemx",
        str(mx_wrong),
        "--verify-launch",
        "--probe-gui",
        env=_base_env(""),
        cwd=tmp_path,
    )
    assert d_wrong["tools"]["stm32cubemx"]["state"] != "executable"
    assert d_wrong["capabilities"]["cubemx_generate"]["status"] == "blocked"

    # 3. Working CubeMX identity + empty FW dir without Drivers/ -> NOT ready (blocked/candidate, not T2)!
    mx_ok_marker = tmp_path / "ok_mx.log"
    mx_ok = _make_version_tool(
        tmp_path / "ok_mx",
        "STM32CubeMX",
        mx_ok_marker,
        stdout_line="STM32CubeMX 6.15.0",
        exit_code=0,
    )
    _, d_nofw = _run_probe(
        "--path-only",
        "--cubemx",
        str(mx_ok),
        "--fw-dir",
        str(fw_root),
        "--verify-launch",
        "--probe-gui",
        env=_base_env(""),
        cwd=tmp_path,
    )
    assert d_nofw["capabilities"]["cubemx_generate"]["status"] != "ready", d_nofw["capabilities"]
    assert d_nofw["capability_tier"] != "T2"

    # 4. Working GCC + Make, but companion objcopy/objdump/size exit with code 7 -> artifact_inspect MUST NOT be ready!
    tc_bin = tmp_path / "tc_bin"
    tc_marker = tmp_path / "tc.log"
    _make_version_tool(tc_bin, "arm-none-eabi-gcc", tc_marker, stdout_line="arm-none-eabi-gcc 13.3.1", exit_code=0)
    _make_version_tool(tc_bin, "mingw32-make", tc_marker, stdout_line="GNU Make 4.4.1", exit_code=0)
    _make_version_tool(tc_bin, "arm-none-eabi-objcopy", tc_marker, stdout_line="broken", exit_code=7)
    _make_version_tool(tc_bin, "arm-none-eabi-objdump", tc_marker, stdout_line="GNU objdump 2.42", exit_code=0)
    _make_version_tool(tc_bin, "arm-none-eabi-size", tc_marker, stdout_line="GNU size 2.42", exit_code=0)

    # Without --verify-launch: zero execution, artifact_inspect is candidate (never ready)
    _, d_no_probe = _run_probe("--path-only", env=_base_env(str(tc_bin)), cwd=tmp_path)
    assert not tc_marker.exists()
    assert d_no_probe["capabilities"]["artifact_inspect"]["status"] == "candidate"

    # With --verify-launch: objcopy fails with rc=7 -> artifact_inspect blocked (NOT ready!), build still ready
    _, d_bad_art = _run_probe("--path-only", "--verify-launch", env=_base_env(str(tc_bin)), cwd=tmp_path)
    assert d_bad_art["capabilities"]["build_existing_source"]["status"] == "ready"
    assert d_bad_art["capabilities"]["artifact_inspect"]["status"] == "blocked", d_bad_art["capabilities"]

    # 5. Positive control: GCC + Make + objcopy/objdump/size all exit 0 with valid GNU identity -> artifact_inspect ready!
    _make_version_tool(tc_bin, "arm-none-eabi-objcopy", tc_marker, stdout_line="GNU objcopy 2.42", exit_code=0)
    _, d_good_art = _run_probe("--path-only", "--verify-launch", env=_base_env(str(tc_bin)), cwd=tmp_path)
    assert d_good_art["capabilities"]["artifact_inspect"]["status"] == "ready", d_good_art["capabilities"]


def test_r1_b3_p1_01_empty_drivers_dir(tmp_path: Path) -> None:
    """R1 Batch 3 P1-01：仅有空 Drivers/ 目录（0 源码/头文件）的固件包不得判 has_drivers=True 或 cubemx_generate=ready."""
    mx_bin = tmp_path / "mx_ok"
    marker = tmp_path / "mx_ok.log"
    _make_version_tool(mx_bin, "STM32CubeMX", marker, stdout_line="STM32CubeMX 6.18.0", exit_code=0)
    mx_exe = next(mx_bin.iterdir())

    fw_root = tmp_path / "fw_empty_drv"
    empty_drv = fw_root / "STM32Cube_FW_F1_V1.8.6" / "Drivers" / "STM32F1xx_HAL_Driver" / "Inc"
    empty_drv.mkdir(parents=True)  # Empty Drivers/ tree — ZERO .h/.c files!

    _, d_empty = _run_probe(
        "--path-only", "--verify-launch", "--probe-gui",
        "--cubemx", str(mx_exe), "--fw-dir", str(fw_root),
        "--target-fw", "STM32Cube FW_F1 V1.8.6",
        env=_base_env(""), cwd=tmp_path,
    )
    fw_info = d_empty["tools"]["stm32cube_firmware"]
    assert fw_info["packages"][0]["has_drivers"] is False, fw_info
    assert fw_info["state"] == "not_found", fw_info
    assert d_empty["capabilities"]["cubemx_generate"]["status"] != "ready", d_empty["capabilities"]

    # Adding an actual HAL header file makes Drivers/ usable -> has_drivers=True, state=installed, ready!
    (empty_drv / "stm32f1xx_hal.h").write_text("/* HAL */\n", encoding="utf-8")
    _, d_ok = _run_probe(
        "--path-only", "--verify-launch", "--probe-gui",
        "--cubemx", str(mx_exe), "--fw-dir", str(fw_root),
        "--target-fw", "STM32Cube FW_F1 V1.8.6",
        env=_base_env(""), cwd=tmp_path,
    )
    assert d_ok["tools"]["stm32cube_firmware"]["packages"][0]["has_drivers"] is True
    assert d_ok["tools"]["stm32cube_firmware"]["state"] == "installed"
    assert d_ok["capabilities"]["cubemx_generate"]["status"] == "ready", d_ok["capabilities"]
