"""Lossless display projection for a single, resolved component query."""

from __future__ import annotations

from typing import Any

_PIN = ("pin_number", "pin_name", "net", "connection_status", "pin_name_status", "net_source")
_PEER = ("designator", "pin_number", "pin_name")
_META = ("unique_id", "component_name", "add_into_bom")
_PS_RESERVED = {"psobject", "psbase", "psadapted", "psextended", "pstypenames"}


def compact_component(data: dict[str, Any]) -> tuple[dict[str, Any], str | None]:
    """Keep the original result and return a reason when a table would be ambiguous."""
    query = data["query_result"]
    matches = query["matches"]
    if not query["found"] or not query["resolved"] or query["ambiguous"] or len(matches) != 1:
        return data, "unresolved_component"
    if data["coverage_gaps"] or "compact" in data:
        return data, "unsupported_data"

    component = matches[0]
    pins = component.get("pins")
    if not isinstance(pins, list) or not pins or "pin_rows" in component:
        return data, "unsupported_pin_map"

    # Native netlists identify the sheet of each peer. Never merge across pages.
    meta = _META + (("page",) if data["format"].startswith("easyeda_pro_native_") else ())
    pin_columns = (*_PIN, "peer_count", "peers")
    pin_fields = set(pin_columns)
    peer_fields = {*_PEER, *meta, "net_source"}
    components: dict[str, list[Any]] = {}
    # PowerShell's JSON reader may collapse object keys differing only by case.
    spellings = {component["designator"].casefold(): component["designator"]}
    seen_pins = set()
    sources = set()
    for pin in pins:
        if not isinstance(pin, dict) or set(pin) != pin_fields:
            return data, "unsupported_pin"
        if not isinstance(pin["peers"], list) or pin["peer_count"] != len(pin["peers"]):
            return data, "unsupported_pin"
        if pin["pin_number"] in seen_pins:
            return data, "duplicate_pin_number"
        seen_pins.add(pin["pin_number"])
        for peer in pin["peers"]:
            if not isinstance(peer, dict) or set(peer) != peer_fields:
                return data, "unsupported_peer"
            if "page" in meta and not peer["page"]:
                return data, "unsupported_peer"
            ref = peer["designator"]
            if not ref or not peer["unique_id"] or spellings.setdefault(ref.casefold(), ref) != ref:
                return data, "ambiguous_peer"
            if ref.casefold() in _PS_RESERVED:
                return data, "reserved_peer_name"
            if ref == component["designator"] and peer["unique_id"] != component["unique_id"]:
                return data, "ambiguous_peer"
            info = [peer[key] for key in meta]
            if components.setdefault(ref, info) != info:
                return data, "ambiguous_peer"
            sources.add(peer["net_source"])

    table = {
        "layout": "component.v1",
        "pin_columns": list(pin_columns),
        "component_columns": list(meta),
        "components_by_ref": components,
    }
    peer_columns: tuple[str, ...] = (*_PEER, "net_source")
    if len(sources) == 1 and all(sources):
        table["peer_net_source"] = next(iter(sources))
        peer_columns = _PEER
    table["peer_columns"] = list(peer_columns)

    rows = []
    for pin in pins:
        peers = [[peer[key] for key in peer_columns] for peer in pin["peers"]]
        rows.append([pin[key] for key in _PIN] + [pin["peer_count"], peers])

    match = {key: value for key, value in component.items() if key != "pins"}
    match["pin_rows"] = rows
    return {**data, "compact": table, "query_result": {**query, "matches": [match]}}, None
