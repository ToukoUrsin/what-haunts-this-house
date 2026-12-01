#!/usr/bin/env python3
"""
sample_homes.py — draw a fixed-seed random sample of residential addresses
from the US DOT National Address Database (NAD) text file on stdin.

The NAD zip uses Deflate64, so stream it with 7z:
    7z e -so data/raw/nad.zip 'TXT/*.txt' | python3 scripts/sample_homes.py

Only rows with Addr_Type == RESIDENTIAL are eligible. We keep only latitude,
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
import sys
from pathlib import Path

ROOT = Path(__file__).parent.parent
OUT_PATH = ROOT / "data" / "sample_homes.csv"
NEEDLE = b",RESIDENTIAL,"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--n", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=20261201)
    ap.add_argument("--out", default=str(OUT_PATH))
    args = ap.parse_args()
    if sys.stdin.isatty():
        sys.exit("Usage: 7z e -so data/raw/nad.zip 'TXT/*.txt' | python3 scripts/sample_homes.py")

    src = sys.stdin.buffer
    header = next(csv.reader([src.readline().decode("utf-8-sig")]))
    col = {name: i for i, name in enumerate(header)}
    for need in ("Latitude", "Longitude", "State", "Addr_Type"):
        if need not in col:
            sys.exit(f"NAD header is missing {need}: {header[:12]}...")

    k = args.n * 3
    rng = random.Random(args.seed)
    reservoir, seen, total = [], 0, 0
    for line in src:
        total += 1
        if NEEDLE not in line:
            continue
        if seen < k:
            reservoir.append(line)
        else:
            j = rng.randint(0, seen)
            if j < k:
                reservoir[j] = line
        seen += 1
        if total % 10_000_000 == 0:
            print(f"  {total:,} lines read, {seen:,} candidate residential", file=sys.stderr, flush=True)

    rows = []
    for raw in reservoir:
        try:
            r = next(csv.reader(io.StringIO(raw.decode("utf-8", "replace"))))
            if r[col["Addr_Type"]].strip().upper() != "RESIDENTIAL":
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
    meta = {"nad_lines": total, "residential_candidates": seen, "sample_size": len(rows), "seed": args.seed,
            "states_in_sample": len({r[2] for r in rows})}
    (out.parent / "sample_homes.meta.json").write_text(json.dumps(meta, indent=2) + "\n")
    print(f"Wrote {len(rows)} rows to {out}; {json.dumps(meta)}", file=sys.stderr)


if __name__ == "__main__":
    main()
