#!/usr/bin/env python3
"""
sample_homes.py — draw a fixed-seed random sample of residential addresses
from the US DOT National Address Database (NAD) text file on stdin.

The NAD zip uses Deflate64, so stream it with 7z:
    7z e -so data/raw/nad.zip 'TXT/*.txt' | python3 scripts/sample_homes.py

--scope residential (default): only rows with Addr_Type == RESIDENTIAL.
Few states fill in Addr_Type, so that sample covers only those states.
--scope addresses: every row except ones whose free-text type names a
non-residential use (commercial, industrial, educational, government, retail,
vacant land, ...; see NON_RESIDENTIAL). Most rows are typed UNKNOWN and are kept. This
covers every state in the NAD. We keep only latitude,
longitude and state (no street address) for privacy.

Method: one pass with reservoir sampling (Algorithm R, seed 20261201) over
lines that contain ",RESIDENTIAL,"; the reservoir is oversampled 3x because
that substring test is a cheap pre-filter. Each kept line is then parsed as
CSV and must have Addr_Type == RESIDENTIAL and valid US coordinates. The
valid rows are shuffled with the same seed and the first N are written.

Writes data/sample_homes.csv (lat, lon, state) and prints how many
residential rows were seen.
"""

import argparse
import csv
import io
import json
import random
import re
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUT_PATH = ROOT / "data" / "sample_homes.csv"
NEEDLE = b",RESIDENTIAL,"
# Addr_Type is free text per state ("UNKNOWN", "RESIDENCE", "SINGLE FAMILY", "COMMERCIAL", codes...).
# --scope addresses drops a row only when its type names a non-residential use.
NON_RESIDENTIAL = re.compile(r"COMMER|INDUST|EDUCAT|SCHOOL|BUSINESS|RETAIL|OFFICE|WAREHOUSE|HOTEL|GOVERN|UTIL|STORE|"
                             r"STORAGE|SHOPPING|INSTITUT|AGRICULT|LANDMARK|ATTRACTION|CHURCH|COMMUNICATION|COM_|"
                             r"VACANT|RAW LAND|UNIMPROVED|PARCEL|^LAND$|OUTDOORS|GATHERING|HIGHWAY")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--out", default=str(OUT_PATH))
    ap.add_argument("--scope", choices=["residential", "addresses"], default="residential")
    ap.add_argument("--oversample", type=int, default=3)
    args = ap.parse_args()
    if sys.stdin.isatty():
        sys.exit("Usage: 7z e -so data/raw/nad.zip 'TXT/*.txt' | python3 scripts/sample_homes.py")

    src = sys.stdin.buffer
    header = next(csv.reader([src.readline().decode("utf-8-sig")]))
    col = {name: i for i, name in enumerate(header)}
    for need in ("Latitude", "Longitude", "State", "Addr_Type"):
        if need not in col:
            sys.exit(f"NAD header is missing {need}: {header[:12]}...")

    k = args.n * args.oversample
    needle = NEEDLE if args.scope == "residential" else None
    rng = random.Random(args.seed)
    reservoir, seen, total = [], 0, 0
    for line in src:
        total += 1
        if needle and needle not in line:
            continue
        if seen < k:
            reservoir.append(line)
        else:
            j = rng.randint(0, seen)
            if j < k:
                reservoir[j] = line
        seen += 1
        if total % 10_000_000 == 0:
            print(f"  {total:,} lines read, {seen:,} candidates", file=sys.stderr, flush=True)

    rows = []
    types = __import__("collections").Counter()
    for raw in reservoir:
        try:
            r = next(csv.reader(io.StringIO(raw.decode("utf-8", "replace"))))
            t = r[col["Addr_Type"]].strip().upper()
            types[t or "(blank)"] += 1
            if args.scope == "residential" and t != "RESIDENTIAL":
                continue
            if args.scope == "addresses" and NON_RESIDENTIAL.search(t):
                continue
            lat, lon = float(r[col["Latitude"]]), float(r[col["Longitude"]])
        except (ValueError, IndexError, StopIteration):
            continue
        if not (17.0 <= lat <= 72.0 and -180.0 <= lon <= -60.0):
            continue
        rows.append((round(lat, 6), round(lon, 6), r[col["State"]].strip()))
    random.Random(args.seed).shuffle(rows)
    rows = rows[: args.n]
    if len(rows) < args.n:
        sys.exit(f"Only {len(rows)} valid residential rows found; expected {args.n}")

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    with open(out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["lat", "lon", "state"])
        w.writerows(rows)
    meta = {"nad_lines": total, "residential_candidates": seen, "sample_size": len(rows), "seed": args.seed, "scope": args.scope,
            "states_in_sample": len({r[2] for r in rows}),
            "addr_type_in_reservoir": dict(types.most_common()),
            "rows_by_state": dict(sorted(__import__("collections").Counter(r[2] for r in rows).items()))}
    out.with_suffix(".meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"Wrote {len(rows)} rows to {out}; {json.dumps(meta)}", file=sys.stderr)


if __name__ == "__main__":
    main()
