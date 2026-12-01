#!/usr/bin/env python3
"""
check_honesty.py — honesty gate hook.

Fails (exit 1) if any of the following are found in static/*.html, static/*.js,
or README.md:
  - Hard-coded percentage literals (digits followed by optional space and %)
    in static/ (exception: the literal phrase "1-percent-annual-chance").
    In README.md a percentage is allowed only if the same value appears in
    data/numbers.json, so the README can quote the measured number but never
    a made-up one.
  - The words "contaminated", "toxic house", "unsafe"

Usage:
    python3 scripts/check_honesty.py [--root PATH]
"""

import argparse
import re
import sys
from pathlib import Path

# Pattern: a number followed by optional space and %
# e.g. "42%", "3.5 %", "100%"
PCT_PATTERN = re.compile(r'\d+(?:\.\d+)?\s?%')

# Exempt literal string (FEMA terminology, allowed verbatim)
PCT_EXEMPT = "1-percent-annual-chance"

BANNED_PHRASES = ["contaminated", "toxic house", "unsafe"]


def measured_values(root: Path) -> set[str]:
    """Every number in data/numbers.json, formatted the ways a README may quote it."""
    import json
    path = root / "data" / "numbers.json"
    if not path.exists():
        return set()
    out = set()

    def walk(v):
        if isinstance(v, dict):
            for x in v.values():
                walk(x)
        elif isinstance(v, list):
            for x in v:
                walk(x)
        elif isinstance(v, (int, float)) and not isinstance(v, bool):
            out.update({f"{v}", f"{v:.0f}", f"{v:.1f}"})
        elif isinstance(v, str):
            out.update(m.group(1) for m in re.finditer(r"(\d+(?:\.\d+)?)%", v))

    walk(json.loads(path.read_text()))
    return out


def check_file(path: Path, allowed: set[str] | None = None) -> list[str]:
    """Return list of violation messages for a file."""
    text = path.read_text(encoding="utf-8", errors="replace")
    violations = []

    # Check percentage literals (after removing exempt phrase)
    cleaned = text.replace(PCT_EXEMPT, "")
    for m in PCT_PATTERN.finditer(cleaned):
        if allowed is not None and re.match(r"[\d.]+", m.group()).group() in allowed:
            continue
        # Find line number
        line_no = text[: m.start()].count("\n") + 1
        violations.append(
            f"{path}:{line_no}: hard-coded percentage {m.group()!r}"
        )

    # Check banned phrases
    lower = text.lower()
    for phrase in BANNED_PHRASES:
        pos = 0
        while True:
            idx = lower.find(phrase, pos)
            if idx == -1:
                break
            line_no = text[:idx].count("\n") + 1
            violations.append(
                f"{path}:{line_no}: banned phrase {phrase!r}"
            )
            pos = idx + len(phrase)

    return violations


def main():
    parser = argparse.ArgumentParser(description="Honesty gate: check for hard-coded stats and banned words")
    parser.add_argument("--root", default=".", help="Project root directory")
    args = parser.parse_args()

    root = Path(args.root)
    static = root / "static"
    readme = root / "README.md"

    targets: list[Path] = []

    # static/*.html and static/*.js
    if static.exists():
        targets.extend(sorted(static.glob("*.html")))
        targets.extend(sorted(static.glob("*.js")))

    # README.md
    if readme.exists():
        targets.append(readme)

    allowed = measured_values(root)
    all_violations: list[str] = []
    for path in targets:
        all_violations.extend(check_file(path, allowed if path == readme else None))

    if all_violations:
        print("HONESTY GATE FAILED:", file=sys.stderr)
        for v in all_violations:
            print(f"  {v}", file=sys.stderr)
        sys.exit(1)
    else:
        print(f"Honesty gate passed ({len(targets)} file(s) checked)")
        sys.exit(0)


if __name__ == "__main__":
    main()
