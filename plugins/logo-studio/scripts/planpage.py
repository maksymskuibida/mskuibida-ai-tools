#!/usr/bin/env python3
"""Render the client's roadmap page (a static HTML artifact) from a plan file.

    planpage.py PLAN.json --out plan.html

PLAN.json (all visible text lives here, labels included; a missing string hides its element):
    {"lang": "en", "title": "...", "subtitle": "...",
     "strings": {"timeline": "...", "revisions": "...", "links": "...", "done": "...", "current": "...",
                 "next": "...", "skipped": "...", "gate": "..."},
     "stages": [{"name": "...", "status": "done|current|next|skipped", "outcome": "...", "gate_url": "https://..."}],
     "revisions": [{"rev": "...", "date": "...", "text": "..."}],
     "links": [{"label": "...", "url": "..."}]}
The output follows the artifact page contract (no doctype/head wrapper; title, tokens, dark mode). Exit 0 ok, 2 bad input.
"""
import argparse
import html
import json
import sys
from pathlib import Path

STATUSES = ("done", "current", "next", "skipped")

CSS = """
/* layout: one reading column, a vertical stage rail with a node per stage, cards for gate links */
:root {
  --bg: #f6f6f3; --surface: #ffffff; --fg: #17181c; --muted: #62656e; --line: #dcdcd5;
  --accent: #2b4de0; --accent-soft: #e6eafc; --done: #1f7a4d; --skip: #9a9ca4;
  --font-display: "Space Grotesk", ui-sans-serif, system-ui, sans-serif;
  --font-body: "Inter", ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif;
}
@media (prefers-color-scheme: dark) {
  :root:not([data-theme="light"]) {
    --bg: #101116; --surface: #181a21; --fg: #ececf0; --muted: #9ea2ad; --line: #2b2e38;
    --accent: #8ea2ff; --accent-soft: #232846; --done: #5fcf9a; --skip: #666a75; color-scheme: dark;
  }
}
:root[data-theme="dark"] {
  --bg: #101116; --surface: #181a21; --fg: #ececf0; --muted: #9ea2ad; --line: #2b2e38;
  --accent: #8ea2ff; --accent-soft: #232846; --done: #5fcf9a; --skip: #666a75; color-scheme: dark;
}
body { background: var(--bg); color: var(--fg); font-family: var(--font-body); font-size: 16px; line-height: 1.55;
  padding-block: 40px 64px; padding-left: max(16px, env(safe-area-inset-left, 0px));
  padding-right: max(16px, env(safe-area-inset-right, 0px)); }
.wrap { max-width: 44rem; margin: 0 auto; display: flex; flex-direction: column; gap: 48px; }
h1, h2 { font-family: var(--font-display); text-wrap: balance; margin: 0; letter-spacing: -0.01em; }
h1 { font-size: clamp(1.9rem, 6vw, 2.8rem); line-height: 1.1; }
h2 { font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.12em; color: var(--muted); font-weight: 600; }
.sub { color: var(--muted); margin: 12px 0 0; max-width: 40rem; }
section { display: flex; flex-direction: column; gap: 20px; min-width: 0; }
ol.rail { list-style: none; margin: 0; padding: 0; display: flex; flex-direction: column; }
.stage { display: grid; grid-template-columns: 28px minmax(0, 1fr); column-gap: 16px; position: relative; padding-bottom: 28px; }
.stage:last-child { padding-bottom: 0; }
.stage::before { content: ""; position: absolute; left: 13px; top: 28px; bottom: 0; width: 2px; background: var(--line); }
.stage:last-child::before { display: none; }
.node { width: 28px; height: 28px; border-radius: 50%; border: 2px solid var(--line); background: var(--bg);
  display: grid; place-items: center; font: 600 0.72rem var(--font-display); color: var(--muted); font-variant-numeric: tabular-nums; }
.done .node { background: var(--done); border-color: var(--done); color: var(--bg); }
.current .node { background: var(--accent); border-color: var(--accent); color: var(--bg); box-shadow: 0 0 0 5px var(--accent-soft); }
.skipped .node { border-style: dashed; color: var(--skip); }
.skipped .name { color: var(--skip); text-decoration: line-through; text-decoration-thickness: 1px; }
.head { display: flex; flex-wrap: wrap; align-items: center; gap: 4px 12px; min-height: 28px; }
.name { font: 600 1.1rem var(--font-display); }
.pill { font-size: 0.72rem; font-weight: 600; letter-spacing: 0.04em; padding: 2px 10px; border-radius: 999px;
  border: 1px solid var(--line); color: var(--muted); }
.done .pill { color: var(--done); border-color: currentColor; }
.current .pill { color: var(--accent); border-color: currentColor; background: var(--accent-soft); }
.outcome { margin: 4px 0 0; color: var(--muted); }
.gate { display: inline-flex; align-items: center; gap: 8px; margin-top: 12px; padding: 10px 14px; background: var(--surface);
  border: 1px solid var(--line); border-radius: 10px; color: var(--accent); font-weight: 600; text-decoration: none; }
.gate:hover { border-color: var(--accent); }
.gate:focus-visible, .links a:focus-visible { outline: 3px solid var(--accent); outline-offset: 2px; }
.gate::after { content: "\\2192"; }
.log { display: flex; flex-direction: column; margin: 0; padding: 0; list-style: none; border-top: 1px solid var(--line); }
.log li { display: grid; grid-template-columns: 4.5rem minmax(0, 1fr); gap: 4px 16px; padding: 14px 0; border-bottom: 1px solid var(--line); }
.rev { font: 600 0.9rem var(--font-display); font-variant-numeric: tabular-nums; }
.date { color: var(--muted); font-size: 0.82rem; font-variant-numeric: tabular-nums; }
.log p { margin: 0; grid-column: 2; }
.links { display: flex; flex-wrap: wrap; gap: 10px; }
.links a { padding: 10px 16px; border: 1px solid var(--line); border-radius: 10px; background: var(--surface);
  color: var(--fg); font-weight: 600; text-decoration: none; }
.links a:hover { border-color: var(--accent); color: var(--accent); }
@media (max-width: 480px) { .log li { grid-template-columns: minmax(0, 1fr); } .log p { grid-column: 1; } }
@media (prefers-reduced-motion: no-preference) { .gate, .links a { transition: border-color .15s, color .15s; } }
"""


def esc(v):
    return html.escape(str(v), quote=True)


def text(v):
    return v.strip() if isinstance(v, str) and v.strip() else ""


def safe_url(u):
    u = text(u)
    return u if u.startswith(("https://", "http://", "#")) else ""


def render(plan):
    s = plan.get("strings") or {}
    title = text(plan.get("title"))
    out = ([f"<title>{esc(title)}</title>"] if title else []) + [
           '<meta name="claude:viewport-fit-sides" content="cover">',
           '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;600&family=Space+Grotesk:wght@500;600;700&display=swap">',
           f"<style>{CSS}</style>", '<main class="wrap">']
    if title or text(plan.get("subtitle")):
        out.append("<header>")
        if title:
            out.append(f"<h1>{esc(title)}</h1>")
        if text(plan.get("subtitle")):
            out.append(f'<p class="sub">{esc(plan["subtitle"])}</p>')
        out.append("</header>")
    stages = plan.get("stages") or []
    if stages:
        out.append("<section>")
        if text(s.get("timeline")):
            out.append(f"<h2>{esc(s['timeline'])}</h2>")
        out.append('<ol class="rail">')
        for i, st in enumerate(stages):
            status = st.get("status") if st.get("status") in STATUSES else "next"
            label = text(s.get(status))
            aria = ' aria-current="step"' if status == "current" else ""
            out.append(f'<li class="stage {status}"{aria}><span class="node" aria-hidden="true">{i}</span><div>')
            out.append('<div class="head">')
            if text(st.get("name")):
                out.append(f'<span class="name">{esc(st["name"])}</span>')
            if label:
                out.append(f'<span class="pill">{esc(label)}</span>')
            out.append("</div>")
            if text(st.get("outcome")):
                out.append(f'<p class="outcome">{esc(st["outcome"])}</p>')
            url, glabel = safe_url(st.get("gate_url")), text(s.get("gate"))
            if url and glabel:
                out.append(f'<a class="gate" href="{esc(url)}">{esc(glabel)}</a>')
            out.append("</div></li>")
        out.append("</ol></section>")
    revs = [r for r in plan.get("revisions") or [] if text(r.get("text"))]
    if revs:
        out.append("<section>")
        if text(s.get("revisions")):
            out.append(f"<h2>{esc(s['revisions'])}</h2>")
        out.append('<ul class="log">')
        for r in revs:
            out.append("<li>")
            if text(r.get("rev")):
                out.append(f'<span class="rev">{esc(r["rev"])}</span>')
            if text(r.get("date")):
                out.append(f'<span class="date">{esc(r["date"])}</span>')
            out.append(f"<p>{esc(r['text'])}</p></li>")
        out.append("</ul></section>")
    links = [(text(l.get("label")), safe_url(l.get("url"))) for l in plan.get("links") or []]
    links = [(a, b) for a, b in links if a and b]
    if links:
        out.append("<section>")
        if text(s.get("links")):
            out.append(f"<h2>{esc(s['links'])}</h2>")
        out.append('<div class="links">' + "".join(f'<a href="{esc(u)}">{esc(l)}</a>' for l, u in links) + "</div></section>")
    out.append("</main>")
    return "\n".join(out) + "\n"


def main(argv=None):
    p = argparse.ArgumentParser(description="render the logo-studio plan page")
    p.add_argument("plan")
    p.add_argument("--out", required=True)
    try:
        a = p.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    try:
        plan = json.loads(Path(a.plan).read_text(encoding="utf-8"))
        if not isinstance(plan, dict):
            raise ValueError("top level must be an object")
        page = render(plan)
        Path(a.out).write_text(page, encoding="utf-8")
    except (OSError, ValueError, AttributeError) as e:
        print(f"planpage.py: {e}", file=sys.stderr)
        return 2
    print(a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
