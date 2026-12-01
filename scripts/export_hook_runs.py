"""Copy Kiro's own record of every hook run in this repo into .kiro/hook-runs.jsonl.

Kiro CLI logs a ContextualHookInvoked event in ~/.kiro/sessions/*/*/messages.jsonl each
time a hook fires. This keeps only the hook file, its name, the action type, the status
and the time, so the /built page can show the hooks firing without guessing.
"""
import glob
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / ".kiro" / "hook-runs.jsonl"


def walk(x, found):
    if isinstance(x, dict):
        if x.get("type") == "ContextualHookInvoked":
            found.append(x)
        for v in x.values():
            walk(v, found)
    elif isinstance(x, list):
        for v in x:
            walk(v, found)


def main():
    sessions = os.path.expanduser(sys.argv[1] if len(sys.argv) > 1 else "~/.kiro/sessions")
    runs = {}
    for f in glob.glob(os.path.join(sessions, "*", "*", "messages.jsonl")):
        for line in open(f, encoding="utf-8"):
            try:
                o = json.loads(line)
            except ValueError:
                continue
            found = []
            walk(o, found)
            for h in found:
                hook_id = h.get("hookId", "")
                if str(ROOT) not in hook_id:
                    continue
                runs[h.get("operationId")] = {
                    "at": o.get("timestamp", ""),
                    "hook": ".kiro/hooks/" + hook_id.split("/.kiro/hooks/")[-1].split("#")[0],
                    "name": h.get("name", ""),
                    "action": h.get("hookActionType", ""),
                    "status": h.get("status", ""),
                }
    rows = sorted(runs.values(), key=lambda r: r["at"])
    if not rows and OUT.exists():
        print("no hook runs found; keeping", OUT)
        return
    OUT.write_text("".join(json.dumps(r) + "\n" for r in rows), encoding="utf-8")
    print(f"{len(rows)} hook runs -> {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
