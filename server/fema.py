"""
fema.py — FEMA NFHL live flood-zone query.

Queries NFHL layer 28 (Flood Hazard Zones) with a 3-second timeout.
Returns FloodResult(status, zone, source_url) where status is one of:
  inside_sfha | outside_sfha | timeout | error
"""

import json
import urllib.error
import urllib.parse
import urllib.request
from typing import NamedTuple, Optional

# FEMA NFHL REST API — layer 28 is the Flood Hazard Zone layer
NFHL_URL = (
    "https://hazards.fema.gov/gis/nfhl/rest/services/public/NFHL/MapServer/28/query"
)
FEMA_TIMEOUT_S = 3

# Zone prefixes that indicate Special Flood Hazard Area
SFHA_PREFIXES = ("A", "V")


class FloodResult(NamedTuple):
    status: str               # inside_sfha | outside_sfha | timeout | error
    zone: Optional[str]       # e.g. "AE", "X", None
    source_url: str


def _make_source_url(lat: float, lon: float) -> str:
    return (
        f"https://msc.fema.gov/portal/search?AddressQuery="
        f"{urllib.parse.quote(f'{lat},{lon}')}"
    )


def query_flood(lat: float, lon: float) -> FloodResult:
    """
    Query FEMA NFHL to determine whether (lat, lon) is in a Special Flood Hazard Area.

    Returns FloodResult.  Never raises; timeout/errors are reported via status field.
    """
    source_url = _make_source_url(lat, lon)

    # Build geometry parameter — a single point
    geometry = json.dumps({"x": lon, "y": lat, "spatialReference": {"wkid": 4326}})
    params = urllib.parse.urlencode({
        "geometry": geometry,
        "geometryType": "esriGeometryPoint",
        "inSR": "4326",
        "spatialRel": "esriSpatialRelIntersects",
        "outFields": "FLD_ZONE,SFHA_TF",
        "returnGeometry": "false",
        "f": "json",
    })
    url = f"{NFHL_URL}?{params}"

    try:
        with urllib.request.urlopen(url, timeout=FEMA_TIMEOUT_S) as resp:
            data = json.loads(resp.read().decode("utf-8"))
    except TimeoutError:
        return FloodResult(status="timeout", zone=None, source_url=source_url)
    except urllib.error.URLError as exc:
        # socket.timeout is wrapped in URLError on some Python versions
        cause = exc.reason
        if isinstance(cause, OSError) and "timed out" in str(cause).lower():
            return FloodResult(status="timeout", zone=None, source_url=source_url)
        return FloodResult(status="error", zone=None, source_url=source_url)
    except Exception:
        return FloodResult(status="error", zone=None, source_url=source_url)

    features = data.get("features", [])
    if not features:
        # No flood-zone feature at this point → outside any mapped zone
        return FloodResult(status="outside_sfha", zone=None, source_url=source_url)

    # Pick the first (and usually only) zone
    attrs = features[0].get("attributes", {})
    zone = attrs.get("FLD_ZONE") or attrs.get("ZONE") or None

    if zone and any(zone.upper().startswith(p) for p in SFHA_PREFIXES):
        return FloodResult(status="inside_sfha", zone=zone, source_url=source_url)
    else:
        return FloodResult(status="outside_sfha", zone=zone, source_url=source_url)
