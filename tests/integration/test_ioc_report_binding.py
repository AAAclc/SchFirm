"""Reproduce stale reports on the same filenames with the public F411 input."""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
from pathlib import Path

import pytest

from schfirm.envelope import canonical_sha256
from schfirm.resource_check import evaluate_pre_generation_gate

ROOT = Path(__file__).resolve().parents[2]
CHECK = ROOT / "skills/schfirm/scripts/check_ioc.py"
F411 = ROOT / "evals/cubemx-validation/fixtures/f411ceu6-usart1-dma.ioc"


def run(*args):
    proc = subprocess.run(
        [sys.executable, "-B", *args], capture_output=True, timeout=25, check=False
    )
    assert not proc.stderr, proc.stderr
    return proc.returncode, json.loads(proc.stdout)


def reports(base, candidate):
    structure = run("-I", "-S", CHECK, base, "--diff", candidate)
    resources = run(
        "-m", "schfirm.cli", "check-resources", "--from-ioc", candidate, "--baseline-ioc", base
    )
    return *structure, *resources


@pytest.fixture
def inputs(tmp_path):
    base, candidate = tmp_path / "基线.ioc", tmp_path / "demo.ioc"
    base.write_bytes(F411.read_bytes())
    candidate.write_bytes(base.read_bytes())
    return base, candidate


def test_mixed_reports_same_filename_must_not_allow(inputs):
    base, target = inputs
    good = reports(base, target)
    target.write_bytes(
        target.read_bytes().replace(b"Instance=DMA2_Stream7", b"Instance=DMA2_Stream5")
    )
    bad = reports(base, target)
    assert bad[0] == 0 and bad[1]["diff"]["change_count"] == 1
    assert bad[2] == 1 and bad[3]["status"] == "FAIL"
    assert not evaluate_pre_generation_gate(*bad[:2], *good[2:])["allowed"]
    live = {"candidate_path": target, "baseline_path": base}
    assert evaluate_pre_generation_gate(*bad, **live)["decision"] == "FAIL"
    for pair in [(*bad[:2], *good[2:]), good]:
        result = evaluate_pre_generation_gate(*pair, **live)
        assert result["decision"] == "BLOCK" and not result["allowed"]
        assert any("candidate_ioc" in reason for reason in result["reasons"])
    target.write_bytes(base.read_bytes())
    ok = evaluate_pre_generation_gate(*reports(base, target), **live)
    assert ok["allowed"] and not ok["board_verified"]
    assert ok["non_blocking_unknowns"] == ["missing_boot0_config"]


def test_both_reports_bind_raw_bytes_and_baseline(inputs):
    base, target = inputs
    before = reports(base, target)
    base.write_bytes(b"\xef\xbb\xbf" + base.read_bytes().replace(b"\n", b"\r\n"))
    after = reports(base, target)
    expected = {
        "baseline_ioc": hashlib.sha256(base.read_bytes()).hexdigest(),
        "candidate_ioc": hashlib.sha256(target.read_bytes()).hexdigest(),
    }
    for rep in after[1::2]:
        assert rep["upstream_hashes"] == expected
        assert rep["artifact_sha256"] == canonical_sha256(rep)
    live = {"candidate_path": target, "baseline_path": base}
    assert evaluate_pre_generation_gate(*after, **live)["allowed"]
    for pair in (before, (*before[:2], *after[2:]), (*after[:2], *before[2:])):
        result = evaluate_pre_generation_gate(*pair, **live)
        assert not result["allowed"] and any("baseline_ioc" in r for r in result["reasons"])
    assert not evaluate_pre_generation_gate(*after)["allowed"]
    assert not evaluate_pre_generation_gate(*after, candidate_path=target)["allowed"]
    target.unlink()
    assert not evaluate_pre_generation_gate(*after, **live)["allowed"]


def test_unbound_or_tampered_reports_are_rejected(inputs):
    base, target = inputs
    live = {"candidate_path": target, "baseline_path": base}
    valid = reports(base, target)
    for i in (1, 3):
        for key, value in (
            ("upstream_hashes", None),
            ("upstream_hashes", {"candidate_ioc": "x" * 64, "baseline_ioc": True}),
            ("artifact_sha256", "0" * 64),
            ("tool" if i == 1 else "stage", "not_this_tool"),
        ):
            pair = list(valid)
            pair[i] = {**valid[i], key: value}
            if key != "artifact_sha256":
                pair[i]["artifact_sha256"] = canonical_sha256(pair[i])
            assert not evaluate_pre_generation_gate(*pair, **live)["allowed"]
        pair = list(valid)
        pair[i] = {**valid[i], "unexpected": True}
        assert not evaluate_pre_generation_gate(*pair, **live)["allowed"]


def test_explicit_single_file_mode_cannot_replace_a_baseline_check(inputs):
    base, target = inputs
    single = (
        *run("-I", "-S", CHECK, target),
        *run("-m", "schfirm.cli", "check-resources", "--from-ioc", target),
    )
    assert single[0] == single[2] == 0
    for report in single[1::2]:
        assert report["upstream_hashes"] == {
            "candidate_ioc": hashlib.sha256(target.read_bytes()).hexdigest()
        }
    assert not evaluate_pre_generation_gate(*single, candidate_path=target)["allowed"]
    assert not evaluate_pre_generation_gate(
        *single, candidate_path=target, baseline_path=base, require_baseline=False
    )["allowed"]
    assert evaluate_pre_generation_gate(*single, candidate_path=target, require_baseline=False)[
        "allowed"
    ]
    target.write_bytes(target.read_bytes() + b"# revised\n")
    assert not evaluate_pre_generation_gate(*single, candidate_path=target, require_baseline=False)[
        "allowed"
    ]


def test_gate_cli_denies_stale_incomplete_and_bad_inputs(inputs, tmp_path):
    base, target = inputs
    files = [tmp_path / n for n in ("结构.json", "资源.json")]

    def gate():
        code, result = run(
            "-m",
            "schfirm.cli",
            "gate-ioc",
            base,
            target,
            "--structure",
            files[0],
            "--resources",
            files[1],
        )
        assert str(tmp_path) not in json.dumps(result, ensure_ascii=False)
        assert result["stage"] == "gate_ioc" and result["artifact_sha256"] == canonical_sha256(
            result
        )
        assert (code == 0) == result["data"]["allowed"]
        return code, result["data"]["decision"]

    assert gate() == (2, "BLOCK")
    for f, rep in zip(files, reports(base, target)[1::2], strict=True):
        f.write_text(json.dumps(rep), encoding="utf-8-sig")
    assert gate() == (0, "ALLOW")
    valid = files[1].read_text(encoding="utf-8-sig")
    files[1].write_text('{"status": "FAIL", ' + valid[1:], encoding="utf-8")
    assert gate() == (2, "BLOCK")
    files[1].write_text(valid, encoding="utf-8")
    target.write_bytes(target.read_bytes() + b"# other bytes\n")
    assert gate() == (2, "BLOCK")
    files[0].write_text("{}", encoding="utf-8")
    files[1].write_text("{", encoding="utf-8")
    assert gate() == (2, "BLOCK")
    for a, b, expected in [
        (b"UFQFPN48", b"LQFP48", (2, "BLOCK")),
        (b"Instance=DMA2_Stream7", b"Instance=DMA2_Stream5", (1, "FAIL")),
    ]:
        target.write_bytes(base.read_bytes().replace(a, b))
        for f, rep in zip(files, reports(base, target)[1::2], strict=True):
            f.write_bytes(json.dumps(rep).encode())
        assert gate() == expected
