"""
server.py — stdlib ThreadingHTTPServer for What Haunts This House.

Routes:
  GET /                   → static/index.html
  GET /methods            → static/methods.html
  GET /built              → static/built.html (scripts/build_built_page.py)
  GET /static/*           → static/ files
  GET /api/haunts         → JSON hazard result
  GET /api/numbers        → data/numbers.json
  GET /api/sources        → data/sources.json
  GET /healthz            → 200 OK

Usage:
  python3 server/server.py [--db PATH] [--port PORT]
  PORT environment variable overrides --port default (8080).
"""

import json
import mimetypes
import os
import sqlite3
import sys
import threading
import traceback
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

# Ensure server/ is importable when run as a script
_SCRIPT_DIR = Path(__file__).parent
if str(_SCRIPT_DIR) not in sys.path:
    sys.path.insert(0, str(_SCRIPT_DIR))

from geocode import AddressNotFound, GeocoderUnavailable, geocode
from fema import query_flood
import flood_cache

FLOOD_LATER_TIMEOUT_S = 12   # how long one /api/flood call waits
FLOOD_QUERY_TIMEOUT_S = 40   # how long the one background query may take (cold Esri answers took 35 s)
from lookup import find_haunts, Record, HauntLayer

ROOT = _SCRIPT_DIR.parent
mimetypes.add_type("font/woff2", ".woff2")
mimetypes.add_type("image/svg+xml", ".svg")
STATIC_DIR = ROOT / "static"
DATA_DIR = ROOT / "data"

# ---------------------------------------------------------------------------
# DB connection — one per thread via threading.local
# ---------------------------------------------------------------------------

_local = threading.local()
_DB_PATH: Path = DATA_DIR / "haunts.db"


def get_conn() -> sqlite3.Connection:
    if not hasattr(_local, "conn") or _local.conn is None:
        _local.conn = sqlite3.connect(f"file:{_DB_PATH}?mode=ro", uri=True)
        _local.conn.row_factory = sqlite3.Row
    return _local.conn


# ---------------------------------------------------------------------------
# Validation helpers
# ---------------------------------------------------------------------------

def parse_lat_lon(params: dict) -> tuple[float, float] | None:
    """Return (lat, lon) from params dict or None on failure."""
    try:
        lat = float(params["lat"])
        lon = float(params["lon"])
    except (KeyError, ValueError, TypeError):
        return None
    return lat, lon


def coords_in_range(lat: float, lon: float) -> bool:
    """Approximate US bounding box check."""
    return 17.0 <= lat <= 72.0 and -180.0 <= lon <= -60.0


import re as _re

_ZIP_RE = _re.compile(r'\b\d{5}\b')
_STATE_CODES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY".split())
_STATE_NAMES = ("alabama alaska arizona arkansas california colorado connecticut delaware florida georgia hawaii idaho illinois indiana iowa "
                "kansas kentucky louisiana maine maryland massachusetts michigan minnesota mississippi missouri montana nebraska nevada "
                "ohio oklahoma oregon pennsylvania tennessee texas utah vermont virginia washington wisconsin wyoming puerto").split()


def state_given(address: str) -> bool:
    """True when the address names a state or a ZIP code after the street. Without one,
    "12 Elm St, Springfield" is whichever Springfield the geocoder picks first."""
    if _ZIP_RE.search(address):
        return True
    rest = address.split(",", 1)[1] if "," in address else address
    words = _re.findall(r"[A-Za-z]+", rest)
    return any(w.upper() in _STATE_CODES for w in words) or any(w.lower() in _STATE_NAMES for w in words) \
        or bool(_re.search(r"\b(new (hampshire|jersey|mexico|york)|(north|south) (carolina|dakota)|west virginia|rhode island|district of columbia)\b", rest.lower()))
_HOUSE_NUMBER_RE = _re.compile(r'^\s*\d')


_STREET_TYPES = {"st", "street", "ave", "avenue", "av", "rd", "road", "dr", "drive", "ln", "lane", "blvd", "boulevard", "ct", "court",
                 "pl", "place", "ter", "terrace", "way", "cir", "circle", "pkwy", "parkway", "hwy", "highway", "sq", "trl", "trail", "pike"}
_NON_US = _re.compile(r"(?:^|[\s,])(uk|u\.k\.|united kingdom|great britain|england|scotland|wales|ireland|canada|mexico|australia|new zealand|"
                      r"germany|deutschland|france|spain|italy|netherlands|belgium|sweden|norway|denmark|finland|suomi|poland|japan|"
                      r"china|india|brazil|south africa)\s*\.?$", _re.I)


def outside_us(address: str) -> bool:
    """True when the address ends with a country other than the US ("221B Baker St, London, UK")."""
    return bool(_NON_US.search(address.strip()))


def validate_address(address: str) -> bool:
    """
    Return True when address passes pre-geocoder checks.
    Fails when:
      - longer than 200 characters
      - no leading house number (no digit before first space or comma)
      - no letter characters at all (e.g. a bare ZIP like "90210")
      - no city component (comma-separated part after the street) AND no 5-digit ZIP
    """
    if len(address) > 200:
        return False
    if not _HOUSE_NUMBER_RE.match(address):
        return False
    # Require at least one letter — rejects bare ZIPs, bare numbers, digit-only strings (US-24, AC 64)
    if not _re.search(r'[A-Za-z]', address):
        return False
    # City check: needs a comma (separating street from city), a 5-digit ZIP, or a word after
    # the street type ("2900 Main St Dallas")
    words = _re.findall(r"[A-Za-z]+", address.lower())
    has_city = ',' in address or any(w in _STREET_TYPES for w in words[1:-1])
    has_zip = bool(_ZIP_RE.search(address))
    if not has_city and not has_zip:
        return False
    return True


# ---------------------------------------------------------------------------
# JSON serialisation helpers
# ---------------------------------------------------------------------------

def record_to_dict(rec: Record) -> dict:
    return {
        "name": rec.name,
        "distance_m": round(rec.distance_m),
        "reported": rec.reported,
        "status": rec.status,
        "open": rec.open,
        "place_doubt": rec.place_doubt,
        "shared_point": rec.shared_point,
        "substance": rec.substance,
        "source_url": rec.source_url,
        "dataset_date": rec.dataset_date,
    }


def haunt_layer_to_dict(layer: HauntLayer) -> dict:
    return {
        "layer": layer.layer,
        "is_hazard": layer.is_hazard,
        "records": [record_to_dict(r) for r in layer.records],
    }


# ---------------------------------------------------------------------------
# Request handler
# ---------------------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):

    # ---- routing -----------------------------------------------------------

    def do_GET(self):
        try:
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            query = urllib.parse.parse_qs(parsed.query, keep_blank_values=False)
            # Flatten single-value params
            params = {k: v[0] for k, v in query.items()}

            if path == "/" or path == "":
                self._serve_file(STATIC_DIR / "index.html")
            elif path == "/methods":
                self._serve_file(STATIC_DIR / "methods.html")
            elif path == "/built":
                self._serve_file(STATIC_DIR / "built.html")
            elif path.startswith("/static/"):
                rel = path[len("/static/"):]
                self._serve_file(STATIC_DIR / rel)
            elif path == "/api/haunts":
                self._handle_haunts(params)
            elif path == "/api/flood":
                self._handle_flood(params)
            elif path == "/api/numbers":
                self._handle_numbers()
            elif path == "/api/sources":
                self._serve_file(DATA_DIR / "sources.json", root=DATA_DIR)
            elif path == "/healthz":
                self._json(200, {"ok": True})
            else:
                self._json(404, {"error": "not_found"})
        except Exception:
            traceback.print_exc()
            self._json(500, {"error": "internal_error"})

    # ---- /api/haunts -------------------------------------------------------

    def _handle_haunts(self, params: dict):
        address_param = params.get("address", "").strip()
        lat_param = params.get("lat", "").strip()
        lon_param = params.get("lon", "").strip()

        # Street addresses need only letters, digits, spaces and , . # & ' / -; drop the rest
        # (Census's firewall answers HTML instead of JSON when it sees markup).
        address_param = " ".join(_re.sub(r"[^\w\s,.#&'/-]", " ", address_param).split())

        if not address_param and not (lat_param and lon_param):
            self._json(400, {"error": "address or lat+lon required"})
            return

        # Resolve coordinates
        if lat_param and lon_param:
            coords = parse_lat_lon({"lat": lat_param, "lon": lon_param})
            if coords is None:
                self._json(400, {"error": "invalid lat/lon"})
                return
            lat, lon = coords
            address_used = f"{lat},{lon}"
            geocoder = None
            state_guessed = False
            if not coords_in_range(lat, lon):
                self._json(400, {"error": "coordinates outside supported range"})
                return
        else:
            # Validate address before geocoding
            if outside_us(address_param):
                self._json(400, {"error": "outside_us"})
                return
            if not validate_address(address_param):
                self._json(400, {"error": "address_incomplete"})
                return
            # Geocode the address
            try:
                result = geocode(address_param)
                lat, lon, address_used = result.lat, result.lon, result.matched_address
                geocoder = getattr(result, "source", "census")
                state_guessed = not state_given(address_param)
            except AddressNotFound:
                self._json(404, {"error": "address_not_found"})
                return
            except GeocoderUnavailable:
                self._json(502, {"error": "geocoder_unavailable"})
                return
            except Exception:
                # Anything else the outside services throw is still their failure, never a 500.
                traceback.print_exc()
                self._json(502, {"error": "geocoder_unavailable"})
                return
            if not coords_in_range(lat, lon):
                self._json(400, {"error": "coordinates outside supported range"})
                return

        # flood=later: the page asks /api/flood separately so slow flood maps never hold up the result
        if params.get("flood", "") == "later":
            try:
                conn = get_conn()
                haunt_result = find_haunts(lat, lon, conn, address_used=address_used)
            except Exception:
                traceback.print_exc()
                self._json(500, {"error": "internal_error"})
                return
            # Seed the FEMA cache so /api/flood can reuse this query (US-15, AC 45)
            flood_cache.seed(lat, lon, lambda: query_flood(lat, lon, timeout=FLOOD_QUERY_TIMEOUT_S))
            self._json(200, {
                "query": {"lat": haunt_result.lat, "lon": haunt_result.lon, "address_used": haunt_result.address_used, "geocoder": geocoder, "state_guessed": state_guessed},
                "haunts": [haunt_layer_to_dict(h) for h in haunt_result.haunts],
                "flood": {"status": "pending", "zone": None, "source_url": ""},
                "nearest": haunt_result.nearest,
                "empty": haunt_result.empty,
            })
            return

        # Run DB queries and FEMA concurrently
        flood_result = [None]
        flood_error = [None]

        def run_fema():
            try:
                flood_result[0] = query_flood(lat, lon)
            except Exception as exc:
                flood_error[0] = exc

        fema_thread = threading.Thread(target=run_fema, daemon=True)
        fema_thread.start()

        try:
            conn = get_conn()
            haunt_result = find_haunts(lat, lon, conn, address_used=address_used)
        except Exception:
            traceback.print_exc()
            self._json(500, {"error": "internal_error"})
            return
        finally:
            fema_thread.join()

        flood = flood_result[0]
        if flood is None:
            flood_dict = {"status": "error", "zone": None, "source_url": ""}
        else:
            flood_dict = {
                "status": flood.status,
                "zone": flood.zone,
                "source_url": flood.source_url,
            }

        body = {
            "query": {
                "lat": haunt_result.lat,
                "lon": haunt_result.lon,
                "address_used": haunt_result.address_used,
                "geocoder": geocoder,
                "state_guessed": state_guessed,
            },
            "haunts": [haunt_layer_to_dict(h) for h in haunt_result.haunts],
            "flood": flood_dict,
            "nearest": haunt_result.nearest,
            "empty": haunt_result.empty,
        }
        self._json(200, body)

    # ---- /api/flood --------------------------------------------------------

    def _handle_flood(self, params: dict):
        coords = parse_lat_lon({"lat": params.get("lat", "").strip(), "lon": params.get("lon", "").strip()})
        if coords is None:
            self._json(400, {"error": "invalid lat/lon"})
            return
        lat, lon = coords
        if not coords_in_range(lat, lon):
            self._json(400, {"error": "coordinates outside supported range"})
            return
        try:
            # Reuse in-flight query from /api/haunts?flood=later if available (US-15, AC 46-47)
            # retry_fn provides both the fallback start and the one retry on timeout (AC 48)
            f = flood_cache.get(lat, lon,
                                timeout_s=FLOOD_LATER_TIMEOUT_S,
                                retry_fn=lambda: query_flood(lat, lon, timeout=FLOOD_QUERY_TIMEOUT_S))
            if f is None:
                self._json(200, {"status": "pending", "zone": None, "source_url": ""})
            else:
                self._json(200, {"status": f.status, "zone": f.zone, "source_url": f.source_url})
        except Exception:
            self._json(200, {"status": "error", "zone": None, "source_url": ""})

    # ---- /api/numbers ------------------------------------------------------

    def _handle_numbers(self):
        numbers_path = DATA_DIR / "numbers.json"
        if not numbers_path.exists():
            self._json(503, {"error": "numbers_not_generated"})
            return
        self._send_response(200, numbers_path.read_bytes(), "application/json")

    # ---- static files ------------------------------------------------------

    def _serve_file(self, path: Path, root: Path = STATIC_DIR):
        path = path.resolve()
        if root.resolve() not in path.parents or not path.is_file():
            self._json(404, {"error": "not_found"})
            return
        mime, _ = mimetypes.guess_type(str(path))
        if mime is None:
            mime = "application/octet-stream"
        data = path.read_bytes()
        self._send_response(200, data, mime)

    # ---- response helpers --------------------------------------------------

    def _json(self, status: int, body: dict):
        data = json.dumps(body, separators=(",", ":")).encode("utf-8")
        self._send_response(status, data, "application/json")

    def _send_response(self, status: int, data: bytes, content_type: str):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt, *args):
        # Suppress default Apache-style logging; use stderr for errors only
        pass


# ---------------------------------------------------------------------------
# Entry point
# ---------------------------------------------------------------------------

def run(db_path: Path = _DB_PATH, port: int = 8080):
    global _DB_PATH
    _DB_PATH = db_path
    if not db_path.exists():
        print(f"ERROR: database not found at {db_path}", file=sys.stderr)
        print("Run: make data", file=sys.stderr)
        sys.exit(1)

    # Warm up one connection to validate DB is readable
    test_conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)
    test_conn.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone()  # cheap: a full count reads the whole cold disk
    test_conn.close()

    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Listening on http://0.0.0.0:{port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="What Haunts This House server")
    parser.add_argument("--db", default=str(_DB_PATH))
    parser.add_argument("--port", type=int, default=int(os.environ.get("PORT", 8080)))
    args = parser.parse_args()
    run(db_path=Path(args.db), port=args.port)
