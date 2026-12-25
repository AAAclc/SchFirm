#!/usr/bin/env python3
"""Read-only environment capability probe for the standalone SchFirm skill."""

from __future__ import annotations

import argparse
import json
import os
import plistlib
import re
import subprocess
import sys
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

TOOLS: tuple[tuple[str, tuple[str, ...], str, str], ...] = (
    (
        "schfirm",
        ("schfirm",),
        "Review text exports and source files directly. No companion skills required.",
        "Optional: install the schfirm CLI onto PATH.",
    ),
    (
        "stm32cubemx",
        ("STM32CubeMX", "stm32cubemx"),
        "Review or draft configuration changes on a copy. CubeMX generation remains unverified.",
        "Optional: install STM32CubeMX and add it to PATH or pass --cubemx <executable>.",
    ),
    (
        "stm32cubeide",
        ("stm32cubeide", "stm32cubeidec"),
        "Use Makefile/CMake CLI builds or inspect .cproject/.ioc directly without CubeIDE.",
        "Optional: install STM32CubeIDE and add it to PATH or pass --cubeide <path>.",
    ),
    (
        "stm32cubeclt",
        (),
        "Use standalone Arm GNU Toolchain, CMake, Ninja, and programmer binaries on PATH.",
        "Optional: install STM32CubeCLT or set STM32CUBECLT_DIR.",
    ),
    (
        "arm-none-eabi-gcc",
        ("arm-none-eabi-gcc",),
        "Degrade to non-compiling work (config, codegen, static review) until a cross-compiler is installed.",
        "Optional: install Arm GNU Toolchain (arm-none-eabi-gcc) or STM32CubeCLT onto PATH.",
    ),
    (
        "cmake",
        ("cmake",),
        "Degrade to Makefiles, vendor IDE projects, or direct compiler build scripts.",
        "Optional: install CMake or STM32CubeCLT onto PATH.",
    ),
    (
        "ninja",
        ("ninja",),
        "Degrade to CMake Makefiles generator (using make) or an IDE build backend.",
        "Optional: install Ninja or STM32CubeCLT onto PATH.",
    ),
    (
        "openocd",
        ("openocd",),
        "Keep hardware steps pending until a suitable probe and permission are available.",
        "Optional: install OpenOCD or an alternative flasher onto PATH.",
    ),
    (
        "make",
        ("make", "mingw32-make", "gmake"),
        "Not needed if Ninja is used; otherwise use Ninja or an IDE build backend.",
        "Optional: install GNU Make (make or mingw32-make) onto PATH for Makefile fallback builds.",
    ),
    (
        "stm32_programmer_cli",
        ("STM32_Programmer_CLI",),
        "Not needed if OpenOCD is used; degrade to build-only output when no flasher is available.",
        "Optional: install STM32CubeProgrammer onto PATH for CLI flashing.",
    ),
    (
        "stm32cube_firmware",
        (),
        "Use existing Drivers/ in the project copy if present; CubeMX regeneration requires matching FW packs.",
        "Optional: install matching STM32Cube firmware package into ~/STM32Cube/Repository or pass --fw-dir.",
    ),
)

_WIN_DEFAULT_EXTS = (".com", ".exe", ".bat", ".cmd")
_GUI_TOOLS = frozenset({"stm32cubemx", "stm32cubeide"})
_EXTERNAL_TOOL_KEYS = (
    "stm32cubemx",
    "stm32cubeide",
    "stm32cubeclt",
    "arm-none-eabi-gcc",
    "cmake",
    "ninja",
    "openocd",
    "make",
    "stm32_programmer_cli",
    "stm32cube_firmware",
)
_CLI_PROBES: dict[str, tuple[list[str], re.Pattern[str]]] = {
    "schfirm": (["--help"], re.compile(r"(?i)schfirm|read-netlist")),
    "stm32cubemx": (["--version"], re.compile(r"(?i)stm32cubemx|microxplorer|stmicroelectronics|db\.\d+\.\d+")),
    "stm32cubeide": (["--version"], re.compile(r"(?i)stm32cubeide|eclipse|stmicroelectronics")),
    "arm-none-eabi-gcc": (["--version"], re.compile(r"(?i)gcc|arm-none-eabi")),
    "arm-none-eabi-objcopy": (["--version"], re.compile(r"(?i)gnu\s+objcopy|binutils|objcopy")),
    "arm-none-eabi-objdump": (["--version"], re.compile(r"(?i)gnu\s+objdump|binutils|objdump")),
    "arm-none-eabi-size": (["--version"], re.compile(r"(?i)gnu\s+size|binutils|size")),
    "arm-none-eabi-readelf": (["--version"], re.compile(r"(?i)gnu\s+readelf|binutils|readelf")),
    "cmake": (["--version"], re.compile(r"(?i)cmake version")),
    "ninja": (["--version"], re.compile(r"^\d+\.\d+")),
    "openocd": (["--version"], re.compile(r"(?i)open on-chip debugger|openocd")),
    "make": (["--version"], re.compile(r"(?i)gnu make|make")),
    "stm32_programmer_cli": (["--version"], re.compile(r"(?i)stm32cubeprogrammer|version")),
}
_PERM_CODES = frozenset({-1073741790, 3221225506, -2147024891, 2147942405})
_LOADER_CODES = frozenset(
    {-1073741207, 3221226089, -1073741502, 3221225794, -1073741515, 3221225781}
)
_PERM_RE = re.compile(
    r"(?i)access is denied|status_access_denied|e_accessdenied|unauthorized|permission denied"
)
_LOADER_RE = re.compile(
    r"(?i)illegal system dll relocation|status_dll_init_failed|status_dll_not_found|0xc0000269|0xc0000142|0xc0000135"
)
_FW_NAME_RE = re.compile(
    r"^STM32Cube[_ ]FW[_ ]([A-Za-z0-9]+)[_ ]V?([0-9]+(?:\.[0-9]+)*)$", re.IGNORECASE
)
_FW_ENV_VARS = (
    "STM32CUBE_FW_DIR",
    "STM32CUBE_REPOSITORY",
    "STM32CUBE_F1_DIR",
    "STM32CUBE_F4_DIR",
    "STM32CUBE_F7_DIR",
    "STM32CUBE_G0_DIR",
    "STM32CUBE_G4_DIR",
    "STM32CUBE_H7_DIR",
    "STM32CUBE_L4_DIR",
    "STM32CUBE_U5_DIR",
)
_QUOTED_PATH_SCRUB_RE = re.compile(
    r'(?i)(["\'])(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/][^"\'\r\n]+|(?:\\\\|(?<!:)//)[A-Za-z0-9_.-]+[/\\][^"\'\r\n]+|/(?:usr|opt|home|Users|tmp|var|etc|Applications|bin|sbin|private|mnt|Volumes|root|srv|data|work|workspace|builds|projects|cygdrive|media|run|lib)/[^"\'\r\n]*)\1'
)
_ABS_PATH_SCRUB_RE = re.compile(
    r"(?i)(?:(?<![A-Za-z0-9_])[A-Za-z]:[\\/]|(?:\\\\|(?<!:)//)[A-Za-z0-9_.-]+[/\\]|(?:^|(?<=[\s'\"=(,]))/(?:usr|opt|home|Users|tmp|var|etc|Applications|bin|sbin|private|mnt|Volumes|root|srv|data|work|workspace|builds|projects|cygdrive|media|run|lib)/)(?:[^\s\"'<>|,;)}\]]+(?:\s+[^\s\"'<>|,;)}\]]*[\\/][^\s\"'<>|,;)}\]]*)*)"
)
_TARGET_DB_SAFE_RE = re.compile(r"^DB\.[0-9]+(?:\.[0-9]+)*$")


def _pathext() -> tuple[str, ...]:
    if os.name != "nt":
        return ("",)
    raw = os.environ.get("PATHEXT", "")
    exts = tuple(
        dict.fromkeys(e.strip().lower() for e in raw.split(os.pathsep) if e.strip().startswith("."))
    )
    return exts or _WIN_DEFAULT_EXTS


def _path_dirs() -> list[Path]:
    raw = os.environ.get("PATH") or ""
    entries = (i.strip().strip('"') if os.name == "nt" else i for i in raw.split(os.pathsep))
    return [p for e in entries if e and (p := Path(e)).is_absolute()]


def _user_home() -> Path | None:
    keys = ("USERPROFILE", "HOME") if os.name == "nt" else ("HOME",)
    for k in keys:
        val = os.environ.get(k, "").strip().strip('"')
        if val:
            p = Path(val)
            if p.is_absolute():
                return p
    return None


def _is_exec_file(path: Path, exts: tuple[str, ...]) -> bool:
    try:
        return (
            path.is_file()
            and path.stat().st_size > 0
            and ((path.suffix.lower() in exts) if os.name == "nt" else os.access(path, os.X_OK))
        )
    except OSError:
        return False


def _find_in_path_detail(
    names: tuple[str, ...], dirs: list[Path], exts: tuple[str, ...]
) -> tuple[Path, str] | None:
    for d in dirs:
        for name in names:
            cands = (
                tuple(d / f"{name}{e}" for e in exts)
                if (os.name == "nt" and Path(name).suffix.lower() not in exts)
                else (d / name,)
            )
            for cand in cands:
                if _is_exec_file(cand, exts):
                    return cand, name
    return None


def _read_windows_uninstall_entries() -> list[dict[str, str]]:
    if os.name != "nt":
        return []
    import winreg

    entries: list[dict[str, str]] = []
    roots = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
        (
            winreg.HKEY_LOCAL_MACHINE,
            r"SOFTWARE\WOW6432Node\Microsoft\Windows\CurrentVersion\Uninstall",
        ),
        (winreg.HKEY_CURRENT_USER, r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall"),
    )
    wanted = re.compile(r"(?i)stm32cube|cubemx|cubeide|cubeclt")
    for root, subkey in roots:
        try:
            with winreg.OpenKey(root, subkey) as parent:
                count = winreg.QueryInfoKey(parent)[0]
                for idx in range(count):
                    try:
                        child_name = winreg.EnumKey(parent, idx)
                    except OSError:
                        continue
                    try:
                        with winreg.OpenKey(parent, child_name) as key:
                            disp_name = _reg_str(winreg, key, "DisplayName")
                            if not (wanted.search(child_name) or wanted.search(disp_name)):
                                continue
                            entries.append(
                                {
                                    "key": child_name,
                                    "display_name": disp_name,
                                    "display_version": _reg_str(winreg, key, "DisplayVersion"),
                                    "install_location": _reg_str(winreg, key, "InstallLocation"),
                                    "display_icon": _reg_str(winreg, key, "DisplayIcon"),
                                }
                            )
                    except OSError:
                        continue
        except OSError:
            continue
    return entries


def _reg_str(winreg: Any, key: Any, name: str) -> str:
    try:
        val, _ = winreg.QueryValueEx(key, name)
        return str(val).strip().strip('"') if val is not None else ""
    except OSError:
        return ""


def _read_binary_version(exe_path: Path) -> str | None:
    if os.name == "nt" and exe_path.suffix.lower() == ".exe":
        try:
            import ctypes

            ver = ctypes.windll.version
            size = ver.GetFileVersionInfoSizeW(str(exe_path), None)
            if not size:
                return None
            buf = ctypes.create_string_buffer(size)
            if not ver.GetFileVersionInfoW(str(exe_path), 0, size, buf):
                return None
            ptr = ctypes.c_void_p()
            length = ctypes.c_uint()
            if not ver.VerQueryValueW(
                buf, r"\VarFileInfo\Translation", ctypes.byref(ptr), ctypes.byref(length)
            ):
                return None
            if length.value < 4:
                return None
            lang_cp = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint16))
            lang_hex = f"{lang_cp[0]:04x}{lang_cp[1]:04x}"
            for field in ("ProductVersion", "FileVersion"):
                if ver.VerQueryValueW(
                    buf,
                    f"\\StringFileInfo\\{lang_hex}\\{field}",
                    ctypes.byref(ptr),
                    ctypes.byref(length),
                ):
                    text = ctypes.wstring_at(ptr).strip()
                    if text:
                        return text
        except (OSError, AttributeError, ValueError, TypeError):
            return None
    if sys.platform == "darwin":
        plist_path = exe_path.parent.parent / "Info.plist"
        if plist_path.is_file():
            try:
                data = plistlib.loads(plist_path.read_bytes())
                for field in ("CFBundleShortVersionString", "CFBundleVersion"):
                    val = str(data.get(field) or "").strip()
                    if val:
                        return val
            except (OSError, ValueError, plistlib.InvalidFileException):
                return None
    return None


def _read_cubemx_bundled_db(mx_dir: Path | None) -> str | None:
    if mx_dir is None:
        return None
    for rel in (Path("db/package.xml"), Path("Contents/Resources/db/package.xml")):
        pkg = mx_dir / rel
        if pkg.is_file():
            try:
                root = ET.fromstring(pkg.read_text(encoding="utf-8", errors="ignore"))
                for elem in root.iter("PackDescription"):
                    release = (elem.attrib.get("Release") or "").strip()
                    if release:
                        return release
            except (OSError, ET.ParseError):
                continue
    return None


def _cubemx_common_paths(reg_entries: list[dict[str, str]]) -> list[tuple[Path, str]]:
    out: list[tuple[Path, str]] = []
    if os.name == "nt":
        rel = Path("STMicroelectronics/STM32Cube/STM32CubeMX/STM32CubeMX.exe")
        vals = {
            k: os.environ.get(k, "").strip().strip('"')
            for k in ("ProgramFiles", "ProgramFiles(x86)", "LOCALAPPDATA", "USERPROFILE")
        }
        for k in ("ProgramFiles", "ProgramFiles(x86)"):
            if vals[k]:
                out.append((Path(vals[k]) / rel, "common_location"))
        if vals["LOCALAPPDATA"]:
            out.append((Path(vals["LOCALAPPDATA"]) / "Programs" / rel, "common_location"))
        if vals["USERPROFILE"]:
            out.append(
                (Path(vals["USERPROFILE"]) / "STM32CubeMX/STM32CubeMX.exe", "common_location")
            )
        for item in reg_entries:
            if "cubemx" not in (item["key"] + " " + item["display_name"]).lower():
                continue
            icon_raw = item["display_icon"].split(",")[0].strip().strip('"')
            if icon_raw:
                target = Path(icon_raw)
                if target.is_absolute() and target.name.lower() == "stm32cubemx.exe":
                    out.append((target, "common_location"))
            if item["install_location"]:
                loc = Path(item["install_location"])
                if loc.is_absolute():
                    out.append((loc / "STM32CubeMX.exe", "common_location"))
        out.append((Path("C:/ST/STM32CubeMX/STM32CubeMX.exe"), "common_location"))
        return out

    home = os.environ.get("HOME", "")
    if sys.platform == "darwin":
        rels = (
            "STMicroelectronics/STM32CubeMX.app/Contents/MacOs/STM32CubeMX",
            "STMicroelectronics/STM32CubeMX.app/Contents/MacOS/STM32CubeMX",
        )
        bases = [Path("/Applications")] + ([Path(home) / "Applications"] if home else [])
        return [(b / r, "common_location") for b in bases for r in rels]
    for p in (
        "/usr/local/STMicroelectronics/STM32CubeMX/STM32CubeMX",
        "/opt/STMicroelectronics/STM32CubeMX/STM32CubeMX",
        "/opt/stm32cubemx/STM32CubeMX",
    ):
        out.append((Path(p), "common_location"))
    if home:
        out.append((Path(home) / "STM32CubeMX/STM32CubeMX", "common_location"))
        out.append((Path(home) / "STMicroelectronics/STM32CubeMX/STM32CubeMX", "common_location"))
    return out


def _resolve_explicit_exec(
    raw: str, exts: tuple[str, ...], rel_candidates: tuple[str, ...]
) -> Path | None:
    cleaned = raw.strip().strip('"') if os.name == "nt" else raw
    if not cleaned:
        return None
    target = Path(cleaned)
    if _is_exec_file(target, exts):
        return target
    if os.name == "nt" and target.name and not target.suffix:
        for e in exts:
            cand = target.with_name(target.name + e)
            if _is_exec_file(cand, exts):
                return cand
    try:
        is_dir = target.is_dir()
    except OSError:
        return None
    if is_dir:
        for rel in rel_candidates:
            cand = target / rel
            if _is_exec_file(cand, exts):
                return cand
    return None


def _resolve_cubemx_explicit(raw: str, exts: tuple[str, ...]) -> Path | None:
    rels = (
        tuple(f"STM32CubeMX{e}" for e in exts)
        if os.name == "nt"
        else (
            "Contents/MacOs/STM32CubeMX",
            "Contents/MacOS/STM32CubeMX",
            "STM32CubeMX",
            "stm32cubemx",
        )
    )
    return _resolve_explicit_exec(raw, exts, rels)


def _discover_clt_root(
    explicit: str | None, reg_entries: list[dict[str, str]], path_only: bool
) -> tuple[Path | None, str | None, str | None]:
    if explicit is not None:
        p = Path(explicit.strip().strip('"'))
        if p.is_dir():
            return p, "explicit", _extract_clt_version(p.name)
        return None, None, None
    if path_only:
        return None, None, None
    env_dir = os.environ.get("STM32CUBECLT_DIR", "").strip().strip('"')
    if env_dir:
        p = Path(env_dir)
        if p.is_dir():
            return p, "env", _extract_clt_version(p.name)
    for item in reg_entries:
        if "cubeclt" in (item["key"] + " " + item["display_name"]).lower():
            loc = item["install_location"]
            if loc:
                p = Path(loc)
                if p.is_dir():
                    return p, "registry", item["display_version"] or _extract_clt_version(p.name)
    bases: list[Path] = []
    if os.name == "nt":
        bases.append(Path("C:/ST"))
        for k in ("ProgramFiles", "ProgramFiles(x86)"):
            v = os.environ.get(k, "").strip().strip('"')
            if v:
                bases.append(Path(v) / "STMicroelectronics/STM32Cube")
    else:
        bases.extend([Path("/opt/st"), Path("/usr/local/STMicroelectronics")])
    for base in bases:
        try:
            if base.is_dir():
                matches = sorted(
                    (c for c in base.iterdir() if c.is_dir() and "cubeclt" in c.name.lower()),
                    reverse=True,
                )
                if matches:
                    return matches[0], "common_location", _extract_clt_version(matches[0].name)
        except OSError:
            continue
    return None, None, None


def _extract_clt_version(name: str) -> str | None:
    m = re.search(r"(\d+\.\d+(?:\.\d+)*)", name)
    return m.group(1) if m else None


def _discover_cubeide(
    explicit: str | None,
    dirs: list[Path],
    exts: tuple[str, ...],
    reg_entries: list[dict[str, str]],
    path_only: bool,
) -> tuple[Path | None, Path | None, str | None, str | None]:
    """Return (exe_path, root_dir, source, registered_version)."""
    rels = (
        ("stm32cubeidec.exe", "stm32cubeide.exe", "STM32CubeIDE/stm32cubeidec.exe")
        if os.name == "nt"
        else ("stm32cubeide", "Contents/MacOS/stm32cubeide")
    )
    if explicit is not None:
        exe = _resolve_explicit_exec(explicit, exts, rels)
        if exe:
            return exe, exe.parent, "explicit", None
        p = Path(explicit.strip().strip('"'))
        if p.is_dir():
            return None, p, "explicit", None
        return None, None, None, None

    hit = _find_in_path_detail(("stm32cubeidec", "stm32cubeide"), dirs, exts)
    if hit:
        return hit[0], hit[0].parent, "path", None
    if path_only:
        return None, None, None, None

    env_dir = os.environ.get("STM32CUBEIDE_DIR", "").strip().strip('"')
    if env_dir:
        exe = _resolve_explicit_exec(env_dir, exts, rels)
        if exe:
            return exe, exe.parent, "env", None
        if Path(env_dir).is_dir():
            return None, Path(env_dir), "env", None

    for item in reg_entries:
        if "cubeide" in (item["key"] + " " + item["display_name"]).lower():
            loc = item["install_location"]
            if loc and Path(loc).is_dir():
                exe = _resolve_explicit_exec(loc, exts, rels)
                return exe, Path(loc), "registry", item["display_version"] or None
            if item["display_icon"]:
                icon_p = Path(item["display_icon"].split(",")[0].strip().strip('"'))
                if icon_p.is_file():
                    return (
                        (icon_p if _is_exec_file(icon_p, exts) else None),
                        icon_p.parent,
                        "registry",
                        item["display_version"] or None,
                    )

    bases = [Path("C:/ST")] if os.name == "nt" else [Path("/opt/st"), Path("/Applications")]
    for base in bases:
        try:
            if base.is_dir():
                for child in sorted(base.iterdir(), reverse=True):
                    if child.is_dir() and "cubeide" in child.name.lower():
                        exe = _resolve_explicit_exec(str(child), exts, rels)
                        return exe, child, "common_location", None
        except OSError:
            continue
    return None, None, None, None


def _bundle_tool_candidates(
    clt_root: Path | None, ide_root: Path | None, exts: tuple[str, ...]
) -> dict[str, tuple[Path, str]]:
    found: dict[str, tuple[Path, str]] = {}
    if clt_root is not None:
        clt_map: dict[str, list[Path]] = {
            "arm-none-eabi-gcc": [clt_root / "GNU-tools-for-STM32/bin/arm-none-eabi-gcc"],
            "cmake": [clt_root / "CMake/bin/cmake"],
            "ninja": [clt_root / "Ninja/bin/ninja"],
            "stm32_programmer_cli": [
                clt_root / "STM32CubeProgrammer/bin/STM32_Programmer_CLI",
            ],
        }
        for key, paths in clt_map.items():
            for base in paths:
                cands = (
                    tuple(base.with_name(base.name + e) for e in exts)
                    if os.name == "nt"
                    else (base,)
                )
                for cand in cands:
                    if _is_exec_file(cand, exts):
                        found[key] = (cand, "clt_bundle")
                        break
    if ide_root is not None and "arm-none-eabi-gcc" not in found:
        plugins = ide_root / "plugins"
        try:
            if plugins.is_dir():
                for child in sorted(plugins.iterdir(), reverse=True):
                    if child.is_dir() and "gnu-tools" in child.name.lower():
                        base = child / "tools/bin/arm-none-eabi-gcc"
                        cands = (
                            tuple(base.with_name(base.name + e) for e in exts)
                            if os.name == "nt"
                            else (base,)
                        )
                        for cand in cands:
                            if _is_exec_file(cand, exts):
                                found["arm-none-eabi-gcc"] = (cand, "ide_bundle")
                                break
        except OSError:
            pass
    return found


def _has_usable_drivers(pkg_dir: Path) -> bool:
    """Return True only when Drivers/ exists and contains at least one non-empty C/H source or header."""
    drv = pkg_dir / "Drivers"
    if not drv.is_dir():
        return False
    try:
        for _dp, _dns, fns in os.walk(drv):
            for fn in fns:
                if fn.lower().endswith((".h", ".c")):
                    try:
                        if (Path(_dp) / fn).stat().st_size > 0:
                            return True
                    except OSError:
                        continue
    except OSError:
        return False
    return False


def _scan_firmware_and_dbs(
    mx_dir: Path | None,
    fw_dir: str | None,
    path_only: bool,
) -> tuple[list[dict[str, Any]], list[str]]:
    packages: list[dict[str, Any]] = []
    seen_pkgs: set[tuple[str, str, str]] = set()
    dbs: set[str] = set()

    def _add_pkg_dir(pkg_dir: Path, source: str, fallback_family: str | None = None) -> None:
        usable_drv = _has_usable_drivers(pkg_dir)
        m = _FW_NAME_RE.match(pkg_dir.name)
        if m:
            family = m.group(1).upper()
            version = m.group(2)
            name = pkg_dir.name
        elif fallback_family and (pkg_dir / "Drivers").is_dir():
            family = fallback_family.upper()
            version = "unknown"
            name = pkg_dir.name
        else:
            return
        sig = (family, version, name)
        if sig not in seen_pkgs:
            seen_pkgs.add(sig)
            packages.append(
                {
                    "name": name,
                    "family": family,
                    "version": version,
                    "has_drivers": usable_drv,
                    "source": source,
                }
            )

    def _scan_repo_root(root: Path, source: str) -> None:
        try:
            if not root.is_dir():
                return
            if _FW_NAME_RE.match(root.name):
                _add_pkg_dir(root, source)
                return
            for child in sorted(root.iterdir()):
                if child.is_dir() and child.name.lower().startswith("stm32cube_fw_"):
                    _add_pkg_dir(child, source)
        except OSError:
            pass

    if fw_dir:
        _scan_repo_root(Path(fw_dir.strip().strip('"')), "explicit")

    if not path_only:
        for var in _FW_ENV_VARS:
            raw = os.environ.get(var, "").strip().strip('"')
            if not raw:
                continue
            p = Path(raw)
            fam_match = re.match(r"^STM32CUBE_([A-Z]\d)_DIR$", var)
            if p.is_dir():
                if _FW_NAME_RE.match(p.name) or (fam_match and (p / "Drivers").is_dir()):
                    _add_pkg_dir(p, "env", fam_match.group(1) if fam_match else None)
                else:
                    _scan_repo_root(p, "env")

        home = _user_home()
        if home is not None:
            _scan_repo_root(home / "STM32Cube/Repository", "repository")
            db_root = home / ".stm32cubemx/databases"
            try:
                if db_root.is_dir():
                    for child in sorted(db_root.iterdir()):
                        if child.is_dir() and child.name.startswith("DB."):
                            dbs.add(child.name)
            except OSError:
                pass

        if mx_dir is not None:
            _scan_repo_root(mx_dir, "cubemx_dir")
            olddb = mx_dir / "olddb"
            try:
                if olddb.is_dir():
                    for child in sorted(olddb.iterdir()):
                        m = re.match(r"^(DB\.[0-9]+(?:\.[0-9]+)*)", child.name)
                        if m:
                            dbs.add(m.group(1))
            except OSError:
                pass

    bundled_db = _read_cubemx_bundled_db(mx_dir)
    if bundled_db:
        dbs.add(bundled_db)

    packages.sort(key=lambda item: (item["family"], item["version"], item["name"]))
    return packages, sorted(dbs)


def _gcc_companions_paths(
    gcc_path: Path | None, dirs: list[Path], exts: tuple[str, ...]
) -> dict[str, Path | None]:
    names = ("objcopy", "objdump", "size", "readelf")
    out: dict[str, Path | None] = {}
    search_dirs = ([gcc_path.parent] if gcc_path is not None else []) + dirs
    for suffix in names:
        tool_name = f"arm-none-eabi-{suffix}"
        hit = _find_in_path_detail((tool_name,), search_dirs, exts)
        out[suffix] = hit[0] if hit is not None else None
    return out


def _gcc_companions(
    gcc_path: Path | None, dirs: list[Path], exts: tuple[str, ...]
) -> dict[str, bool]:
    paths = _gcc_companions_paths(gcc_path, dirs, exts)
    return {k: v is not None for k, v in paths.items()}


def _scrub_paths(text: str) -> str:
    s = text
    home = _user_home()
    if home is not None:
        for form in (str(home), home.as_posix()):
            if form and form in s:
                s = s.replace(form, "<path>")
    s = _QUOTED_PATH_SCRUB_RE.sub(r"\1<path>\1", s)
    return _ABS_PATH_SCRUB_RE.sub("<path>", s).strip()


def _redact_obj(obj: Any) -> Any:
    if isinstance(obj, dict):
        return {_scrub_paths(str(k)): _redact_obj(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [_redact_obj(v) for v in obj]
    if isinstance(obj, str):
        return _scrub_paths(obj)
    return obj


def _sanitize_target_spec(raw: str | None, kind: str) -> str | None:
    if not raw:
        return None
    s = raw.strip()
    if kind == "db":
        return s if _TARGET_DB_SAFE_RE.fullmatch(s) else "<invalid_target_db>"
    if kind == "fw":
        return s if _FW_NAME_RE.fullmatch(s.replace(" ", "_")) else "<invalid_target_fw>"
    return "<redacted>"


def _probe_launch(key: str, exe_path: Path, timeout: int = 8) -> dict[str, Any]:
    probe_spec = _CLI_PROBES.get(key)
    args = probe_spec[0] if probe_spec else ["--version"]
    expected_re = probe_spec[1] if probe_spec else None
    try:
        proc = subprocess.run(
            [str(exe_path), *args],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return {
            "attempted": True,
            "launched": False,
            "kind": "timeout",
            "returncode": None,
            "version_line": None,
            "reason": f"probe timed out after {timeout}s",
        }
    except PermissionError:
        return {
            "attempted": True,
            "launched": False,
            "kind": "permission_denied",
            "returncode": None,
            "version_line": None,
            "reason": "permission denied launching executable",
        }
    except OSError as exc:
        msg = _scrub_paths(str(exc))
        kind = "permission_denied" if _PERM_RE.search(msg) else "unknown_launch_blocked"
        return {
            "attempted": True,
            "launched": False,
            "kind": kind,
            "returncode": None,
            "version_line": None,
            "reason": msg[:200],
        }

    combined = "\n".join(s for s in (proc.stdout, proc.stderr) if s).strip()
    first_line = _scrub_paths(combined.splitlines()[0])[:160] if combined else None
    rc = proc.returncode
    if rc in _PERM_CODES or (rc != 0 and _PERM_RE.search(combined)):
        return {
            "attempted": True,
            "launched": False,
            "kind": "permission_denied",
            "returncode": rc,
            "version_line": None,
            "reason": "access denied during launch probe",
        }
    if rc in _LOADER_CODES or (rc != 0 and _LOADER_RE.search(combined)):
        return {
            "attempted": True,
            "launched": False,
            "kind": "transient_loader_fail",
            "returncode": rc,
            "version_line": None,
            "reason": "loader or DLL failure during launch probe",
        }
    if rc < 0 or rc >= 3221225472:
        return {
            "attempted": True,
            "launched": False,
            "kind": "unknown_launch_blocked",
            "returncode": rc,
            "version_line": None,
            "reason": f"abnormal process exit code {rc}",
        }
    if rc != 0:
        return {
            "attempted": True,
            "launched": True,
            "kind": "nonzero_exit",
            "returncode": rc,
            "version_line": first_line,
            "reason": f"probe exited with code {rc}",
        }
    if not combined:
        return {
            "attempted": True,
            "launched": True,
            "kind": "empty_output",
            "returncode": rc,
            "version_line": None,
            "reason": "probe exited 0 but produced no recognizable identity output",
        }
    if expected_re is not None and not expected_re.search(combined):
        return {
            "attempted": True,
            "launched": True,
            "kind": "unexpected_output",
            "returncode": rc,
            "version_line": first_line,
            "reason": "probe output did not match expected tool version signature",
        }
    return {
        "attempted": True,
        "launched": True,
        "kind": "ok",
        "returncode": rc,
        "version_line": first_line,
        "reason": None,
    }


def _match_target_fw(target_fw: str, packages: list[dict[str, Any]]) -> bool:
    norm = target_fw.strip()
    m = _FW_NAME_RE.match(norm.replace(" ", "_"))
    if m:
        fam, ver = m.group(1).upper(), m.group(2)
        return any(
            p["family"].upper() == fam and p["version"] == ver and p["has_drivers"]
            for p in packages
        )
    low = norm.lower().replace(" ", "_")
    return any(p["name"].lower() == low and p["has_drivers"] for p in packages)


def _evaluate_capabilities(
    tools: dict[str, dict[str, Any]],
    *,
    target_db: str | None,
    target_fw: str | None,
) -> tuple[dict[str, dict[str, Any]], str]:
    mx = tools["stm32cubemx"]
    fw = tools["stm32cube_firmware"]
    gcc = tools["arm-none-eabi-gcc"]
    mk = tools["make"]
    cmake = tools["cmake"]
    ninja = tools["ninja"]
    openocd = tools["openocd"]
    prog = tools["stm32_programmer_cli"]

    # 1. static_check
    caps: dict[str, dict[str, Any]] = {
        "static_check": {"status": "ready", "reasons": ["python_stdlib_available"]}
    }

    # 2. cubemx_generate
    mx_reasons: list[str] = []
    if mx["state"] == "not_found":
        mx_status = "missing"
        mx_reasons.append("stm32cubemx_not_found")
    else:
        avail_dbs = set(fw.get("databases") or [])
        if mx.get("bundled_db_version"):
            avail_dbs.add(str(mx["bundled_db_version"]))
        avail_pkgs = list(fw.get("packages") or [])
        usable_pkgs = [p for p in avail_pkgs if p.get("has_drivers")]
        missing_req = False
        safe_db = _sanitize_target_spec(target_db, "db")
        safe_fw = _sanitize_target_spec(target_fw, "fw")
        if target_db and target_db not in avail_dbs:
            mx_reasons.append(f"missing_matching_db:{safe_db}")
            missing_req = True
        if target_fw and not _match_target_fw(target_fw, avail_pkgs):
            mx_reasons.append(f"missing_matching_firmware:{safe_fw}")
            missing_req = True
        probe_info = mx.get("launch_probe") or {}
        if probe_info.get("attempted") and probe_info.get("kind") != "ok":
            mx_status = "blocked"
            mx_reasons.append(f"cubemx_probe_failed:{probe_info.get('kind')}")
        elif missing_req:
            mx_status = "blocked"
        elif mx["state"] == "executable":
            if usable_pkgs:
                mx_status = "ready"
                mx_reasons.append("cubemx_executable_and_dependencies_present")
            else:
                mx_status = "candidate"
                mx_reasons.append(
                    "firmware_packages_missing_drivers" if avail_pkgs else "no_firmware_packages_found"
                )
        else:
            mx_status = "candidate"
            mx_reasons.append("cubemx_launch_unverified")
            if not usable_pkgs:
                mx_reasons.append(
                    "firmware_packages_missing_drivers" if avail_pkgs else "no_firmware_packages_found"
                )
    caps["cubemx_generate"] = {"status": mx_status, "reasons": mx_reasons}

    # 3. build_existing_source (independent of CubeMX)
    bld_reasons: list[str] = []
    has_gcc = gcc["state"] != "not_found"
    has_make = mk["state"] != "not_found"
    has_cmake_ninja = cmake["state"] != "not_found" and ninja["state"] != "not_found"
    has_cmake_make = cmake["state"] != "not_found" and has_make
    has_driver = has_make or has_cmake_ninja or has_cmake_make

    if not has_gcc or not has_driver:
        bld_status = "missing"
        if not has_gcc:
            bld_reasons.append("arm-none-eabi-gcc_not_found")
        if not has_driver:
            bld_reasons.append("build_driver_not_found")
    else:
        gcc_ready = gcc["state"] == "executable"
        make_ready = mk["state"] == "executable"
        cmake_ninja_ready = cmake["state"] == "executable" and ninja["state"] == "executable"
        gcc_failed = bool(
            (gcc.get("launch_probe") or {}).get("attempted")
            and (gcc.get("launch_probe") or {}).get("kind") != "ok"
        )
        driver_probes = [
            t.get("launch_probe") or {}
            for t in (mk, cmake, ninja)
            if t["state"] != "not_found" and (t.get("launch_probe") or {}).get("attempted")
        ]
        all_drivers_failed = bool(driver_probes) and all(
            p.get("kind") != "ok" for p in driver_probes
        )
        if gcc_failed or all_drivers_failed:
            bld_status = "blocked"
            if gcc_failed:
                bld_reasons.append("arm-none-eabi-gcc_probe_failed")
            if all_drivers_failed:
                bld_reasons.append("build_driver_probe_failed")
        elif gcc_ready and (make_ready or cmake_ninja_ready):
            bld_status = "ready"
            bld_reasons.append("cross_compiler_and_build_driver_executable")
        else:
            bld_status = "candidate"
            bld_reasons.append("toolchain_launch_unverified")
    caps["build_existing_source"] = {"status": bld_status, "reasons": bld_reasons}

    # 4. artifact_inspect (R1-P1-01: verify companions individually; never inherit GCC executable state)
    comps = gcc.get("companions") or {}
    comp_probes = gcc.get("companion_probes") or {}
    req_art = ("objcopy", "objdump", "size")
    has_art = any(comps.get(k) for k in req_art)
    failed_comps = [
        k for k in req_art if isinstance(comp_probes.get(k), dict) and comp_probes[k].get("attempted") and comp_probes[k].get("kind") != "ok"
    ]
    all_req_verified = all(
        comps.get(k) and isinstance(comp_probes.get(k), dict) and comp_probes[k].get("kind") == "ok"
        for k in req_art
    )
    if not has_art:
        art_status = "missing"
        art_reasons = ["binutils_not_found"]
    elif failed_comps:
        art_status = "blocked"
        art_reasons = [f"binutils_probe_failed:{','.join(failed_comps)}"]
    elif all_req_verified:
        art_status = "ready"
        art_reasons = ["binutils_companions_individually_launch_verified"]
    else:
        art_status = "candidate"
        art_reasons = ["binutils_companions_launch_unverified"]
    caps["artifact_inspect"] = {"status": art_status, "reasons": art_reasons}

    # 5. hardware_ops (never ready from static probe)
    has_flasher = openocd["state"] != "not_found" or prog["state"] != "not_found"
    if not has_flasher:
        hw_status = "missing"
        hw_reasons = ["no_flasher_discovered", "hardware_authorization_not_inferred"]
    else:
        hw_status = "unknown"
        hw_reasons = ["hardware_connection_and_authorization_unverified"]
    caps["hardware_ops"] = {"status": hw_status, "reasons": hw_reasons}

    # Tier calculation per design §4.7
    all_external_missing = all(tools[k]["state"] == "not_found" for k in _EXTERNAL_TOOL_KEYS)
    if all_external_missing:
        tier = "T1"
    elif mx_status == "ready" and bld_status == "ready":
        tier = "T3"
    elif mx_status == "ready" and bld_status == "missing":
        tier = "T2"
    else:
        tier = "mixed"
    return caps, tier


def probe(
    cubemx: str | None = None,
    path_only: bool = False,
    *,
    cubeide: str | None = None,
    cubeclt: str | None = None,
    fw_dir: str | None = None,
    verify_launch: bool = False,
    probe_gui: bool = False,
    target_db: str | None = None,
    target_fw: str | None = None,
) -> dict[str, object]:
    exts, dirs = _pathext(), _path_dirs()
    reg_entries = [] if path_only else _read_windows_uninstall_entries()

    clt_root, clt_source, clt_version = _discover_clt_root(cubeclt, reg_entries, path_only)
    ide_exe, ide_root, ide_source, ide_reg_ver = _discover_cubeide(
        cubeide, dirs, exts, reg_entries, path_only
    )
    bundled = _bundle_tool_candidates(clt_root, ide_root, exts)

    # Discover CubeMX first so firmware/DB scan can also inspect its directory.
    mx_exe: Path | None = None
    mx_source: str | None = None
    mx_reg_ver: str | None = None
    for item in reg_entries:
        if "cubemx" in (item["key"] + " " + item["display_name"]).lower() and item["display_version"]:
            mx_reg_ver = item["display_version"]
            break

    if cubemx is not None:
        mx_exe = _resolve_cubemx_explicit(cubemx, exts)
        mx_source = "explicit" if mx_exe is not None else None
    else:
        hit = _find_in_path_detail(("STM32CubeMX", "stm32cubemx"), dirs, exts)
        if hit:
            mx_exe, mx_source = hit[0], "path"
        elif not path_only:
            for cand, src in _cubemx_common_paths(reg_entries):
                if _is_exec_file(cand, exts):
                    mx_exe, mx_source = cand, src
                    break

    mx_dir = mx_exe.parent if mx_exe is not None else None
    fw_packages, fw_dbs = _scan_firmware_and_dbs(mx_dir, fw_dir, path_only)

    tools: dict[str, dict[str, Any]] = {}
    resolved_execs: dict[str, Path] = {}

    for key, names, fallback, install in TOOLS:
        source: str | None = None
        state = "not_found"
        matched_cmd: str | None = None
        extra: dict[str, Any] = {}

        if key == "stm32cubemx":
            if mx_exe is not None:
                source = mx_source
                state = "discoverable"
                resolved_execs[key] = mx_exe
                bin_ver = _read_binary_version(mx_exe)
                db_ver = _read_cubemx_bundled_db(mx_dir)
                extra.update(
                    registered_version=mx_reg_ver,
                    binary_version=bin_ver,
                    bundled_db_version=db_ver,
                    version_mismatch=bool(mx_reg_ver and bin_ver and mx_reg_ver != bin_ver),
                )
            elif not path_only and mx_reg_ver and cubemx is None:
                source = "registry"
                state = "installed"
                extra.update(
                    registered_version=mx_reg_ver,
                    binary_version=None,
                    bundled_db_version=None,
                    version_mismatch=False,
                )
        elif key == "stm32cubeide":
            if ide_exe is not None:
                source = ide_source
                state = "discoverable"
                resolved_execs[key] = ide_exe
                extra["registered_version"] = ide_reg_ver
                extra["binary_version"] = _read_binary_version(ide_exe)
            elif ide_root is not None:
                source = ide_source
                state = "installed"
                extra["registered_version"] = ide_reg_ver
                extra["binary_version"] = None
        elif key == "stm32cubeclt":
            if clt_root is not None:
                source = clt_source
                state = "installed"
                extra["version"] = clt_version
        elif key == "stm32cube_firmware":
            usable_fw = [p for p in fw_packages if p.get("has_drivers")]
            if usable_fw:
                source = usable_fw[0]["source"]
                state = "installed"
            elif fw_packages or fw_dbs:
                source = fw_packages[0]["source"] if fw_packages else "cubemx_cache"
                state = "not_found"
            extra["packages"] = fw_packages
            extra["usable_package_count"] = len(usable_fw)
            extra["databases"] = fw_dbs
            extra["launch_applicable"] = False
        else:
            hit = _find_in_path_detail(names, dirs, exts)
            if hit is not None:
                resolved_execs[key] = hit[0]
                matched_cmd = hit[1]
                source = "path"
                state = "discoverable"
            elif key in bundled:
                resolved_execs[key] = bundled[key][0]
                matched_cmd = names[0] if names else key
                source = bundled[key][1]
                state = "discoverable"

        if key == "arm-none-eabi-gcc":
            comp_paths = _gcc_companions_paths(resolved_execs.get(key), dirs, exts)
            extra["companions"] = {k: v is not None for k, v in comp_paths.items()}
            if verify_launch:
                extra["companion_probes"] = {
                    k: _probe_launch(f"arm-none-eabi-{k}", p)
                    for k, p in comp_paths.items()
                    if p is not None
                }
        if key == "make" and matched_cmd:
            extra["matched_command"] = matched_cmd

        launch_verified = False
        launch_probe_data: dict[str, Any] | None = None
        if verify_launch and key in resolved_execs and (key not in _GUI_TOOLS or probe_gui):
            launch_probe_data = _probe_launch(key, resolved_execs[key])
            if launch_probe_data["kind"] == "ok":
                state = "executable"
                launch_verified = True

        status = "FOUND" if state != "not_found" else "NOT_FOUND"
        item: dict[str, Any] = {
            "status": status,
            "state": state,
            "source": source,
            "launch_verified": launch_verified,
            "end_to_end_verified": False,
        }
        item.update(extra)
        if launch_probe_data is not None:
            item["launch_probe"] = launch_probe_data
        if status == "NOT_FOUND":
            item.update(fallback=fallback, optional_install=install)
        if key == "stm32cubemx" and cubemx is not None and status == "NOT_FOUND":
            item["note"] = "Explicit --cubemx target was not found or is not an executable file."
        tools[key] = item

    capabilities, capability_tier = _evaluate_capabilities(
        tools, target_db=target_db, target_fw=target_fw
    )
    any_launch_verified = any(bool(v["launch_verified"]) for v in tools.values())
    return {
        "schema_version": "1.1",
        "standalone": True,
        "companions_required": False,
        "read_only": True,
        "hardware_enumerated": False,
        "platform": sys.platform,
        "probe_mode": "path_only" if path_only else "standard",
        "options": {
            "path_only": path_only,
            "cubemx_explicit": cubemx is not None,
        },
        "probe_options": {
            "verify_launch": verify_launch,
            "probe_gui": probe_gui,
        },
        "status_semantics": {
            "FOUND": "Presence-only discovery unless launch_verified=true; SDK/HAL compatibility and hardware remain unverified.",
            "NOT_FOUND": "No matching executable or package discovered in searched locations.",
            "states": {
                "not_found": "Not discovered in searched locations.",
                "installed": "Static install record, bundle root, or firmware package found; executable not launched.",
                "discoverable": "Executable file located, not yet launch-verified.",
                "executable": "Executable launched with expected probe output (still not end-to-end project verified).",
            },
        },
        "verified": {
            "tool_launch": any_launch_verified,
            "sdk_and_packs": False,
            "hardware": False,
        },
        "capability_tier": capability_tier,
        "capabilities": capabilities,
        "tools": tools,
        "summary": {
            "found": [k for k, v in tools.items() if v["status"] == "FOUND"],
            "missing": [k for k, v in tools.items() if v["status"] == "NOT_FOUND"],
            "executable": [k for k, v in tools.items() if v["state"] == "executable"],
        },
    }


class _JsonArgumentParser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        err_rep = _redact_obj(
            {
                "schema_version": "1.1",
                "standalone": True,
                "read_only": True,
                "status": "FAIL",
                "error": f"cli_argument_error:{message}",
            }
        )
        print(json.dumps(err_rep, indent=2, ensure_ascii=True))
        raise SystemExit(2)


def main(argv: list[str] | None = None) -> int:
    p = _JsonArgumentParser(
        description="Read-only SchFirm environment probe (presence-only by default; opt-in --verify-launch)."
    )
    p.add_argument(
        "--cubemx", default=None, help="Explicit STM32CubeMX executable or install/app directory."
    )
    p.add_argument(
        "--cubeide", default=None, help="Explicit STM32CubeIDE executable or install directory."
    )
    p.add_argument("--cubeclt", default=None, help="Explicit STM32CubeCLT install directory.")
    p.add_argument("--fw-dir", default=None, help="Explicit STM32Cube firmware repository dir.")
    p.add_argument(
        "--path-only",
        action="store_true",
        help="Only inspect PATH for discovery (skip common install locations and registry).",
    )
    p.add_argument(
        "--verify-launch",
        action="store_true",
        help="Run a single non-mutating --version probe on discovered CLI tools.",
    )
    p.add_argument(
        "--probe-gui",
        action="store_true",
        help="With --verify-launch, also probe GUI-oriented tools (CubeMX/CubeIDE) with a short timeout.",
    )
    p.add_argument(
        "--target-db", default=None, help="Optional CubeMX DB version to check (e.g. DB.6.0.150)."
    )
    p.add_argument(
        "--target-fw",
        default=None,
        help="Optional firmware package to check (e.g. 'STM32Cube FW_F1 V1.8.6').",
    )
    try:
        a = p.parse_args(argv)
        result = probe(
            cubemx=a.cubemx,
            path_only=a.path_only,
            cubeide=a.cubeide,
            cubeclt=a.cubeclt,
            fw_dir=a.fw_dir,
            verify_launch=a.verify_launch,
            probe_gui=a.probe_gui,
            target_db=a.target_db,
            target_fw=a.target_fw,
        )
        print(json.dumps(_redact_obj(result), indent=2, ensure_ascii=True))
        return 0
    except (OSError, UnicodeDecodeError, TypeError, ValueError, KeyError, AttributeError) as exc:
        err_rep = {
            "schema_version": "1.1",
            "standalone": True,
            "read_only": True,
            "status": "FAIL",
            "error": _scrub_paths(type(exc).__name__),
        }
        print(json.dumps(err_rep, indent=2, ensure_ascii=True))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
