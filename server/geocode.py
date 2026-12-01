"""
geocode.py — US Census Geocoder wrapper.

Calls the Census onelineaddress endpoint with benchmark Public_AR_Current.
The Census geocoder interpolates along street ranges and misses some real
addresses; when it finds nothing (or is down) we ask OpenStreetMap's Nominatim
once, limited to the US and to house- or street-level results, at most one
request per second as its usage policy asks.
"""

import json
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
    """House- or street-level US match from Nominatim, or None."""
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
    street = " ".join(x for x in (a.get("house_number"), a.get("road")) if x)
    town = a.get("city") or a.get("town") or a.get("village") or a.get("hamlet") or a.get("county") or ""
    label = ", ".join(x for x in (street, town, " ".join(x for x in (a.get("state"), a.get("postcode")) if x)) if x)
    return GeocoderResult(lat=float(r["lat"]), lon=float(r["lon"]), matched_address=label or r.get("display_name", address), source="osm")


def geocode(address: str) -> GeocoderResult:
    """Census first, OpenStreetMap when Census has no match or is down."""
    try:
        return _census(address)
    except (AddressNotFound, GeocoderUnavailable) as census_exc:
        try:
            hit = _osm(address)
        except (urllib.error.URLError, TimeoutError, OSError, ValueError, KeyError):
            hit = None
        if hit:
            return hit
        raise census_exc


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
