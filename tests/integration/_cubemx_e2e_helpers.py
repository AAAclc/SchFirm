"""Shared helpers for R1-P1-06 measured build fingerprinting and isolated CubeMX cache management.

Imported by both offline public tests (`test_audit_project.py::test_r1_p1_06_measured_fingerprint`)
and the real balance-car E2E suite (`test_cubemx_balance_car_e2e.py`) so the exact collection,
isolation, and failure-cleanup logic is always covered by offline public tests.
"""

from __future__ import annotations

import hashlib
import os
import shlex
import shutil
import subprocess
import sys
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import Any

_STALE_EXTS = frozenset({".o", ".d", ".su", ".cyclo", ".elf", ".map", ".bin", ".hex", ".list"})


def compute_project_input_snapshot_sha256(proj_dir: Path) -> str:
    """Compute a deterministic raw-byte digest of persistent build inputs (excluding build artifacts & .mxproject)."""
    root = proj_dir.resolve()
    h = hashlib.sha256()
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in (".git", "__pycache__"))
        for fn in sorted(fns):
            full = Path(dp) / fn
            rel = full.relative_to(root).as_posix()
            if fn == ".mxproject":
                continue
            if full.suffix.lower() in _STALE_EXTS and fn != "objects.list":
                continue
            raw = full.read_bytes()
            h.update(f"{rel}\0{hashlib.sha256(raw).hexdigest()}\n".encode())
    return h.hexdigest()


def compute_startup_files_sha256(proj_dir: Path) -> str:
    """Hash all assembly/startup source files (.s/.S) under the project."""
    root = proj_dir.resolve()
    h = hashlib.sha256()
    found = 0
    for dp, dns, fns in os.walk(root):
        dns[:] = sorted(d for d in dns if d not in (".git", "__pycache__", "Debug", "Release"))
        for fn in sorted(fns):
            full = Path(dp) / fn
            if full.suffix.lower() == ".s":
                rel = full.relative_to(root).as_posix()
                h.update(f"{rel}\0{hashlib.sha256(full.read_bytes()).hexdigest()}\n".encode())
                found += 1
    if found == 0:
        h.update(b"<no-startup-files>")
    return h.hexdigest()


def parse_measured_flags_from_build_log(build_log_text: str) -> tuple[list[str], list[str]]:
    """Extract observed compile cflags and link ldflags directly from real compiler/linker commands."""
    observed_cflags: list[str] = []
    observed_ldflags: list[str] = []
    for ln in build_log_text.splitlines():
        s = ln.strip()
        if not s or not any(tok in s.lower() for tok in ("gcc", "g++", "clang", "ld")):
            continue
        try:
            tokens = shlex.split(s, posix=True)
        except ValueError:
            tokens = s.split()
        if not tokens or not any(
            Path(tokens[0]).stem.lower().endswith(sfx)
            for sfx in ("gcc", "g++", "clang", "clang++", "ld")
        ):
            continue
        if "-c" in tokens[1:]:
            is_asm = False
            cf: list[str] = []
            i = 1
            while i < len(tokens):
                tok = tokens[i]
                if tok in ("-o", "-MF", "-MT", "-MQ", "-I", "-isystem") and i + 1 < len(tokens):
                    i += 2
                    continue
                if tok == "-include" and i + 1 < len(tokens):
                    cf.append(f"-include {Path(tokens[i + 1]).name}")
                    i += 2
                    continue
                if tok == "-x" and i + 1 < len(tokens):
                    if "assembler" in tokens[i + 1].lower():
                        is_asm = True
                    cf.append(f"-x {tokens[i + 1]}")
                    i += 2
                    continue
                if tok in ("-D", "-U") and i + 1 < len(tokens):
                    cf.append(f"{tok}{tokens[i + 1]}")
                    i += 2
                    continue
                if tok.startswith(
                    ("-m", "-O", "-g", "-std=", "-D", "-U", "-f", "-W", "--specs=", "-specs=", "-nostd", "-Wa,", "-Wp,")
                ):
                    cf.append(tok)
                elif not tok.startswith("-") and Path(tok).suffix.lower() == ".s":
                    is_asm = True
                i += 1
            if cf:
                prefix = "asm:" if is_asm else "c:"
                observed_cflags.append(prefix + " ".join(sorted(set(cf))))
        else:
            lf: list[str] = []
            is_link = False
            i = 1
            while i < len(tokens):
                tok = tokens[i]
                if tok == "-o" and i + 1 < len(tokens):
                    if tokens[i + 1].lower().endswith((".elf", ".axf", ".out")):
                        is_link = True
                    i += 2
                    continue
                if tok == "-T" and i + 1 < len(tokens):
                    is_link = True
                    i += 2
                    continue
                if tok.startswith("-T") and len(tok) > 2:
                    is_link = True
                    i += 1
                    continue
                if tok.startswith("-Wl,-Map="):
                    is_link = True
                    lf.append("-Wl,-Map=<map>")
                    i += 1
                    continue
                if tok.startswith("@") and len(tok) > 1:
                    is_link = True
                    i += 1
                    continue
                if tok.startswith(("-m", "--specs=", "-Wl,", "-static", "-u")):
                    if tok == "-u" and i + 1 < len(tokens):
                        lf.append(f"-u {tokens[i + 1]}")
                        i += 2
                        continue
                    lf.append(tok)
                    i += 1
                    continue
                if not tok.startswith("-") and tok.lower().endswith(".o"):
                    is_link = True
                i += 1
            if is_link and lf:
                observed_ldflags.append(" ".join(sorted(set(lf))))
    return sorted(set(observed_cflags)), sorted(set(observed_ldflags))


def read_ioc_versions(ioc_path: Path) -> dict[str, str]:
    """Read MxCube.Version, MxDb.Version, and ProjectManager.FirmwarePackage from an .ioc file."""
    out: dict[str, str] = {}
    if not ioc_path.is_file():
        return out
    for ln in ioc_path.read_text(encoding="utf-8-sig", errors="replace").splitlines():
        for key in ("MxCube.Version", "MxDb.Version", "ProjectManager.FirmwarePackage"):
            if ln.startswith(f"{key}="):
                out[key] = ln.split("=", 1)[1].strip()
    return out


def collect_measured_build_fingerprint(
    proj_dir: Path,
    build_log_text: str,
    link_order: list[str],
    *,
    compiler_version: str,
    binutils_version: str,
    objcopy_flags: str,
    same_functional_input: bool,
    cubemx_version: str | None = None,
    db_version: str | None = None,
    fw_version: str | None = None,
    linker_script_rel: str | None = None,
) -> dict[str, Any]:
    """Assemble toolchain_fingerprint purely from measured project inputs, IOC/log metadata, and build log."""
    ioc_files = sorted(proj_dir.glob("*.ioc"))
    ioc_meta = read_ioc_versions(ioc_files[0]) if len(ioc_files) == 1 else {}

    eff_cubemx = cubemx_version or ioc_meta.get("MxCube.Version") or "unknown"
    eff_db = db_version or ioc_meta.get("MxDb.Version") or "unknown"
    eff_fw = fw_version or ioc_meta.get("ProjectManager.FirmwarePackage") or "unknown"

    obs_cflags, obs_ldflags = parse_measured_flags_from_build_log(build_log_text)
    cflags_str = " | ".join(obs_cflags) if obs_cflags else ""
    ldflags_str = " | ".join(obs_ldflags) if obs_ldflags else ""

    ld_candidates = sorted(proj_dir.glob("*.ld"))
    ld_file: Path | None = None
    if linker_script_rel:
        cand = (proj_dir / "Debug" / linker_script_rel).resolve()
        if cand.is_file():
            ld_file = cand
    if ld_file is None and ld_candidates:
        ld_file = ld_candidates[0]
    ld_sha = hashlib.sha256(ld_file.read_bytes()).hexdigest() if ld_file and ld_file.is_file() else ""

    return {
        "cubemx_version": eff_cubemx,
        "db_version": eff_db,
        "fw_version": eff_fw,
        "compiler_version": compiler_version,
        "binutils_version": binutils_version,
        "cflags": cflags_str,
        "ldflags": ldflags_str,
        "linker_script": linker_script_rel or (ld_file.name if ld_file else ""),
        "linker_script_sha256": ld_sha,
        "startup_files_sha256": compute_startup_files_sha256(proj_dir),
        "input_snapshot_sha256": compute_project_input_snapshot_sha256(proj_dir),
        "link_order": list(link_order),
        "objcopy_flags": objcopy_flags,
        "same_functional_input": bool(same_functional_input),
    }


def tree_integrity_signature(root: Path, *, hash_contents: bool = False) -> dict[str, Any]:
    """Capture a lightweight (or full-content) tree signature to prove source caches were never mutated."""
    file_count = 0
    total_bytes = 0
    max_mtime_ns = 0
    h = hashlib.sha256() if hash_contents else None
    for dp, dns, fns in os.walk(root):
        dns.sort()
        for fn in sorted(fns):
            p = Path(dp) / fn
            st = p.stat()
            file_count += 1
            total_bytes += st.st_size
            max_mtime_ns = max(max_mtime_ns, st.st_mtime_ns)
            if h is not None:
                rel = p.relative_to(root).as_posix()
                h.update(f"{rel}\0{hashlib.sha256(p.read_bytes()).hexdigest()}\n".encode())
    sig: dict[str, Any] = {
        "file_count": file_count,
        "total_bytes": total_bytes,
        "max_mtime_ns": max_mtime_ns,
    }
    if h is not None:
        sig["content_sha256"] = h.hexdigest()
    return sig


def _fast_copy_dir(src: Path, dst: Path) -> None:
    """Copy a directory tree into an isolated destination (multi-threaded robocopy on Windows for large trees)."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    if sys.platform == "win32":
        proc = subprocess.run(
            ["robocopy", str(src), str(dst), "/E", "/MT:16", "/NFL", "/NDL", "/NJH", "/NJS", "/NP"],
            capture_output=True,
            check=False,
        )
        # robocopy exit codes 0-7 indicate success; >=8 indicates error
        if proc.returncode >= 8:
            shutil.copytree(src, dst, dirs_exist_ok=True)
    else:
        shutil.copytree(src, dst, dirs_exist_ok=True)


def copy_deps_to_isolated_root(db_src: Path, fw_src: Path, iso_root: Path) -> tuple[Path, Path]:
    """Create an independent temp copy of DB and FW caches completely disconnected from real user home."""
    iso_db = iso_root / "databases" / db_src.name
    iso_fw = iso_root / "Repository" / fw_src.name
    _fast_copy_dir(db_src, iso_db)
    _fast_copy_dir(fw_src, iso_fw)
    return iso_db, iso_fw


@contextmanager
def isolated_cube_home(
    work_dir: Path,
    db_src: Path,
    fw_src: Path,
    *,
    real_mx_dir: Path | None = None,
    prebuilt_isolated_deps: tuple[Path, Path] | None = None,
    cleanup: bool = True,
) -> Iterator[Path]:
    """Create a fully isolated -Duser.home with ZERO writable links to real user caches, with guaranteed cleanup.

    - If `prebuilt_isolated_deps` is None: copies `db_src` and `fw_src` directly into `fake_home`
      (zero junctions/symlinks anywhere).
    - If `prebuilt_isolated_deps` is provided (from a session-scoped temp copy created by
      `copy_deps_to_isolated_root`), links ONLY to that isolated temp copy (never to real user caches),
      and cleans up the link + `fake_home` in `finally`.
    """
    fake_home = work_dir / "cube-user"
    db_parent = fake_home / ".stm32cubemx" / "databases"
    fw_parent = fake_home / "STM32Cube" / "Repository"
    db_parent.mkdir(parents=True, exist_ok=True)
    fw_parent.mkdir(parents=True, exist_ok=True)

    if real_mx_dir is not None and real_mx_dir.is_dir():
        for sub in ("plugins", "thirdparties"):
            src_sub = real_mx_dir / sub
            dst_sub = fake_home / ".stm32cubemx" / sub
            if src_sub.is_dir() and not dst_sub.exists():
                shutil.copytree(src_sub, dst_sub)

    updater_ini = fake_home / ".stm32cubemx" / "plugins" / "updater" / "updater.ini"
    if updater_ini.is_file():
        repo_str = str(fw_parent).replace("\\", "/")
        lines: list[str] = []
        for ln in updater_ini.read_text(encoding="utf-8", errors="replace").splitlines():
            if ln.startswith("RepositoryPath="):
                lines.append(f"RepositoryPath={repo_str}")
            elif ln.startswith("DataRefresh="):
                lines.append("DataRefresh=0")
            elif ln.startswith("CheckType="):
                lines.append("CheckType=0")
            else:
                lines.append(ln)
        updater_ini.write_text("\n".join(lines) + "\n", encoding="utf-8")

    temp_links: list[Path] = []
    try:
        if prebuilt_isolated_deps is not None:
            iso_db, iso_fw = prebuilt_isolated_deps
            # Safety invariant: prebuilt deps MUST NOT be the original source paths!
            assert iso_db.resolve() != db_src.resolve(), "Isolated DB copy must be distinct from source DB!"
            assert iso_fw.resolve() != fw_src.resolve(), "Isolated FW copy must be distinct from source FW!"
            for link, target in (
                (db_parent / db_src.name, iso_db),
                (fw_parent / fw_src.name, iso_fw),
            ):
                if not link.exists():
                    if sys.platform == "win32":
                        subprocess.run(
                            ["cmd", "/c", "mklink", "/J", str(link), str(target)],
                            check=True,
                            capture_output=True,
                        )
                    else:
                        link.symlink_to(target, target_is_directory=True)
                    temp_links.append(link)
        else:
            _fast_copy_dir(db_src, db_parent / db_src.name)
            _fast_copy_dir(fw_src, fw_parent / fw_src.name)
        yield fake_home
    finally:
        for link in temp_links:
            if link.exists():
                if sys.platform == "win32":
                    subprocess.run(["cmd", "/c", "rmdir", str(link)], capture_output=True, check=False)
                else:
                    link.unlink(missing_ok=True)
        if cleanup and fake_home.exists():
            shutil.rmtree(fake_home, ignore_errors=True)
