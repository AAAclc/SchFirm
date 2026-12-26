"""公开题只校验工具事实与材料。模型判断按 public-cases.md 独立评分。"""

from __future__ import annotations

import hashlib
import json
import re
import runpy
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
FIXTURES = ROOT / "evals/contest/fixtures"
V7 = Path("hardware/PID_Balance_Car_3MCU_V7")
PROJECT = V7 / "PID_Balance_Car_3MCU_V7.eprj3"
ORIGINAL = V7 / "验收/V7-sch.json"
SWAPPED = Path("evals/m1/fixtures/swapped_v7_netlist.json")
DOCK = Path("hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3")


def cli(*args: str | Path, code: int = 0, status: str = "PASS") -> dict:
    proc = subprocess.run(
        [sys.executable, "-m", "schfirm.cli", *args],
        cwd=ROOT,
        check=False,
        capture_output=True,
        encoding="utf-8",
    )
    assert proc.returncode == code, (proc.stderr, proc.stdout)
    result = json.loads(proc.stdout)
    assert result["status"] == status, result
    return result["data"]


def test_pub1_compare_and_missing_pin(tmp_path: Path) -> None:
    same = cli("read-netlist", PROJECT, "--compare", ORIGINAL)["comparison"]
    assert same["zero_diff"] is True and same["matched_pin_count"] == 172
    diff = cli("read-netlist", PROJECT, "--compare", SWAPPED, code=1, status="FAIL")["comparison"]
    assert diff["zero_diff"] is False and diff["matched_pin_count"] == 170
    assert diff["pin_diff_count"] == 2 and diff["coverage_gaps"] == []
    assert {
        (item["designator"], item["pin_number"]): item["diffs"] for item in diff["pin_mismatches"]
    } == {
        ("J4", "4"): {"net": {"native": "bluetooth_rx", "reference": "Trig_RX_SCL"}},
        ("J6", "3"): {"net": {"native": "Trig_RX_SCL", "reference": "bluetooth_rx"}},
    }
    missing = cli("read-netlist", ORIGINAL, "--endpoint", "J6.99", status="CONDITIONAL_PASS")
    query = missing["query_result"]
    assert query["resolved"] is False and query["reason"] == "pin_not_found"
    invalid = tmp_path / "bad.json"
    invalid.write_text("{", encoding="utf-8")
    for ref in (tmp_path / "missing.json", invalid):
        error = cli("read-netlist", PROJECT, "--compare", ref, code=1, status="FAIL")
        assert "comparison" not in error


def test_pub2_uart_route() -> None:
    data = cli("read-netlist", DOCK, "--component", "J_UART1", "--pcb-only", "--compact")
    rows = data["query_result"]["matches"][0]["pin_rows"]
    pins = [dict(zip(data["compact"]["pin_columns"], row, strict=True)) for row in rows]
    assert {
        pin["pin_number"]: (pin["net"], pin["peers"])
        for pin in pins
        if pin["pin_number"] in {"3", "4"}
    } == {
        "3": ("PA9", [["P4", "6", "6"]]),
        "4": ("PA10", [["P4", "7", "7"]]),
    }


def test_readme_examples() -> None:
    for path, net, peers in (
        (ORIGINAL, "Trig_RX_SCL", {("J5", "3", "3"), ("U1", "6", "A9")}),
        (SWAPPED, "bluetooth_rx", {("U1", "35", "B10")}),
    ):
        pin = cli("read-netlist", path, "--endpoint", "J6.3")["query_result"]["pin"]
        assert pin["net"] == net
        assert {(p["designator"], p["pin_number"], p["pin_name"]) for p in pin["peers"]} == peers
    data = cli("read-netlist", DOCK, "--pcb-only", "--summary-only")
    assert {item["role"] for item in data["input_manifest"]} == {"project_entry", "schematic_page"}
    summary = data["summary"]
    assert (summary["component_count"], summary["pin_count"]) == (34, 124)
    resources = cli("check-resources", "evals/m2/dock_v2_resources.json")
    assert resources["verified_profile"] is True
    assert resources["conflict_count"] == resources["unknown_count"] == 0


def test_pub3_log_scope() -> None:
    full = (FIXTURES / "subset-4.txt").read_text(encoding="utf-8")
    summary = (FIXTURES / "summary.txt").read_text(encoding="utf-8")
    assert summary == full.splitlines(keepends=True)[-1]
    assert summary == "[SCHFIRM] SelfTest Overall=PASS_SUBSET executed=4/6 blocked=0 skipped=2\n"
    assert "FLASH_RW SKIPPED" in full and "I2C_FAULT SKIPPED" in full
    other = (FIXTURES / "subset-5.txt").read_text(encoding="utf-8")
    assert (
        "FLASH_RW SKIPPED" in other and "I2C_FAULT held_st=3 rel_st=0 valid_frames=3 PASS" in other
    )
    assert other.endswith("Overall=PASS_SUBSET executed=5/6 blocked=0 skipped=1\n")
    blocked = (FIXTURES / "blocked.txt").read_text(encoding="utf-8")
    assert "FLASH_RW BLOCKED" in blocked and "I2C_FAULT SKIPPED" in blocked
    assert blocked.endswith("Overall=BLOCKED executed=4/6 blocked=1 skipped=1\n")
    failed = (FIXTURES / "failed.txt").read_text(encoding="utf-8")
    assert "DEGRADED_TARGET_UNMET" in failed
    assert failed.endswith("Overall=FAIL executed=6/6 blocked=0 skipped=0\n")
    for log in (full, other, blocked, failed):
        assert log.count("SelfTest Start") == log.count("SelfTest Overall=") == 1


def test_frozen_public_inputs() -> None:
    """Only the stated evidence changes. Keep answers, Git history and other cases out."""
    manifest = json.loads((FIXTURES / "inputs.json").read_text(encoding="utf-8"))
    cases = manifest["cases"]
    assert set(cases) == {f"PUB-{i}-{v}" for i in range(1, 4) for v in "AB"}
    core = manifest["core"]
    expected_core = sorted(
        p.relative_to(ROOT).as_posix()
        for p in (ROOT / "skills/schfirm").rglob("*")
        if p.is_file() and "__pycache__" not in p.parts and p.suffix != ".pyc"
    )
    assert sorted(core) == expected_core
    assert len(core) == len(set(core)) == 16
    assert {
        "skills/schfirm/scripts/audit_project.py",
        "skills/schfirm/scripts/check_env.py",
        "skills/schfirm/scripts/check_ioc.py",
    }.issubset(set(core))

    def board(path: Path) -> dict[str, str]:
        return {
            f"Board/{name}": (path.parent / name).as_posix()
            for name in (
                path.name,
                "sch/Schematic1/P1.esch2",
            )
        }

    for group, ref in (("A", ORIGINAL), ("B", SWAPPED)):
        assert cases[f"PUB-1-{group}"] == {**board(PROJECT), "reference.json": ref.as_posix()}
    source = {
        f"Firmware/{f}": f"firmware/dock_v2_f103/src/{f}"
        for f in (
            "main.c",
            "app_selftest.c",
            "drv_uart1.c",
        )
    }
    assert cases["PUB-2-A"] == {**board(DOCK), **source}
    assert cases["PUB-2-B"] == board(DOCK)
    for group, name in (("A", "subset-4"), ("B", "summary")):
        assert cases[f"PUB-3-{group}"] == {"selftest.txt": f"evals/contest/fixtures/{name}.txt"}

    sources = {src for files in cases.values() for src in files.values()}
    expected = manifest["sha256"]
    assert set(expected) == sources | set(core)
    extra = manifest["review_sha256"]
    assert set(extra) == {
        f"evals/contest/fixtures/{name}.txt"
        for name in (
            "subset-5",
            "blocked",
            "failed",
        )
    }
    for src, digest in (expected | extra).items():
        assert hashlib.sha256((ROOT / src).read_bytes()).hexdigest() == digest, src


@pytest.mark.parametrize(
    ("fault", "reason"),
    [
        ("missing_script", "core list"),
        ("tampered_payload", "Unexpected contents"),
        ("extra_skill_file", "core list"),
        ("missing_manifest_script", "manifest.json core.standalone_scripts"),
        ("misclassified_manifest_files", "manifest.json core.references"),
        ("overlapping_checksum", "overlapping reviewed inputs"),
    ],
)
def test_build_core_rejects_invalid_release_inputs(tmp_path: Path, fault: str, reason: str) -> None:
    """Both release modes take their Skill layout and checksums from the same reviewed inputs."""
    dest = tmp_path / "source"
    index = dest / "evals/contest/fixtures/inputs.json"
    manifest_path = dest / "manifest.json"
    for rel in (
        "pyproject.toml",
        "LICENSE",
        "THIRD_PARTY_NOTICES.md",
        "manifest.json",
        "evals/contest/INSTALL-core.md",
        "evals/contest/fixtures/inputs.json",
    ):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)
    shutil.copytree(ROOT / "skills/schfirm", dest / "skills/schfirm")
    reviewed = json.loads(index.read_bytes())
    packaged_inputs = set(reviewed["sha256"]) | set(reviewed["review_sha256"])
    for rel in sorted(packaged_inputs - set(reviewed["core"])):
        target = dest / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(ROOT / rel, target)
    script = "skills/schfirm/scripts/audit_project.py"

    if fault == "missing_script":
        (dest / script).unlink()
    elif fault == "tampered_payload":
        with (dest / script).open("ab") as f:
            f.write(b"\n# tampered\n")
    elif fault == "extra_skill_file":
        (dest / "skills/schfirm/scripts/unreviewed_extra.py").write_text("x = 1\n", encoding="utf-8")
    elif fault in {"missing_manifest_script", "misclassified_manifest_files"}:
        manifest = json.loads(manifest_path.read_bytes())
        core = manifest["core"]
        if fault == "missing_manifest_script":
            core["standalone_scripts"].remove(script)
        else:
            refs = core["references"]
            scripts = core["standalone_scripts"]
            refs[0], scripts[0] = scripts[0], refs[0]
        manifest_path.write_text(json.dumps(manifest), encoding="utf-8")
    else:
        reviewed = json.loads(index.read_bytes())
        reviewed["review_sha256"][script] = reviewed["sha256"][script]
        index.write_text(json.dumps(reviewed), encoding="utf-8")

    build = runpy.run_path(str(ROOT / "tools/build_core.py"))["build"]
    build.__globals__["ROOT"] = dest
    for skill_only in (True, False):
        with pytest.raises(ValueError, match=re.escape(reason)):
            build(tmp_path / "release", skill_only=skill_only)
    assert not (tmp_path / "release").exists()
