"""P3-T6: 真实 STM32 平衡车工程 CubeMX 闭环验证（C01–C05, C09–C12）。

安全与边界约束：
1. 所有用例标记 `@pytest.mark.cubemx_e2e`，默认不被选中，且 `--require-full` 不授予执行权限；
   仅在显式传入 `--run-cubemx-e2e` 时才选中运行。
2. 严禁修改原始归档 `PID_Project_Balance_Car.zip`；每个用例前后（含异常退出）均校验大小、mtime 与 SHA-256。
3. 严禁烧录、探测或驱动任何硬件，严禁在仓库工作树中残留产物或私有源码。
4. 全部隔离副本置于 `tmp_path`；CubeMX 通过官方 CLI `popupwrapper set` + `record_answer ... OK`
   显式选择 Continue（保留原工程 6.15.0 / DB.6.0.150 / STM32Cube FW_F1 V1.8.6，不迁移升级）。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
import xml.etree.ElementTree as ET
import zipfile
from collections.abc import Iterator
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

from schfirm.resource_check import evaluate_pre_generation_gate

if str(Path(__file__).resolve().parent) not in sys.path:
    sys.path.insert(0, str(Path(__file__).resolve().parent))
from _cubemx_e2e_helpers import (
    collect_measured_build_fingerprint,
    copy_deps_to_isolated_root,
    isolated_cube_home,
    read_ioc_versions,
    tree_integrity_signature,
)

ROOT = Path(__file__).resolve().parents[2]
CHECK_ENV = ROOT / "skills/schfirm/scripts/check_env.py"
CHECK_IOC = ROOT / "skills/schfirm/scripts/check_ioc.py"
AUDIT_PROJ = ROOT / "skills/schfirm/scripts/audit_project.py"

HIST_REF_BIN_SHA256 = "8bf8c8f15d3a175f1454d9926d22b33e5901727a7dcbd719c9879ce3ba2ee273"
HIST_C01_BIN_SHA256 = "b77517d2918183cc298b439659e884f4f66d7391383a14dfa29e4dfb9f1de18e"

_LD_ABS_RE = re.compile(r'([A-Za-z]:[/\\][^"\r\n\s]+?STM32F103C8TX_FLASH\.ld)')
_OBJ_LINE_RE = re.compile(r'"([^"]+\.o)"')


def _zip_fingerprint(path: Path) -> tuple[int, int, str]:
    st = path.stat()
    return st.st_size, st.st_mtime_ns, hashlib.sha256(path.read_bytes()).hexdigest()


@pytest.fixture
def guarded_balance_zip(balance_zip: Path) -> Iterator[Path]:
    before = _zip_fingerprint(balance_zip)
    try:
        yield balance_zip
    finally:
        after = _zip_fingerprint(balance_zip)
        assert after == before, (
            f"Original archive PID_Project_Balance_Car.zip mutated! before={before} after={after}"
        )


def _record_evidence(case_id: str, payload: dict[str, Any]) -> None:
    report_path = os.environ.get("SCHFIRM_E2E_REPORT_JSON", "").strip()
    if not report_path:
        return
    out = Path(report_path)
    out.parent.mkdir(parents=True, exist_ok=True)
    data: dict[str, Any] = {}
    if out.is_file():
        data = json.loads(out.read_text(encoding="utf-8"))
    data[case_id] = payload
    out.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")


def _run_py(script: Path, *args: object) -> tuple[int, dict[str, Any], str]:
    proc = subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(script), *(str(a) for a in args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return proc.returncode, json.loads(proc.stdout), proc.stdout


def _run_schfirm(*args: object) -> tuple[int, dict[str, Any]]:
    proc = subprocess.run(
        [sys.executable, "-m", "schfirm.cli", *(str(a) for a in args)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    return proc.returncode, json.loads(proc.stdout)


def _extract_copy(zpath: Path, dest_parent: Path) -> Path:
    dest_parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(zpath) as zf:
        zf.extractall(dest_parent)
    proj = dest_parent / "PID_Project_Balance_Car"
    assert (proj / "PID_Project_Balance_Car.ioc").is_file()
    return proj


@pytest.fixture(scope="module")
def _isolated_deps_store(tmp_path_factory: pytest.TempPathFactory) -> Iterator[dict[str, Any]]:
    """Module-scoped store guaranteeing disposable DB/FW copy cleanup and source cache integrity checks."""
    store: dict[str, Any] = {"iso_root": None, "sources": None, "deps": None}
    try:
        yield store
    finally:
        iso_root = store.get("iso_root")
        if iso_root is not None and Path(iso_root).exists():
            shutil.rmtree(iso_root, ignore_errors=True)
        sources = store.get("sources")
        if sources is not None:
            db_src, fw_src, sig_db, sig_fw = sources
            assert tree_integrity_signature(db_src) == sig_db, "Source DB.6.0.150 cache was mutated!"
            assert tree_integrity_signature(fw_src) == sig_fw, "Source FW_F1 V1.8.6 cache was mutated!"


@pytest.fixture
def isolated_cube_deps(
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    _isolated_deps_store: dict[str, Any],
    tmp_path_factory: pytest.TempPathFactory,
) -> tuple[Path, Path]:
    """R1-P1-06: Copy real DB.6.0.150 & FW_F1 V1.8.6 ONCE per module into a disposable temp root."""
    if _isolated_deps_store["deps"] is None:
        sig_db = tree_integrity_signature(cubemx_db_150)
        sig_fw = tree_integrity_signature(cubemx_fw_f1_186)
        iso_root = tmp_path_factory.mktemp("cubemx_isolated_deps")
        _isolated_deps_store["iso_root"] = iso_root
        _isolated_deps_store["sources"] = (cubemx_db_150, cubemx_fw_f1_186, sig_db, sig_fw)
        _isolated_deps_store["deps"] = copy_deps_to_isolated_root(
            cubemx_db_150, cubemx_fw_f1_186, iso_root
        )
    return _isolated_deps_store["deps"]


def _run_cubemx_generate(
    proj_dir: Path,
    cubemx_bundle: dict[str, Path],
    db_150: Path,
    fw_f1_186: Path,
    work_dir: Path,
    *,
    mode: str = "change",
    run_id: str | None = None,
    timeout_s: int = 90,
    isolated_deps: tuple[Path, Path] | None = None,
) -> dict[str, Any]:
    """Run STM32CubeMX CLI -q inside an isolated temp home (zero writable links to real user caches)."""
    work_dir.mkdir(parents=True, exist_ok=True)
    _, pre_snap, _ = _run_py(AUDIT_PROJ, "snapshot", proj_dir)
    ioc = proj_dir / "PID_Project_Balance_Car.ioc"
    input_ioc_sha = hashlib.sha256(ioc.read_bytes()).hexdigest()
    eff_run_id = run_id or f"{mode}-{work_dir.name}"

    script_file = work_dir / "cubemx_run.mx"
    log_file = work_dir / "cubemx.log"
    log_report_file = work_dir / "cubemx_log_report.json"

    ioc_arg = f'"{ioc}"' if " " in str(ioc) else str(ioc)
    proj_arg = f'"{proj_dir}"' if " " in str(proj_dir) else str(proj_dir)
    script_file.write_text(
        "popupwrapper set\n"
        'popupwrapper record_answer "New STM32Cube firmware version available" OK\n'
        f"config load {ioc_arg}\n"
        f"project path {proj_arg}\n"
        "project generate\n"
        "exit\n",
        encoding="utf-8",
    )

    t0 = time.monotonic()
    timed_out = False
    rc: int | None = None
    with isolated_cube_home(
        work_dir,
        db_150,
        fw_f1_186,
        real_mx_dir=Path.home() / ".stm32cubemx",
        prebuilt_isolated_deps=isolated_deps,
        cleanup=True,
    ) as fake_home:
        cmd = [
            str(cubemx_bundle["java"]),
            "-Djavax.net.ssl.trustStoreType=WINDOWS-ROOT",
            "-Dsun.java2d.d3d=false",
            "--add-exports",
            "java.desktop/sun.awt=ALL-UNNAMED",
            "--add-opens",
            "java.desktop/java.awt=ALL-UNNAMED",
            "-Dfile.encoding=UTF8",
            f"-Duser.home={fake_home}",
            "-jar",
            str(cubemx_bundle["exe"]),
            "-q",
            str(script_file),
        ]
        try:
            proc = subprocess.run(
                cmd,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout_s,
                check=False,
            )
            rc = proc.returncode
            raw_log = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
        except subprocess.TimeoutExpired as exc:
            timed_out = True
            out_b = exc.stdout or b""
            err_b = exc.stderr or b""
            out_s = out_b.decode("utf-8", errors="replace") if isinstance(out_b, bytes) else out_b
            err_s = err_b.decode("utf-8", errors="replace") if isinstance(err_b, bytes) else err_b
            raw_log = out_s + ("\n" + err_s if err_s else "")

    elapsed = round(time.monotonic() - t0, 2)
    log_file.write_text(raw_log, encoding="utf-8")
    _, post_snap, _ = _run_py(AUDIT_PROJ, "snapshot", proj_dir)

    parse_args: list[object] = [
        "parse-cubemx-log",
        log_file,
        "--toolchain",
        "STM32CubeIDE",
        "--mode",
        mode,
        "--run-id",
        eff_run_id,
        "--input-ioc-sha256",
        input_ioc_sha,
        "--input-snapshot-sha256",
        pre_snap["tree_sha256"],
        "--output-snapshot-sha256",
        post_snap["tree_sha256"],
        "--project-dir",
        proj_dir,
    ]
    if rc is not None:
        parse_args.extend(["--exit-code", rc])
    if timed_out:
        parse_args.append("--timed-out")
    parse_rc, parse_rep, _ = _run_py(AUDIT_PROJ, *parse_args)
    log_report_file.write_text(json.dumps(parse_rep, indent=2), encoding="utf-8")

    ioc_meta = read_ioc_versions(ioc) if ioc.is_file() else {}

    return {
        "rc": rc,
        "timed_out": timed_out,
        "elapsed_s": elapsed,
        "log_file": log_file,
        "log_report_file": log_report_file,
        "parse_rc": parse_rc,
        "log_report": parse_rep,
        "ioc_meta": ioc_meta,
    }


def _collect_expected_mappings(proj_dir: Path) -> tuple[dict[str, str], list[str]]:
    """Independently freeze expected {src: obj} from .cproject sourceEntries + source tree; read objects.list separately for link order."""
    cproj = proj_dir / ".cproject"
    tree = ET.fromstring(cproj.read_text(encoding="utf-8", errors="ignore"))
    source_roots: list[tuple[str, list[str]]] = []
    for cfg in tree.findall(".//configuration"):
        if cfg.attrib.get("name", "").lower() == "debug":
            for ent in cfg.findall(".//sourceEntries/entry"):
                if ent.attrib.get("kind") == "sourcePath":
                    name = ent.attrib.get("name", "").strip().strip("/")
                    excl = [p.strip().strip("/") for p in ent.attrib.get("excluding", "").split("|") if p.strip()]
                    source_roots.append((name, excl))
            break
    assert source_roots, ".cproject Debug configuration missing <sourceEntries>"

    mappings: dict[str, str] = {}
    for root_rel, exclusions in source_roots:
        sroot = proj_dir / root_rel if root_rel else proj_dir
        if not sroot.is_dir():
            continue
        for dp, dns, fns in os.walk(sroot):
            dns[:] = sorted(d for d in dns if d not in (".git", "__pycache__", "Debug", "Release"))
            for fn in sorted(fns):
                p = Path(dp) / fn
                if p.suffix.lower() not in (".c", ".s", ".cpp"):
                    continue
                rel_src = p.relative_to(proj_dir).as_posix()
                rel_under = rel_src[len(root_rel) + 1 :] if root_rel and rel_src.startswith(root_rel + "/") else rel_src
                if any(
                    rel_under == ex or rel_under.startswith(ex + "/") or rel_src == ex or rel_src.startswith(ex + "/")
                    for ex in exclusions
                ):
                    continue
                mappings[rel_src] = p.with_suffix(".o").relative_to(proj_dir).as_posix()

    obj_list = proj_dir / "Debug" / "objects.list"
    raw = obj_list.read_text(encoding="utf-8", errors="replace")
    objects = [m.group(1).lstrip("./") for m in _OBJ_LINE_RE.finditer(raw)]
    return mappings, objects


def _clean_debug_outputs(debug_dir: Path) -> list[str]:
    """Remove stale compiled/linked outputs while preserving Debug/makefile, objects.list, subdir.mk."""
    stale_suffixes = (".o", ".d", ".su", ".cyclo", ".elf", ".map", ".bin", ".hex", ".list")
    removed: list[str] = []
    for p in sorted(debug_dir.rglob("*")):
        if not p.is_file():
            continue
        if p.name == "objects.list":
            continue
        if p.suffix.lower() in stale_suffixes:
            removed.append(p.relative_to(debug_dir).as_posix())
            p.unlink()
    return removed


def _apply_minimal_ld_fix(proj_dir: Path) -> dict[str, Any]:
    """Replace original machine's hardcoded absolute .ld path in Debug/makefile with ../STM32F103C8TX_FLASH.ld."""
    mf = proj_dir / "Debug" / "makefile"
    before = mf.read_text(encoding="utf-8", errors="replace")
    hits = _LD_ABS_RE.findall(before)
    after = _LD_ABS_RE.sub("../STM32F103C8TX_FLASH.ld", before)
    if after != before:
        mf.write_text(after, encoding="utf-8")
    return {"replaced_count": len(hits), "changed": after != before}


def _toolchain_versions(arm_gcc: dict[str, Path]) -> tuple[str, str]:
    gcc_v = subprocess.run(
        [str(arm_gcc["gcc"]), "--version"], capture_output=True, text=True, check=True
    ).stdout.splitlines()[0].strip()
    obj_v = subprocess.run(
        [str(arm_gcc["objcopy"]), "--version"], capture_output=True, text=True, check=True
    ).stdout.splitlines()[0].strip()
    return gcc_v, obj_v


def _clean_build(
    proj_dir: Path,
    gnu_make: Path,
    arm_gcc: dict[str, Path],
    work_dir: Path,
    *,
    fix_ld_path: bool = True,
    same_functional_input: bool = False,
    cubemx_version: str | None = None,
    db_version: str | None = None,
    fw_version: str | None = None,
) -> dict[str, Any]:
    """Run clean build via GNU Make + Arm GCC and emit measured build manifest for audit_project.py."""
    work_dir.mkdir(parents=True, exist_ok=True)
    debug_dir = proj_dir / "Debug"
    _clean_debug_outputs(debug_dir)
    preexisting_objs = [
        p.relative_to(debug_dir).as_posix() for p in debug_dir.rglob("*.o") if p.is_file()
    ]
    assert preexisting_objs == [], f"Stale objects remained before clean build: {preexisting_objs}"

    ld_fix = _apply_minimal_ld_fix(proj_dir) if fix_ld_path else {"replaced_count": 0, "changed": False}
    expected_mappings, link_order = _collect_expected_mappings(proj_dir)

    t0 = time.monotonic()
    proc = subprocess.run(
        [str(gnu_make), "-C", str(debug_dir), "-j4", "all"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=False,
    )
    elapsed = round(time.monotonic() - t0, 2)
    log_text = (proc.stdout or "") + ("\n" + proc.stderr if proc.stderr else "")
    log_file = work_dir / "build.log"
    log_file.write_text(log_text, encoding="utf-8")

    elf_path = debug_dir / "PID_Project_Balance_Car.elf"
    map_path = debug_dir / "PID_Project_Balance_Car.map"
    bin_path = debug_dir / "PID_Project_Balance_Car.bin"
    bin_sha: str | None = None
    bin_bytes: int | None = None
    sections: dict[str, int] | None = None
    built_objects = [o for o in link_order if (debug_dir / o).is_file()]

    if proc.returncode == 0 and elf_path.is_file():
        subprocess.run(
            [str(arm_gcc["objcopy"]), "-O", "binary", str(elf_path), str(bin_path)],
            check=True,
            capture_output=True,
        )
        raw_bin = bin_path.read_bytes()
        bin_sha = hashlib.sha256(raw_bin).hexdigest()
        bin_bytes = len(raw_bin)
        sz = subprocess.run(
            [str(arm_gcc["size"]), str(elf_path)],
            check=True,
            capture_output=True,
            text=True,
        ).stdout.splitlines()
        if len(sz) >= 2:
            parts = sz[1].split()
            if len(parts) >= 4:
                sections = {"text": int(parts[0]), "data": int(parts[1]), "bss": int(parts[2])}

    gcc_ver, obj_ver = _toolchain_versions(arm_gcc)
    measured_fp = collect_measured_build_fingerprint(
        proj_dir,
        log_text,
        link_order,
        compiler_version=gcc_ver,
        binutils_version=obj_ver,
        objcopy_flags="-O binary",
        same_functional_input=same_functional_input,
        cubemx_version=cubemx_version,
        db_version=db_version,
        fw_version=fw_version,
        linker_script_rel="../STM32F103C8TX_FLASH.ld" if fix_ld_path else None,
    )
    manifest = {
        "exit_code": proc.returncode,
        "build_dir": str(debug_dir),
        "expected_mappings": expected_mappings,
        "response_files": {"objects.list": link_order},
        "link_inputs": built_objects if proc.returncode == 0 else [],
        "preexisting_objects": preexisting_objs,
        "toolchain_fingerprint": measured_fp,
    }
    manifest_file = work_dir / "build_manifest.json"
    manifest_file.write_text(json.dumps(manifest, indent=2), encoding="utf-8")

    return {
        "rc": proc.returncode,
        "elapsed_s": elapsed,
        "ld_fix": ld_fix,
        "log_file": log_file,
        "manifest_file": manifest_file,
        "elf_path": elf_path if elf_path.is_file() else None,
        "map_path": map_path if map_path.is_file() else None,
        "bin_path": bin_path if bin_path.is_file() else None,
        "bin_sha256": bin_sha,
        "bin_bytes": bin_bytes,
        "sections": sections,
    }


def _disasm_symbol(arm_gcc: dict[str, Path], elf_path: Path, symbol: str) -> str:
    proc = subprocess.run(
        [str(arm_gcc["objdump"]), "-d", f"--disassemble={symbol}", str(elf_path)],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    body = "\n".join(
        line for line in proc.stdout.splitlines() if re.match(r"^\s*[0-9a-f]+:\s", line)
    )
    assert body, f"Missing instructions for {symbol}"
    return body


def _thumb_instructions(disassembly: str) -> list[str]:
    return [
        " ".join(re.sub(r"^\s*[0-9a-f]+:\s+(?:[0-9a-f]{4,8}\s+)+", "", line).split("@", 1)[0].split())
        for line in disassembly.splitlines()
    ]


def _has_immediate_store(disassembly: str, value: int, offset: int) -> bool:
    instructions = _thumb_instructions(disassembly)
    for move, store in pairwise(instructions):
        reg = re.fullmatch(rf"mov(?:s|w|\.w)? (r\d+), #{value}", move)
        if reg and re.fullmatch(rf"str(?:\.w)? {reg[1]}, \[r\d+, #{offset}\]", store):
            return True
    return False


def _has_led_level(disassembly: str, level: int) -> bool:
    instructions = _thumb_instructions(disassembly)
    for i, insn in enumerate(instructions):
        if not re.fullmatch(r"bl(?:\.w)? \S+ <HAL_GPIO_WritePin>", insn):
            continue
        args = instructions[max(0, i - 5):i]
        if any(re.fullmatch(r"mov(?:s|w|\.w)? r1, #8192", arg) for arg in args) and any(
            re.fullmatch(rf"mov(?:s|w|\.w)? r2, #{level}", arg) for arg in args
        ):
            return True
    return False


def _assert_pre_generation_gate(
    ioc_ref: Path, ioc_mod: Path, expected_changes: int
) -> dict[str, Any]:
    """Run check_ioc.py --diff + schfirm check-resources --from-ioc and enforce unified gate."""
    ci_rc, ci_rep, _ = _run_py(CHECK_IOC, ioc_ref, "--diff", ioc_mod)
    assert ci_rc == 0 and ci_rep["diff"]["change_count"] == expected_changes
    cr_rc, cr_rep = _run_schfirm("check-resources", "--from-ioc", ioc_mod, "--baseline-ioc", ioc_ref)
    gate = evaluate_pre_generation_gate(
        ci_rc, ci_rep, cr_rc, cr_rep, candidate_path=ioc_mod, baseline_path=ioc_ref
    )
    assert gate["allowed"] is True, f"Pre-generation gate blocked/failed: {gate}"
    return {"ioc_diff": ci_rep, "resource_report": cr_rep, "gate": gate}


def _replace_ioc_lines(ioc_path: Path, replacements: list[tuple[str, str]]) -> None:
    text = ioc_path.read_text(encoding="utf-8")
    for old, new in replacements:
        assert old in text, f"Expected IOC line not found: {old!r}"
        text = text.replace(old, new, 1)
    ioc_path.write_text(text, encoding="utf-8")


def _assert_honest_gen_status(log_rep: dict[str, Any]) -> str:
    """Allow PASS when clean, require CONDITIONAL_PASS whenever unexplained errors exist (never upgrade!)."""
    st = str(log_rep["status"])
    assert st in ("PASS", "CONDITIONAL_PASS"), log_rep
    ce_err = int(log_rep["diagnostics"]["code_engine_errors"])
    opt_err = int(log_rep["diagnostics"]["optional_message_errors"]["total"])
    other_err = int(log_rep["diagnostics"]["other_errors"])
    if ce_err > 0 or opt_err > 0 or other_err > 0:
        assert st == "CONDITIONAL_PASS", f"Unexplained errors ({ce_err}/{opt_err}) must not upgrade to PASS"
    assert log_rep["generated_records"]["source_header_count"] >= 1
    return st


def _generation_evidence(gen: dict[str, Any]) -> dict[str, Any]:
    log = gen["log_report"]
    return {
        "process_exit_code": gen["rc"],
        "timed_out": gen["timed_out"],
        "status": log["status"],
        "provenance": log.get("provenance"),
        "app_version": log.get("app_version"),
        "generation_dbs": log.get("generation_dbs"),
        "db_trace": log.get("db_trace_dedup"),
        "versions": gen["ioc_meta"],
        "diagnostics": log.get("diagnostics"),
        "failure_reasons": log.get("failure_reasons"),
    }


def _require_generation(gen: dict[str, Any], expected_versions: dict[str, str]) -> str:
    result = _generation_evidence(gen)
    assert gen["rc"] == 0 and not gen["timed_out"], result
    assert gen["ioc_meta"] == expected_versions, result
    assert gen["log_report"]["generation_dbs"] == [expected_versions["MxDb.Version"]], result
    return _assert_honest_gen_status(gen["log_report"])


def _assert_preserved_user_code(comparison: dict[str, Any]) -> None:
    user = comparison["user_code"]
    assert user["before_count"] == user["after_count"] == user["preserved_exact_count"] == 160
    assert comparison["protected_dir_changes"] == []


@pytest.fixture
def audited_control(
    guarded_balance_zip: Path,
    cubemx_bundle: dict[str, Path],
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    isolated_cube_deps: tuple[Path, Path],
    tmp_path_factory: pytest.TempPathFactory,
    _isolated_deps_store: dict[str, Any],
) -> dict[str, Any]:
    """Share a verified, pre-build A tree. Every change test still gets its own new inputs."""
    cached = _isolated_deps_store.get("control")
    if cached is not None:
        return cached

    control_root = tmp_path_factory.mktemp("balance_control")
    ref = _extract_copy(guarded_balance_zip, control_root / "ref")
    control = _extract_copy(guarded_balance_zip, control_root / "A")
    versions = read_ioc_versions(ref / "PID_Project_Balance_Car.ioc")
    assert versions == {
        "MxCube.Version": "6.15.0",
        "MxDb.Version": "DB.6.0.150",
        "ProjectManager.FirmwarePackage": "STM32Cube FW_F1 V1.8.6",
    }
    gen = _run_cubemx_generate(
        control, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, control_root / "mx_A",
        mode="control", run_id="control-A", isolated_deps=isolated_cube_deps,
    )
    summary = _generation_evidence(gen)
    _record_evidence("control_A_generation", summary)
    status = _require_generation(gen, versions)
    rc, cmp, _ = _run_py(
        AUDIT_PROJ, "compare-projects", ref, control, "--mode", "control",
        "--log-report", gen["log_report_file"],
    )
    assert rc == 0 and cmp["status"] == status, cmp
    _assert_preserved_user_code(cmp)
    diff = cmp["file_diff"]
    assert diff["added"] == diff["removed"] == []
    assert set(diff["changed"]) <= {
        ".cproject", ".settings/language.settings.xml", "PID_Project_Balance_Car.ioc"
    }
    cached = {"path": control, "gen": gen, "comparison": cmp, "versions": versions}
    _isolated_deps_store["control"] = cached
    return cached


@pytest.mark.cubemx_e2e
def test_e2e_control_c01_usart3_c09_compat_c10_repeat(
    guarded_balance_zip: Path,
    cubemx_bundle: dict[str, Path],
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    isolated_cube_deps: tuple[Path, Path],
    audited_control: dict[str, Any],
    arm_gcc_toolchain: dict[str, Path],
    gnu_make_bin: Path,
    tmp_path: Path,
) -> None:
    """Control (ref/rawA/fullA) + C01 (USART3 9600->57600) + C09 (6.15.0 compat) + C10 (repeat)."""
    # 0. Environment capture + preflight on untouched reference copy
    env_rc, env_rep, env_raw = _run_py(
        CHECK_ENV, "--cubemx", cubemx_bundle["exe"], "--target-db", "DB.6.0.150", "--target-fw", "STM32Cube FW_F1 V1.8.6"
    )
    assert env_rc == 0
    env_json = tmp_path / "env.json"
    env_json.write_text(env_raw, encoding="utf-8")

    ref_dir = _extract_copy(guarded_balance_zip, tmp_path / "ref")
    pf_rc, pf_rep, _ = _run_py(AUDIT_PROJ, "preflight", ref_dir, "--env-json", env_json)
    assert pf_rc == 1  # Original Debug/makefile has absolute .ld path on lines 65 & 66
    assert pf_rep["ioc_metadata"]["mxcube_version"] == "6.15.0"
    assert pf_rep["ioc_metadata"]["mxdb_version"] == "DB.6.0.150"
    assert pf_rep["compatibility"]["missing_matching_db"] is False
    assert pf_rep["compatibility"]["missing_matching_firmware"] is False
    err_issues = [i for i in pf_rep["build_portability"]["issues"] if i["severity"] == "error"]
    assert sorted((i["code"], i.get("file"), i.get("line")) for i in err_issues) == [
        ("ABSOLUTE_PATH_IN_BUILD_FILE", "Debug/makefile", 65),
        ("ABSOLUTE_PATH_IN_BUILD_FILE", "Debug/makefile", 66),
    ]

    # Clean build reference copy (with minimal .ld path fix)
    ref_build = _clean_build(
        ref_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_ref",
        fix_ld_path=True, same_functional_input=True,
    )
    assert ref_build["rc"] == 0 and ref_build["bin_sha256"] is not None

    # Reuse the validated pre-build A tree. Build only its separate copies.
    a_dir = audited_control["path"]
    gen_a = audited_control["gen"]
    cmp_ctrl = audited_control["comparison"]
    orig_snap_dir = _extract_copy(guarded_balance_zip, tmp_path / "orig_clean")
    mx_app_ver = gen_a["log_report"]["app_version"]
    assert isinstance(mx_app_ver, str) and mx_app_ver and mx_app_ver != "6.15.0"

    # Build rawA (without .ld fix) -> must fail link on original absolute path with 35/35 compiled
    raw_a_dir = tmp_path / "raw_A_build"
    shutil.copytree(a_dir, raw_a_dir)
    raw_a = _clean_build(
        raw_a_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_rawA",
        fix_ld_path=False, cubemx_version=mx_app_ver,
    )
    assert raw_a["rc"] != 0 and raw_a["elf_path"] is None
    raw_cmp_rc, raw_cmp, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_build["log_file"], raw_a["log_file"],
        "--build-a", ref_build["manifest_file"], "--build-b", raw_a["manifest_file"],
    )
    assert raw_cmp_rc == 1
    assert raw_cmp["new_build"]["compile_coverage"]["unique_compiled_count"] == 35
    assert raw_cmp["diagnostics"]["portability_error_count"] >= 1

    # Build fullA (with minimal .ld fix) -> BIN identical to THIS run's ref
    full_a_dir = tmp_path / "full_A_build"
    shutil.copytree(a_dir, full_a_dir)
    full_a = _clean_build(
        full_a_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_fullA",
        fix_ld_path=True, same_functional_input=True, cubemx_version=mx_app_ver,
    )
    assert json.loads(full_a["manifest_file"].read_text(encoding="utf-8"))["toolchain_fingerprint"]["cubemx_version"] == mx_app_ver
    assert full_a["rc"] == 0 and full_a["bin_sha256"] == ref_build["bin_sha256"]
    cmp_bld_a_rc, cmp_bld_a, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_build["log_file"], full_a["log_file"],
        "--build-a", ref_build["manifest_file"], "--build-b", full_a["manifest_file"],
        "--bin-a", ref_build["bin_path"], "--bin-b", full_a["bin_path"],
        "--elf-a", ref_build["elf_path"], "--elf-b", full_a["elf_path"],
        "--map-a", ref_build["map_path"], "--map-b", full_a["map_path"],
        "--symbol", "MX_USART3_UART_Init",
    )
    assert cmp_bld_a_rc == 0 and cmp_bld_a["status"] == "PASS"
    assert cmp_bld_a["bin_comparison"]["identical"] is True
    assert cmp_bld_a["diagnostics"]["new_warning_count"] == 0

    # 2. C01 Change group B: USART3.BaudRate 9600 -> 57600
    b_dir = _extract_copy(guarded_balance_zip, tmp_path / "group_B")
    ioc_b = b_dir / "PID_Project_Balance_Car.ioc"
    ioc_orig = orig_snap_dir / "PID_Project_Balance_Car.ioc"
    _replace_ioc_lines(ioc_b, [("USART3.BaudRate=9600", "USART3.BaudRate=57600")])

    # Pre-generation gates: check_ioc.py --diff & schfirm check-resources --from-ioc
    pre_c01 = _assert_pre_generation_gate(ioc_orig, ioc_b, expected_changes=1)
    ci_rep = pre_c01["ioc_diff"]
    b_pre_dir = tmp_path / "group_B_pre"
    shutil.copytree(b_dir, b_pre_dir)

    # Freeze C01 minimal expectation BEFORE calling CubeMX (R1.4 §2.1 & §5.1)
    expect_c01 = tmp_path / "expect_c01.json"
    expect_c01.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/usart.c", "PID_Project_Balance_Car.ioc"],
                "allowed_ioc_keys": ["USART3.BaudRate"],
                "expected_ioc_values": {"USART3.BaudRate": "57600"},
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
                "forbidden_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 9600;"]},
            }
        ),
        encoding="utf-8",
    )

    gen_b = _run_cubemx_generate(
        b_dir, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, tmp_path / "mx_B",
        mode="change", run_id="c01-B", isolated_deps=isolated_cube_deps,
    )
    log_b = gen_b["log_report"]
    st_b = _require_generation(gen_b, audited_control["versions"])

    # Compare A -> B (isolates real change from common CubeMX metadata additions; verify pre-gen input snapshot!)
    cmp_c01_rc, cmp_c01, _ = _run_py(
        AUDIT_PROJ, "compare-projects", a_dir, b_dir,
        "--mode", "change", "--expect", expect_c01,
        "--log-report", gen_b["log_report_file"], "--pre-gen-dir", b_pre_dir,
    )
    assert cmp_c01_rc == 0 and cmp_c01["status"] == st_b
    assert sorted(cmp_c01["file_diff"]["changed"]) == [
        "Core/Src/usart.c", "PID_Project_Balance_Car.ioc"
    ]
    _assert_preserved_user_code(cmp_c01)

    # Clean build fullB
    full_b_dir = tmp_path / "full_B_build"
    shutil.copytree(b_dir, full_b_dir)
    full_b = _clean_build(
        full_b_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_fullB",
        fix_ld_path=True, same_functional_input=False, cubemx_version=mx_app_ver,
    )
    assert full_b["rc"] == 0
    cmp_bld_b_rc, cmp_bld_b, _ = _run_py(
        AUDIT_PROJ, "compare-builds", full_a["log_file"], full_b["log_file"],
        "--build-a", full_a["manifest_file"], "--build-b", full_b["manifest_file"],
        "--bin-a", full_a["bin_path"], "--bin-b", full_b["bin_path"],
        "--elf-a", full_a["elf_path"], "--elf-b", full_b["elf_path"],
        "--map-a", full_a["map_path"], "--map-b", full_b["map_path"],
        "--symbol", "MX_USART3_UART_Init",
    )
    assert cmp_bld_b_rc == 0 and cmp_bld_b["status"] == "PASS"
    assert cmp_bld_b["new_build"]["compile_coverage"]["coverage_verified"] is True
    assert cmp_bld_b["new_build"]["compile_coverage"]["unique_compiled_count"] == 35
    assert cmp_bld_b["new_build"]["link_coverage"]["link_verified"] is True
    assert cmp_bld_b["symbol_check"]["new_status"] == "active_linked"
    assert cmp_bld_b["diagnostics"]["new_warning_count"] == 0
    assert cmp_bld_b["bin_comparison"]["hash_comparable"] is False
    assert cmp_bld_b["bin_comparison"]["diff_byte_count"] > 0

    # Disassembly confirms active call chain main -> MX_USART3_UART_Init and 57600 (0xe100)
    dis_main = _disasm_symbol(arm_gcc_toolchain, full_b["elf_path"], "main")
    dis_u3_a = _disasm_symbol(arm_gcc_toolchain, full_a["elf_path"], "MX_USART3_UART_Init")
    dis_u3_b = _disasm_symbol(arm_gcc_toolchain, full_b["elf_path"], "MX_USART3_UART_Init")
    assert "MX_USART3_UART_Init" in dis_main and "HAL_UART_Init" in dis_u3_b
    assert ("#9600" in dis_u3_a or "0x2580" in dis_u3_a)
    assert ("#57600" in dis_u3_b or "0xe100" in dis_u3_b)

    # 3. C10 Repeat generation on fresh copy of generated B (pre-build snapshot!)
    rep_dir = tmp_path / "group_repeat" / "PID_Project_Balance_Car"
    shutil.copytree(b_dir, rep_dir)
    gen_rep = _run_cubemx_generate(
        rep_dir, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, tmp_path / "mx_repeat",
        mode="repeat", run_id="c10-repeat", isolated_deps=isolated_cube_deps,
    )
    st_rep = _require_generation(gen_rep, audited_control["versions"])
    cmp_rep_rc, cmp_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", b_dir, rep_dir,
        "--mode", "repeat",
        "--log-report", gen_rep["log_report_file"],
        "--prior-log-report", gen_b["log_report_file"],
    )
    assert cmp_rep_rc == 0 and cmp_rep["status"] == st_rep
    assert cmp_rep["file_diff"]["persistent_change_count"] == 0
    _assert_preserved_user_code(cmp_rep)
    _, b_snapshot, _ = _run_py(AUDIT_PROJ, "snapshot", b_dir)
    _, repeat_snapshot, _ = _run_py(AUDIT_PROJ, "snapshot", rep_dir)
    assert b_snapshot["summary"]["user_code_nonempty_count"] == 26
    assert repeat_snapshot["summary"]["user_code_nonempty_count"] == 26

    # 3b. R1.4 §5.3 offline fault-injection replay on isolated copies of real C01/C10 materials
    # (explicitly tagged as fault_injection — NOT additional real CubeMX generations)
    fi_root = tmp_path / "r14_fault_injection"
    fi_root.mkdir(parents=True, exist_ok=True)
    real_log_b = json.loads(gen_b["log_report_file"].read_text(encoding="utf-8"))

    # FI-D1: tamper ONLY input_ioc_sha256 on real C01 log report -> FAIL / input_ioc_digest_mismatch
    fi_d1_log = fi_root / "fi_d1_log.json"
    d1_obj = json.loads(json.dumps(real_log_b))
    d1_obj["provenance"]["input_ioc_sha256"] = "f" * 64
    fi_d1_log.write_text(json.dumps(d1_obj), encoding="utf-8")
    fi_d1_rc, fi_d1_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", a_dir, b_dir,
        "--mode", "change", "--expect", expect_c01,
        "--log-report", fi_d1_log, "--pre-gen-dir", b_pre_dir,
    )
    assert fi_d1_rc == 1 and fi_d1_rep["status"] == "FAIL", fi_d1_rep
    assert "input_ioc_digest_mismatch:PID_Project_Balance_Car.ioc" in fi_d1_rep["failure_reasons"]

    # FI-D2: omit run_id & mode on real C01 log report -> BLOCKED
    fi_d2_log = fi_root / "fi_d2_log.json"
    d2_obj = json.loads(json.dumps(real_log_b))
    d2_obj["provenance"].pop("run_id", None)
    d2_obj["provenance"].pop("mode", None)
    fi_d2_log.write_text(json.dumps(d2_obj), encoding="utf-8")
    fi_d2_rc, fi_d2_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", a_dir, b_dir,
        "--mode", "change", "--expect", expect_c01,
        "--log-report", fi_d2_log, "--pre-gen-dir", b_pre_dir,
    )
    assert fi_d2_rc == 2 and fi_d2_rep["status"] == "BLOCKED", fi_d2_rep
    assert "missing_run_id" in fi_d2_rep["blocked_reasons"]
    assert any("invalid_run_mode" in r for r in fi_d2_rep["blocked_reasons"])

    # FI-D3: remove Core/Src/usart.c line from copy of real C01 raw log & re-parse -> FAIL / required_generated_file_missing
    fi_d3_raw = fi_root / "fi_d3_cubemx.log"
    orig_raw_lines = gen_b["log_file"].read_text(encoding="utf-8", errors="replace").splitlines()
    fi_d3_raw.write_text(
        "\n".join(ln for ln in orig_raw_lines if not ("Generated code:" in ln and "usart.c" in ln)) + "\n",
        encoding="utf-8",
    )
    _, pre_b_snap, _ = _run_py(AUDIT_PROJ, "snapshot", b_pre_dir)
    _, post_b_snap, _ = _run_py(AUDIT_PROJ, "snapshot", b_dir)
    fi_d3_parse_rc, fi_d3_parsed, _ = _run_py(
        AUDIT_PROJ, "parse-cubemx-log", fi_d3_raw, "--exit-code", "0",
        "--toolchain", "STM32CubeIDE", "--mode", "change", "--run-id", "fi-d3-real",
        "--input-ioc-sha256", hashlib.sha256((b_pre_dir / "PID_Project_Balance_Car.ioc").read_bytes()).hexdigest(),
        "--input-snapshot-sha256", pre_b_snap["tree_sha256"],
        "--output-snapshot-sha256", post_b_snap["tree_sha256"],
        "--project-dir", b_dir,
    )
    assert fi_d3_parse_rc == 0, fi_d3_parsed
    fi_d3_log = fi_root / "fi_d3_log.json"
    fi_d3_log.write_text(json.dumps(fi_d3_parsed), encoding="utf-8")
    fi_d3_rc, fi_d3_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", a_dir, b_dir,
        "--mode", "change", "--expect", expect_c01,
        "--log-report", fi_d3_log, "--pre-gen-dir", b_pre_dir,
    )
    assert fi_d3_rc == 1 and fi_d3_rep["status"] == "FAIL", fi_d3_rep
    assert "required_generated_file_missing:Core/Src/usart.c" in fi_d3_rep["failure_reasons"]

    # FI-D4: mutate ONLY output IOC to 38400 in isolated copy of real B & refresh output snapshot -> FAIL / output_ioc_value_mismatch
    fi_d4_b = fi_root / "b_d4_38400"
    shutil.copytree(b_dir, fi_d4_b)
    _replace_ioc_lines(fi_d4_b / "PID_Project_Balance_Car.ioc", [("USART3.BaudRate=57600", "USART3.BaudRate=38400")])
    _, fi_d4_snap, _ = _run_py(AUDIT_PROJ, "snapshot", fi_d4_b)
    fi_d4_log = fi_root / "fi_d4_log.json"
    d4_obj = json.loads(json.dumps(real_log_b))
    d4_obj["provenance"]["output_snapshot_sha256"] = fi_d4_snap["tree_sha256"]
    # Both bindings refer to this isolated output. Keep the D4 replay a single-fault test.
    d4_obj["provenance"]["project_snapshot_sha256"] = fi_d4_snap["tree_sha256"]
    fi_d4_log.write_text(json.dumps(d4_obj), encoding="utf-8")
    fi_d4_rc, fi_d4_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", a_dir, fi_d4_b,
        "--mode", "change", "--expect", expect_c01,
        "--log-report", fi_d4_log, "--pre-gen-dir", b_pre_dir,
    )
    assert fi_d4_rc == 1 and fi_d4_rep["status"] == "FAIL", fi_d4_rep
    assert any("output_ioc_value_mismatch:USART3.BaudRate:" in r for r in fi_d4_rep["failure_reasons"])
    assert "log_output_snapshot_mismatch" not in fi_d4_rep["failure_reasons"]
    assert "generated_project_snapshot_mismatch" not in fi_d4_rep["failure_reasons"]

    # FI-D5: omit --prior-log-report on real C10 repeat -> BLOCKED / missing_prior_log_report
    fi_d5_rc, fi_d5_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", b_dir, rep_dir,
        "--mode", "repeat", "--log-report", gen_rep["log_report_file"],
    )
    assert fi_d5_rc == 2 and fi_d5_rep["status"] == "BLOCKED", fi_d5_rep
    assert "missing_prior_log_report" in fi_d5_rep["blocked_reasons"]

    _record_evidence(
        "r14_real_c01_c10_fault_injection",
        {
            "fault_injection": True,
            "source_real_runs": ["c01-B", "c10-repeat"],
            "control_c01_status": cmp_c01["status"],
            "control_c10_status": cmp_rep["status"],
            "D1": {"rc": fi_d1_rc, "status": fi_d1_rep["status"], "reasons": fi_d1_rep["failure_reasons"]},
            "D2": {"rc": fi_d2_rc, "status": fi_d2_rep["status"], "reasons": fi_d2_rep["blocked_reasons"]},
            "D3": {"rc": fi_d3_rc, "status": fi_d3_rep["status"], "reasons": fi_d3_rep["failure_reasons"]},
            "D4": {"rc": fi_d4_rc, "status": fi_d4_rep["status"], "reasons": fi_d4_rep["failure_reasons"]},
            "D5": {"rc": fi_d5_rc, "status": fi_d5_rep["status"], "reasons": fi_d5_rep["blocked_reasons"]},
        },
    )

    full_rep_dir = tmp_path / "full_repeat_build"
    shutil.copytree(rep_dir, full_rep_dir)
    full_rep = _clean_build(
        full_rep_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_repeat",
        fix_ld_path=True, same_functional_input=True, cubemx_version=mx_app_ver,
    )
    # Mark B manifest with same_functional_input=True for repeat hash comparability check
    b_man_same = tmp_path / "out_fullB_same_manifest.json"
    b_man_data = json.loads(full_b["manifest_file"].read_text(encoding="utf-8"))
    b_man_data["toolchain_fingerprint"]["same_functional_input"] = True
    b_man_same.write_text(json.dumps(b_man_data, indent=2), encoding="utf-8")

    cmp_bld_rep_rc, cmp_bld_rep, _ = _run_py(
        AUDIT_PROJ, "compare-builds", full_b["log_file"], full_rep["log_file"],
        "--build-a", b_man_same, "--build-b", full_rep["manifest_file"],
        "--bin-a", full_b["bin_path"], "--bin-b", full_rep["bin_path"],
        "--elf-a", full_b["elf_path"], "--elf-b", full_rep["elf_path"],
        "--map-a", full_b["map_path"], "--map-b", full_rep["map_path"],
        "--symbol", "MX_USART3_UART_Init",
    )
    assert cmp_bld_rep_rc == 0 and cmp_bld_rep["status"] == "PASS"
    assert cmp_bld_rep["bin_comparison"]["hash_comparable"] is True
    assert cmp_bld_rep["bin_comparison"]["identical"] is True
    assert full_rep["bin_sha256"] == full_b["bin_sha256"]

    _record_evidence(
        "control_c01_c09_c10",
        {
            "ref_bin_sha256": ref_build["bin_sha256"],
            "ref_bin_matches_historical": ref_build["bin_sha256"] == HIST_REF_BIN_SHA256,
            "rawA_rc": raw_a["rc"],
            "rawA_portability_errors": raw_cmp["diagnostics"]["portability_error_count"],
            "control_A_status": cmp_ctrl["status"],
            "control_A_changed_files": cmp_ctrl["file_diff"]["changed"],
            "control_A_bin_sha256": full_a["bin_sha256"],
            "c01_ioc_diff_count": ci_rep["diff"]["change_count"],
            "c01_log_status": gen_b["log_report"]["status"],
            "c01_log_gen_raw_src_tmp": [
                log_b["generated_records"]["raw_count"],
                log_b["generated_records"]["source_header_count"],
                log_b["generated_records"]["temp_count"],
            ],
            "c01_log_opt_err": log_b["diagnostics"]["optional_message_errors"],
            "c01_log_code_engine_err": log_b["diagnostics"]["code_engine_errors"],
            "c01_log_db_trace_raw": log_b["db_trace_raw"],
            "c01_log_db_trace_dedup": log_b["db_trace_dedup"],
            "c01_project_status": cmp_c01["status"],
            "c01_changed_files_vs_A": cmp_c01["file_diff"]["changed"],
            "c01_user_code_count": cmp_c01["user_code"]["after_count"],
            "c01_unique_compiled": cmp_bld_b["new_build"]["compile_coverage"]["unique_compiled_count"],
            "c01_warnings_pre_new": [
                cmp_bld_b["diagnostics"]["preexisting_warning_count"],
                cmp_bld_b["diagnostics"]["new_warning_count"],
            ],
            "c01_bin_sha256": full_b["bin_sha256"],
            "c01_bin_matches_historical": full_b["bin_sha256"] == HIST_C01_BIN_SHA256,
            "c01_bin_diff_bytes": cmp_bld_b["bin_comparison"]["diff_byte_count"],
            "c01_bin_diff_sample": cmp_bld_b["bin_comparison"]["diff_sample"],
            "c01_sections": full_b["sections"],
            "c09_ioc_meta_preserved": gen_b["ioc_meta"],
            "c09_cubemx_app_version": mx_app_ver,
            "c09_env_cubemx": env_rep["tools"]["stm32cubemx"],
            "c01_generation": _generation_evidence(gen_b),
            "c10_generation": _generation_evidence(gen_rep),
            "c10_user_code_exact": cmp_rep["user_code"]["preserved_exact_count"],
            "c10_nonempty_user_code": repeat_snapshot["summary"]["user_code_nonempty_count"],
            "c10_repeat_persistent_changes": cmp_rep["file_diff"]["persistent_change_count"],
            "c10_repeat_bin_sha256": full_rep["bin_sha256"],
            "c10_repeat_hash_comparable": cmp_bld_rep["bin_comparison"]["hash_comparable"],
            "c10_repeat_identical": cmp_bld_rep["bin_comparison"]["identical"],
        },
    )


@pytest.mark.cubemx_e2e
def test_e2e_c02_gpio_output_config(
    guarded_balance_zip: Path,
    cubemx_bundle: dict[str, Path],
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    isolated_cube_deps: tuple[Path, Path],
    audited_control: dict[str, Any],
    arm_gcc_toolchain: dict[str, Path],
    gnu_make_bin: Path,
    tmp_path: Path,
) -> None:
    """C02: Modify LED (PC13-TAMPER-RTC) GPIO output initial state & speed; verify gpio.c, main.h, disasm."""
    ref_dir = _extract_copy(guarded_balance_zip, tmp_path / "ref")
    mod_dir = _extract_copy(guarded_balance_zip, tmp_path / "mod")
    ioc_ref = ref_dir / "PID_Project_Balance_Car.ioc"
    ioc_mod = mod_dir / "PID_Project_Balance_Car.ioc"

    _replace_ioc_lines(
        ioc_mod,
        [
            (
                (
                    "PC13-TAMPER-RTC.GPIOParameters=GPIO_PuPd,GPIO_Label\n"
                    "PC13-TAMPER-RTC.GPIO_Label=LED\n"
                    "PC13-TAMPER-RTC.GPIO_PuPd=GPIO_PULLUP"
                ),
                (
                    "PC13-TAMPER-RTC.GPIOParameters=PinState,GPIO_Speed,GPIO_PuPd,GPIO_Label\n"
                    "PC13-TAMPER-RTC.GPIO_Label=LED\n"
                    "PC13-TAMPER-RTC.GPIO_PuPd=GPIO_PULLUP\n"
                    "PC13-TAMPER-RTC.GPIO_Speed=GPIO_SPEED_FREQ_MEDIUM\n"
                    "PC13-TAMPER-RTC.PinState=GPIO_PIN_SET"
                ),
            )
        ],
    )

    pre_c02 = _assert_pre_generation_gate(ioc_ref, ioc_mod, expected_changes=3)
    ci_rep = pre_c02["ioc_diff"]
    mod_pre = tmp_path / "mod_pre"
    shutil.copytree(mod_dir, mod_pre)

    # Freeze C02 expectation BEFORE calling CubeMX
    expect = tmp_path / "expect_c02.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/gpio.c", "PID_Project_Balance_Car.ioc"],
                "expected_snippets": {
                    "Core/Src/gpio.c": [
                        "HAL_GPIO_WritePin(LED_GPIO_Port, LED_Pin, GPIO_PIN_SET);",
                        "GPIO_InitStruct.Speed = GPIO_SPEED_FREQ_MEDIUM;",
                    ],
                    "Core/Inc/main.h": ["#define LED_Pin GPIO_PIN_13", "#define LED_GPIO_Port GPIOC"],
                },
                "allowed_ioc_keys": [
                    "PC13-TAMPER-RTC.GPIOParameters",
                    "PC13-TAMPER-RTC.GPIO_Speed",
                    "PC13-TAMPER-RTC.PinState",
                ],
                "expected_ioc_values": {
                    "PC13-TAMPER-RTC.GPIOParameters": {
                        "pre": "PinState,GPIO_Speed,GPIO_PuPd,GPIO_Label",
                        "post": "GPIO_Speed,PinState,GPIO_PuPd,GPIO_Label",
                        "reason": (
                            "STM32CubeMX canonicalizes PC13 GPIOParameters list order to "
                            "GPIO_Speed,PinState,GPIO_PuPd,GPIO_Label on writeback (same 4 parameters)"
                        ),
                    },
                    "PC13-TAMPER-RTC.GPIO_Speed": "GPIO_SPEED_FREQ_MEDIUM",
                    "PC13-TAMPER-RTC.PinState": "GPIO_PIN_SET",
                },
            }
        ),
        encoding="utf-8",
    )

    gen = _run_cubemx_generate(
        mod_dir, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, tmp_path / "mx_c02",
        isolated_deps=isolated_cube_deps,
    )
    st_c02 = _require_generation(gen, audited_control["versions"])
    mx_ver = gen["log_report"].get("app_version")
    assert isinstance(mx_ver, str) and mx_ver

    cmp_rc, cmp_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", audited_control["path"], mod_dir,
        "--mode", "change", "--expect", expect,
        "--log-report", gen["log_report_file"], "--pre-gen-dir", mod_pre,
    )
    assert cmp_rc == 0 and cmp_rep["status"] == st_c02
    _assert_preserved_user_code(cmp_rep)

    ref_build_dir = tmp_path / "build_ref" / ref_dir.name
    mod_build_dir = tmp_path / "build_B" / mod_dir.name
    shutil.copytree(ref_dir, ref_build_dir)
    shutil.copytree(mod_dir, mod_build_dir)
    ref_b = _clean_build(ref_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_ref")
    mod_b = _clean_build(mod_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_mod", cubemx_version=mx_ver)
    assert ref_b["rc"] == 0 and mod_b["rc"] == 0

    bld_rc, bld_rep, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_b["log_file"], mod_b["log_file"],
        "--build-a", ref_b["manifest_file"], "--build-b", mod_b["manifest_file"],
        "--bin-a", ref_b["bin_path"], "--bin-b", mod_b["bin_path"],
        "--elf-a", ref_b["elf_path"], "--elf-b", mod_b["elf_path"],
        "--map-a", ref_b["map_path"], "--map-b", mod_b["map_path"],
        "--symbol", "MX_GPIO_Init",
    )
    assert bld_rc == 0 and bld_rep["status"] == "PASS"
    assert bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"] == 35
    assert bld_rep["new_build"]["link_coverage"]["link_verified"] is True
    assert bld_rep["symbol_check"]["new_status"] == "active_linked"
    assert bld_rep["diagnostics"]["new_warning_count"] == 0
    assert bld_rep["bin_comparison"]["diff_byte_count"] > 0

    dis_main = _disasm_symbol(arm_gcc_toolchain, mod_b["elf_path"], "main")
    dis_gpio_ref = _disasm_symbol(arm_gcc_toolchain, ref_b["elf_path"], "MX_GPIO_Init")
    dis_gpio_mod = _disasm_symbol(arm_gcc_toolchain, mod_b["elf_path"], "MX_GPIO_Init")
    assert "MX_GPIO_Init" in dis_main
    assert _has_led_level(dis_gpio_ref, 0), dis_gpio_ref
    assert _has_led_level(dis_gpio_mod, 1), dis_gpio_mod
    assert (ref_dir / "Core/Inc/main.h").read_bytes() == (mod_dir / "Core/Inc/main.h").read_bytes()

    _record_evidence(
        "c02_gpio_output",
        {
            "ioc_diff_count": ci_rep["diff"]["change_count"],
            "log_status": gen["log_report"]["status"],
            "generation": _generation_evidence(gen),
            "project_status": cmp_rep["status"],
            "changed_files": cmp_rep["file_diff"]["changed"],
            "user_code_count": cmp_rep["user_code"]["after_count"],
            "unique_compiled": bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"],
            "warnings_pre_new": [
                bld_rep["diagnostics"]["preexisting_warning_count"],
                bld_rep["diagnostics"]["new_warning_count"],
            ],
            "bin_sha256": mod_b["bin_sha256"],
            "bin_diff_bytes": bld_rep["bin_comparison"]["diff_byte_count"],
            "sections": mod_b["sections"],
            "symbol_status": bld_rep["symbol_check"]["new_status"],
            "disasm_LED_GPIO_WritePin_levels": [0, 1],
            "main_h_bytes_unchanged": True,
        },
    )


@pytest.mark.cubemx_e2e
def test_e2e_c03_tim3_pwm_frequency_20khz(
    guarded_balance_zip: Path,
    cubemx_bundle: dict[str, Path],
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    isolated_cube_deps: tuple[Path, Path],
    audited_control: dict[str, Any],
    arm_gcc_toolchain: dict[str, Path],
    gnu_make_bin: Path,
    tmp_path: Path,
) -> None:
    """C03: TIM3 PWM 10 kHz -> 20 kHz via Prescaler 2-1 -> 0 keeping Period=3600-1 & Motor.c intact."""
    ref_dir = _extract_copy(guarded_balance_zip, tmp_path / "ref")
    mod_dir = _extract_copy(guarded_balance_zip, tmp_path / "mod")
    ioc_ref = ref_dir / "PID_Project_Balance_Car.ioc"
    ioc_mod = mod_dir / "PID_Project_Balance_Car.ioc"

    _replace_ioc_lines(ioc_mod, [("TIM3.Prescaler=2-1", "TIM3.Prescaler=0")])

    pre = _assert_pre_generation_gate(ioc_ref, ioc_mod, expected_changes=1)
    ci_rep = pre["ioc_diff"]
    mod_pre = tmp_path / "mod_pre"
    shutil.copytree(mod_dir, mod_pre)

    # Freeze C03 expectation BEFORE calling CubeMX
    expect = tmp_path / "expect_c03.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/tim.c", "PID_Project_Balance_Car.ioc"],
                "expected_snippets": {
                    "Core/Src/tim.c": [
                        "htim3.Init.Prescaler = 0;",
                        "htim3.Init.Period = 3600-1;",
                    ],
                    "Lib/Src/Motor.c": ["__HAL_TIM_SET_COMPARE(&htim3,TIM_CHANNEL_1,3600"],
                },
                "forbidden_snippets": {"Core/Src/tim.c": ["htim3.Init.Prescaler = 2-1;"]},
                "allowed_ioc_keys": ["TIM3.Prescaler"],
                "expected_ioc_values": {"TIM3.Prescaler": "0"},
            }
        ),
        encoding="utf-8",
    )

    gen = _run_cubemx_generate(
        mod_dir, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, tmp_path / "mx_c03",
        isolated_deps=isolated_cube_deps,
    )
    st_c03 = _require_generation(gen, audited_control["versions"])
    mx_ver = gen["log_report"].get("app_version")
    assert isinstance(mx_ver, str) and mx_ver

    cmp_rc, cmp_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", audited_control["path"], mod_dir,
        "--mode", "change", "--expect", expect,
        "--log-report", gen["log_report_file"], "--pre-gen-dir", mod_pre,
    )
    assert cmp_rc == 0 and cmp_rep["status"] == st_c03
    _assert_preserved_user_code(cmp_rep)

    ref_build_dir = tmp_path / "build_ref" / ref_dir.name
    mod_build_dir = tmp_path / "build_B" / mod_dir.name
    shutil.copytree(ref_dir, ref_build_dir)
    shutil.copytree(mod_dir, mod_build_dir)
    ref_b = _clean_build(ref_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_ref")
    mod_b = _clean_build(mod_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_mod", cubemx_version=mx_ver)
    assert ref_b["rc"] == 0 and mod_b["rc"] == 0

    bld_rc, bld_rep, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_b["log_file"], mod_b["log_file"],
        "--build-a", ref_b["manifest_file"], "--build-b", mod_b["manifest_file"],
        "--bin-a", ref_b["bin_path"], "--bin-b", mod_b["bin_path"],
        "--elf-a", ref_b["elf_path"], "--elf-b", mod_b["elf_path"],
        "--map-a", ref_b["map_path"], "--map-b", mod_b["map_path"],
        "--symbol", "MX_TIM3_Init",
    )
    assert bld_rc == 0 and bld_rep["status"] == "PASS"
    assert bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"] == 35
    assert bld_rep["new_build"]["link_coverage"]["link_verified"] is True
    assert bld_rep["symbol_check"]["new_status"] == "active_linked"
    assert bld_rep["diagnostics"]["new_warning_count"] == 0
    assert bld_rep["bin_comparison"]["diff_byte_count"] > 0

    dis_main = _disasm_symbol(arm_gcc_toolchain, mod_b["elf_path"], "main")
    dis_t3_ref = _disasm_symbol(arm_gcc_toolchain, ref_b["elf_path"], "MX_TIM3_Init")
    dis_t3_mod = _disasm_symbol(arm_gcc_toolchain, mod_b["elf_path"], "MX_TIM3_Init")
    assert "MX_TIM3_Init" in dis_main
    # TIM_HandleTypeDef.Init.Prescaler / Period are at offsets 4 / 12 for this Arm build.
    assert _has_immediate_store(dis_t3_ref, 1, 4), dis_t3_ref
    assert _has_immediate_store(dis_t3_mod, 0, 4), dis_t3_mod
    assert _has_immediate_store(dis_t3_ref, 3599, 12) and _has_immediate_store(dis_t3_mod, 3599, 12)
    assert "RCC.APB1TimFreq_Value=72000000" in ioc_mod.read_text(encoding="utf-8").splitlines()
    assert (ref_dir / "Lib/Src/Motor.c").read_bytes() == (mod_dir / "Lib/Src/Motor.c").read_bytes()

    _record_evidence(
        "c03_tim3_pwm_20khz",
        {
            "ioc_diff_count": ci_rep["diff"]["change_count"],
            "log_status": gen["log_report"]["status"],
            "generation": _generation_evidence(gen),
            "project_status": cmp_rep["status"],
            "changed_files": cmp_rep["file_diff"]["changed"],
            "motor_c_untouched": "Lib/Src/Motor.c" not in cmp_rep["file_diff"]["changed"],
            "user_code_count": cmp_rep["user_code"]["after_count"],
            "unique_compiled": bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"],
            "warnings_pre_new": [
                bld_rep["diagnostics"]["preexisting_warning_count"],
                bld_rep["diagnostics"]["new_warning_count"],
            ],
            "bin_sha256": mod_b["bin_sha256"],
            "bin_diff_bytes": bld_rep["bin_comparison"]["diff_byte_count"],
            "sections": mod_b["sections"],
            "symbol_status": bld_rep["symbol_check"]["new_status"],
            "timer_input_hz": 72000000,
            "pwm_hz": [10000, 20000],
            "disasm_prescaler": [1, 0],
            "disasm_arr": [3599, 3599],
        },
    )


@pytest.mark.cubemx_e2e
def test_e2e_c04_i2c1_clock_speed_100khz(
    guarded_balance_zip: Path,
    cubemx_bundle: dict[str, Path],
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    isolated_cube_deps: tuple[Path, Path],
    audited_control: dict[str, Any],
    arm_gcc_toolchain: dict[str, Path],
    gnu_make_bin: Path,
    tmp_path: Path,
) -> None:
    """C04: I2C1 Fast (400 kHz) -> Standard (100 kHz); verify i2c.c, MX_I2C1_Init disasm, PB8/PB9 remap."""
    ref_dir = _extract_copy(guarded_balance_zip, tmp_path / "ref")
    mod_dir = _extract_copy(guarded_balance_zip, tmp_path / "mod")
    ioc_ref = ref_dir / "PID_Project_Balance_Car.ioc"
    ioc_mod = mod_dir / "PID_Project_Balance_Car.ioc"

    _replace_ioc_lines(ioc_mod, [("I2C1.I2C_Mode=I2C_Fast", "I2C1.I2C_Mode=I2C_Standard")])

    pre = _assert_pre_generation_gate(ioc_ref, ioc_mod, expected_changes=1)
    ci_rep = pre["ioc_diff"]
    mod_pre = tmp_path / "mod_pre"
    shutil.copytree(mod_dir, mod_pre)

    # Freeze C04 expectation BEFORE calling CubeMX (IOC I2C_Standard <-> C ClockSpeed 100000)
    expect = tmp_path / "expect_c04.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/i2c.c", "PID_Project_Balance_Car.ioc"],
                "expected_snippets": {
                    "Core/Src/i2c.c": [
                        "hi2c1.Init.ClockSpeed = 100000;",
                        "__HAL_AFIO_REMAP_I2C1_ENABLE();",
                    ],
                },
                "forbidden_snippets": {"Core/Src/i2c.c": ["hi2c1.Init.ClockSpeed = 400000;"]},
                "allowed_ioc_keys": ["I2C1.I2C_Mode"],
                "expected_ioc_values": {"I2C1.I2C_Mode": "I2C_Standard"},
            }
        ),
        encoding="utf-8",
    )

    gen = _run_cubemx_generate(
        mod_dir, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, tmp_path / "mx_c04",
        isolated_deps=isolated_cube_deps,
    )
    st_c04 = _require_generation(gen, audited_control["versions"])
    mx_ver = gen["log_report"].get("app_version")
    assert isinstance(mx_ver, str) and mx_ver

    cmp_rc, cmp_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", audited_control["path"], mod_dir,
        "--mode", "change", "--expect", expect,
        "--log-report", gen["log_report_file"], "--pre-gen-dir", mod_pre,
    )
    assert cmp_rc == 0 and cmp_rep["status"] == st_c04
    _assert_preserved_user_code(cmp_rep)

    ref_build_dir = tmp_path / "build_ref" / ref_dir.name
    mod_build_dir = tmp_path / "build_B" / mod_dir.name
    shutil.copytree(ref_dir, ref_build_dir)
    shutil.copytree(mod_dir, mod_build_dir)
    ref_b = _clean_build(ref_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_ref")
    mod_b = _clean_build(mod_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_mod", cubemx_version=mx_ver)
    assert ref_b["rc"] == 0 and mod_b["rc"] == 0

    bld_rc, bld_rep, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_b["log_file"], mod_b["log_file"],
        "--build-a", ref_b["manifest_file"], "--build-b", mod_b["manifest_file"],
        "--bin-a", ref_b["bin_path"], "--bin-b", mod_b["bin_path"],
        "--elf-a", ref_b["elf_path"], "--elf-b", mod_b["elf_path"],
        "--map-a", ref_b["map_path"], "--map-b", mod_b["map_path"],
        "--symbol", "MX_I2C1_Init",
    )
    assert bld_rc == 0 and bld_rep["status"] == "PASS"
    assert bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"] == 35
    assert bld_rep["new_build"]["link_coverage"]["link_verified"] is True
    assert bld_rep["symbol_check"]["new_status"] == "active_linked"
    assert bld_rep["diagnostics"]["new_warning_count"] == 0
    assert bld_rep["bin_comparison"]["diff_byte_count"] > 0

    dis_main = _disasm_symbol(arm_gcc_toolchain, mod_b["elf_path"], "main")
    dis_i2c_ref = _disasm_symbol(arm_gcc_toolchain, ref_b["elf_path"], "MX_I2C1_Init")
    dis_i2c_mod = _disasm_symbol(arm_gcc_toolchain, mod_b["elf_path"], "MX_I2C1_Init")
    assert "MX_I2C1_Init" in dis_main
    assert ("61a80" in dis_i2c_ref.lower() or "#400000" in dis_i2c_ref)
    assert ("186a0" in dis_i2c_mod.lower() or "#100000" in dis_i2c_mod)
    assert "HAL_I2C_Init" in dis_i2c_mod
    assert "I2C1.IPParameters=I2C_Mode" in ioc_mod.read_text(encoding="utf-8").splitlines()

    _record_evidence(
        "c04_i2c1_100khz",
        {
            "ioc_diff_count": ci_rep["diff"]["change_count"],
            "log_status": gen["log_report"]["status"],
            "generation": _generation_evidence(gen),
            "project_status": cmp_rep["status"],
            "changed_files": cmp_rep["file_diff"]["changed"],
            "user_code_count": cmp_rep["user_code"]["after_count"],
            "unique_compiled": bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"],
            "warnings_pre_new": [
                bld_rep["diagnostics"]["preexisting_warning_count"],
                bld_rep["diagnostics"]["new_warning_count"],
            ],
            "bin_sha256": mod_b["bin_sha256"],
            "bin_diff_bytes": bld_rep["bin_comparison"]["diff_byte_count"],
            "sections": mod_b["sections"],
            "symbol_status": bld_rep["symbol_check"]["new_status"],
            "disasm_clock_speed_hz": [400000, 100000],
            "ioc_parameter_name_preserved": "I2C_Mode",
        },
    )


@pytest.mark.cubemx_e2e
def test_e2e_c05_usart3_dma_priority(
    guarded_balance_zip: Path,
    cubemx_bundle: dict[str, Path],
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    isolated_cube_deps: tuple[Path, Path],
    audited_control: dict[str, Any],
    arm_gcc_toolchain: dict[str, Path],
    gnu_make_bin: Path,
    tmp_path: Path,
) -> None:
    """C05: Single DMA priority edit (USART3_RX LOW -> MEDIUM); verify usart.c, dma.c, stm32f1xx_it.c."""
    ref_dir = _extract_copy(guarded_balance_zip, tmp_path / "ref")
    mod_dir = _extract_copy(guarded_balance_zip, tmp_path / "mod")
    ioc_ref = ref_dir / "PID_Project_Balance_Car.ioc"
    ioc_mod = mod_dir / "PID_Project_Balance_Car.ioc"

    _replace_ioc_lines(
        ioc_mod,
        [("Dma.USART3_RX.0.Priority=DMA_PRIORITY_LOW", "Dma.USART3_RX.0.Priority=DMA_PRIORITY_MEDIUM")],
    )

    pre = _assert_pre_generation_gate(ioc_ref, ioc_mod, expected_changes=1)
    ci_rep = pre["ioc_diff"]
    mod_pre = tmp_path / "mod_pre"
    shutil.copytree(mod_dir, mod_pre)

    # Freeze C05 expectation BEFORE calling CubeMX
    expect = tmp_path / "expect_c05.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": ["Core/Src/usart.c", "PID_Project_Balance_Car.ioc"],
                "expected_snippets": {
                    "Core/Src/usart.c": [
                        "hdma_usart3_rx.Instance = DMA1_Channel3;",
                        "hdma_usart3_rx.Init.Priority = DMA_PRIORITY_MEDIUM;",
                        "__HAL_LINKDMA(uartHandle,hdmarx,hdma_usart3_rx);",
                        "hdma_usart3_tx.Instance = DMA1_Channel2;",
                        "hdma_usart3_tx.Init.Priority = DMA_PRIORITY_LOW;",
                        "__HAL_LINKDMA(uartHandle,hdmatx,hdma_usart3_tx);",
                    ],
                    "Core/Src/dma.c": [
                        "HAL_NVIC_EnableIRQ(DMA1_Channel2_IRQn);",
                        "HAL_NVIC_EnableIRQ(DMA1_Channel3_IRQn);",
                    ],
                    "Core/Src/stm32f1xx_it.c": [
                        "HAL_DMA_IRQHandler(&hdma_usart3_tx);",
                        "HAL_DMA_IRQHandler(&hdma_usart3_rx);",
                    ],
                },
                "allowed_ioc_keys": ["Dma.USART3_RX.0.Priority"],
                "expected_ioc_values": {"Dma.USART3_RX.0.Priority": "DMA_PRIORITY_MEDIUM"},
            }
        ),
        encoding="utf-8",
    )

    gen = _run_cubemx_generate(
        mod_dir, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, tmp_path / "mx_c05",
        isolated_deps=isolated_cube_deps,
    )
    st_c05 = _require_generation(gen, audited_control["versions"])
    mx_ver = gen["log_report"].get("app_version")
    assert isinstance(mx_ver, str) and mx_ver

    cmp_rc, cmp_rep, _ = _run_py(
        AUDIT_PROJ, "compare-projects", audited_control["path"], mod_dir,
        "--mode", "change", "--expect", expect,
        "--log-report", gen["log_report_file"], "--pre-gen-dir", mod_pre,
    )
    assert cmp_rc == 0 and cmp_rep["status"] == st_c05
    _assert_preserved_user_code(cmp_rep)

    ref_build_dir = tmp_path / "build_ref" / ref_dir.name
    mod_build_dir = tmp_path / "build_B" / mod_dir.name
    shutil.copytree(ref_dir, ref_build_dir)
    shutil.copytree(mod_dir, mod_build_dir)
    ref_b = _clean_build(ref_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_ref")
    mod_b = _clean_build(mod_build_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_mod", cubemx_version=mx_ver)
    assert ref_b["rc"] == 0 and mod_b["rc"] == 0

    bld_rc, bld_rep, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_b["log_file"], mod_b["log_file"],
        "--build-a", ref_b["manifest_file"], "--build-b", mod_b["manifest_file"],
        "--bin-a", ref_b["bin_path"], "--bin-b", mod_b["bin_path"],
        "--elf-a", ref_b["elf_path"], "--elf-b", mod_b["elf_path"],
        "--map-a", ref_b["map_path"], "--map-b", mod_b["map_path"],
        "--symbol", "HAL_UART_MspInit",
    )
    assert bld_rc == 0 and bld_rep["status"] == "PASS"
    assert bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"] == 35
    assert bld_rep["new_build"]["link_coverage"]["link_verified"] is True
    assert bld_rep["symbol_check"]["new_status"] == "active_linked"
    assert bld_rep["diagnostics"]["new_warning_count"] == 0
    assert bld_rep["bin_comparison"]["diff_byte_count"] > 0

    dis_msp_ref = _disasm_symbol(arm_gcc_toolchain, ref_b["elf_path"], "HAL_UART_MspInit")
    dis_msp_mod = _disasm_symbol(arm_gcc_toolchain, mod_b["elf_path"], "HAL_UART_MspInit")
    # DMA_HandleTypeDef.Init.Priority is at offset 28. HAL medium priority is 0x1000.
    assert _has_immediate_store(dis_msp_ref, 0, 28), dis_msp_ref
    assert _has_immediate_store(dis_msp_mod, 4096, 28), dis_msp_mod
    assert dis_msp_ref != dis_msp_mod
    for rel in ("Core/Src/dma.c", "Core/Src/stm32f1xx_it.c"):
        assert (ref_dir / rel).read_bytes() == (mod_dir / rel).read_bytes()

    _record_evidence(
        "c05_usart3_dma_priority",
        {
            "ioc_diff_count": ci_rep["diff"]["change_count"],
            "log_status": gen["log_report"]["status"],
            "generation": _generation_evidence(gen),
            "log_opt_err": gen["log_report"]["diagnostics"]["optional_message_errors"],
            "log_code_engine_err": gen["log_report"]["diagnostics"]["code_engine_errors"],
            "project_status": cmp_rep["status"],
            "changed_files": cmp_rep["file_diff"]["changed"],
            "user_code_count": cmp_rep["user_code"]["after_count"],
            "unique_compiled": bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"],
            "warnings_pre_new": [
                bld_rep["diagnostics"]["preexisting_warning_count"],
                bld_rep["diagnostics"]["new_warning_count"],
            ],
            "bin_sha256": mod_b["bin_sha256"],
            "bin_diff_bytes": bld_rep["bin_comparison"]["diff_byte_count"],
            "sections": mod_b["sections"],
            "symbol_status": bld_rep["symbol_check"]["new_status"],
            "disasm_priority_immediates": [0, 4096],
            "dma_c_and_irq_handlers_unchanged": True,
        },
    )


@pytest.mark.cubemx_e2e
def test_e2e_c11_chinese_and_spaces_path(
    guarded_balance_zip: Path,
    cubemx_bundle: dict[str, Path],
    cubemx_db_150: Path,
    cubemx_fw_f1_186: Path,
    isolated_cube_deps: tuple[Path, Path],
    audited_control: dict[str, Any],
    arm_gcc_toolchain: dict[str, Path],
    gnu_make_bin: Path,
    tmp_path: Path,
) -> None:
    """C11: Independently generate and build the same input in English and Chinese paths."""
    ref = _extract_copy(guarded_balance_zip, tmp_path / "ref")
    en_dir = _extract_copy(guarded_balance_zip, tmp_path / "en_c11")
    zh_base = tmp_path / "中文 路径 验证 01" / "平衡车 工程 副本"
    zh_dir = _extract_copy(guarded_balance_zip, zh_base)
    ioc = "PID_Project_Balance_Car.ioc"
    expect = tmp_path / "expect_c11.json"
    expect.write_text(
        json.dumps(
            {
                "target_files": [ioc, "Core/Src/usart.c"],
                "allowed_ioc_keys": ["USART3.BaudRate"],
                "expected_ioc_values": {"USART3.BaudRate": "57600"},
                "expected_snippets": {"Core/Src/usart.c": ["huart3.Init.BaudRate = 57600;"]},
            }
        ),
        encoding="utf-8",
    )
    cases = [("en", en_dir), ("zh", zh_dir)]
    for _, project in cases:
        _replace_ioc_lines(project / ioc, [("USART3.BaudRate=9600", "USART3.BaudRate=57600")])
        _assert_pre_generation_gate(ref / ioc, project / ioc, expected_changes=1)

    pf_rc, pf_rep, pf_raw = _run_py(AUDIT_PROJ, "preflight", zh_dir)
    assert pf_rc == 1
    assert pf_rep["path_flags"] == {"has_non_ascii": True, "has_spaces": True}
    assert "中文 路径" not in pf_raw

    observed: dict[str, Any] = {}
    for label, project in cases:
        before = tmp_path / f"pre_{label}" / project.name
        shutil.copytree(project, before)
        gen = _run_cubemx_generate(
            project, cubemx_bundle, cubemx_db_150, cubemx_fw_f1_186, tmp_path / f"mx_{label}",
            run_id=f"c11-{label}", isolated_deps=isolated_cube_deps,
        )
        observed[label] = _generation_evidence(gen)
        _record_evidence("c11_generation_attempts", observed)
        # A started generation failure cannot be converted into a successful build-only test.
        st = _require_generation(gen, audited_control["versions"])
        rc, cmp, _ = _run_py(
            AUDIT_PROJ, "compare-projects", audited_control["path"], project,
            "--mode", "change", "--log-report", gen["log_report_file"], "--expect", expect,
            "--pre-gen-dir", before,
        )
        assert rc == 0 and cmp["status"] == st, cmp
        _assert_preserved_user_code(cmp)
        observed[label]["changed_files"] = cmp["file_diff"]["changed"]

    en_prov, zh_prov = (observed[k]["provenance"] for k in ("en", "zh"))
    assert en_prov["input_snapshot_sha256"] == zh_prov["input_snapshot_sha256"]
    assert en_prov["output_snapshot_sha256"] == zh_prov["output_snapshot_sha256"]
    assert en_prov["log_sha256"] != zh_prov["log_sha256"]
    assert observed["en"]["app_version"] == observed["zh"]["app_version"]

    en_build = tmp_path / "build_en" / en_dir.name
    zh_build = zh_base / "包含空格的 构建副本" / zh_dir.name
    shutil.copytree(en_dir, en_build)
    shutil.copytree(zh_dir, zh_build)
    mx_version = observed["en"]["app_version"]
    en_b = _clean_build(
        en_build, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_en",
        same_functional_input=True, cubemx_version=mx_version,
    )
    zh_b = _clean_build(
        zh_build, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_zh",
        same_functional_input=True, cubemx_version=mx_version,
    )
    assert en_b["rc"] == zh_b["rc"] == 0
    bld_rc, bld_rep, _ = _run_py(
        AUDIT_PROJ, "compare-builds", en_b["log_file"], zh_b["log_file"],
        "--build-a", en_b["manifest_file"], "--build-b", zh_b["manifest_file"],
        "--bin-a", en_b["bin_path"], "--bin-b", zh_b["bin_path"],
        "--elf-a", en_b["elf_path"], "--elf-b", zh_b["elf_path"],
        "--map-a", en_b["map_path"], "--map-b", zh_b["map_path"],
        "--symbol", "MX_USART3_UART_Init",
    )
    assert bld_rc == 0 and bld_rep["status"] == "PASS", bld_rep
    assert bld_rep["bin_comparison"]["hash_comparable"] is True
    assert bld_rep["bin_comparison"]["identical"] is True
    assert zh_b["bin_sha256"] == en_b["bin_sha256"]
    disasm = _disasm_symbol(arm_gcc_toolchain, zh_b["elf_path"], "MX_USART3_UART_Init")
    assert "#57600" in disasm or "0xe100" in disasm

    _record_evidence(
        "c11_chinese_spaces_path",
        {
            "generation": observed,
            "en_gen_status": observed["en"]["status"],
            "zh_gen_status": observed["zh"]["status"],
            "zh_gen_succeeded": True,
            "generated_snapshots_identical": True,
            "zh_build_status": bld_rep["status"],
            "en_bin_sha256": en_b["bin_sha256"],
            "zh_bin_sha256": zh_b["bin_sha256"],
            "bins_identical": True,
            "zh_unique_compiled": bld_rep["new_build"]["compile_coverage"]["unique_compiled_count"],
            "warnings_pre_new": [
                bld_rep["diagnostics"]["preexisting_warning_count"],
                bld_rep["diagnostics"]["new_warning_count"],
            ],
            "disasm_baudrate": 57600,
        },
    )


@pytest.mark.cubemx_e2e
def test_e2e_c12_defect_attribution_and_static_makefile_sync(
    guarded_balance_zip: Path,
    arm_gcc_toolchain: dict[str, Path],
    gnu_make_bin: Path,
    tmp_path: Path,
) -> None:
    """C12: Real compiler attribution (baseline warnings, preexisting error, new error) + STATIC_MAKEFILE_OUT_OF_SYNC."""
    # 1. Baseline warnings (ref vs clean copy -> Δ=0)
    ref_dir = _extract_copy(guarded_balance_zip, tmp_path / "ref")
    ok_dir = _extract_copy(guarded_balance_zip, tmp_path / "ok")
    ref_b = _clean_build(ref_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_ref", same_functional_input=True)
    ok_b = _clean_build(ok_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "bld_ok", same_functional_input=True)
    assert ref_b["rc"] == 0 and ok_b["rc"] == 0
    rc_ok, rep_ok, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_b["log_file"], ok_b["log_file"],
        "--build-a", ref_b["manifest_file"], "--build-b", ok_b["manifest_file"],
    )
    assert rc_ok == 0 and rep_ok["status"] == "PASS"
    assert rep_ok["diagnostics"]["preexisting_warning_count"] >= 0
    assert rep_ok["diagnostics"]["new_warning_count"] == 0

    # 2. Preexisting compile error variant (same syntax error in both baseline and modified copy)
    pre_a = _extract_copy(guarded_balance_zip, tmp_path / "pre_a")
    pre_b = _extract_copy(guarded_balance_zip, tmp_path / "pre_b")
    for d in (pre_a, pre_b):
        p = d / "Lib" / "Src" / "Motor.c"
        p.write_text(p.read_text(encoding="utf-8", errors="replace") + "\nint __preexisting_broken_decl = ;\n", encoding="utf-8")
    bld_pre_a = _clean_build(pre_a, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_pre_a")
    bld_pre_b = _clean_build(pre_b, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_pre_b")
    assert bld_pre_a["rc"] != 0 and bld_pre_b["rc"] != 0
    rc_pre, rep_pre, _ = _run_py(
        AUDIT_PROJ, "compare-builds", bld_pre_a["log_file"], bld_pre_b["log_file"],
        "--build-a", bld_pre_a["manifest_file"], "--build-b", bld_pre_b["manifest_file"],
    )
    assert rc_pre == 1 and rep_pre["status"] == "FAIL"
    assert rep_pre["diagnostics"]["preexisting_error_count"] >= 1
    assert rep_pre["diagnostics"]["new_error_count"] == 0

    # 3. Newly introduced compile error variant (only in modified copy)
    new_err_dir = _extract_copy(guarded_balance_zip, tmp_path / "new_err")
    u3 = new_err_dir / "Core" / "Src" / "usart.c"
    u3.write_text(u3.read_text(encoding="utf-8", errors="replace") + "\nint __newly_introduced_error = ;\n", encoding="utf-8")
    bld_new_err = _clean_build(new_err_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_new_err")
    assert bld_new_err["rc"] != 0
    rc_new, rep_new, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_b["log_file"], bld_new_err["log_file"],
        "--build-a", ref_b["manifest_file"], "--build-b", bld_new_err["manifest_file"],
    )
    assert rc_new == 1 and rep_new["status"] == "FAIL"
    assert rep_new["diagnostics"]["new_error_count"] >= 1
    assert "new_compile_errors_introduced" in rep_new["failure_reasons"]

    # A warning-only change gets a successful compiler exit and must still fail the audit.
    warn_dir = _extract_copy(guarded_balance_zip, tmp_path / "new_warning")
    uart = warn_dir / "Core/Src/usart.c"
    with uart.open("a", encoding="utf-8") as src:
        src.write("\n#warning P3_C12_new_warning\n")
    bld_warn = _clean_build(warn_dir, gnu_make_bin, arm_gcc_toolchain, tmp_path / "out_warn")
    assert bld_warn["rc"] == 0
    warn_rc, warn_rep, _ = _run_py(
        AUDIT_PROJ, "compare-builds", ref_b["log_file"], bld_warn["log_file"],
        "--build-a", ref_b["manifest_file"], "--build-b", bld_warn["manifest_file"],
    )
    assert warn_rc == 1 and warn_rep["failure_reasons"] == ["new_compile_warnings_introduced"]
    assert warn_rep["diagnostics"]["new_warning_count"] == 1
    assert warn_rep["diagnostics"]["new_error_count"] == 0

    # 4. Static Makefile out-of-sync check: add new peripheral Core/Src/adc.c not indexed in Debug/objects.list
    oob_dir = _extract_copy(guarded_balance_zip, tmp_path / "static_oob")
    _apply_minimal_ld_fix(oob_dir)
    _clean_debug_outputs(oob_dir / "Debug")
    (oob_dir / "Core" / "Src" / "adc.c").write_text("void MX_ADC1_Init(void) {}\n", encoding="utf-8")
    pf_oob_rc, pf_oob, _ = _run_py(AUDIT_PROJ, "preflight", oob_dir)
    assert pf_oob_rc == 1 and pf_oob["status"] == "FAIL"
    oob_codes = {i["code"] for i in pf_oob["build_portability"]["issues"]}
    assert "STATIC_MAKEFILE_OUT_OF_SYNC" in oob_codes

    _record_evidence(
        "c12_attribution_and_static_makefile",
        {
            "baseline_warnings_pre_new": [
                rep_ok["diagnostics"]["preexisting_warning_count"],
                rep_ok["diagnostics"]["new_warning_count"],
            ],
            "preexisting_err_pre_new": [
                rep_pre["diagnostics"]["preexisting_error_count"],
                rep_pre["diagnostics"]["new_error_count"],
            ],
            "introduced_err_pre_new": [
                rep_new["diagnostics"]["preexisting_error_count"],
                rep_new["diagnostics"]["new_error_count"],
            ],
            "warning_only_compiler_rc": bld_warn["rc"],
            "warning_only_audit_status": warn_rep["status"],
            "warning_only_new_warnings": warn_rep["diagnostics"]["new_warning_count"],
            "static_makefile_oob_detected": "STATIC_MAKEFILE_OUT_OF_SYNC" in oob_codes,
        },
    )
