"""
geocode.py — US Census Geocoder wrapper.

Calls the Census onelineaddress endpoint with benchmark Public_AR_Current.
Timeout: 8 seconds.
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple

GEOCODER_URL = (
    "https://geocoding.geo.census.gov/geocoder/locations/onelineaddress"
)
BENCHMARK = "Public_AR_Current"
TIMEOUT_S = 8


class GeocoderResult(NamedTuple):
    lat: float
    lon: float
    matched_address: str


class AddressNotFound(Exception):
    """Census Geocoder returned no match."""
    pass


class GeocoderUnavailable(Exception):
    """Census Geocoder timed out or returned an HTTP error."""
    pass


def geocode(address: str) -> GeocoderResult:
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
        raise GeocoderUnavailable(f"Census geocoder HTTP {exc.code}") from exc
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise GeocoderUnavailable(f"Census geocoder unavailable: {exc}") from exc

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
