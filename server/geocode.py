"""
geocode.py — US Census Geocoder wrapper.

Calls the Census onelineaddress endpoint with benchmark Public_AR_Current.
The Census geocoder interpolates along street ranges and misses some real
addresses; when it finds nothing (or is down) we ask OpenStreetMap's Nominatim
once, limited to the US and to house- or street-level results, at most one
request per second as its usage policy asks.
"""

import json
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

GEOCODER_URL = (
    "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
)
BENCHMARK = "Public_AR_Current"
TIMEOUT_S = 8
NOMINATIM_URL = "https://nominatim.openstreetmap.org/search"
NOMINATIM_UA = "what-haunts-this-house/1.0 (+https://github.com/ToukoUrsin/what-haunts-this-house)"
NOMINATIM_TIMEOUT_S = 5
_osm_lock = threading.Lock()
_osm_last = [0.0]

# ---------------------------------------------------------------------------
# 24-hour in-memory geocoder cache (US-23, AC 62)
# ---------------------------------------------------------------------------

_GEO_CACHE_TTL_S = 86_400   # 24 hours
_geo_cache_lock = threading.Lock()
_geo_cache: dict = {}        # normalised_address -> (GeocoderResult, expires_at)


def _normalise(address: str) -> str:
    """Lower-case and collapse whitespace for cache key."""
    return re.sub(r"\s+", " ", address.strip().lower())


_STATES = set("AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY".split())


def _tidy(address: str) -> str:
    """The typed address for a heading: single spaces, words capitalised, the state code in
    capitals ("221 hudson st, hoboken, nj" -> "221 Hudson St, Hoboken, NJ")."""
    segs = [s.strip() for s in re.sub(r"\s+", " ", address.strip()).split(",")]

    def word(w: str, last: bool) -> str:
        if any(c.isdigit() for c in w):
            return w.upper()
        if last and w.upper() in _STATES:
            return w.upper()
        return w[:1].upper() + w[1:].lower()

    return ", ".join(
        " ".join(word(w, i == len(segs) - 1) for w in s.split(" ") if w) for i, s in enumerate(segs) if s
    )


class GeocoderResult(NamedTuple):
    lat: float
    lon: float
    matched_address: str
    source: str = "census"  # "osm" when OpenStreetMap placed it (the page then credits OSM)


class AddressNotFound(Exception):
    """Census Geocoder returned no match."""
    pass


class GeocoderUnavailable(Exception):
    """Census Geocoder timed out or returned an HTTP error."""
    pass


def _osm(address: str) -> GeocoderResult | None:
    """House- or street-level US match from Nominatim, or None.
    Returns matched_address as the normalised form of the input address (US-23, AC 63),
    not OSM's own display label which can carry wrong ZIP codes."""
    params = urllib.parse.urlencode({"q": address, "format": "jsonv2", "countrycodes": "us", "limit": 1, "addressdetails": 1})
    req = urllib.request.Request(f"{NOMINATIM_URL}?{params}", headers={"User-Agent": NOMINATIM_UA})
    with _osm_lock:
        wait = 1.0 - (time.monotonic() - _osm_last[0])
        if wait > 0:
            time.sleep(wait)
        try:
            with urllib.request.urlopen(req, timeout=NOMINATIM_TIMEOUT_S) as resp:
                rows = json.loads(resp.read().decode("utf-8"))
        finally:
            _osm_last[0] = time.monotonic()
    if not rows or int(rows[0].get("place_rank", 0)) < 26:
        return None
    r, a = rows[0], rows[0].get("address", {})
    # Accept only results with a house_number; street-only results are not found (US-1, AC 2)
    if not a.get("house_number"):
        return None
    # Use the normalised form of what the user typed, not OSM's label (AC 63)
    label = _tidy(address)
    return GeocoderResult(lat=float(r["lat"]), lon=float(r["lon"]), matched_address=label, source="osm")


def geocode(address: str) -> GeocoderResult:
    """Census first, OpenStreetMap when Census has no match or is down.
    Results are cached in memory for 24 hours keyed by normalised address (US-23, AC 62)."""
    key = _normalise(address)
    now = time.monotonic()
    with _geo_cache_lock:
        entry = _geo_cache.get(key)
        if entry is not None:
            result, expires_at = entry
            if now < expires_at:
                return result
            del _geo_cache[key]

    try:
        result = _census(address)
    except (AddressNotFound, GeocoderUnavailable) as census_exc:
        try:
            hit = _osm(address)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
            hit = None
        if hit:
            result = hit
        else:
            raise census_exc

    with _geo_cache_lock:
        _geo_cache[key] = (result, time.monotonic() + _GEO_CACHE_TTL_S)
    return result


def _census(address: str) -> GeocoderResult:
    """
    Geocode a US address string.

    Returns GeocoderResult(lat, lon, matched_address).
    Raises AddressNotFound if no match.
    Raises GeocoderUnavailable on timeout or HTTP error.
    """
    params = urllib.parse.urlencode({
        "address": address,
        "benchmark": BENCHMARK,
        "format": "json",
    })
    url = f"{GEOCODER_URL}?{params}"

    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT_S) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        if 400 <= exc.code < 500:
            # Census rejects the input itself (too long, malformed): no match, not an outage.
            raise AddressNotFound(f"Census geocoder rejected the address (HTTP {exc.code})") from exc
        raise GeocoderUnavailable(f"Census geocoder HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GeocoderUnavailable(f"Census geocoder unavailable: {exc}") from exc
    except ValueError as exc:
        # A non-JSON body (an HTML error page from Census's firewall) is an answer we can't read.
        raise GeocoderUnavailable("Census geocoder returned something other than JSON") from exc

    matches = (
        data.get("result", {})
            .get("addressMatches", [])
    )
    if not matches:
        raise AddressNotFound(f"No match for: {address!r}")

    best = matches[0]
    coords = best["coordinates"]
    return GeocoderResult(
        lat=float(coords["y"]),
        lon=float(coords["x"]),
        matched_address=best.get("matchedAddress", address),
    )
