#!/usr/bin/env python3
"""
build_numbers.py — generate data/numbers.json from haunts.db and sample_homes.csv.

Requires data/sample_homes.csv (run scripts/sample_homes.py first).
If that file is missing, exits with a clear message.

Usage:
    python3 scripts/build_numbers.py [--quick]

--quick uses the first 200 homes instead of all.
"""

import argparse
import csv
import json
import math
import os
import sqlite3
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).parent.parent
DATA = ROOT / "data"
DB_PATH = DATA / "haunts.db"
SAMPLE_PATH = DATA / "sample_homes.csv"
OUT_PATH = DATA / "numbers.json"

# Add server/ to path so we can import lookup
sys.path.insert(0, str(ROOT / "server"))
from lookup import (
    find_haunts,
    DIST_UST_M, DIST_NPL_M, DIST_FUDS_M, DIST_WELLS_M, DIST_CEMETERY_M,
    haversine_m,
)


def get_git_commit() -> str:
    try:
        result = subprocess.run(
            ["git", "rev-parse", "--short", "HEAD"],
            capture_output=True, text=True, cwd=str(ROOT), timeout=5
        )
        return result.stdout.strip() or "unknown"
    except Exception:
        return "unknown"


def layer_counts(conn: sqlite3.Connection) -> dict:
    return {
        "ust_release_count":    conn.execute("SELECT count(*) FROM ust").fetchone()[0],
        "npl_site_count":       conn.execute("SELECT count(*) FROM npl").fetchone()[0],
        "npl_polygon_count":    conn.execute("SELECT count(*) FROM npl_polygons").fetchone()[0],
        "fuds_property_count":  conn.execute("SELECT count(*) FROM fuds").fetchone()[0],
        "fuds_mrs_count":       conn.execute("SELECT count(*) FROM fuds_mrs_polygons").fetchone()[0],
        "well_count":           conn.execute("SELECT count(*) FROM wells").fetchone()[0],
        "radon_high_count":     conn.execute("SELECT count(*) FROM radon_polygons WHERE grp=1").fetchone()[0],
        "cemetery_count":       conn.execute("SELECT count(*) FROM cemeteries").fetchone()[0],
    }


def run_proof(conn: sqlite3.Connection, homes: list, quick: bool) -> dict:
    if quick:
        homes = homes[:200]

    n = len(homes)
    if n == 0:
        return {}

    # Per-layer hit counts and distance lists
    layers = ["ust", "superfund", "fuds", "wells", "radon", "cemetery"]
    hits = {l: 0 for l in layers}
    distances = {l: [] for l in layers}

    hazard_layers = {"ust", "superfund", "fuds", "wells"}
    hazard_incl_radon = hazard_layers | {"radon"}

    any_hazard_count = 0
    any_hazard_incl_radon_count = 0

    for lat, lon, _ in homes:
        result = find_haunts(lat, lon, conn)

        layer_names = {h.layer for h in result.haunts}

        for layer_obj in result.haunts:
            lname = layer_obj.layer
            if lname in hits:
                hits[lname] += 1
                # nearest distance for this layer
                if layer_obj.records:
                    distances[lname].append(layer_obj.records[0].distance_m)

        if layer_names & hazard_layers:
            any_hazard_count += 1
        if layer_names & hazard_incl_radon:
            any_hazard_incl_radon_count += 1

    def share(count):
        return round(100.0 * count / n, 1) if n else 0.0

    def median_dist(dlist):
        if not dlist:
            return None
        s = sorted(dlist)
        mid = len(s) // 2
        if len(s) % 2 == 0:
            return round((s[mid - 1] + s[mid]) / 2)
        return round(s[mid])

    pct_hazard = share(any_hazard_count)
    pct_hazard_incl_radon = share(any_hazard_incl_radon_count)

    headline_pct = f"{pct_hazard:.0f}%"

    return {
        "sample_size": n,
        "per_layer_share": {l: share(hits[l]) for l in layers},
        "per_layer_median_nearest_m": {l: median_dist(distances[l]) for l in layers},
        "share_any_hazard_pct": pct_hazard,
        "share_any_hazard_incl_radon_pct": pct_hazard_incl_radon,
        "headline": {
            "value": headline_pct,
            "sentence": (
                f"{headline_pct} of {n:,} randomly sampled US homes sit within the "
                "documented distance of at least one public hazard record "
                "(leaking tank, Superfund, old military land or orphaned well)."
            ),
        },
    }


def main():
    parser = argparse.ArgumentParser(description="Generate data/numbers.json")
    parser.add_argument(
        "--quick", action="store_true",
        help="Use only first 200 sample homes (for fast iteration)"
    )
    parser.add_argument("--db", default=str(DB_PATH))
    parser.add_argument("--sample", default=str(SAMPLE_PATH))
    args = parser.parse_args()

    db_path = Path(args.db)
    sample_path = Path(args.sample)

    if not db_path.exists():
        print(f"ERROR: database not found at {db_path}", file=sys.stderr)
        print("Run: make data", file=sys.stderr)
        sys.exit(1)

    if not sample_path.exists():
        print(
            f"ERROR: sample homes file not found at {sample_path}\n"
            "Generate it with:\n"
            "  7z e -so data/raw/nad.zip | python3 scripts/sample_homes.py",
            file=sys.stderr,
        )
        sys.exit(1)

    # Load sample homes
    homes = []
    with open(sample_path, newline="", encoding="utf-8") as f:
        for row in csv.DictReader(f):
            try:
                homes.append((float(row["lat"]), float(row["lon"]), row.get("state", "")))
            except (ValueError, KeyError):
                continue

    if not homes:
        print("ERROR: sample_homes.csv is empty or malformed", file=sys.stderr)
        sys.exit(1)

    conn = sqlite3.connect(f"file:{db_path}?mode=ro", uri=True)

    counts = layer_counts(conn)

    if args.quick:
        print(f"--quick: using first 200 of {len(homes)} homes", file=sys.stderr)

    print(f"Running proof-number lookup on {min(len(homes), 200) if args.quick else len(homes)} homes...",
          file=sys.stderr)
    proof = run_proof(conn, homes, args.quick)
    conn.close()

    out = {
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "git_commit": get_git_commit(),
    }
    out.update(counts)
    out.update(proof)

    OUT_PATH.write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8")
    print(f"Written to {OUT_PATH}")
    print(json.dumps(out, indent=2))


if __name__ == "__main__":
    main()
