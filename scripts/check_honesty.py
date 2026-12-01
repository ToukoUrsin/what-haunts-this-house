#!/usr/bin/env python3
"""
check_honesty.py — honesty gate hook.

Fails (exit 1) if any of the following are found in static/*.html, static/*.js,
or README.md:
  - Hard-coded percentage literals (digits followed by optional space and %)
    (exception: the literal phrase "1-percent-annual-chance")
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


def check_file(path: Path) -> list[str]:
    """Return list of violation messages for a file."""
    text = path.read_text(encoding="utf-8", errors="replace")
    violations = []

    # Check percentage literals (after removing exempt phrase)
    cleaned = text.replace(PCT_EXEMPT, "")
    for m in PCT_PATTERN.finditer(cleaned):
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

    all_violations: list[str] = []
    for path in targets:
        all_violations.extend(check_file(path))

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
