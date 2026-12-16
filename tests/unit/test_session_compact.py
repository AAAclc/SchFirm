"""Q5 的紧凑网表必须能还原为完整查询，既有默认输出保持兼容。"""

from __future__ import annotations

import io
import json
from contextlib import redirect_stdout
from pathlib import Path

import pytest

from schfirm.cli import main
from schfirm.envelope import canonical_sha256

ROOT = Path(__file__).resolve().parents[2]
BOARD = ROOT / "hardware" / "PID_Balance_Car_3MCU_V7"
V7 = BOARD / "验收" / "V7-sch.json"
NATIVE = BOARD / "PID_Balance_Car_3MCU_V7.eprj3"


def invoke(*args, path=V7):
    stream = io.StringIO()
    with redirect_stdout(stream):
        rc = main(["read-netlist", str(path), *args])
    text = stream.getvalue()
    doc = json.loads(text)
    assert doc["artifact_sha256"] == canonical_sha256(doc)
    return rc, doc, text


def payload(doc):
    return {k: v for k, v in doc.items() if k not in {"artifact_sha256", "timestamp_utc"}}


@pytest.mark.parametrize(
    "args",
    [
        (),
        ("--summary-only",),
        ("--net", "GND"),
        ("--compare", str(V7)),
        ("--endpoint", "J6.3", "--summary-only"),
        ("--component", "  "),
        ("--endpoint", ""),
    ],
)
def test_compact_cli_contract_invalid(args, tmp_path, capsys):
    dest = tmp_path / "result.json"
    with pytest.raises(SystemExit) as error:
        invoke("--compact", *args, "--out", str(dest), path=tmp_path / "missing")
    assert error.value.code == 2
    assert "--compact" in capsys.readouterr().err
    assert not dest.exists()


def test_compact_cli_contract():
    rc, doc, _ = invoke("--component", "J6", "--compact", "--pcb-only")
    assert rc == 0 and doc["status"] == "PASS"


def test_default_unchanged():
    rc, doc, text = invoke("--component", "J6")
    assert rc == 0 and "compact" not in doc["data"]
    assert text == json.dumps(doc, ensure_ascii=False, indent=2) + "\n"
    assert len(doc["data"]["query_result"]["matches"][0]["pins"]) == 5


@pytest.mark.parametrize("endpoint", ["J6.3", "J6.5", "U1.22", "NONE.1"])
def test_endpoint_whitespace_only(endpoint):
    rc, original, _ = invoke("--endpoint", endpoint)
    code, result, text = invoke("--compact", "--endpoint", endpoint)
    assert (code, payload(result)) == (rc, payload(original))
    assert text == json.dumps(result, ensure_ascii=False, separators=(",", ":")) + "\n"


def restore_component(data: dict) -> dict:
    """从自描述列独立还原，并拒绝列错位、少项、静默覆盖。"""
    data = json.loads(json.dumps(data))
    table = data.pop("compact")
    assert table["layout"] == "component.v1"
    (match,) = data["query_result"]["matches"]
    pins = []
    for row in match.pop("pin_rows"):
        pin = dict(zip(table["pin_columns"], row, strict=True))
        peers = []
        for values in pin["peers"]:
            peer = dict(zip(table["peer_columns"], values, strict=True))
            meta = table["components_by_ref"][peer["designator"]]
            peer.update(zip(table["component_columns"], meta, strict=True))
            if "peer_net_source" in table:
                peer["net_source"] = table["peer_net_source"]
            peers.append(peer)
        assert len(peers) == pin["peer_count"]
        pin["peers"] = peers
        pins.append(pin)
    match["pins"] = pins
    return data


@pytest.mark.parametrize("ref", ["J6", "J5", "U1", "R3"])
def test_component_roundtrip(ref):
    rc, original, _ = invoke("--component", ref)
    code, result, text = invoke("--component", ref, "--compact")
    assert code == rc and len(text.encode()) < 10_000
    result["data"] = restore_component(result["data"])
    assert payload(result) == payload(original)


def test_peer_metadata_with_page():
    _, original, _ = invoke("--component", "U1", path=NATIVE)
    _, result, _ = invoke("--component", "U1", "--compact", path=NATIVE)
    assert "page" in result["data"]["compact"]["component_columns"]
    assert restore_component(result["data"]) == original["data"]


def test_missing_peer_is_detected():
    _, original, _ = invoke("--component", "J6")
    _, result, _ = invoke("--compact", "--component", "J6")
    rows = result["data"]["query_result"]["matches"][0]["pin_rows"]
    row = next(r for r in rows if r[0] == "5")
    row[-1].pop()
    with pytest.raises(AssertionError):
        restore_component(result["data"])
    row[-2] -= 1
    assert restore_component(result["data"]) != original["data"]


def make_netlist(tmp_path, components):
    path = tmp_path / "临时 测试.json"
    path.write_text(json.dumps({"version": "2.0.0", "components": components}), encoding="utf-8")
    return path


def part(ref, net="S"):
    return {
        "props": {"Designator": ref},
        "pinInfoMap": {"1": {"number": "01", "name": '中文 "quoted"\n pin', "net": net}},
    }


@pytest.mark.parametrize(
    "case", ["missing", "duplicate", "duplicate_pin", "no_map", "empty", "no_net", "peer_duplicate"]
)
def test_fallback_preserves_diagnostics(tmp_path, case):
    a = part("A")
    parts = {"a": a, "b": part("B")}
    if case == "duplicate":
        parts["c"] = part("A")
    if case == "peer_duplicate":
        parts["c"] = part("B")
    if case == "duplicate_pin":
        a["pinInfoMap"]["2"] = a["pinInfoMap"]["1"]
    if case == "no_map":
        del a["pinInfoMap"]
    if case == "empty":
        a["pinInfoMap"] = {}
    if case == "no_net":
        del a["pinInfoMap"]["1"]["net"]
    path = make_netlist(tmp_path, parts)
    ref = "Z" if case == "missing" else "A"
    for flag, target in [("--component", ref), ("--endpoint", ref + ".01")]:
        rc, original, _ = invoke(flag, target, path=path)
        code, doc, _ = invoke("--compact", flag, target, path=path)
        if flag == "--component":
            warning = doc["warnings"].pop()
            assert warning.startswith("compact_fallback: ") and not warning.endswith("ok")
        assert (rc, payload(original)) == (code, payload(doc))


@pytest.mark.parametrize(
    "case",
    [
        "casefold",
        "new_field",
        "missing_peer_field",
        "pin_field",
        "page",
        "id",
        "count",
        "coverage",
        "null_ref",
        "missing_peers",
    ],
)
def test_projection_rejects_loss(case):
    from schfirm.compact import compact_component

    _, doc, _ = invoke("--component", "J6", path=NATIVE)
    data = doc["data"]
    pin = data["query_result"]["matches"][0]["pins"][0]
    peer = pin["peers"][0]
    if case == "casefold":
        peer["designator"] = peer["designator"].lower()
    if case == "new_field":
        peer["unrecognized"] = 1
    if case == "missing_peer_field":
        del peer["pin_name"]
    if case == "pin_field":
        pin["other"] = True
    if case == "page":
        peer["page"] = "other sheet"
    if case == "id":
        peer["unique_id"] = "other peer"
    if case == "count":
        pin["peer_count"] = 0
    if case == "coverage":
        data["coverage_gaps"] = [{"sheet": "missing"}]
    if case == "null_ref":
        peer["designator"] = None
    if case == "missing_peers":
        pin["peers"] = None
    before = json.dumps(data)
    result, reason = compact_component(data)
    assert reason and json.dumps(result) == before == json.dumps(data)


def test_unconnected_vs_unknown(tmp_path):
    b = part("B")
    del b["pinInfoMap"]["1"]["net"]
    path = make_netlist(tmp_path, {"a": part("A", ""), "b": b})
    for ref, status, connection in [
        ("A", "PASS", "unconnected"),
        ("B", "BLOCKED", "missing_field"),
    ]:
        rc, doc, _ = invoke("--compact", "--endpoint", ref + ".01", path=path)
        assert rc == 0 and doc["status"] == status
        pin = doc["data"]["query_result"]["pin"]
        assert pin["connection_status"] == connection
        assert pin["pin_number"] == "01" and pin["pin_name"] == '中文 "quoted"\n pin'


@pytest.mark.parametrize("flag,target", [("--component", "U1"), ("--endpoint", "J6.5")])
def test_envelope_and_out(tmp_path, flag, target):
    path = tmp_path / "产物 1.json"
    _, doc, _ = invoke(flag, target, "--compact", "--out", str(path))
    assert json.loads(path.read_text(encoding="utf-8")) == doc
    q = doc["data"]["query_result"]
    if flag == "--component":
        q["matches"][0]["pin_rows"][0][-1].clear()
    else:
        q["pin"]["peers"].clear()
    assert doc["artifact_sha256"] != canonical_sha256(doc)


@pytest.mark.parametrize(
    "source",
    [
        V7,
        NATIVE,
        *sorted((ROOT / "evals/m1/fixtures").glob("*v7_netlist.json")),
        ROOT / "hardware/carrier_lqfp48_v2/SchFirm_Carrier_Dock_V2/SchFirm_Carrier_Dock_V2.eprj3",
    ],
)
def test_source_parity_and_readonly(source, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    flags = ["--pcb-only"] if "carrier" in str(source) else []
    _, whole, _ = invoke(*flags, path=source)
    ref = max(whole["data"]["components"], key=lambda m: m["pin_count"])["designator"]
    rc, orig, _ = invoke(*flags, "--component", ref, path=source)
    code, result, _ = invoke(*flags, "--component", ref, "--compact", path=source)
    result["data"] = restore_component(result["data"])
    assert (code, payload(result)) == (rc, payload(orig))
    assert not list(tmp_path.iterdir())


def test_large_network_complete(tmp_path):
    parts = {str(i): part(f"X{i}") for i in range(500)}
    path = make_netlist(tmp_path, parts)
    _, orig, _ = invoke("--component", "X0", path=path)
    _, doc, text = invoke("--compact", "--component", "X0", path=path)
    assert len(text) > 10000
    assert restore_component(doc["data"]) == orig["data"]
    assert len(orig["data"]["query_result"]["matches"][0]["pins"][0]["peers"]) == 499


def test_mixed_sources_and_repeated_peers():
    from schfirm.compact import compact_component

    _, orig, _ = invoke("--component", "J6")
    data = orig["data"]
    pin = data["query_result"]["matches"][0]["pins"][0]
    pin["peers"].append({**pin["peers"][0], "net_source": "wire"})
    pin["peer_count"] += 1
    before = json.dumps(data)
    result, reason = compact_component(data)
    assert reason is None and "peer_net_source" not in result["compact"]
    assert restore_component(result) == data and json.dumps(data) == before


def test_legacy_compare_abbreviation():
    # argparse accepted this unambiguous prefix before --compact was added.
    rc, expected, _ = invoke("--compare", str(V7))
    code, actual, _ = invoke("--compa", str(V7))
    assert (code, payload(actual)) == (rc, payload(expected))


@pytest.mark.parametrize("ref", ["PSObject", "psbase", "PSAdapted", "PSExtended", "PSTypeNames"])
def test_powershell_reserved_peer_fallback(tmp_path, ref):
    path = make_netlist(tmp_path, {"a": part("A"), "p": part(ref)})
    rc, expected, _ = invoke("--component", "A", path=path)
    code, actual, _ = invoke("--compact", "--component", "A", path=path)
    assert actual["warnings"].pop() == "compact_fallback: reserved_peer_name"
    assert (code, payload(actual)) == (rc, payload(expected))
