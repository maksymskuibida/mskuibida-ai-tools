#!/usr/bin/env python3
"""Build a self-contained HTML deck (publishable as a claude.ai artifact) from a SPEC.json.

Usage:
  deck.py SPEC.json --out deck.html [--standalone] [--verbose]

SPEC top-level keys (paths relative to the spec file):
  title    page <title> (required)
  lang     language code for the lang attribute (default "en" attribute only; no copy is added)
  accent   optional #hex accent colour (light theme); accentDark for the dark theme
  ui       optional aria-labels {"prev", "next", "theme"}; left out when absent (buttons are icon-only)
  slides   [{"title", "text", "images": [paths], "layout": "hero|grid|split"}]  text: blank line = new paragraph

Images are embedded as data URIs, downscaled to at most 1600 px (JPEG when opaque, PNG when transparent);
the total is kept under 12 MB where possible and a warning is printed above it.
Desktop: one slide at a time, arrow keys / swipe / buttons. Phones: plain vertical scroll.
Default output is the artifact page body (starts with <title>); --standalone wraps it in a full HTML document.
Exit 0 ok, 2 bad input.
"""
import argparse
import base64
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _brandkit as bk  # noqa: E402
from PIL import Image  # noqa: E402

LIMIT = 12 * 1024 * 1024
LAYOUTS = ("hero", "grid", "split")
PASSES = ((1600, 82), (1400, 72), (1200, 64), (1000, 56))


def encode(path, max_dim, q):
    try:
        im = Image.open(path)
        im.load()
    except Exception as exc:  # noqa: BLE001
        bk.die(f"cannot read image {path}: {exc}")
    if im.format == "MPO":
        im = im.convert("RGB")
    if max(im.size) > max_dim:
        im.thumbnail((max_dim, max_dim), Image.LANCZOS)
    has_alpha = im.mode in ("RGBA", "LA") or (im.mode == "P" and "transparency" in im.info)
    b = io.BytesIO()
    if has_alpha:
        im.convert("RGBA").save(b, "PNG", optimize=True)
        mime = "image/png"
    else:
        im.convert("RGB").save(b, "JPEG", quality=q, optimize=True, progressive=True)
        mime = "image/jpeg"
    return mime, base64.b64encode(b.getvalue()).decode(), im.size


def para_html(text):
    return "".join(f"<p>{bk.xml(p.strip()).replace(chr(10), '<br>')}</p>"
                   for p in re.split(r"\n\s*\n", text or "") if p.strip())


CSS = """
:root {
  /* layout: one slide per screen on desktop, a plain scroll on phones; type pairs a display grotesque with Inter */
  --bg: #F1F2F4; --surface: #FFFFFF; --fg: #0E1013; --muted: #596070; --line: #D9DCE2; --accent: @ACCENT@;
  --on-media: #FFFFFF; --scrim: rgba(8, 9, 12, .62);
  --display: "Bricolage Grotesque", "Avenir Next", "Segoe UI", system-ui, sans-serif;
  --body: "Inter", system-ui, -apple-system, "Segoe UI", sans-serif;
  padding-top: env(safe-area-inset-top, 0px); padding-bottom: env(safe-area-inset-bottom, 0px);
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #0B0C0F; --surface: #15171C; --fg: #ECEEF2; --muted: #9BA2B0; --line: #2A2D35; --accent: @ACCENTD@; color-scheme: dark; } }
:root[data-theme="dark"] {
  --bg: #0B0C0F; --surface: #15171C; --fg: #ECEEF2; --muted: #9BA2B0; --line: #2A2D35; --accent: @ACCENTD@; color-scheme: dark; }
* { box-sizing: border-box; }
html, body { margin: 0; }
body { background: var(--bg); color: var(--fg); font: 17px/1.55 var(--body); -webkit-font-smoothing: antialiased; }
.deck-root { padding-left: max(16px, env(safe-area-inset-left, 0px)); padding-right: max(16px, env(safe-area-inset-right, 0px)); }
h1, h2 { font-family: var(--display); line-height: 1.04; letter-spacing: -.02em; text-wrap: balance; margin: 0; }
.slide { padding-block: 40px; display: grid; gap: 22px; min-width: 0; border-bottom: 1px solid var(--line); }
.slide h2 { font-size: clamp(30px, 8vw, 54px); }
.slide .copy { display: grid; gap: 14px; align-content: start; min-width: 0; max-width: 62ch; }
.slide p { margin: 0; color: var(--muted); font-size: clamp(17px, 2.2vw, 21px); }
.imgs { display: grid; gap: 12px; min-width: 0; }
.imgs figure { margin: 0; background: var(--surface); border-radius: 14px; overflow: hidden; border: 1px solid var(--line); }
.imgs img { display: block; width: 100%; height: auto; max-width: 100%; }
.slide.hero .media { position: relative; border-radius: 18px; overflow: hidden; background: #000; }
.slide.hero .media img { display: block; width: 100%; height: auto; }
.slide.hero .media .copy { position: absolute; inset: auto 0 0 0; padding: 28px 22px 22px; max-width: none; background: linear-gradient(transparent, var(--scrim)); }
.slide.hero .media h2, .slide.hero .media p { color: var(--on-media); }
.slide.hero.noimg h2 { font-size: clamp(40px, 11vw, 96px); }
.slide.hero.noimg { padding-block: 72px; }
.slide .mark { width: 36px; height: 4px; border-radius: 2px; background: var(--accent); }
.ctl { position: fixed; z-index: 20; display: none; align-items: center; gap: 8px;
  right: calc(16px + env(safe-area-inset-right, 0px)); bottom: calc(14px + env(safe-area-inset-bottom, 0px)); }
.ctl button, .theme { appearance: none; border: 1px solid var(--line); background: var(--surface); color: var(--fg); width: 42px; height: 42px;
  border-radius: 50%; display: grid; place-items: center; cursor: pointer; padding: 0; }
.ctl button:hover, .theme:hover { border-color: var(--accent); }
.ctl button:focus-visible, .theme:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; }
.ctl svg, .theme svg { width: 18px; height: 18px; fill: none; stroke: currentColor; stroke-width: 2; stroke-linecap: round; stroke-linejoin: round; }
.count { font: 600 13px var(--body); color: var(--muted); font-variant-numeric: tabular-nums; min-width: 4.5em; text-align: center; }
.theme { position: fixed; z-index: 20; top: calc(12px + env(safe-area-inset-top, 0px)); right: calc(16px + env(safe-area-inset-right, 0px)); }
.bar { position: fixed; left: 0; top: 0; height: 3px; background: var(--accent); width: 0; z-index: 30; transition: width .3s; display: none; }
body.deck { overflow: hidden; height: 100%; }
.deck .deck-root { position: fixed; inset: 0; padding: 0; }
.deck .slide { position: absolute; inset: 0; border: 0; padding: 56px max(56px, env(safe-area-inset-right, 0px)) 72px max(56px, env(safe-area-inset-left, 0px));
  align-content: center; opacity: 0; visibility: hidden; transform: translateY(10px); transition: opacity .35s, transform .35s, visibility 0s .35s; overflow: hidden; }
.deck .slide.on { opacity: 1; visibility: visible; transform: none; transition-delay: 0s; }
.deck .ctl, .deck .bar { display: flex; }
.deck .slide h2 { font-size: clamp(34px, 5.2vw, 72px); }
.deck .slide.split { grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: 56px; align-items: center; }
.deck .slide.split .imgs { max-height: calc(100vh - 150px); align-content: center; }
.deck .slide.split .imgs img, .deck .slide.grid .imgs img { max-height: calc(100vh - 170px); object-fit: contain; }
.deck .slide.grid { grid-template-rows: auto minmax(0, 1fr); }
.deck .slide.grid .imgs { align-content: center; }
.deck .slide.hero { padding: 0; }
.deck .slide.hero .media { position: absolute; inset: 0; border-radius: 0; }
.deck .slide.hero .media img { width: 100%; height: 100%; object-fit: cover; }
.deck .slide.hero .media .copy { padding: 64px max(56px, env(safe-area-inset-left, 0px)) 84px; }
.deck .slide.hero.noimg { padding: 56px max(56px, env(safe-area-inset-left, 0px)); align-content: end; }
@media (min-width: 720px) { .slide.split { grid-template-columns: minmax(0, 5fr) minmax(0, 7fr); gap: 40px; align-items: center; }
  .imgs.n2 { grid-template-columns: 1fr 1fr; } .imgs.n3 { grid-template-columns: repeat(3, 1fr); } .imgs.n4 { grid-template-columns: 1fr 1fr; }
  .slide.grid .imgs.n3 { grid-template-columns: repeat(3, 1fr); } .imgs.nm { grid-template-columns: repeat(auto-fill, minmax(220px, 1fr)); } }
@media (prefers-reduced-motion: reduce) { .deck .slide, .bar { transition: none; } }
"""

ICON_PREV = '<svg viewBox="0 0 24 24"><path d="M15 5l-7 7 7 7"/></svg>'
ICON_NEXT = '<svg viewBox="0 0 24 24"><path d="M9 5l7 7-7 7"/></svg>'
ICON_THEME = '<svg viewBox="0 0 24 24"><circle cx="12" cy="12" r="8"/><path d="M12 4v16" /></svg>'

JS = """
(function () {
  var slides = Array.prototype.slice.call(document.querySelectorAll('.slide'));
  var n = slides.length, cur = 0;
  var mq = window.matchMedia('(min-width: 820px) and (min-height: 520px)');
  var count = document.getElementById('count'), bar = document.getElementById('bar');
  function show(i, fromHash) {
    cur = Math.max(0, Math.min(n - 1, i));
    slides.forEach(function (s, k) { s.classList.toggle('on', k === cur); s.setAttribute('aria-hidden', document.body.classList.contains('deck') && k !== cur ? 'true' : 'false'); });
    if (count) count.textContent = (cur + 1) + ' / ' + n;
    if (bar) bar.style.width = (n > 1 ? cur / (n - 1) * 100 : 100) + '%';
    if (!fromHash && document.body.classList.contains('deck')) { try { history.replaceState(null, '', '#s' + (cur + 1)); } catch (e) {} }
  }
  function fromHash() { var m = /^#s(\\d+)$/.exec(location.hash); return m ? parseInt(m[1], 10) - 1 : 0; }
  function mode() { document.body.classList.toggle('deck', mq.matches); show(mq.matches ? fromHash() : cur, true); }
  document.addEventListener('keydown', function (e) {
    if (!document.body.classList.contains('deck') || e.metaKey || e.ctrlKey || e.altKey) return;
    var k = e.key;
    if (k === 'ArrowRight' || k === 'ArrowDown' || k === 'PageDown' || k === ' ') { e.preventDefault(); show(cur + 1); }
    else if (k === 'ArrowLeft' || k === 'ArrowUp' || k === 'PageUp') { e.preventDefault(); show(cur - 1); }
    else if (k === 'Home') { show(0); } else if (k === 'End') { show(n - 1); }
  });
  var x0 = null, y0 = null;
  document.addEventListener('touchstart', function (e) { x0 = e.touches[0].clientX; y0 = e.touches[0].clientY; }, { passive: true });
  document.addEventListener('touchend', function (e) {
    if (x0 === null || !document.body.classList.contains('deck')) return;
    var dx = e.changedTouches[0].clientX - x0, dy = e.changedTouches[0].clientY - y0; x0 = null;
    if (Math.abs(dx) > 50 && Math.abs(dx) > Math.abs(dy) * 1.5) show(cur + (dx < 0 ? 1 : -1));
  }, { passive: true });
  var p = document.getElementById('prev'), nx = document.getElementById('next');
  if (p) p.addEventListener('click', function () { show(cur - 1); });
  if (nx) nx.addEventListener('click', function () { show(cur + 1); });
  window.addEventListener('hashchange', function () { if (document.body.classList.contains('deck')) show(fromHash(), true); });
  if (mq.addEventListener) mq.addEventListener('change', mode); else if (mq.addListener) mq.addListener(mode);
  var t = document.getElementById('theme');
  if (t) t.addEventListener('click', function () {
    var r = document.documentElement, dark = r.getAttribute('data-theme') === 'dark' ||
      (!r.getAttribute('data-theme') && window.matchMedia('(prefers-color-scheme: dark)').matches);
    r.setAttribute('data-theme', dark ? 'light' : 'dark');
  });
  mode();
})();
"""


def slide_html(i, s, imgs):
    layout = s.get("layout") if s.get("layout") in LAYOUTS else ("hero" if i == 0 and imgs else "split" if len(imgs) == 1 else "grid" if imgs else "hero")
    if s.get("layout") and s["layout"] not in LAYOUTS:
        bk.die(f"slide {i + 1}: layout must be one of {', '.join(LAYOUTS)}")
    title = f"<h2>{bk.xml(s['title'])}</h2>" if s.get("title") else ""
    text = para_html(s.get("text"))
    copy = f'<div class="copy">{title}{text}</div>' if (title or text) else ""
    figs = "".join(f'<figure><img src="data:{m};base64,{d}" width="{w}" height="{h}" alt="" loading="eager"></figure>'
                   for (m, d, (w, h)) in imgs)
    n = len(imgs)
    cls = f"imgs n{n if n in (2, 3, 4) else 'm' if n > 4 else 1}"
    if layout == "hero":
        if imgs:
            m, d, (w, h) = imgs[0]
            body = f'<div class="media"><img src="data:{m};base64,{d}" width="{w}" height="{h}" alt="">{copy}</div>'
            extra = f'<div class="{cls}" style="margin-top:12px">' + "".join(
                f'<figure><img src="data:{m2};base64,{d2}" width="{w2}" height="{h2}" alt=""></figure>' for (m2, d2, (w2, h2)) in imgs[1:]) + "</div>" if n > 1 else ""
            return f'<section class="slide hero" id="s{i + 1}">{body}{extra}</section>'
        return f'<section class="slide hero noimg" id="s{i + 1}"><div class="mark"></div>{copy}</section>'
    return f'<section class="slide {layout}" id="s{i + 1}">{copy}<div class="{cls}">{figs}</div></section>'


def main():
    ap = argparse.ArgumentParser(description="Build a self-contained HTML deck from a SPEC.json (see module docstring).")
    ap.add_argument("spec")
    ap.add_argument("--out", required=True, help="output HTML file")
    ap.add_argument("--standalone", action="store_true", help="wrap in a full HTML document (default: artifact page body)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    spec, base = bk.load_spec(a.spec)
    title = spec.get("title")
    slides = spec.get("slides")
    if not title or not isinstance(title, str):
        bk.die("spec.title is required")
    if not isinstance(slides, list) or not slides:
        bk.die("spec.slides must be a non-empty list")
    lang = spec.get("lang") or "en"
    if not re.fullmatch(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*", str(lang)):
        bk.die("spec.lang is not a language code")
    accent = bk.hexcol(spec.get("accent"), "#2F4BFF")
    accent_dark = bk.hexcol(spec.get("accentDark")) or (accent if spec.get("accent") and bk.luminance(accent) > 0.2 else "#93A4FF")
    paths = []
    for i, s in enumerate(slides):
        if not isinstance(s, dict):
            bk.die(f"slide {i + 1} must be an object")
        ps = []
        for p in s.get("images") or []:
            full = bk.resolve(base, p)
            if not os.path.isfile(full):
                bk.die(f"slide {i + 1}: image not found: {full}")
            ps.append(full)
        paths.append(ps)
    for dim, q in PASSES:
        enc = [[encode(p, dim, q) for p in ps] for ps in paths]
        total = sum(len(d) for sl in enc for (_, d, _) in sl) * 3 // 4
        if total <= LIMIT:
            break
    else:
        bk.warn(f"embedded images total {total / 1048576:.1f} MB (limit 12 MB); use fewer or smaller images")
    parts = [slide_html(i, s, enc[i]) for i, s in enumerate(slides)]
    ui = spec.get("ui") or {}
    lab = lambda k: f' aria-label="{bk.xml(ui[k])}"' if ui.get(k) else ""  # noqa: E731
    css = CSS.replace("@ACCENT@", accent).replace("@ACCENTD@", accent_dark)
    fonts = ('<link rel="preconnect" href="https://fonts.googleapis.com">'
             '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
             '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,600;12..96,800'
             '&family=Inter:wght@400;600&display=swap">')
    body = (f'<div class="deck-root" lang="{bk.xml(lang)}">{"".join(parts)}</div><div class="bar" id="bar"></div>'
            f'<button class="theme" id="theme" type="button"{lab("theme")}>{ICON_THEME}</button>'
            f'<div class="ctl"><button id="prev" type="button"{lab("prev")}>{ICON_PREV}</button><span class="count" id="count"></span>'
            f'<button id="next" type="button"{lab("next")}>{ICON_NEXT}</button></div>')
    head = (f'<title>{bk.xml(title)}</title>\n<meta name="claude:viewport-fit-sides" content="cover">\n{fonts}\n<style>{css}</style>\n')
    page = head + body + f"\n<script>document.documentElement.lang={json.dumps(lang)};{JS}</script>\n"
    if a.standalone:
        page = (f'<!doctype html>\n<html lang="{bk.xml(lang)}"><head><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width, initial-scale=1, viewport-fit=cover">\n'
                + head + "</head><body>" + body + f"\n<script>{JS}</script></body></html>\n")
    out = os.path.abspath(a.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "w", encoding="utf-8") as fh:
        fh.write(page)
    print(out)
    if a.verbose:
        print(f"{len(slides)} slides, {len(page) / 1048576:.1f} MB", file=sys.stderr)


if __name__ == "__main__":
    main()
