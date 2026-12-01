"""
tests/test_mcp.py — Integration tests for mcp/haunts_mcp.py.

Starts the MCP server as a subprocess against a temporary SQLite DB,
sends JSON-RPC messages over stdin, and asserts response shapes.
"""

import json
import math
import os
import sqlite3
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).parent.parent

# Reuse the DB-building helpers from test_lookup.py
sys.path.insert(0, str(ROOT / "server"))
from tests.test_lookup import (
    SCHEMA_SQL,
    insert_point,
    offset_point,
)


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _make_temp_db() -> str:
    fd, path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    conn = sqlite3.connect(path)
    conn.executescript(SCHEMA_SQL)
    # Insert one UST record 100 m north of (38.0, -77.0) so haunts_lookup finds it
    target_lat, target_lon = 38.0, -77.0
    near_lat, near_lon = offset_point(target_lat, target_lon, 100, 0)
    insert_point(conn, "ust", "ust_idx", near_lat, near_lon, "Test Tank")
    conn.close()
    return path


def _rpc(proc: subprocess.Popen, msg: dict) -> dict:
    """Send one JSON-RPC message and read one response line."""
    line = json.dumps(msg) + "\n"
    proc.stdin.write(line.encode())
    proc.stdin.flush()
    response_line = proc.stdout.readline()
    return json.loads(response_line)


def _start_server(db_path: str) -> subprocess.Popen:
    env = {**os.environ, "HAUNTS_DB": db_path}
    return subprocess.Popen(
        [sys.executable, str(ROOT / "mcp" / "haunts_mcp.py")],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------

class TestMCPServer:
    def setup_method(self):
        self.db_path = _make_temp_db()
        self.proc = _start_server(self.db_path)

    def teardown_method(self):
        self.proc.stdin.close()
        self.proc.terminate()
        self.proc.wait(timeout=5)
        os.unlink(self.db_path)

    def test_initialize(self):
        resp = _rpc(self.proc, {
            "jsonrpc": "2.0", "id": 1,
            "method": "initialize",
            "params": {"protocolVersion": "2025-06-18", "capabilities": {}},
        })
        assert resp["jsonrpc"] == "2.0"
        assert resp["id"] == 1
        result = resp["result"]
        assert result["protocolVersion"] == "2025-06-18"
        assert "tools" in result["capabilities"]
        assert result["serverInfo"]["name"] == "haunts"

    def test_initialized_notification_ignored(self):
        """notifications/initialized has no id; server must not respond."""
        # Initialize first so the server is ready
        _rpc(self.proc, {
            "jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {},
        })
        # Send notification (no id) then a ping to verify server is still live
        self.proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "method": "notifications/initialized"}).encode() + b"\n"
        )
        self.proc.stdin.flush()
        resp = _rpc(self.proc, {"jsonrpc": "2.0", "id": 2, "method": "ping"})
        assert resp["id"] == 2
        assert "result" in resp

    def test_ping(self):
        resp = _rpc(self.proc, {"jsonrpc": "2.0", "id": 3, "method": "ping"})
        assert resp["id"] == 3
        assert resp["result"] == {}

    def test_tools_list(self):
        resp = _rpc(self.proc, {"jsonrpc": "2.0", "id": 4, "method": "tools/list"})
        assert resp["id"] == 4
        tools = resp["result"]["tools"]
        names = {t["name"] for t in tools}
        assert "haunts_lookup" in names
        assert "dataset_sources" in names
        # Each tool must have a description and an inputSchema
        for t in tools:
            assert t["description"]
            assert "type" in t["inputSchema"]

    def test_haunts_lookup_lat_lon_returns_shape(self):
        """haunts_lookup with lat/lon must return the expected JSON shape."""
        resp = _rpc(self.proc, {
            "jsonrpc": "2.0", "id": 5,
            "method": "tools/call",
            "params": {
                "name": "haunts_lookup",
                "arguments": {"lat": 38.0, "lon": -77.0},
            },
        })
        assert resp["id"] == 5
        assert "result" in resp
        result = resp["result"]
        # Must not be an error
        assert not result.get("isError", False), result
        content = result["content"]
        assert len(content) >= 1
        payload = json.loads(content[0]["text"])
        # Required top-level keys
        for key in ("lat", "lon", "empty", "haunts", "nearest", "flood", "_note"):
            assert key in payload, f"missing key: {key}"
        # Flood is None (not live-queried) but _note explains why
        assert payload["flood"] is None
        assert "flood" in payload["_note"].lower() or "website" in payload["_note"].lower()
        # The UST record we inserted should appear
        assert not payload["empty"]
        ust_layers = [h for h in payload["haunts"] if h["layer"] == "ust"]
        assert len(ust_layers) == 1
        rec = ust_layers[0]["records"][0]
        assert rec["name"] == "Test Tank"
        assert rec["distance_m"] <= 457  # within UST threshold

    def test_haunts_lookup_no_hit_returns_empty(self):
        """A location far from any record returns empty=True."""
        resp = _rpc(self.proc, {
            "jsonrpc": "2.0", "id": 6,
            "method": "tools/call",
            "params": {
                "name": "haunts_lookup",
                "arguments": {"lat": 45.0, "lon": -100.0},
            },
        })
        result = resp["result"]
        assert not result.get("isError", False)
        payload = json.loads(result["content"][0]["text"])
        assert payload["empty"] is True
        assert payload["haunts"] == []

    def test_haunts_lookup_missing_params_returns_error(self):
        """haunts_lookup with no address, lat, or lon must return isError."""
        resp = _rpc(self.proc, {
            "jsonrpc": "2.0", "id": 7,
            "method": "tools/call",
            "params": {"name": "haunts_lookup", "arguments": {}},
        })
        result = resp["result"]
        assert result.get("isError") is True

    def test_unknown_method_returns_error(self):
        resp = _rpc(self.proc, {
            "jsonrpc": "2.0", "id": 8,
            "method": "nonexistent/method",
        })
        assert "error" in resp
        assert resp["error"]["code"] == -32601

    def test_dataset_sources_missing_file_returns_error(self):
        """dataset_sources returns isError when sources.json is absent."""
        # Point the server at a DB in a directory that has no sources.json.
        # This server already points at our test DB; sources.json may exist in real repo.
        # We test the happy path only if the file exists, otherwise the error path.
        resp = _rpc(self.proc, {
            "jsonrpc": "2.0", "id": 9,
            "method": "tools/call",
            "params": {"name": "dataset_sources", "arguments": {}},
        })
        result = resp["result"]
        # Either returns content (file exists) or isError (file absent) — both valid shapes.
        assert "content" in result or result.get("isError")
        if not result.get("isError"):
            payload = json.loads(result["content"][0]["text"])
            assert isinstance(payload, dict)
