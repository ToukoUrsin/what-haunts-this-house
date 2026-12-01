#!/usr/bin/env python3
"""
check_live.py — spot-check the live site against data/sample_homes.csv.

Calls GET /api/haunts?lat=..&lon=..&flood=later for each row in
data/sample_homes.csv (at most 4 concurrent requests, stdlib only) and prints
the same headline share, open-case share and per-kind shares that
build_numbers.py computes, so anyone can verify the live API matches the
local numbers without re-fetching 10 GB.

Usage:
    python3 scripts/check_live.py [BASE_URL]

Defaults to https://hk-kiroween.fly.dev.
"""

import csv
import json
import math
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

DEFAULT_BASE_URL = "https://hk-kiroween.fly.dev"
MAX_CONCURRENCY = 4
REQUEST_TIMEOUT_S = 30

ROOT = Path(__file__).parent.parent
SAMPLE_PATH = ROOT / "data" / "sample_homes.csv"

LAYERS = ["ust", "superfund", "fuds", "wells", "radon"]
HAZARD_LAYERS = {"ust", "superfund", "fuds", "wells"}


def fetch_haunts(base_url: str, lat: float, lon: float) -> dict | None:
    url = (
        base_url.rstrip("/") + "/api/haunts?"
        + urllib.parse.urlencode({"lat": lat, "lon": lon, "flood": "later"})
    )
    try:
        with urllib.request.urlopen(url, timeout=REQUEST_TIMEOUT_S) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception as exc:
        print(f"  WARN: {lat},{lon} → {exc}", file=sys.stderr)
        return None


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    if n == 0:
        return [0.0, 0.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(100 * (c - h), 1), round(100 * (c + h), 1)]


def main():
    base_url = sys.argv[1] if len(sys.argv) > 1 else DEFAULT_BASE_URL

    if not SAMPLE_PATH.exists():
        print(f"ERROR: {SAMPLE_PATH} not found. Run: make sample", file=sys.stderr)
        sys.exit(1)

    homes: list[tuple[float, float, str]] = []
    with open(SAMPLE_PATH, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                homes.append((float(row["lat"]), float(row["lon"]), row.get("state", "")))
            except (ValueError, KeyError):
                continue

    if not homes:
        print("ERROR: sample_homes.csv is empty or malformed", file=sys.stderr)
        sys.exit(1)

    n = len(homes)
    print(f"Checking {n} addresses against {base_url} ...", file=sys.stderr)

    # Counters
    hits = {l: 0 for l in LAYERS}
    any_hazard = 0
    open_tank = 0
    errors = 0
    done = 0

    sem = threading.Semaphore(MAX_CONCURRENCY)
    lock = threading.Lock()
    threads = []

    def process(lat, lon, _state):
        nonlocal done, errors, any_hazard, open_tank
        try:
            data = fetch_haunts(base_url, lat, lon)
            if data is None:
                with lock:
                    errors += 1
                return
            layer_names = set()
            for h in data.get("haunts", []):
                lname = h.get("layer", "")
                if lname in hits:
                    hits[lname] += 1
                    layer_names.add(lname)
                # open tank
                if lname == "ust":
                    for rec in h.get("records", []):
                        if rec.get("open") or rec.get("status") == "Open":
                            with lock:
                                open_tank += 1
                            break
            with lock:
                if layer_names & HAZARD_LAYERS:
                    any_hazard += 1
                done += 1
                if done % 100 == 0:
                    print(f"  {done}/{n} done...", file=sys.stderr)
        finally:
            sem.release()

    for lat, lon, state in homes:
        sem.acquire()
        t = threading.Thread(target=process, args=(lat, lon, state), daemon=True)
        threads.append(t)
        t.start()

    for t in threads:
        t.join()

    responded = n - errors
    if responded == 0:
        print("ERROR: no successful responses", file=sys.stderr)
        sys.exit(1)

    def share(count):
        return round(100.0 * count / responded, 1) if responded else 0.0

    ci = wilson(any_hazard, responded)
    print(f"\n--- Live-site check results ({responded} of {n} addresses answered) ---")
    print(f"Headline share:      {share(any_hazard):.0f}%  (95% CI {ci[0]}–{ci[1]})")
    print(f"Open tank cases:     {share(open_tank):.0f}%")
    print()
    print("Per-kind shares:")
    for layer in LAYERS:
        print(f"  {layer:<12} {share(hits[layer]):.1f}%")
    if errors:
        print(f"\n({errors} addresses returned errors or timed out)", file=sys.stderr)


if __name__ == "__main__":
    main()
