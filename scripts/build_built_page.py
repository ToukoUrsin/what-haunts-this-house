#!/usr/bin/env python3
"""Build static/built.html ("How it was built") from the repo's .kiro folder and README.

Everything on the page is read from files, so it cannot drift from what is in the repo:
spec files, hooks, steering, custom agents, the MCP server's tools, the test counts and
the README's "Built with Kiro" section.  Run: python3 scripts/build_built_page.py
"""
import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KIRO = ROOT / ".kiro"
OUT = ROOT / "static" / "built.html"
REPO = "https://github.com/ToukoUrsin/what-haunts-this-house"
e = html.escape


def md_inline(s):
    s = e(s)
    s = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", lambda m: f'<a href="{REPO}/tree/main/{m.group(2)}">{m.group(1)}</a>' if not m.group(2).startswith("http") else f'<a href="{m.group(2)}">{m.group(1)}</a>', s)
    s = re.sub(r"\*\*([^*]+)\*\*", r"<b>\1</b>", s)
    s = re.sub(r"\x60([^\x60]+)\x60", r"<code>\1</code>", s)
    return s


def spec():
    rows, d = [], KIRO / "specs" / "what-haunts-this-house"
    req = (d / "requirements.md").read_text()
    tasks = (d / "tasks.md").read_text()
    n_ac = len(re.findall(r"^\d+\. \*\*\[", req, re.M))
    n_us = len(re.findall(r"^## US-\d+", req, re.M))
    by_claude = [m.group(1) for m in re.finditer(r"^## (US-\d+)[^\n]*\n+\*Written by Claude", req, re.M)]
    done = len(re.findall(r"^\s*- \[x\]", tasks, re.M | re.I))
    todo = len(re.findall(r"^\s*- \[ \]", tasks, re.M))
    removed = len(re.findall(r"^\s*- \*\*T\d+\*\* \*\(removed\)\*", tasks, re.M))
    for f in ("requirements.md", "design.md", "tasks.md"):
        n = len((d / f).read_text().splitlines())
        rows.append(f'<tr><td><a href="{REPO}/blob/main/.kiro/specs/what-haunts-this-house/{f}"><code>{f}</code></a></td><td>{n} lines</td></tr>')
    first = re.search(r"^## (US-1[^\n]*)\n+(.*?)\n### ", req, re.M | re.S)
    story = " ".join(first.group(2).split()) if first else ""
    return n_us, n_ac, done, todo, removed, "".join(rows), story, by_claude


def hooks():
    out = []
    for p in sorted((KIRO / "hooks").glob("*.json")):
        for h in json.loads(p.read_text()).get("hooks", []):
            when = h.get("trigger", "")
            if h.get("matcher"):
                when += f' <code>{e(h["matcher"])}</code>'
            act = h.get("action", {})
            kind = "runs a command" if act.get("type") == "command" else "asks the agent"
            out.append(f'<tr><td><b>{e(h.get("name", p.stem))}</b></td><td>{when}</td><td>{e(h.get("description", ""))} <span class="meta">({kind})</span></td></tr>')
    return "".join(out)


def hook_runs():
    p = KIRO / "hook-runs.jsonl"
    if not p.exists():
        return ""
    runs = [json.loads(l) for l in p.read_text().splitlines() if l.strip()]
    if not runs:
        return ""
    by = {}
    for r in runs:
        by[r["name"]] = by.get(r["name"], 0) + 1
    counts = " and ".join(f"{e(k)} {v} times" for k, v in sorted(by.items(), key=lambda kv: -kv[1]))
    named = {h.get("name") for p2 in (KIRO / "hooks").glob("*.json") for h in json.loads(p2.read_text()).get("hooks", [])}
    silent = sorted(n for n in named if n and n not in by)
    rows = "".join(f'<tr><td>{e(r["at"][:16].replace("T", " "))} UTC</td><td>{e(r["name"])}</td><td>{e(r["status"])}</td></tr>' for r in runs)
    note = f" No runs are recorded for {e(' or '.join(silent))}." if silent else ""
    return (f'<p>Kiro\'s own session logs record {len(runs)} hook runs while it worked on this repo: {counts}.{note} '
            f'Exported by <code>scripts/export_hook_runs.py</code> to <a href="{REPO}/blob/main/.kiro/hook-runs.jsonl"><code>.kiro/hook-runs.jsonl</code></a>.</p>'
            f'<table class="rules"><thead><tr><th>When</th><th>Hook</th><th>Result</th></tr></thead><tbody>{rows}</tbody></table>')


def steering():
    out = []
    for p in sorted((KIRO / "steering").glob("*.md")):
        t = p.read_text()
        inc = re.search(r"^inclusion:\s*(\w+)", t, re.M)
        h1 = re.search(r"^# (.+)$", t, re.M)
        out.append(f'<tr><td><code>{p.name}</code></td><td>{e(h1.group(1) if h1 else "")}</td><td>{e(inc.group(1) if inc else "")}</td></tr>')
    return "".join(out)


def agents():
    out = []
    for p in sorted((KIRO / "agents").glob("*.json")):
        a = json.loads(p.read_text())
        tools = ", ".join(a.get("tools", []))
        out.append(f'<tr><td><code>{e(a.get("name", p.stem))}</code></td><td>{e(a.get("description", ""))} <span class="meta">Tools: {e(tools)}</span></td></tr>')
    return "".join(out)


def mcp():
    cfg = json.loads((KIRO / "settings" / "mcp.json").read_text()).get("mcpServers", {})
    src = (ROOT / "mcp" / "haunts_mcp.py").read_text()
    tools = sorted(set(re.findall(r'"name":\s*"((?:haunts|dataset)_\w+)"', src)))
    servers = ", ".join(f'<code>{e(k)}</code> (<code>{e(v.get("command", ""))} {e(" ".join(v.get("args", [])))}</code>)' for k, v in cfg.items())
    return servers, ", ".join(f"<code>{e(t)}</code>" for t in tools)


def tests():
    src = "".join(p.read_text() for p in (ROOT / "tests").glob("test_*.py"))
    return len(re.findall(r"^\s*def test_", src, re.M)), len(re.findall(r"^\s*@given\(", src, re.M))


def who():
    t = (ROOT / "README.md").read_text()
    sec = t.split("## Built with Kiro", 1)[1] if "## Built with Kiro" in t else ""
    items = [l[2:].strip() for l in sec.splitlines() if l.startswith("- **")]
    return "".join(f"<li>{md_inline(i)}</li>" for i in items)


def verify():
    """The README's "Check the Kiro claims yourself" block: where Kiro's raw session files are and how to read them."""
    t = (ROOT / "README.md").read_text()
    head = "### Check the Kiro claims yourself"
    if head not in t:
        return ""
    sec = t.split(head, 1)[1].split("\n#", 1)[0].split("\nMIT licensed", 1)[0]
    paras = [p.strip() for p in sec.strip().split("\n\n") if p.strip()]
    out = []
    for p in paras:
        lines = p.splitlines()
        if lines[0].startswith("- "):
            out.append("<ul>" + "".join(f"<li>{md_inline(l[2:].strip())}</li>" for l in lines if l.startswith("- ")) + "</ul>")
        else:
            out.append(f"<p>{md_inline(' '.join(lines))}</p>")
    return "<h2>Check the Kiro claims yourself</h2>" + "".join(out)


def main():
    n_us, n_ac, done, todo, removed, spec_rows, story, by_claude = spec()
    claude_note = f" Claude wrote {len(by_claude)} of the stories ({by_claude[0]} to {by_claude[-1]}) after Kiro's free tier ran out; Kiro wrote the rest." if by_claude else ""
    servers, mcp_tools = mcp()
    n_tests, n_pbt = tests()
    page = f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">
<title>How it was built · What Haunts This House</title>
<meta name="theme-color" content="#fdfcf9">
<link rel="preload" href="/static/fonts/archivo-var-latin.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="/static/style.css">
<link rel="icon" href="/static/ghost.svg" type="image/svg+xml">
</head>
<body>
<header class="sign">
  <a class="sign-board" href="/" aria-label="What Haunts This House, home"><span class="sign-title">What haunts<br>this house</span></a>
  <p class="sign-rider">What the listing leaves out</p>
</header>
<main class="doc">
  <h1>How it was built</h1>
  <p>Built by Touko Ursin with AI agents: Kiro (Kiro CLI, free tier) and Claude (Claude Code). This page is generated from the repository's <a href="{REPO}/tree/main/.kiro"><code>.kiro</code></a> folder and README by <code>scripts/build_built_page.py</code>, so it shows what is in the repo.</p>
  <h2>Watch Kiro work</h2>
  <p>Replays of the terminal recordings of four Kiro CLI runs, with the prompt each one was given: <a href="/static/kiro/replay.html?run=12">run 12</a>, where Kiro took eleven fixes from a third review and the property tests ran on every server save, until the free tier's monthly limit ran out; <a href="/static/kiro/replay.html?run=9">run 9</a>, where Kiro took nine fixes from two rounds of review by AI judge agents, wrote them into the spec, built them and ran its tests; <a href="/static/kiro/replay.html?run=11">run 11</a>, where it answers a lookup through the MCP server; and <a href="/static/kiro/replay.html?run=10">run 10</a>, where the honesty gate flagged a line and Kiro checked it.</p>
  <h2>The spec</h2>
  <p>Kiro turned a one-page brief into a spec, now {n_us} user stories with {n_ac} acceptance criteria in EARS notation, a design, and a task list ({done} tasks done, {todo} open, {removed} removed with the dropped brownfield and cemetery layers).{claude_note}</p>
  <table class="rules"><tbody>{spec_rows}</tbody></table>
  <p class="meta">First story: {md_inline(story)}</p>
  <h2>Hooks</h2>
  <table class="rules"><thead><tr><th>Hook</th><th>When</th><th>What it does</th></tr></thead><tbody>{hooks()}</tbody></table>
  {hook_runs()}
  <h2>Steering</h2>
  <table class="rules"><thead><tr><th>File</th><th>About</th><th>Included</th></tr></thead><tbody>{steering()}</tbody></table>
  <h2>Custom agents</h2>
  <table class="rules"><tbody>{agents()}</tbody></table>
  <h2>MCP</h2>
  <p>An MCP server over the same database the site uses: {servers}, with tools {mcp_tools}. Kiro agents call it to look up an address or check a dataset's source (<a href="/static/kiro/replay.html?run=11">see a recorded call</a>).</p>
  <h2>Tests</h2>
  <p>{n_tests} tests, {n_pbt} of them Hypothesis property tests of the distance and polygon rules.</p>
  <h2>Who did what</h2>
  <ul>{who()}</ul>
  {verify()}
</main>
<footer class="foot"><a href="/">Check an address</a><span>Built by Touko Ursin with Kiro and Claude.</span></footer>
</body>
</html>
"""
    OUT.write_text(page)
    print(f"wrote {OUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
