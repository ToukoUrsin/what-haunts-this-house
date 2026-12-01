#!/usr/bin/env python3
"""
mcp/haunts_mcp.py — stdio MCP server for What Haunts This House.

Protocol: JSON-RPC 2.0 over newline-delimited stdin/stdout.
MCP protocol version: 2025-06-18.

Tools:
  haunts_lookup   — look up public hazard records near a US address or lat/lon.
  dataset_sources — return data/sources.json.

Run with: python3 mcp/haunts_mcp.py
The server reads from the haunts.db database in data/.
Override the DB path with the HAUNTS_DB environment variable.
"""

import json
import os
import sqlite3
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# Path setup — allow import of server modules from any working directory
# ---------------------------------------------------------------------------

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT / "server"))

DEFAULT_DB = ROOT / "data" / "haunts.db"
SOURCES_JSON = ROOT / "data" / "sources.json"

# ---------------------------------------------------------------------------
# Lazy DB connection (opened once, read-only)
# ---------------------------------------------------------------------------

_conn: sqlite3.Connection | None = None


def _get_conn() -> sqlite3.Connection:
    global _conn
    if _conn is None:
        db_path = os.environ.get("HAUNTS_DB", str(DEFAULT_DB))
        uri = f"file:{db_path}?mode=ro"
        _conn = sqlite3.connect(uri, uri=True, check_same_thread=False)
    return _conn


# ---------------------------------------------------------------------------
# Tool implementations
# ---------------------------------------------------------------------------

def _record_to_dict(rec) -> dict:
    return {
        "name": rec.name,
        "distance_m": round(rec.distance_m),
        "reported": rec.reported,
        "status": rec.status,
        "substance": rec.substance,
        "source_url": rec.source_url,
        "dataset_date": rec.dataset_date,
    }


def tool_haunts_lookup(params: dict) -> dict:
    """
    Accepts {"address": str} or {"lat": float, "lon": float}.
    Returns the same JSON shape as GET /api/haunts minus the flood field.
    """
    from lookup import find_haunts

    lat = params.get("lat")
    lon = params.get("lon")
    address = params.get("address", "")
    matched_address = address

    if lat is None or lon is None:
        if not address:
            return {"isError": True, "content": [{"type": "text", "text":
                "Provide either an address or lat and lon."}]}
        try:
            from geocode import geocode, AddressNotFound, GeocoderUnavailable
            result = geocode(address)
            lat, lon, matched_address = result.lat, result.lon, result.matched_address
        except Exception as exc:
            name = type(exc).__name__
            msg = (
                "No US address match found — check the address and try again."
                if name == "AddressNotFound"
                else f"The Census geocoder did not respond: {exc}"
            )
            return {"isError": True, "content": [{"type": "text", "text": msg}]}
    else:
        try:
            lat, lon = float(lat), float(lon)
        except (TypeError, ValueError):
            return {"isError": True, "content": [{"type": "text", "text":
                "lat and lon must be numbers."}]}

    try:
        conn = _get_conn()
        haunt_result = find_haunts(lat, lon, conn, address_used=matched_address)
    except Exception as exc:
        return {"isError": True, "content": [{"type": "text", "text":
            f"Database query failed: {exc}"}]}

    haunts_out = []
    for layer in haunt_result.haunts:
        haunts_out.append({
            "layer": layer.layer,
            "is_hazard": layer.is_hazard,
            "records": [_record_to_dict(r) for r in layer.records],
        })

    payload = {
        "lat": lat,
        "lon": lon,
        "address_used": matched_address,
        "empty": haunt_result.empty,
        "haunts": haunts_out,
        "nearest": haunt_result.nearest,
        "flood": None,
        "_note": (
            "Flood zone status (FEMA SFHA) is only checked live on the website "
            "because it requires a real-time FEMA NFHL query. "
            "The six hazard kinds in this database are: leaking UST, Superfund NPL, "
            "FUDS (old military land), orphaned oil/gas well, high-radon geology, and flood zone."
        ),
    }

    text = json.dumps(payload, indent=2)
    return {"content": [{"type": "text", "text": text}]}


def tool_dataset_sources(_params: dict) -> dict:
    try:
        text = SOURCES_JSON.read_text(encoding="utf-8")
    except FileNotFoundError:
        return {"isError": True, "content": [{"type": "text", "text":
            "data/sources.json not found — run scripts/ingest/*.py first."}]}
    return {"content": [{"type": "text", "text": text}]}


# ---------------------------------------------------------------------------
# Tool registry
# ---------------------------------------------------------------------------

TOOLS = {
    "haunts_lookup": {
        "name": "haunts_lookup",
        "description": (
            "Look up public environmental hazard records near a US address or coordinate. "
            "Returns records from six public datasets within the stated distance of the location: "
            "leaking underground storage tank releases (EPA, within 1,500 ft), "
            "Superfund NPL sites (EPA, within 1 mile or inside boundary), "
            "Formerly Used Defense Sites (USACE FUDS, within 1 mile or inside munitions response area), "
            "orphaned oil and gas wells (USGS, within 1 km), "
            "high-radon geology (USGS, address inside high-potential polygon), and "
            "flood zones (FEMA NFHL, live query — only available on the website). "
            "Each record means a release, site, or feature was reported nearby — not that the "
            "address, building, or soil is affected."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "address": {
                    "type": "string",
                    "description": "US street address (geocoded via US Census Geocoder).",
                },
                "lat": {
                    "type": "number",
                    "description": "WGS-84 latitude. Provide with lon to skip geocoding.",
                },
                "lon": {
                    "type": "number",
                    "description": "WGS-84 longitude. Provide with lat to skip geocoding.",
                },
            },
        },
        "fn": tool_haunts_lookup,
    },
    "dataset_sources": {
        "name": "dataset_sources",
        "description": (
            "Return data/sources.json: publisher, licence, row count, fetch date, "
            "and source URL for every dataset loaded into the hazard database."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {},
        },
        "fn": tool_dataset_sources,
    },
}


# ---------------------------------------------------------------------------
# JSON-RPC 2.0 dispatch
# ---------------------------------------------------------------------------

def _send(obj: dict) -> None:
    sys.stdout.write(json.dumps(obj) + "\n")
    sys.stdout.flush()


def _error(req_id, code: int, message: str) -> None:
    _send({"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}})


def _handle(msg: dict) -> None:
    method = msg.get("method", "")
    req_id = msg.get("id")
    params = msg.get("params") or {}

    # Notifications — no response expected
    if req_id is None:
        return

    if method == "initialize":
        _send({
            "jsonrpc": "2.0",
            "id": req_id,
            "result": {
                "protocolVersion": "2025-06-18",
                "capabilities": {"tools": {}},
                "serverInfo": {"name": "haunts", "version": "1.0.0"},
            },
        })

    elif method == "ping":
        _send({"jsonrpc": "2.0", "id": req_id, "result": {}})

    elif method == "tools/list":
        tools_out = [
            {
                "name": t["name"],
                "description": t["description"],
                "inputSchema": t["inputSchema"],
            }
            for t in TOOLS.values()
        ]
        _send({"jsonrpc": "2.0", "id": req_id, "result": {"tools": tools_out}})

    elif method == "tools/call":
        tool_name = params.get("name", "")
        tool_params = params.get("arguments") or {}
        if tool_name not in TOOLS:
            _error(req_id, -32601, f"Unknown tool: {tool_name!r}")
            return
        try:
            result = TOOLS[tool_name]["fn"](tool_params)
        except Exception as exc:
            result = {"isError": True, "content": [{"type": "text", "text": str(exc)}]}
        _send({"jsonrpc": "2.0", "id": req_id, "result": result})

    else:
        _error(req_id, -32601, f"Method not found: {method!r}")


# ---------------------------------------------------------------------------
# Main loop
# ---------------------------------------------------------------------------

def main() -> None:
    for raw_line in sys.stdin:
        raw_line = raw_line.strip()
        if not raw_line:
            continue
        try:
            msg = json.loads(raw_line)
        except json.JSONDecodeError as exc:
            _send({"jsonrpc": "2.0", "id": None,
                   "error": {"code": -32700, "message": f"Parse error: {exc}"}})
            continue
        try:
            _handle(msg)
        except Exception as exc:
            _error(msg.get("id"), -32603, f"Internal error: {exc}")


if __name__ == "__main__":
    main()
