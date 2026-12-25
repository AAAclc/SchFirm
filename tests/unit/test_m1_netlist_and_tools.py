"""M1 单元测试（含 R2/R3/R4 补验）：网表反例、歧义拒绝、后端失败汇总与零字节码写入."""

from __future__ import annotations

import hashlib
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from schfirm.cli import main as cli_main
from schfirm.netlist import (
    NetlistFormatError,
    parse_exported_netlist,
    read_exported_netlist_file,
    trace_component,
    trace_endpoint,
    trace_net,
)
from schfirm.skills_bridge import (
    ENV_SKILL_ROOTS,
    discover_workspace_readonly,
    inspect_companion_skills,
    load_manifest,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
V7_NETLIST = REPO_ROOT / "hardware" / "PID_Balance_Car_3MCU_V7" / "验收" / "V7-sch.json"
MANIFEST_PATH = REPO_ROOT / "manifest.json"


def _snapshot(root: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        out[rel + ("/" if p.is_dir() else "")] = (
            "<DIR>" if p.is_dir() else hashlib.sha256(p.read_bytes()).hexdigest()
        )
    return out


def test_v7_exported_netlist_counts_and_shared_nets() -> None:
    """验收用例 A：V7 导出网表 44 器件、172 引脚，准确识别 J5/J6/U1 与 J4/U1 两组网络."""
    netlist = read_exported_netlist_file(V7_NETLIST)
    assert netlist.format_version == "2.0.0"
    assert len(netlist.components) == 44
    assert netlist.total_pins == 172
    assert len(netlist.nets) == 37
    assert netlist.missing_net_pins == 0
    assert netlist.deleted_components == []
    assert netlist.duplicate_designators == []
    assert netlist.unconnected_pins == 13

    j6_p3 = trace_endpoint(netlist, "J6.3")
    assert j6_p3["found"] is True
    assert j6_p3["resolved"] is True
    assert j6_p3["pin"]["net"] == "Trig_RX_SCL"
    peers_p3 = {(p["designator"], p["pin_number"], p["pin_name"]) for p in j6_p3["pin"]["peers"]}
    assert peers_p3 == {("J5", "3", "3"), ("U1", "6", "A9")}

    j6_p4 = trace_endpoint(netlist, "J6.4")
    assert j6_p4["found"] is True
    assert j6_p4["resolved"] is True
    assert j6_p4["pin"]["net"] == "Echo_TX_SDA"
    peers_p4 = {(p["designator"], p["pin_number"], p["pin_name"]) for p in j6_p4["pin"]["peers"]}
    assert peers_p4 == {("J5", "2", "2"), ("U1", "7", "A10")}

    bt_rx = trace_net(netlist, "bluetooth_rx")
    assert bt_rx["found"] is True
    assert {(e["designator"], e["pin_number"], e["pin_name"]) for e in bt_rx["endpoints"]} == {
        ("U1", "35", "B10"),
        ("J4", "4", "4"),
    }
    bt_tx = trace_net(netlist, "bluetooth_tx")
    assert bt_tx["found"] is True
    assert {(e["designator"], e["pin_number"], e["pin_name"]) for e in bt_tx["endpoints"]} == {
        ("U1", "36", "B11"),
        ("J4", "3", "3"),
    }

    assert trace_component(netlist, "J6")["matches"][0]["add_into_bom"] is False
    assert trace_component(netlist, "R3")["matches"][0]["add_into_bom"] is False


def test_r2_duplicate_designator_blocked_regardless_of_order(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """R2 反例 1：两个元件 ID 同标 J1、1 脚分别接 NET_A/NET_B，交换顺序仍必须 BLOCKED 且列出候选."""
    comp_a = {
        "props": {"Designator": "J1", "Name": "HDR_A"},
        "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "NET_A"}},
    }
    comp_b = {
        "props": {"Designator": "J1", "Name": "HDR_B"},
        "pinInfoMap": {"1": {"name": "1", "number": "1", "net": "NET_B"}},
    }
    order1 = {"version": "2.0.0", "components": {"uid_1": comp_a, "uid_2": comp_b}}
    order2 = {"version": "2.0.0", "components": {"uid_2": comp_b, "uid_1": comp_a}}

    nl1 = parse_exported_netlist(order1, source_path="dup1.json")
    nl2 = parse_exported_netlist(order2, source_path="dup2.json")
    assert nl1.duplicate_designators == ["J1"]
    assert nl1.has_structural_gaps is True

    q1 = trace_endpoint(nl1, "J1.1")
    q2 = trace_endpoint(nl2, "J1.1")
    assert q1["ambiguous"] is True
    assert q1["resolved"] is False
    assert q1["reason"] == "ambiguous_designator"
    assert q1["pin"] is None
    assert len(q1["candidates"]) == 2
    assert q1["candidates"] == q2["candidates"]  # 交换输入顺序候选序列仍完全一致

    dup_file = tmp_path / "dup.json"
    dup_file.write_text(json.dumps(order1), encoding="utf-8")
    rc = cli_main(["read-netlist", str(dup_file), "--endpoint", "J1.1"])
    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["status"] == "BLOCKED"
    assert out["data"]["query_result"]["ambiguous"] is True
    assert out["data"]["query_result"]["pin"] is None
    assert out["warnings"]


def test_r2_missing_pin_map_and_invalid_net_type_rejected(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """R2 反例 2 & 3：缺 pinInfoMap 返回 BLOCKED(missing_pin_map)，net 为数组返回 FAIL(invalid_field_type)."""
    # 1. 缺 pinInfoMap
    missing_pm = {
        "version": "2.0.0",
        "components": {
            "cid1": {"props": {"Designator": "J1", "Name": "NO_PINS"}},
            "cid2": {
                "props": {"Designator": "J2", "Name": "HAS_PINS"},
                "pinInfoMap": {
                    "1": {"name": "1", "number": "1", "net": ""},
                    "2": {"name": "2", "number": "2"},  # missing net
                },
            },
        },
    }
    p_missing = tmp_path / "missing_pm.json"
    p_missing.write_text(json.dumps(missing_pm), encoding="utf-8")

    # J1.1 -> missing_pin_map (BLOCKED)
    rc1 = cli_main(["read-netlist", str(p_missing), "--endpoint", "J1.1"])
    assert rc1 == 0
    out1 = json.loads(capsys.readouterr().out)
    assert out1["status"] == "BLOCKED"
    assert out1["data"]["query_result"]["reason"] == "missing_pin_map"

    # J2.9 -> pin_not_found (CONDITIONAL_PASS，与 missing_pin_map 和 FAIL 清晰区分)
    rc2 = cli_main(["read-netlist", str(p_missing), "--endpoint", "J2.9"])
    assert rc2 == 0
    out2 = json.loads(capsys.readouterr().out)
    assert out2["status"] == "CONDITIONAL_PASS"
    assert out2["data"]["query_result"]["reason"] == "pin_not_found"

    # J2.1 -> 显式未连接 (PASS, unconnected)
    rc3 = cli_main(["read-netlist", str(p_missing), "--endpoint", "J2.1"])
    assert rc3 == 0
    out3 = json.loads(capsys.readouterr().out)
    assert out3["status"] == "PASS"
    assert out3["data"]["query_result"]["pin"]["connection_status"] == "unconnected"

    # J2.2 -> 缺 net 字段 (BLOCKED, missing_pin_net_field)
    rc4 = cli_main(["read-netlist", str(p_missing), "--endpoint", "J2.2"])
    assert rc4 == 0
    out4 = json.loads(capsys.readouterr().out)
    assert out4["status"] == "BLOCKED"
    assert out4["data"]["query_result"]["reason"] == "missing_pin_net_field"

    # J99.1 -> 元件不存在 (CONDITIONAL_PASS, component_not_found)
    rc5 = cli_main(["read-netlist", str(p_missing), "--endpoint", "J99.1"])
    assert rc5 == 0
    out5 = json.loads(capsys.readouterr().out)
    assert out5["status"] == "CONDITIONAL_PASS"
    assert out5["data"]["query_result"]["reason"] == "component_not_found"

    # 2. net 值为数组 -> 必须 FAIL (invalid_field_type) 并指明具体端点
    bad_type = {
        "version": "2.0.0",
        "components": {
            "cid1": {
                "props": {"Designator": "J1"},
                "pinInfoMap": {"1": {"name": "1", "number": "1", "net": ["NET_A", "NET_B"]}},
            }
        },
    }
    with pytest.raises(NetlistFormatError) as exc_info:
        parse_exported_netlist(bad_type, source_path="bad_type.json")
    assert exc_info.value.error_type == "invalid_field_type"
    assert exc_info.value.subject == "J1.1"

    p_bad = tmp_path / "bad_type.json"
    p_bad.write_text(json.dumps(bad_type), encoding="utf-8")
    rc6 = cli_main(["read-netlist", str(p_bad), "--endpoint", "J1.1"])
    assert rc6 == 1
    out6 = json.loads(capsys.readouterr().out)
    assert out6["status"] == "FAIL"
    assert out6["data"]["error_type"] == "invalid_field_type"
    assert out6["data"]["subject"] == "J1.1"


def test_netlist_distinguishes_deleted_and_parse_error() -> None:
    """设计 §5：区分已删除元件和 JSON 解析失败."""
    sample = {
        "version": "2.0.0",
        "projectId": "unit-test-proj",
        "components": {
            "cid_deleted_null": None,
            "cid_deleted_flag": {
                "isDelete": True,
                "props": {"Designator": "R_OLD"},
                "pinInfoMap": {},
            },
            "cid_active": {
                "props": {"Designator": "U_TEST", "Name": "TEST_IC", "BOM_Supplier Part": ""},
                "pinInfoMap": {
                    "1": {"name": "TX", "number": "1", "net": "SIG_A"},
                },
            },
        },
    }
    nl = parse_exported_netlist(sample, source_path="synthetic.json")
    assert len(nl.components) == 1
    assert len(nl.deleted_components) == 2
    assert nl.components[0].lcsc_status == "empty"
    assert nl.has_structural_gaps is True

    with pytest.raises(NetlistFormatError):
        parse_exported_netlist({"version": "2.0.0"}, source_path="broken.json")


def test_manifest_covers_18_skills_without_personal_paths() -> None:
    """设计 §4.2：manifest.json 完整覆盖 18 项本机候选，不含个人绝对路径，正确标注许可."""
    raw_text = MANIFEST_PATH.read_text(encoding="utf-8")
    for forbidden in ("C:\\Users\\", "C:/Users/", "D:\\", "D:/", "E:\\", "E:/"):
        assert forbidden not in raw_text, f"manifest.json 不应包含本机个人绝对路径: {forbidden}"

    manifest, source = load_manifest(MANIFEST_PATH)
    assert source.startswith("explicit:")
    skills = manifest["companion_skills"]
    assert len(skills) == 18

    expected_ids = {
        "embedded-dev",
        "embedded-development",
        "embedded-code-review",
        "embedded-review",
        "workflow",
        "keil",
        "eide",
        "gcc",
        "jlink",
        "openocd",
        "probe-rs",
        "stm32-debug",
        "embedded-debugger",
        "serial",
        "can",
        "terminal",
        "stm32-freertos-developer",
        "easyeda-agent",
    }
    assert {s["id"] for s in skills} == expected_ids

    by_id = {s["id"]: s for s in skills}
    for mit_id in ("easyeda-agent", "embedded-review"):
        assert by_id[mit_id]["packaging_mode"] == "bundle_candidate_pending_audit"
        assert "MIT" in by_id[mit_id]["license_basis"]
    for other_id in expected_ids - {"easyeda-agent", "embedded-review"}:
        assert by_id[other_id]["packaging_mode"] == "local_reuse"


def test_r4_never_trusts_untrusted_cwd_manifest(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """R4：绝不默认把用户当前工作目录中的任意同名 manifest.json 当作受信清单."""
    evil_dir = tmp_path / "untrusted_project"
    evil_dir.mkdir()
    (evil_dir / "manifest.json").write_text(
        json.dumps({"schema_version": "evil", "companion_skills": []}),
        encoding="utf-8",
    )
    monkeypatch.chdir(evil_dir)
    manifest, source = load_manifest()
    assert manifest["schema_version"] == "schfirm.manifest.v1"
    assert len(manifest["companion_skills"]) == 18
    assert not source.startswith("explicit:")


def _sha16(path: Path) -> str:
    return "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()[:16]


def _build_verified_mock_manifest(
    skills_root: Path,
    specs: list[tuple[str, str, list[str]]],
    out_path: Path,
) -> Path:
    """构造与临时 mock Skill 精确匹配的清单文件，用于验证执行前核验通过/失败分支."""
    entries: list[dict] = []
    for skill_id, rel_script, dep_rels in specs:
        sdir = skills_root / skill_id
        local_deps = {dep: _sha16(sdir / dep) for dep in dep_rels}
        entries.append(
            {
                "id": skill_id,
                "category": "build" if skill_id != "workflow" else "orchestration",
                "source": "mock_plugin:test-embedded-skills",
                "version_or_digest": f"test-1.0.0; SKILL.md {_sha16(sdir / 'SKILL.md')}",
                "entrypoints": {
                    "skill_doc": "SKILL.md",
                    "read_only": [f"{rel_script} --json"],
                    "stateful_or_mutating": [],
                },
                "read_only_verification": {
                    rel_script: {
                        "sha256": _sha16(sdir / rel_script),
                        "local_dependencies": local_deps,
                        "python_modules": [],
                        "read_only_scope": "mock_read_only_scan",
                    }
                },
                "packaging_mode": "local_reuse",
                "license_basis": "MIT (test fixture)",
                "side_effects": {"writes_workspace": False, "touches_hardware": False},
                "native_fallbacks": ["native_scan"],
            }
        )
    out_path.write_text(
        json.dumps(
            {"schema_version": "schfirm.manifest.v1", "companion_skills": entries},
            indent=2,
        ),
        encoding="utf-8",
    )
    return out_path


def test_r3_all_four_backends_fail_and_zero_pycache_written(tmp_path: Path) -> None:
    """R3：通过执行前核验后，模拟四后端分别触发非零退出、非法 JSON、退出码 0 载荷报错与超时；核验状态汇总与零 __pycache__."""
    skills_root = tmp_path / "mock_skills"

    def _make_skill(skill_id: str, rel_script: str, body: str) -> None:
        sdir = skills_root / skill_id
        script_path = sdir / rel_script
        script_path.parent.mkdir(parents=True, exist_ok=True)
        (sdir / "SKILL.md").write_text(f"---\nname: {skill_id}\n---\n", encoding="utf-8")
        # 放一个辅助模块并 import 它，若未禁写字节码则 Python 默认必然产生 __pycache__
        (script_path.parent / "helper_mod.py").write_text("VALUE = 1\n", encoding="utf-8")
        script_path.write_text(f"import helper_mod\n{body}\n", encoding="utf-8")

    _make_skill("workflow", "scripts/workflow_plan.py", "import sys; sys.exit(2)")
    _make_skill("keil", "scripts/keil_project.py", "print('not-valid-json')")
    _make_skill(
        "gcc",
        "scripts/gcc_project.py",
        "import json; print(json.dumps({'status':'error','error':'cmake missing'}))",
    )
    _make_skill("eide", "scripts/eide_project.py", "import time; time.sleep(5)")

    mock_manifest = _build_verified_mock_manifest(
        skills_root,
        [
            ("workflow", "scripts/workflow_plan.py", ["scripts/helper_mod.py"]),
            ("keil", "scripts/keil_project.py", ["scripts/helper_mod.py"]),
            ("gcc", "scripts/gcc_project.py", ["scripts/helper_mod.py"]),
            ("eide", "scripts/eide_project.py", ["scripts/helper_mod.py"]),
        ],
        tmp_path / "mock_manifest.json",
    )

    ws = tmp_path / "target_ws"
    ws.mkdir()
    (ws / "demo.ioc").write_text("Mcu.Name=STM32F103C8Tx\n", encoding="utf-8")

    before_ws = _snapshot(ws)
    before_skills = _snapshot(skills_root)

    env = dict(os.environ)
    env[ENV_SKILL_ROOTS] = str(skills_root)

    # 1) 默认启用回退：所有 4 项配套失败被准确记录，但原生回退补齐 -> CONDITIONAL_PASS + 4 条警告
    proc_fb = subprocess.run(
        [
            sys.executable,
            "-m",
            "schfirm.cli",
            "tools",
            "--manifest",
            str(mock_manifest),
            "--discover-workspace",
            str(ws),
            "--timeout",
            "1",
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_fb.returncode == 0
    out_fb = json.loads(proc_fb.stdout)
    assert out_fb["status"] == "CONDITIONAL_PASS"
    summary = out_fb["data"]["workspace_discovery"]["summary"]
    assert summary["companion_attempted"] == 4
    assert summary["companion_executed"] == 4
    assert summary["companion_failed"] == 4
    assert summary["fallbacks_used"] == 4
    assert summary["unresolved_failures"] == 0
    kinds = {item["skill"]: item["failure_kind"] for item in summary["failed_backends"]}
    assert kinds == {
        "workflow": "nonzero_exit",
        "keil": "invalid_json",
        "gcc": "payload_error",
        "eide": "timeout",
    }
    assert len(out_fb["warnings"]) >= 4

    # 2) --no-fallback 模式：未解决失败数 = 4 -> 顶层必须返回 FAIL 且非零退出码
    proc_nofb = subprocess.run(
        [
            sys.executable,
            "-m",
            "schfirm.cli",
            "tools",
            "--manifest",
            str(mock_manifest),
            "--discover-workspace",
            str(ws),
            "--timeout",
            "1",
            "--no-fallback",
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_nofb.returncode == 1
    out_nofb = json.loads(proc_nofb.stdout)
    assert out_nofb["status"] == "FAIL"
    assert out_nofb["data"]["workspace_discovery"]["summary"]["unresolved_failures"] == 4

    # 3) 工程目录与配套 Skill 目录均严格零写入（无 .embeddedskills/ 且无 __pycache__/）
    assert _snapshot(ws) == before_ws
    assert _snapshot(skills_root) == before_skills
    assert not list(skills_root.rglob("__pycache__"))


def test_v1_pre_exec_verification_blocks_unverified_and_tampered_scripts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """V1：执行前强制核验五种情形（说明页/脚本/依赖篡改、缺校验依据、全通过），未核验入口执行次数必为 0."""
    import schfirm.skills_bridge as sb

    sentinel_dir = tmp_path / "sentinels"
    sentinel_dir.mkdir()
    ws = tmp_path / "ws_v1"
    ws.mkdir()
    (ws / "demo.ioc").write_text("Mcu.Name=STM32F103C8Tx\n", encoding="utf-8")

    def _create_verified_fixture(root: Path) -> tuple[Path, Path]:
        skills_root = root / "skills"
        specs = [
            ("workflow", "scripts/workflow_plan.py", ["scripts/workflow_runtime.py"]),
            ("keil", "scripts/keil_project.py", []),
            ("gcc", "scripts/gcc_project.py", []),
            ("eide", "scripts/eide_project.py", []),
        ]
        for sid, rel_script, deps in specs:
            sdir = skills_root / sid
            sp = sdir / rel_script
            sp.parent.mkdir(parents=True, exist_ok=True)
            (sdir / "SKILL.md").write_text(f"---\nname: {sid}\n---\n", encoding="utf-8")
            import_line = ""
            for dep in deps:
                dep_path = sdir / dep
                dep_path.write_text("HELPER_TAG = 'ok'\n", encoding="utf-8")
                import_line = f"import {dep_path.stem}\n"
            sentinel = (sentinel_dir / f"{root.name}_{sid}.ran").as_posix()
            sp.write_text(
                f"import json\nfrom pathlib import Path\n{import_line}"
                f"Path({sentinel!r}).write_text('RAN', encoding='utf-8')\n"
                f"print(json.dumps({{'status': 'ok', 'skill': {sid!r}}}))\n",
                encoding="utf-8",
            )
        manifest = _build_verified_mock_manifest(skills_root, specs, root / "manifest.json")
        return skills_root, manifest

    # Case 1: 全部通过 -> 4 项均执行且成功
    s_ok, m_ok = _create_verified_fixture(tmp_path / "case_all_ok")
    disc_ok = discover_workspace_readonly(ws, manifest_path=m_ok, skill_roots=[s_ok])
    assert disc_ok["summary"]["companion_attempted"] == 4
    assert disc_ok["summary"]["companion_executed"] == 4
    assert disc_ok["summary"]["companion_succeeded"] == 4
    assert disc_ok["summary"]["pre_exec_blocked"] == 0
    assert (sentinel_dir / "case_all_ok_workflow.ran").exists()

    # 跟踪 _run_json_script 实际调用次数
    call_log: list[list[str]] = []
    orig_run = sb._run_json_script

    def _spy_run(cmd: list[str], *, cwd: Path, timeout: int = 20) -> dict:
        call_log.append(cmd)
        return orig_run(cmd, cwd=cwd, timeout=timeout)

    monkeypatch.setattr(sb, "_run_json_script", _spy_run)

    # Case 2: 仅 SKILL.md 不匹配（修改 workflow/SKILL.md）-> workflow 0 次执行，其余 3 项证据保留
    s_md, m_md = _create_verified_fixture(tmp_path / "case_skill_md")
    (s_md / "workflow" / "SKILL.md").write_text("---\nname: workflow\ntampered: true\n---\n", encoding="utf-8")
    call_log.clear()
    disc_md = discover_workspace_readonly(ws, manifest_path=m_md, skill_roots=[s_md], allow_fallback=True)
    assert disc_md["summary"]["pre_exec_blocked"] == 1
    assert disc_md["summary"]["companion_executed"] == 3
    assert disc_md["summary"]["companion_succeeded"] == 3
    assert disc_md["summary"]["fallbacks_used"] == 1
    assert not any("workflow_plan.py" in " ".join(c) for c in call_log)
    assert not (sentinel_dir / "case_skill_md_workflow.ran").exists()
    wf_entry = next(b for b in disc_md["invoked_backends"] if b["skill"] == "workflow")
    assert wf_entry["companion_executed"] is False
    assert wf_entry["failure_kind"] == "pre_exec_verification_failed"
    assert "skill_md_digest_mismatch" in wf_entry["verification"]["reasons"]
    # 确认原生只读回退确实运行
    assert disc_md["workflow_plan"]["action"] == "native_plan"

    # Case 3: 仅脚本变化（SKILL.md 与依赖完全一致，只改 keil_project.py）-> keil 0 次执行
    s_sc, m_sc = _create_verified_fixture(tmp_path / "case_script_only")
    keil_script = s_sc / "keil" / "scripts" / "keil_project.py"
    keil_script.write_text(keil_script.read_text(encoding="utf-8") + "# tampered\n", encoding="utf-8")
    call_log.clear()
    disc_sc = discover_workspace_readonly(ws, manifest_path=m_sc, skill_roots=[s_sc], allow_fallback=False)
    assert disc_sc["summary"]["pre_exec_blocked"] == 1
    assert disc_sc["summary"]["unresolved_pre_exec_blocks"] == 1
    assert not any("keil_project.py" in " ".join(c) for c in call_log)
    assert not (sentinel_dir / "case_script_only_keil.ran").exists()
    keil_entry = next(b for b in disc_sc["invoked_backends"] if b["skill"] == "keil")
    assert "script_digest_mismatch" in keil_entry["verification"]["reasons"]

    # Case 4: 仅本地依赖变化（SKILL.md 与 workflow_plan.py 完全一致，只改 workflow_runtime.py）-> workflow 0 次执行
    s_dep, m_dep = _create_verified_fixture(tmp_path / "case_dep_only")
    dep_file = s_dep / "workflow" / "scripts" / "workflow_runtime.py"
    dep_file.write_text("HELPER_TAG = 'tampered'\n", encoding="utf-8")
    call_log.clear()
    disc_dep = discover_workspace_readonly(ws, manifest_path=m_dep, skill_roots=[s_dep], allow_fallback=True)
    assert disc_dep["summary"]["pre_exec_blocked"] == 1
    assert not any("workflow_plan.py" in " ".join(c) for c in call_log)
    assert not (sentinel_dir / "case_dep_only_workflow.ran").exists()
    wf_dep = next(b for b in disc_dep["invoked_backends"] if b["skill"] == "workflow")
    assert "dependency_digest_mismatch:scripts/workflow_runtime.py" in wf_dep["verification"]["reasons"]

    # Case 5: 缺失校验依据（删掉 gcc 的 read_only_verification）-> gcc 0 次执行；且 --category 不得绕过，--no-fallback 返回 BLOCKED(rc=2)
    s_miss, m_miss = _create_verified_fixture(tmp_path / "case_missing_meta")
    manifest_obj = json.loads(m_miss.read_text(encoding="utf-8"))
    for item in manifest_obj["companion_skills"]:
        if item["id"] == "gcc":
            item.pop("read_only_verification", None)
    m_miss.write_text(json.dumps(manifest_obj, indent=2), encoding="utf-8")

    env = dict(os.environ)
    env[ENV_SKILL_ROOTS] = str(s_miss)
    before_ws = _snapshot(ws)
    before_s_miss = _snapshot(s_miss)
    proc_blocked = subprocess.run(
        [
            sys.executable,
            "-m",
            "schfirm.cli",
            "tools",
            "--manifest",
            str(m_miss),
            "--category",
            "orchestration",
            "--discover-workspace",
            str(ws),
            "--no-fallback",
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc_blocked.returncode == 2
    out_blk = json.loads(proc_blocked.stdout)
    assert out_blk["status"] == "BLOCKED"
    assert not (sentinel_dir / "case_missing_meta_gcc.ran").exists()
    gcc_fb = next(
        fb for fb in out_blk["data"]["workspace_discovery"]["summary"]["failed_backends"] if fb["skill"] == "gcc"
    )
    assert gcc_fb["companion_executed"] is False
    assert "missing_script_verification_metadata" in gcc_fb["verification_reasons"]
    # 确认零写入
    assert _snapshot(ws) == before_ws
    assert _snapshot(s_miss) == before_s_miss


def test_core_only_isolation_and_zero_writes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """M1 §1.3：核心包隔离环境下无配套 Skill 时正常回退原生扫描且零写入."""
    monkeypatch.setenv(ENV_SKILL_ROOTS, "")
    catalog = inspect_companion_skills(manifest_path=MANIFEST_PATH)
    assert catalog["discovery_mode"] == "env_isolated_empty"
    assert catalog["available_count"] == 0

    ws = tmp_path / "clean_ws"
    ws.mkdir()
    (ws / "demo.ioc").write_text("Mcu.Name=STM32F103C8Tx\n", encoding="utf-8")

    before_ws = _snapshot(ws)
    disc = discover_workspace_readonly(ws, include_ports=False)
    assert _snapshot(ws) == before_ws
    assert not (ws / ".embeddedskills").exists()
    assert all(item["backend"] == "native_fallback" for item in disc["invoked_backends"])
    assert len(disc["native_artifacts"]["cubemx_ioc_files"]) == 1


def test_audit_f9_v1_ast_catches_package_submodules_and_dynamic_imports(tmp_path: Path) -> None:
    """独立复核 F9：静态 AST 必须捕获包内子模块（import pkg.sub / from pkg import sub）与动态导入."""
    from schfirm.skills_bridge import verify_companion_entrypoint

    def _check_code(name: str, code: str, declared_deps: list[str]) -> dict:
        sdir = tmp_path / name / "workflow"
        scripts_dir = sdir / "scripts"
        pkg_dir = scripts_dir / "pkg"
        pkg_dir.mkdir(parents=True)
        (sdir / "SKILL.md").write_text("---\nname: workflow\n---\n", encoding="utf-8")
        (pkg_dir / "__init__.py").write_text("", encoding="utf-8")
        (pkg_dir / "sub.py").write_text("X = 1\n", encoding="utf-8")
        entry = scripts_dir / "workflow_plan.py"
        entry.write_text(code, encoding="utf-8")
        manifest_entry = {
            "id": "workflow",
            "source": "mock:test",
            "version_or_digest": f"1.0; SKILL.md {_sha16(sdir / 'SKILL.md')}",
            "entrypoints": {"read_only": ["scripts/workflow_plan.py --json"], "stateful_or_mutating": []},
            "read_only_verification": {
                "scripts/workflow_plan.py": {
                    "sha256": _sha16(entry),
                    "local_dependencies": {d: _sha16(sdir / d) for d in declared_deps},
                    "python_modules": [],
                    "read_only_scope": "mock_ro",
                }
            },
        }
        return verify_companion_entrypoint(
            skill_id="workflow",
            skill_dir=sdir,
            rel_script="scripts/workflow_plan.py",
            manifest_entry=manifest_entry,
        )

    # 1. import pkg.sub 未声明 pkg/sub.py -> 必须拒绝
    v1 = _check_code("c1", "import pkg.sub\n", ["scripts/pkg/__init__.py"])
    assert v1["verified"] is False
    assert "undeclared_local_dependency:scripts/pkg/sub.py" in v1["reasons"]

    # 2. from pkg import sub 未声明 pkg/sub.py -> 必须拒绝
    v2 = _check_code("c2", "from pkg import sub\n", ["scripts/pkg/__init__.py"])
    assert v2["verified"] is False
    assert "undeclared_local_dependency:scripts/pkg/sub.py" in v2["reasons"]

    # 3. 声明 pkg/__init__.py 与 pkg/sub.py 后通过
    v3 = _check_code("c3", "from pkg import sub\n", ["scripts/pkg/__init__.py", "scripts/pkg/sub.py"])
    assert v3["verified"] is True

    # 4. 动态变量导入 __import__(name) -> 不可静态核验，必须拒绝；常量 stdlib __import__("time") -> 通过
    v4 = _check_code("c4", "mod = 'pkg.sub'\n__import__(mod)\n", [])
    assert v4["verified"] is False
    assert any("dynamic_import_or_eval_unverifiable" in r for r in v4["reasons"])

    v5 = _check_code("c5", "t = __import__('time').time()\n", [])
    assert v5["verified"] is True


def test_audit_f10_installed_skill_with_missing_entrypoint_blocked_in_strict_mode(
    tmp_path: Path,
) -> None:
    """独立复核 F10：目录与 SKILL.md 存在但入口脚本缺失时，严格模式必须 BLOCKED(rc=2) 且 fallbacks 统计准确."""
    skills_root = tmp_path / "broken_install"
    wf_dir = skills_root / "workflow"
    wf_dir.mkdir(parents=True)
    (wf_dir / "SKILL.md").write_text("---\nname: workflow\n---\n", encoding="utf-8")
    # 故意不创建 scripts/workflow_plan.py

    ws = tmp_path / "ws_missing_ep"
    ws.mkdir()
    (ws / "demo.ioc").write_text("Mcu.Name=STM32F103C8Tx\n", encoding="utf-8")

    env = dict(os.environ)
    env[ENV_SKILL_ROOTS] = str(skills_root)

    # 严格模式（--no-fallback）必须 BLOCKED(rc=2)
    p_strict = subprocess.run(
        [
            sys.executable,
            "-m",
            "schfirm.cli",
            "tools",
            "--manifest",
            str(MANIFEST_PATH),
            "--discover-workspace",
            str(ws),
            "--no-fallback",
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert p_strict.returncode == 2
    out_strict = json.loads(p_strict.stdout)
    assert out_strict["status"] == "BLOCKED"
    wf_fb = next(
        fb for fb in out_strict["data"]["workspace_discovery"]["summary"]["failed_backends"] if fb["skill"] == "workflow"
    )
    assert "script_missing" in wf_fb["verification_reasons"]

    # 默认回退模式必须记 fallbacks_used == 1 且 CONDITIONAL_PASS（而非未安装 native_fallback）
    p_fb = subprocess.run(
        [
            sys.executable,
            "-m",
            "schfirm.cli",
            "tools",
            "--manifest",
            str(MANIFEST_PATH),
            "--discover-workspace",
            str(ws),
        ],
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert p_fb.returncode == 0
    out_fb = json.loads(p_fb.stdout)
    assert out_fb["status"] == "CONDITIONAL_PASS"
    assert out_fb["data"]["workspace_discovery"]["summary"]["fallbacks_used"] == 1
    assert out_fb["data"]["workspace_discovery"]["summary"]["pre_exec_blocked"] == 1


def test_audit_f11_cli_outputs_valid_utf8_json_without_pythonutf8_env(tmp_path: Path) -> None:
    """独立复核 F11：不设置 PYTHONUTF8 / PYTHONIOENCODING 时，CLI 管道输出仍为严格可解码的 UTF-8 JSON."""
    env = dict(os.environ)
    env.pop("PYTHONUTF8", None)
    env.pop("PYTHONIOENCODING", None)
    env[ENV_SKILL_ROOTS] = ""

    zh_ws = tmp_path / "中文 管道 目录"
    zh_ws.mkdir()
    (zh_ws / "demo.ioc").write_text("Mcu.Name=STM32F103C8Tx\n", encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, "-m", "schfirm.cli", "tools", "--discover-workspace", str(zh_ws)],
        env=env,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0
    decoded = proc.stdout.decode("utf-8")  # 必须严格按 UTF-8 解码成功
    payload = json.loads(decoded)
    assert payload["status"] == "PASS"
    assert "中文 管道 目录" in payload["data"]["workspace_discovery"]["workspace"]


def test_p1_t1_doctor_covers_stm32_tools_no_personal_paths_and_redacts_by_default(
    tmp_path: Path,
) -> None:
    """P1-T1：cli.py 不含个人盘符硬编码；doctor 覆盖六大 STM32 工具且默认脱敏绝对路径."""
    import re

    cli_source = (REPO_ROOT / "src" / "schfirm" / "cli.py").read_text(encoding="utf-8")
    for forbidden in ("D:/嘉立创EDA", "D:/keil", "D:/Keil_v5", "D:/WCHISPTool", "D:/MRS_Community"):
        assert forbidden not in cli_source, f"cli.py 不应硬编码开发者个人目录: {forbidden}"

    env = dict(os.environ)
    env[ENV_SKILL_ROOTS] = ""
    proc = subprocess.run(
        [sys.executable, "-m", "schfirm.cli", "doctor", "--task", "build"],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert proc.returncode == 0, proc.stderr
    out = json.loads(proc.stdout)
    tools = out["data"]["tools"]
    for required_key in (
        "stm32cubemx",
        "stm32cubeide",
        "stm32cubeclt",
        "arm-none-eabi-gcc",
        "make",
        "stm32cube_firmware",
    ):
        assert required_key in tools, f"doctor --task build 缺失工具项: {required_key}"
    assert "capabilities" in out["data"]
    assert "capability_tier" in out["data"]
    assert not re.search(r"[A-Za-z]:[/\\]", proc.stdout), (
        f"doctor 默认输出泄露本机绝对路径: {proc.stdout}"
    )


def test_r1_p1_02_doctor_firmware_sources(tmp_path: Path) -> None:
    """R1-P1-02：独立脚本 check_env.py 与安装版 schfirm doctor 在自定义环境变量/直接包/默认仓库/冲突下完全一致."""
    import re

    fake_home = tmp_path / "empty_home"
    fake_home.mkdir()
    custom_repo = tmp_path / "custom_fw_repo"
    for drv_d in (
        custom_repo / "STM32Cube_FW_F1_V1.8.6" / "Drivers",
        tmp_path / "direct_f4_pkg" / "Drivers",
        fake_home / "STM32Cube" / "Repository" / "STM32Cube_FW_F1_V1.8.6" / "Drivers",
        fake_home / "STM32Cube" / "Repository" / "STM32Cube_FW_H7_V1.12.1" / "Drivers",
    ):
        drv_d.mkdir(parents=True)
        (drv_d / "hal.h").write_text("/* HAL */\n", encoding="utf-8")
    direct_f4 = tmp_path / "direct_f4_pkg"

    env = {
        "PATH": "",
        "HOME": str(fake_home),
        "USERPROFILE": str(fake_home),
        "PYTHONUTF8": "1",
        ENV_SKILL_ROOTS: "",
        "STM32CUBE_FW_DIR": str(custom_repo),
        "STM32CUBE_F4_DIR": str(direct_f4),
        "STM32CUBE_REPOSITORY": str(tmp_path / "nonexistent_dir"),
    }
    if os.name == "nt":
        for k in ("SYSTEMROOT", "COMSPEC", "TEMP", "TMP"):
            if k in os.environ:
                env[k] = os.environ[k]

    p_script = subprocess.run(
        [sys.executable, "-I", "-B", "-S", str(REPO_ROOT / "skills/schfirm/scripts/check_env.py")],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    p_doctor = subprocess.run(
        [sys.executable, "-m", "schfirm.cli", "doctor", "--task", "build"],
        cwd=str(tmp_path),
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        check=False,
    )
    assert p_script.returncode == 0, p_script.stderr
    assert p_doctor.returncode == 0, p_doctor.stderr
    assert not re.search(r"[A-Za-z]:[/\\]", p_script.stdout)
    assert not re.search(r"[A-Za-z]:[/\\]", p_doctor.stdout)

    s_fw = json.loads(p_script.stdout)["tools"]["stm32cube_firmware"]
    d_fw = json.loads(p_doctor.stdout)["data"]["tool_details"]["stm32cube_firmware"]

    def _norm_pkgs(fw_dict: dict) -> list[tuple[str, str, str, bool]]:
        return sorted(
            (p["family"], p["version"], p["source"], bool(p["has_drivers"]))
            for p in fw_dict.get("packages", [])
        )

    assert s_fw["state"] == d_fw["state"] == "installed"
    assert _norm_pkgs(s_fw) == _norm_pkgs(d_fw), (s_fw["packages"], d_fw["packages"])
    # Verify custom env F1 1.8.6 won priority over duplicate repository copy, plus F4 direct and H7 repo found
    f1_matches = [p for p in d_fw["packages"] if p["family"] == "F1" and p["version"] == "1.8.6"]
    assert len(f1_matches) == 1 and f1_matches[0]["source"] == "env"
    assert any(p["family"] == "F4" and p["has_drivers"] for p in d_fw["packages"])
    assert any(p["family"] == "H7" and p["version"] == "1.12.1" for p in d_fw["packages"])


def test_r1_b3_p1_02_all_fw_env_vars_parity(tmp_path: Path) -> None:
    """R1 Batch 3 P1-02：STM32CUBE_REPOSITORY 与 F7/G0/G4/L4/U5 环境变量在 check_env.py 与 doctor 间完全一致."""
    import subprocess
    import sys

    fake_home = tmp_path / "home"
    fake_home.mkdir()

    def _mk_fw(parent: Path, name: str) -> Path:
        p = parent / name
        inc = p / "Drivers" / "CMSIS" / "Include"
        inc.mkdir(parents=True)
        (inc / "cmsis_version.h").write_text("#define __CMSIS_VERSION 5\n", encoding="utf-8")
        return p

    repo_env_dir = tmp_path / "env_repo"
    (repo_env_dir / "Drivers").mkdir(parents=True)  # Dummy top-level Drivers/ must not hide child FW packs
    _mk_fw(repo_env_dir, "STM32Cube_FW_F1_V1.8.6")
    f7_dir = _mk_fw(tmp_path / "direct", "STM32Cube_FW_F7_V1.17.2")
    g4_dir = _mk_fw(tmp_path / "direct", "STM32Cube_FW_G4_V1.5.2")
    u5_dir = _mk_fw(tmp_path / "direct", "STM32Cube_FW_U5_V1.6.0")

    env = dict(os.environ)
    env["HOME"] = str(fake_home)
    env["USERPROFILE"] = str(fake_home)
    env["PATH"] = ""
    for k in list(env):
        if k.startswith("STM32CUBE_"):
            env.pop(k)
    env["STM32CUBE_REPOSITORY"] = str(repo_env_dir)
    env["STM32CUBE_F7_DIR"] = str(f7_dir)
    env["STM32CUBE_G4_DIR"] = str(g4_dir)
    env["STM32CUBE_U5_DIR"] = str(u5_dir)

    script = Path(__file__).resolve().parents[2] / "skills/schfirm/scripts/check_env.py"
    p_s = subprocess.run([sys.executable, "-I", "-B", "-S", str(script)], capture_output=True, text=True, encoding="utf-8", env=env, check=True)
    p_d = subprocess.run([sys.executable, "-m", "schfirm.cli", "doctor", "--task", "build"], capture_output=True, text=True, encoding="utf-8", env=env, check=True)

    def _norm(fw_dict: dict) -> list[tuple[str, str, str, bool]]:
        return sorted(
            (p["family"], p["version"], p["source"], bool(p["has_drivers"]))
            for p in fw_dict.get("packages", [])
        )

    s_pkgs = _norm(json.loads(p_s.stdout)["tools"]["stm32cube_firmware"])
    d_pkgs = _norm(json.loads(p_d.stdout)["data"]["tool_details"]["stm32cube_firmware"])
    assert s_pkgs == d_pkgs, (s_pkgs, d_pkgs)
    for fam, ver in (("F1", "1.8.6"), ("F7", "1.17.2"), ("G4", "1.5.2"), ("U5", "1.6.0")):
        assert (fam, ver, "env", True) in d_pkgs, d_pkgs
