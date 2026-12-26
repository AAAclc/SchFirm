"""M1 集成测试（含 R4/R5/R6 补验）：核心包与多 Skill 隔离只读验证、非 Gemini 宿主与盲测样例核验."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from schfirm.netlist import read_exported_netlist_file, trace_component, trace_endpoint
from schfirm.skills_bridge import ENV_SKILL_ROOTS, inspect_companion_skills

REPO_ROOT = Path(__file__).resolve().parents[2]
SKILL_DIR = REPO_ROOT / "skills" / "schfirm"
MANIFEST_PATH = REPO_ROOT / "manifest.json"
V7_NETLIST = REPO_ROOT / "hardware" / "PID_Balance_Car_3MCU_V7" / "验收" / "V7-sch.json"
RENAMED_NETLIST = REPO_ROOT / "evals" / "m1" / "fixtures" / "renamed_v7_netlist.json"
BLIND_NETLIST = REPO_ROOT / "evals" / "m1" / "fixtures" / "blind_renamed_v7_netlist.json"
SWAPPED_NETLIST = REPO_ROOT / "evals" / "m1" / "fixtures" / "swapped_v7_netlist.json"


def _snapshot_tree(root: Path) -> dict[str, str]:
    """记录目录树下全部文件的相对路径与 SHA-256，用于验证绝对零写入."""
    snap: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_dir():
            snap[rel + "/"] = "<DIR>"
        else:
            snap[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return snap


def _run_schfirm(args: list[str], *, cwd: Path, env: dict[str, str]) -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "schfirm.cli", *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, f"cmd failed ({proc.returncode}): {proc.stderr}\n{proc.stdout}"
    return json.loads(proc.stdout)


def test_r5_skill_docs_extensible_hygiene_and_no_answer_leakage() -> None:
    """R5：验证必需参考页、双向链接可达性与零旧命令/零答案泄漏，且允许按里程碑新增专题页."""
    skill_md = (SKILL_DIR / "SKILL.md").read_text(encoding="utf-8")
    refs = sorted((SKILL_DIR / "references").glob("*.md"))
    ref_names = {r.name for r in refs}
    assert {"schematic-analysis.md", "tools.md"}.issubset(ref_names)

    linked_refs: set[str] = set()
    for link in re.findall(r"\[[^\]]+\]\(([^)]+)\)", skill_md):
        if not link.startswith(("http://", "https://")):
            target = SKILL_DIR / link
            assert target.exists(), f"SKILL.md 存在失效链接: {link}"
            if target.parent.name == "references":
                linked_refs.add(target.name)

    # 每份放在 references/ 下的专题页都必须从入口可达
    assert ref_names == linked_refs, f"存在未被 SKILL.md 索引的参考页: {ref_names - linked_refs}"

    removed_legacy_cmds = (
        "check_schematic",
        "gen_bsp",
        "build_symbol_ledger",
        "analyze_impact",
        "check_residual",
        "check_diff_locality",
        "build_and_check",
        "hil_run",
        "render_report",
    )
    all_skill_text = "\n".join([skill_md, *(r.read_text(encoding="utf-8") for r in refs)])
    for legacy in removed_legacy_cmds:
        assert legacy not in all_skill_text, f"skills/schfirm/ 仍残留未实现旧命令: {legacy}"

    leaked_tokens = (
        "Trig_RX_SCL",
        "Echo_TX_SDA",
        "bluetooth_rx",
        "bluetooth_tx",
        "PID_Project_Balance_Car",
        "J6.3",
        "J5.3",
        "25.02 ms",
    )
    for token in leaked_tokens:
        assert token not in all_skill_text, f"通用 Skill 不得硬编码样例答案或特定常数: {token}"


def test_r6_renamed_blind_and_swapped_fixtures() -> None:
    """R6：验证改名样例无残留旧网名、盲测样例无线索、改线对照样例正确改变端点对端."""
    old_nets = (
        "Trig_RX_SCL",
        "Echo_TX_SDA",
        "bluetooth_rx",
        "bluetooth_tx",
        "DBG_B15",
        "DBG_A8",
    )
    renamed_text = RENAMED_NETLIST.read_text(encoding="utf-8")
    for old_net in old_nets:
        assert old_net not in renamed_text, f"renamed_v7_netlist.json 残留旧网名: {old_net}"

    blind_text = BLIND_NETLIST.read_text(encoding="utf-8")
    for clue in (*old_nets, "DEBUG", "PID_", "bluetooth"):
        assert clue not in blind_text, f"blind_renamed_v7_netlist.json 残留线索: {clue}"

    orig = read_exported_netlist_file(V7_NETLIST)
    ren = read_exported_netlist_file(RENAMED_NETLIST)
    blind = read_exported_netlist_file(BLIND_NETLIST)
    swapped = read_exported_netlist_file(SWAPPED_NETLIST)

    for nl in (ren, blind, swapped):
        assert len(nl.components) == len(orig.components) == 44
        assert nl.total_pins == orig.total_pins == 172
        assert len(nl.nets) == len(orig.nets) == 37

    for nl in (ren, blind):
        p_mon_3 = trace_endpoint(nl, "P_MON.3")
        assert p_mon_3["resolved"] is True
        assert p_mon_3["pin"]["net"] == "BUS_ALPHA"
        assert {
            (p["designator"], p["pin_number"], p["pin_name"]) for p in p_mon_3["pin"]["peers"]
        } == {("P_SENS", "3", "3"), ("SOCK_CORE", "6", "A9")}

        sock = trace_component(nl, "SOCK_CORE")
        pins_by_num = {p["pin_number"]: p for p in sock["matches"][0]["pins"]}
        assert pins_by_num["35"]["net"] == "LINK_A"
        assert {(p["designator"], p["pin_number"]) for p in pins_by_num["35"]["peers"]} == {
            ("P_RADIO", "4")
        }

    # 改线不改名对照：J6.3 与 J4.4 交换网络后结论必须随之翻转
    sw_j6 = trace_endpoint(swapped, "J6.3")
    assert sw_j6["resolved"] is True
    assert sw_j6["pin"]["net"] == "bluetooth_rx"
    assert {(p["designator"], p["pin_number"]) for p in sw_j6["pin"]["peers"]} == {("U1", "35")}

    sw_j4 = trace_endpoint(swapped, "J4.4")
    assert sw_j4["resolved"] is True
    assert sw_j4["pin"]["net"] == "Trig_RX_SCL"
    assert {(p["designator"], p["pin_number"]) for p in sw_j4["pin"]["peers"]} == {
        ("J5", "3"),
        ("U1", "6"),
    }


def _prepare_isolated_workspace(ws: Path) -> None:
    """构造含网表、CubeMX .ioc 与 Keil .uvprojx 的独立只读测试工作区."""
    ws.mkdir(parents=True, exist_ok=True)
    shutil.copy2(BLIND_NETLIST, ws / "board-sch.json")
    (ws / "demo.ioc").write_text(
        "Mcu.Name=STM32F103C8Tx\nPB10.Signal=USART3_TX\nPB11.Signal=USART3_RX\n",
        encoding="utf-8",
    )
    (ws / "demo.uvprojx").write_text(
        """<?xml version="1.0" encoding="UTF-8" standalone="no" ?>
<Project>
  <Targets>
    <Target>
      <TargetName>Target 1</TargetName>
    </Target>
  </Targets>
</Project>
""",
        encoding="utf-8",
    )


def test_core_only_isolated_environment_zero_writes(tmp_path: Path) -> None:
    """M1 §1.3：仅安装核心包的隔离环境中完成咨询与发现，前后文件哈希完全一致、无 .embeddedskills/."""
    bundle_dir = tmp_path / "core_pkg"
    shutil.copytree(SKILL_DIR, bundle_dir / "skills" / "schfirm")
    shutil.copy2(MANIFEST_PATH, bundle_dir / "manifest.json")

    ws = tmp_path / "ws_core_only"
    _prepare_isolated_workspace(ws)
    before_ws = _snapshot_tree(ws)
    before_pkg = _snapshot_tree(bundle_dir)

    env = dict(os.environ)
    env[ENV_SKILL_ROOTS] = ""

    doc_out = _run_schfirm(["doctor", "--task", "schematic"], cwd=ws, env=env)
    assert doc_out["status"] == "PASS"
    assert doc_out["data"]["companion_skills"]["available_count"] == 0

    tools_out = _run_schfirm(
        [
            "tools",
            "--manifest",
            str(bundle_dir / "manifest.json"),
            "--discover-workspace",
            str(ws),
            "--include-ports",
        ],
        cwd=ws,
        env=env,
    )
    assert tools_out["status"] == "PASS"
    assert tools_out["data"]["catalog"]["available_count"] == 0
    disc = tools_out["data"]["workspace_discovery"]
    assert all(b["backend"].startswith("native_fallback") for b in disc["invoked_backends"])
    assert disc["scanners"]["keil"]["result"]["count"] == 1
    assert len(disc["native_artifacts"]["cubemx_ioc_files"]) == 1
    assert len(disc["native_artifacts"]["exported_netlists"]) == 1

    nl_out = _run_schfirm(
        ["read-netlist", str(ws / "board-sch.json"), "--component", "P_MON"],
        cwd=ws,
        env=env,
    )
    assert nl_out["status"] == "PASS"
    assert nl_out["data"]["query_result"]["resolved"] is True

    assert not (ws / ".embeddedskills").exists()
    assert _snapshot_tree(ws) == before_ws
    assert _snapshot_tree(bundle_dir) == before_pkg


def test_r5_non_gemini_host_discovery(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """R5：在非 Gemini 宿主布局（~/.codex/skills 与 ~/.claude/skills）下准确发现配套 Skill."""
    fake_home = tmp_path / "fake_home"
    codex_keil = fake_home / ".codex" / "skills" / "keil"
    claude_serial = fake_home / ".claude" / "skills" / "serial"
    codex_keil.mkdir(parents=True)
    claude_serial.mkdir(parents=True)
    (codex_keil / "SKILL.md").write_text("---\nname: keil\n---\n", encoding="utf-8")
    (claude_serial / "SKILL.md").write_text("---\nname: serial\n---\n", encoding="utf-8")

    monkeypatch.delenv(ENV_SKILL_ROOTS, raising=False)
    monkeypatch.setattr(Path, "home", lambda: fake_home)

    catalog = inspect_companion_skills(manifest_path=MANIFEST_PATH)
    assert catalog["discovery_mode"] == "host_default"
    assert set(catalog["available_skills"]) == {"keil", "serial"}


def test_multi_skill_local_reuse_environment_zero_writes(tmp_path: Path, missing_dependency) -> None:
    """M1 §1.3 & R5：本机多 Skill 环境真实复用只读脚本，缺插件时显式跳过而非伪装通过."""
    plugin_root = Path.home() / ".gemini" / "config" / "plugins"
    emb_skills = plugin_root / "codex-embedded-skills" / "skills"
    eda_skills = plugin_root / "easyeda-agent" / "skills"
    if not (emb_skills.is_dir() and eda_skills.is_dir()):
        missing_dependency("缺少 Gemini 本机插件 codex-embedded-skills 或 easyeda-agent")

    ws = tmp_path / "ws_multi_skill"
    _prepare_isolated_workspace(ws)
    before_ws = _snapshot_tree(ws)

    env = dict(os.environ)
    env[ENV_SKILL_ROOTS] = os.pathsep.join([str(emb_skills), str(eda_skills)])

    tools_out = _run_schfirm(
        [
            "tools",
            "--manifest",
            str(MANIFEST_PATH),
            "--discover-workspace",
            str(ws),
            "--include-ports",
        ],
        cwd=ws,
        env=env,
    )
    assert tools_out["status"] == "PASS"
    assert tools_out["data"]["catalog"]["available_count"] == 18

    disc = tools_out["data"]["workspace_discovery"]
    backends = {b["skill"]: b for b in disc["invoked_backends"]}
    for skill_id in ("workflow", "keil", "gcc", "eide", "serial"):
        assert backends[skill_id]["backend"] == f"companion_skill:{skill_id}"
        assert backends[skill_id]["ok"] is True

    assert disc["scanners"]["keil"]["result"]["status"] == "ok"
    assert disc["scanners"]["keil"]["result"]["details"]["count"] == 1
    assert "keil" in disc["workflow_plan"]["details"]["build_candidates"]

    assert not (ws / ".embeddedskills").exists()
    assert _snapshot_tree(ws) == before_ws


def test_repo_inputs_untouched_and_no_embeddedskills_created() -> None:
    """核对仓库根无 .embeddedskills/ 且只读样例输入文件未被修改."""
    assert not (REPO_ROOT / ".embeddedskills").exists()
    assert (
        hashlib.sha256(V7_NETLIST.read_bytes()).hexdigest()
        == "643ebfab7920eaacc249f20d1d20f70edfbd556c79f5db652843816038feb52f"
    )


def test_balance_archive_digest(balance_zip: Path) -> None:
    """The fixture checks the digest before any archive member is read."""
    assert zipfile.is_zipfile(balance_zip)


def test_r15_package_inputs_line_endings(tmp_path: Path) -> None:
    """A Windows editor changing only the index newlines must not alter the release."""
    index = "evals/contest/fixtures/inputs.json"
    raw = (REPO_ROOT / index).read_bytes().replace(b"\r\n", b"\n")
    inputs = json.loads(raw)
    copy = tmp_path / "source"
    paths = {
        "LICENSE", "THIRD_PARTY_NOTICES.md", "README.md", "pyproject.toml",
        "manifest.json", "tools/build_core.py", "evals/contest/INSTALL-core.md",
        *inputs["sha256"], *inputs["review_sha256"],
        *(p.relative_to(REPO_ROOT) for p in (REPO_ROOT / "src/schfirm").glob("*.py")),
    }
    for name in paths:
        (copy / name).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(REPO_ROOT / name, copy / name)
    (copy / index).parent.mkdir(parents=True, exist_ok=True)
    archives = []
    for label, content in (("lf", raw), ("crlf", raw.replace(b"\n", b"\r\n"))):
        (copy / index).write_bytes(content)
        dest = tmp_path / label
        subprocess.run(
            [sys.executable, "-I", "-B", "-S", copy / "tools/build_core.py", dest],
            cwd=copy, check=True,
        )
        archive, = dest.glob("schfirm-core-*.zip")
        with zipfile.ZipFile(archive) as z:
            assert z.read(index) == raw
        assert (copy / index).read_bytes() == content
        archives.append(archive.read_bytes())
    assert archives[0] == archives[1]


def test_core_bundle_outside_checkout(tmp_path: Path) -> None:
    """Build the release, install its wheel, then use only the installed commands."""
    uv = os.environ.get("UV") or shutil.which("uv")
    assert uv, "需要 uv 构建和安装核心包"
    root = tmp_path / "仓库外 核心包"
    root.mkdir()
    assert not root.resolve().is_relative_to(REPO_ROOT.resolve())
    env = dict(os.environ)
    for key in ("PYTHONPATH", "PYTHONHOME", "VIRTUAL_ENV", "UV_PROJECT_ENVIRONMENT"):
        env.pop(key, None)
    env.update(PYTHONUTF8="1", PYTHONDONTWRITEBYTECODE="1")

    def invoke(*cmd: str | Path, code: int = 0) -> str:
        proc = subprocess.run(
            cmd, env=env, cwd=root, capture_output=True, encoding="utf-8", check=False
        )
        assert proc.returncode == code, (cmd, proc.stdout, proc.stderr)
        return proc.stdout

    invoke(sys.executable, REPO_ROOT / "tools/build_core.py", root)
    manifest = json.loads(MANIFEST_PATH.read_bytes())
    version = manifest["version"]
    archive = root / f"schfirm-core-{version}.zip"
    assert archive.with_suffix(".zip.sha256").read_text().split() == [
        hashlib.sha256(archive.read_bytes()).hexdigest(), archive.name
    ]
    package = root / "解压 目录"
    with zipfile.ZipFile(archive) as z:
        z.extractall(package)
    listing = (package / "SHA256SUMS").read_text(encoding="utf-8").splitlines()
    expected = {line[66:]: line[:64] for line in listing}
    assert expected == {
        name: digest for name, digest in _snapshot_tree(package).items()
        if not name.endswith("/") and name != "SHA256SUMS"
    }
    skill = package / "skills/schfirm"
    assert _snapshot_tree(skill) == _snapshot_tree(SKILL_DIR)
    assert len(list((skill / "references").glob("*.md"))) == 9
    assert (skill / "scripts/audit_project.py").is_file()
    assert (skill / "scripts/check_env.py").is_file()
    assert (skill / "scripts/check_ioc.py").is_file()
    assert len(list((skill / "examples").glob("*.ioc"))) == 3
    assert {"INSTALL.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "manifest.json"} <= expected.keys()
    wheel, = package.glob("*.whl")
    with zipfile.ZipFile(wheel) as w:
        assert {n for n in w.namelist() if ".dist-info/" not in n} == {
            "schfirm/bundled_manifest.json",
            *(f"schfirm/{p.name}" for p in (REPO_ROOT / "src/schfirm").glob("*.py")),
        }
        assert w.read("schfirm/bundled_manifest.json") == MANIFEST_PATH.read_bytes()
        for module in (REPO_ROOT / "src/schfirm").glob("*.py"):
            assert w.read(f"schfirm/{module.name}") == module.read_bytes()

    empty = root / "无配套"
    empty.mkdir()
    env[ENV_SKILL_ROOTS] = str(empty)
    home = root / "用户"
    home.mkdir()
    env.update(HOME=str(home), USERPROFILE=str(home))

    # Test both distribution modes before installing any dependencies.
    env["PATH"], saved_path = "", env["PATH"]
    verify = (sys.executable, "-I", "-S", "-B", "-X", "utf8")
    standalone_dir = root / "仅 Skill"
    invoke(*verify, REPO_ROOT / "tools/build_core.py", standalone_dir, "--skill-only")
    standalone_zip = standalone_dir / f"schfirm-skill-{version}.zip"
    with zipfile.ZipFile(standalone_zip) as z:
        names = {f"schfirm/{item}" for item in _snapshot_tree(skill) if not item.endswith("/")}
        assert set(z.namelist()) == names | {"schfirm/LICENSE", "SHA256SUMS"}
        for name in names:
            assert z.read(name) == (package / "skills" / name).read_bytes()
        z.extractall(standalone_dir)
    for src in (skill, standalone_dir / "schfirm"):
        snapshot = _snapshot_tree(src)
        report = json.loads(invoke(*verify, src / "scripts/check_env.py", "--path-only"))
        assert report["summary"]["found"] == []
        assert not report["hardware_enumerated"]
        checker = src / "scripts/check_ioc.py"
        for example in ("f103_minimal_base", "f103_minimal_modified"):
            result = json.loads(invoke(*verify, checker, src / f"examples/{example}.ioc"))
            assert result["status"] == "no_structural_issues"
        conflict = json.loads(invoke(*verify, checker, src / "examples/f103_bad_conflicts.ioc", code=1))
        assert {"DUPLICATE_KEY", "DMA_INSTANCE_CONFLICT", "MISSING_INDEX"} <= {
            item["code"] for item in conflict["issues"]
        }
        snap_rep = json.loads(invoke(*verify, src / "scripts/audit_project.py", "snapshot", src))
        assert snap_rep["status"] == "PASS" and snap_rep["summary"]["file_count"] >= 16
        assert _snapshot_tree(src) == snapshot
    env["PATH"] = saved_path
    venv = package / ".venv"
    bins = venv / ("Scripts" if os.name == "nt" else "bin")
    python = bins / ("python.exe" if os.name == "nt" else "python")
    command = "schfirm.exe" if os.name == "nt" else "schfirm"
    invoke(uv, "venv", "--python", sys.executable, venv)
    invoke(uv, "pip", "install", "--python", python, wheel)
    env["PATH"] = str(bins) + os.pathsep + env["PATH"]
    origin = (
        "import importlib.metadata as m, pathlib, schfirm, shutil, sys; "
        "assert pathlib.Path(shutil.which('schfirm')).parent == pathlib.Path(sys.executable).parent; "
        "print(m.version('schfirm'), schfirm.__file__)"
    )
    actual, module = invoke(python, "-I", "-X", "utf8", "-c", origin).strip().split(" ", 1)
    assert actual == version and Path(module).resolve().is_relative_to(venv.resolve())
    old = root / "旧版"
    old.mkdir()
    # An older CLI on PATH must be rejected before the first real query.
    if os.name == "nt":
        (old / "schfirm.cmd").write_bytes(b"@echo schfirm 0.0.0\r\n")
    else:
        (old / "schfirm").write_bytes(b"#!/bin/sh\necho schfirm 0.0.0\n")
        (old / "schfirm").chmod(0o755)
    clean_path = env["PATH"]
    env["PATH"] = str(old) + os.pathsep + clean_path
    assert Path(shutil.which("schfirm", path=env["PATH"])).parent == old
    invoke(python, "-I", "-X", "utf8", "-c", origin, code=1)
    env["PATH"] = clean_path

    # Use an absolute executable after checking PATH. Windows may search the parent PATH.
    cli = bins / command
    assert "read-netlist" in invoke(cli, "--help")
    doctor = json.loads(invoke(cli, "doctor", "--task", "schematic"))
    assert doctor["data"]["companion_skills"]["available_count"] == 0

    # R1-P1-02: Verify standalone check_env.py and newly installed wheel doctor --task build / all
    # discover identical firmware family/version/source/has_drivers/state under custom STM32CUBE_FW_DIR
    # with zero absolute path leakage!
    custom_fw = root / "自建固件仓库"
    f1_inc = custom_fw / "STM32Cube_FW_F1_V1.8.6" / "Drivers" / "STM32F1xx_HAL_Driver" / "Inc"
    f1_inc.mkdir(parents=True)
    (f1_inc / "stm32f1xx_hal.h").write_text("/* HAL */\n", encoding="utf-8")
    (custom_fw / "STM32Cube_FW_F4_V1.27.0" / "Drivers").mkdir(parents=True)  # empty Drivers/ -> has_drivers=False
    fw_env = dict(env)
    fw_env["STM32CUBE_FW_DIR"] = str(custom_fw)
    fw_env["PATH"] = ""

    def _run_with_env(*cmd: str | Path, code: int = 0) -> str:
        proc = subprocess.run(
            cmd, env=fw_env, cwd=root, capture_output=True, encoding="utf-8", check=False
        )
        assert proc.returncode == code, (cmd, proc.stdout, proc.stderr)
        return proc.stdout

    standalone_env_raw = _run_with_env(*verify, standalone_dir / "schfirm/scripts/check_env.py")
    standalone_env = json.loads(standalone_env_raw)
    standalone_fw = standalone_env["tools"]["stm32cube_firmware"]
    for forbidden in (str(root), str(custom_fw), str(home)):
        assert forbidden not in standalone_env_raw, f"path leaked in standalone check_env.py: {forbidden}"

    fw_env["PATH"] = str(bins)
    for task_arg in ("build", "all"):
        doc_raw = _run_with_env(cli, "doctor", "--task", task_arg)
        for forbidden in (str(root), str(custom_fw), str(home)):
            assert forbidden not in doc_raw, f"path leaked in doctor --task {task_arg}: {forbidden}"
        doc_fw = json.loads(doc_raw)["data"]["tool_details"]["stm32cube_firmware"]
        assert doc_fw["state"] == standalone_fw["state"] == "installed"
        assert doc_fw["usable_package_count"] == standalone_fw["usable_package_count"] >= 1
        norm_doc = [
            (p["family"], p["version"], p["source"], p["has_drivers"]) for p in doc_fw["packages"]
        ]
        norm_standalone = [
            (p["family"], p["version"], p["source"], p["has_drivers"])
            for p in standalone_fw["packages"]
        ]
        assert norm_doc == norm_standalone
        assert ("F1", "1.8.6", "env", True) in norm_doc
        assert ("F4", "1.27.0", "env", False) in norm_doc

    # Wheel CLI resource-check positive and conflict-blocking negative control (with zero path leaks)
    ioc_res = json.loads(
        invoke(cli, "check-resources", "--from-ioc", skill / "examples/f103_minimal_modified.ioc")
    )
    assert ioc_res["data"]["verified_profile"] is True and ioc_res["data"]["conflict_count"] == 0
    ioc_bad_raw = invoke(
        cli, "check-resources", "--from-ioc", skill / "examples/f103_bad_conflicts.ioc", code=1
    )
    ioc_bad = json.loads(ioc_bad_raw)
    assert ioc_bad["status"] == "FAIL" and ioc_bad["data"]["conflict_count"] >= 1
    assert str(root) not in ioc_bad_raw and str(home) not in ioc_bad_raw
    board = package / V7_NETLIST.parent.parent.relative_to(REPO_ROOT)
    project = board / "PID_Balance_Car_3MCU_V7.eprj3"
    for ref, code, hits in ((V7_NETLIST, 0, 172), (SWAPPED_NETLIST, 1, 170)):
        result = json.loads(invoke(
            cli, "read-netlist", project, "--compare", package / ref.relative_to(REPO_ROOT), code=code
        ))
        comparison = result["data"]["comparison"]
        assert comparison["matched_pin_count"] == hits
        assert comparison["zero_diff"] is (code == 0)
        assert comparison["pin_diff_count"] == 172 - hits

    target = home / ".codex/skills/schfirm"
    register = (
        "import pathlib, shutil, sys; "
        "shutil.copytree(sys.argv[1], pathlib.Path.home()/'.codex/skills/schfirm')"
    )
    invoke(python, "-I", "-X", "utf8", "-c", register, skill)
    assert _snapshot_tree(target) == _snapshot_tree(skill)
    shutil.rmtree(target)
    target.mkdir()
    (target / "SKILL.md").write_bytes(b"previous installation")
    previous = _snapshot_tree(target)
    invoke(python, "-I", "-X", "utf8", "-c", register, skill, code=1)
    shutil.rmtree(package)
    assert _snapshot_tree(target) == previous
