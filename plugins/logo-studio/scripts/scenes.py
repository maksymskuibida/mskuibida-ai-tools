#!/usr/bin/env python3
"""Render real-world mockup scenes (PNG, 2x) for a logo from a SPEC.json.

Usage:
  scenes.py SPEC.json --out DIR [--scale 2] [--verbose]

SPEC top-level keys (paths relative to the spec file):
  logos        {"lockupLight": svg|png (lockup for light grounds), "lockupDark": (for dark grounds),
                "symbol": svg|png, "symbolDark": optional, "appIcon": png|svg, "favicon": svg|png}
               at least one logo is required; missing ones fall back to the others.
  colors       {"ink", "paper", "brand", "accent"} hex values; neutral defaults when absent
  screenshots  {"website": png, "app": png, ...}  real product images; never replaced by invented UI
  texts        {"name", "url", "title", "headline", "subline", "tagline", "person", "role", "email",
                "phone", "address", "post", "subject", "deckTitle", "deckSubtitle"}
               a missing text is drawn as a blank shape; nothing is ever filled in for you
  font         CSS font stack used for scene text (default sans-serif)
  scenes       list from the catalogue below (default: all)

Catalogue: website-hero launcher browser-tab business-card social-avatar social-post
           email-signature sticker signage deck-cover
Output: DIR/<scene>.png (base size x --scale), one absolute path per line.
Exit 0 ok, 2 bad input or rsvg-convert missing (brew install librsvg).
"""
import argparse
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _brandkit as bk  # noqa: E402

SHADOW = ('<filter id="sh" x="-20%" y="-20%" width="140%" height="150%">'
          '<feDropShadow dx="0" dy="14" stdDeviation="20" flood-color="#000" flood-opacity=".22"/></filter>'
          '<filter id="sh2" x="-20%" y="-20%" width="140%" height="150%">'
          '<feDropShadow dx="0" dy="5" stdDeviation="7" flood-color="#000" flood-opacity=".25"/></filter>')


class Ctx:
    def __init__(self, spec, base):
        c = spec.get("colors") or {}
        g = lambda k, d: bk.hexcol(c.get(k)) or d  # noqa: E731
        self.ink = g("ink", "#14161A")
        self.paper = g("paper", "#FFFFFF")
        self.brand = g("brand", self.ink)
        self.accent = g("accent", self.brand)
        self.surface = bk.mix(self.paper, self.ink, 0.05)
        self.ground = bk.mix(self.paper, self.ink, 0.12)
        self.line = bk.mix(self.paper, self.ink, 0.16)
        self.muted = bk.mix(self.paper, self.ink, 0.55)
        font = str(spec.get("font") or "sans-serif")
        self.font = font if re.fullmatch(r"[\w ,'\-]+", font) else "sans-serif"
        self.tx = {k: str(v) for k, v in (spec.get("texts") or {}).items() if v not in (None, "")}
        lg = spec.get("logos") or {}
        self.L = {k: bk.Asset.load(base, lg.get(k)) for k in
                  ("lockupLight", "lockupDark", "symbol", "symbolDark", "appIcon", "favicon")}
        if not any(self.L.values()):
            bk.die("spec.logos needs at least one logo file")
        self.shots = {k: bk.Asset.load(base, v) for k, v in (spec.get("screenshots") or {}).items()}
        self._id = 0

    def uid(self, p="c"):
        self._id += 1
        return f"{p}{self._id}"

    # logo selection by the ground it sits on
    def lockup(self, ground):
        d = bk.is_dark(ground)
        order = ("lockupDark", "lockupLight") if d else ("lockupLight", "lockupDark")
        return self._first(order + ("symbolDark", "symbol") if d else order + ("symbol", "symbolDark"))

    def symbol(self, ground):
        d = bk.is_dark(ground)
        order = ("symbolDark", "symbol") if d else ("symbol", "symbolDark")
        return self._first(order + (("lockupDark", "lockupLight") if d else ("lockupLight", "lockupDark")))

    def app_icon(self):
        return self.L["appIcon"]

    def _first(self, keys):
        for k in keys:
            if self.L.get(k):
                return self.L[k]


# ------------------------------------------------------------ drawing helpers

def R(x, y, w, h, fill, r=0, extra=""):
    return f'<rect x="{bk.fmt(x)}" y="{bk.fmt(y)}" width="{bk.fmt(w)}" height="{bk.fmt(h)}" rx="{bk.fmt(r)}" fill="{fill}" {extra}/>'


def C(cx, cy, r, fill, extra=""):
    return f'<circle cx="{bk.fmt(cx)}" cy="{bk.fmt(cy)}" r="{bk.fmt(r)}" fill="{fill}" {extra}/>'


def T(cx, x, y, s, size, fill, weight=400, anchor="start"):
    if not s:
        return ""
    return (f'<text x="{bk.fmt(x)}" y="{bk.fmt(y)}" font-family="{cx.font}" font-size="{size}" '
            f'font-weight="{weight}" fill="{fill}" text-anchor="{anchor}">{bk.xml(s)}</text>')


def line(cx, x, y, key, size, fill, weight=400, bar_w=None, bar_fill=None, anchor="start"):
    """Text from spec.texts[key]; blank bar of similar footprint when absent."""
    s = cx.tx.get(key)
    if s:
        return T(cx, x, y, s, size, fill, weight, anchor)
    w = bar_w or size * 8
    bx = x if anchor == "start" else (x - w / 2 if anchor == "middle" else x - w)
    return R(bx, y - size * 0.8, w, size * 0.6, bar_fill or bk.mix(fill, cx.paper, 0.6), size * 0.3)


def wrap(s, max_chars):
    words, lines, cur = s.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > max_chars:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    return lines + ([cur] if cur else [])


def para(cx, x, y, s, size, fill, max_chars, lh=1.35, weight=400):
    return "".join(T(cx, x, y + i * size * lh, ln, size, fill, weight) for i, ln in enumerate(wrap(s, max_chars)))


def asset(a, cx_, cy_, bw, bh):
    return a.place_fit(cx_, cy_, bw, bh) if a else ""


def clip_image(cx, a, x, y, w, h, r=0, par="xMidYMid slice"):
    cid = cx.uid("clip")
    return (f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}"/></clipPath>'
            f'<g clip-path="url(#{cid})">{a.embed(x, y, w, h, par)}</g>')


def brand_tile(cx, x, y, s, r, ground=None):
    """The app icon, or the symbol on a brand tile when no app icon file was supplied."""
    ic = cx.app_icon()
    if ic:
        cid = cx.uid("ic")
        return (f'<clipPath id="{cid}"><rect x="{x}" y="{y}" width="{s}" height="{s}" rx="{r}"/></clipPath>'
                f'<g clip-path="url(#{cid})">{ic.embed(x, y, s, s)}</g>')
    return R(x, y, s, s, cx.brand, r) + asset(cx.symbol(cx.brand), x + s / 2, y + s / 2, s * 0.58, s * 0.58)


# ------------------------------------------------------------ scenes (return w, h, body)

def website_hero(cx):
    W, H = 1600, 1000
    p = [R(0, 0, W, H, cx.ground),
         R(80, 60, 1440, 880, cx.paper, 18, 'filter="url(#sh)"'),
         R(80, 60, 1440, 56, cx.surface, 18), R(80, 100, 1440, 16, cx.surface),
         C(112, 88, 7, cx.line), C(136, 88, 7, cx.line), C(160, 88, 7, cx.line),
         R(200, 72, 1000, 32, cx.paper, 16),
         line(cx, 222, 94, "url", 16, cx.muted, 400, 220)]
    shot = cx.shots.get("website")
    if shot:
        p.append(clip_image(cx, shot, 80, 116, 1440, 824, 0, "xMidYMin slice"))
        return W, H, "".join(p)
    p += [R(80, 116, 1440, 80, cx.paper), R(80, 195, 1440, 1.5, cx.line),
          asset(cx.lockup(cx.paper), 280, 156, 280, 52)]
    for i in range(4):
        p.append(R(940 + i * 120, 150, 90, 12, cx.line, 6))
    p.append(R(1340, 138, 130, 38, cx.accent, 19))
    p.append(line(cx, 150, 360, "headline", 60, cx.ink, 700, 520))
    if not cx.tx.get("headline"):
        p.append(R(150, 400, 420, 40, cx.ink, 8, 'opacity=".85"'))
    p.append(para(cx, 150, 470, cx.tx["subline"], 24, cx.muted, 44) if cx.tx.get("subline") else
             "".join(R(150, 480 + i * 34, 560 - i * 90, 16, cx.line, 8) for i in range(3)))
    p.append(R(150, 620, 200, 58, cx.accent, 29))
    p.append(R(370, 620, 200, 58, cx.paper, 29, f'stroke="{cx.line}" stroke-width="2"'))
    app = cx.shots.get("app")
    if app:
        ph_h = 640
        ph_w = ph_h * app.aspect + 30
        px = 1010
        p += [R(px, 250, ph_w, ph_h + 30, cx.ink, 44, 'filter="url(#sh)"'),
              clip_image(cx, app, px + 15, 265, ph_w - 30, ph_h, 30)]
    else:
        p += [R(860, 250, 560, 640, cx.surface, 24),
              C(1140, 470, 110, cx.line),
              R(920, 740, 440, 22, cx.line, 11), R(980, 786, 320, 22, cx.line, 11)]
    return W, H, "".join(p)


def launcher(cx):
    W, H = 1000, 1700
    bgc = bk.mix(cx.brand, cx.ink, 0.55) if not bk.is_dark(cx.brand) else bk.mix(cx.brand, cx.paper, 0.15)
    wall = (f'<linearGradient id="wall" x1="0" y1="0" x2="0.4" y2="1"><stop offset="0" stop-color="{bk.mix(bgc, cx.paper, 0.2)}"/>'
            f'<stop offset="1" stop-color="{bk.mix(bgc, cx.ink, 0.5)}"/></linearGradient>')
    p = [wall, R(0, 0, W, H, cx.ground),
         R(120, 70, 760, 1560, cx.ink, 110, 'filter="url(#sh)"'),
         R(138, 88, 724, 1524, "url(#wall)", 94),
         R(420, 112, 160, 44, cx.ink, 22),
         R(180, 150, 90, 16, "#FFFFFF", 8, 'opacity=".7"'), R(730, 150, 90, 16, "#FFFFFF", 8, 'opacity=".7"'),
         R(330, 260, 340, 56, "#FFFFFF", 28, 'opacity=".35"')]
    gx, gy, step = 215, 420, 175
    slot = (1, 2)  # column, row of the brand icon
    for r in range(5):
        for c in range(4):
            x, y = 205 + c * 170, gy + r * 230
            if (c, r) == slot:
                p.append(brand_tile(cx, x, y, 130, 30))
                p.append(line(cx, x + 65, y + 172, "name", 24, "#FFFFFF", 600, 100, "#FFFFFF", "middle"))
            else:
                p.append(R(x, y, 130, 130, "#FFFFFF", 30, 'opacity=".22"'))
                p.append(R(x + 25, y + 152, 80, 14, "#FFFFFF", 7, 'opacity=".4"'))
    p.append(R(175, 1500, 650, 120, "#FFFFFF", 56, 'opacity=".2"'))
    for c in range(4):
        p.append(R(205 + c * 155, 1520, 100, 100 * 0.8, "#FFFFFF", 26, 'opacity=".35"'))
    p.append(R(400, 1590, 200, 8, "#FFFFFF", 4, 'opacity=".8"'))
    return W, H, "".join(p)


def browser_tab(cx):
    W, H = 1600, 640
    fav = cx.L["favicon"] or cx.app_icon() or cx.symbol(cx.paper)
    p = [R(0, 0, W, H, cx.ground)]
    for i, (frame, tab, fg) in enumerate((("#DEE1E6", "#FFFFFF", "#202124"), ("#202124", "#35363A", "#E8EAED"))):
        y = 60 + i * 290
        p.append(R(100, y, 1400, 250, frame, 20, 'filter="url(#sh2)"'))
        for k, (x, w) in enumerate(((130, 340), (490, 300))):
            fill = tab if k == 0 else frame
            p.append(f'<path d="M{x} {y+60} V{y+34} Q{x} {y+22} {x+12} {y+22} H{x+w-12} Q{x+w} {y+22} {x+w} {y+34} V{y+60} Z" fill="{fill}"/>')
        p.append(R(100, y + 60, 1400, 56, tab))
        p.append(fav.embed(152, y + 31, 16, 16))
        p.append(line(cx, 180, y + 45, "title", 14, fg, 400, 170, bk.mix(fg, tab, 0.7)))
        p.append(R(532, y + 36, 14, 14, bk.mix(fg, frame, 0.6), 7))
        p.append(R(556, y + 38, 120, 10, bk.mix(fg, frame, 0.7), 5))
        p.append(R(130, y + 70, 900, 30, bk.mix(fg, tab, 0.9), 15))
        # enlarged copies at 32 px (hinted view) and 64 px
        p.append(fav.embed(1100, y + 140, 32, 32))
        p.append(fav.embed(1180, y + 124, 64, 64))
        p.append(fav.embed(1280, y + 92, 96, 96))
        p.append(R(130, y + 140, 700, 18, bk.mix(fg, tab, 0.88), 9))
        p.append(R(130, y + 176, 520, 18, bk.mix(fg, tab, 0.92), 9))
    return W, H, "".join(p)


def business_card(cx):
    W, H = 1800, 1100
    cw, ch = 680, 440
    front = [R(0, 0, cw, ch, cx.paper, 10, 'filter="url(#sh2)"'), asset(cx.lockup(cx.paper), cw / 2, ch / 2, cw * 0.6, ch * 0.34)]
    back_bg = cx.brand
    fg = "#FFFFFF" if bk.is_dark(back_bg) else cx.ink
    back = [R(0, 0, cw, ch, back_bg, 10, 'filter="url(#sh2)"'), asset(cx.symbol(back_bg), 90, 84, 80, 80),
            line(cx, 50, 250, "person", 32, fg, 700, 260),
            line(cx, 50, 290, "role", 20, fg, 400, 200)]
    for i, k in enumerate(("email", "phone", "url", "address")):
        back.append(line(cx, 50, 340 + i * 26, k, 17, fg, 400, 220 - i * 20))
    return W, H, (R(0, 0, W, H, cx.ground) + f'<g transform="translate(190 330) rotate(-5 {cw/2} {ch/2})">{"".join(front)}</g>'
                  + f'<g transform="translate(930 260) rotate(4 {cw/2} {ch/2})">{"".join(back)}</g>')


def social_avatar(cx):
    W, H = 1400, 800
    p = [R(0, 0, W, H, cx.ground), R(100, 60, 1200, 680, cx.paper, 24, 'filter="url(#sh)"'),
         R(100, 60, 1200, 220, bk.mix(cx.brand, cx.paper, 0.75), 24), R(100, 200, 1200, 80, bk.mix(cx.brand, cx.paper, 0.75)),
         C(300, 300, 130, cx.paper), C(300, 300, 120, cx.brand),
         asset(cx.symbol(cx.brand), 300, 300, 140, 140),
         line(cx, 460, 330, "name", 44, cx.ink, 700, 340), line(cx, 460, 380, "tagline", 24, cx.muted, 400, 420)]
    p += [R(460, 430, 160, 52, cx.accent, 26), R(640, 430, 160, 52, cx.surface, 26)]
    for i, d in enumerate((120, 72, 40)):
        x = 960 + i * 140 - (0 if i else 0)
        p += [C(x, 600, d / 2, cx.brand), asset(cx.symbol(cx.brand), x, 600, d * 0.58, d * 0.58)]
    return W, H, "".join(p)


def social_post(cx):
    W, H = 1200, 1200
    p = [R(0, 0, W, H, cx.ground), R(70, 70, 1060, 1060, cx.paper, 28, 'filter="url(#sh)"'),
         C(150, 160, 44, cx.brand), asset(cx.symbol(cx.brand), 150, 160, 52, 52),
         line(cx, 220, 155, "name", 28, cx.ink, 700, 260), R(220, 172, 150, 14, cx.line, 7),
         R(100, 240, 1000, 620, cx.brand, 18), asset(cx.lockup(cx.brand), 600, 550, 560, 280)]
    cap = cx.tx.get("post")
    p.append(para(cx, 100, 920, cap, 28, cx.ink, 62) if cap else
              "".join(R(100, 905 + i * 40, 900 - i * 160, 18, cx.line, 9) for i in range(3)))
    for i in range(3):
        p.append(C(116 + i * 70, 1068, 20, "none", f'stroke="{cx.muted}" stroke-width="3"'))
    return W, H, "".join(p)


def email_signature(cx):
    W, H = 1600, 900
    p = [R(0, 0, W, H, cx.ground), R(120, 70, 1360, 760, cx.paper, 20, 'filter="url(#sh)"'),
         R(120, 70, 1360, 90, cx.surface, 20), R(120, 130, 1360, 30, cx.surface),
         C(170, 115, 22, cx.line), line(cx, 215, 124, "subject", 26, cx.ink, 700, 420)]
    for i in range(5):
        p.append(R(170, 220 + i * 40, 1100 - (i % 3) * 140, 16, cx.line, 8))
    p.append(R(170, 470, 1260, 1.5, cx.line))
    p.append(asset(cx.lockup(cx.paper), 320, 590, 300, 110))
    p.append(R(500, 535, 1.5, 150, cx.line))
    p.append(line(cx, 540, 560, "person", 26, cx.ink, 700, 260))
    p.append(line(cx, 540, 594, "role", 20, cx.muted, 400, 200))
    for i, k in enumerate(("email", "phone", "url")):
        p.append(line(cx, 540, 640 + i * 30, k, 19, cx.accent if k == "url" else cx.muted, 400, 220))
    return W, H, "".join(p)


def sticker(cx):
    W, H = 1200, 1200
    lid = bk.mix(cx.paper, cx.ink, 0.3)
    p = [R(0, 0, W, H, cx.ground), R(90, 110, 1020, 980, lid, 40, 'filter="url(#sh)"'),
         R(90, 110, 1020, 980, "none", 40, 'stroke="#FFFFFF" stroke-opacity=".25" stroke-width="3"')]
    s = (f'<g transform="rotate(-8 520 580)" filter="url(#sh2)">{C(520, 580, 330, cx.paper)}{C(520, 580, 300, cx.brand)}'
         f'{asset(cx.symbol(cx.brand), 520, 580, 300, 300)}</g>')
    s2 = (f'<g transform="rotate(7 880 880)" filter="url(#sh2)">{R(740, 820, 280, 120, cx.paper, 36)}'
          f'{asset(cx.lockup(cx.paper), 880, 880, 220, 76)}</g>')
    return W, H, "".join(p) + s + s2


def signage(cx):
    W, H = 1600, 1000
    screen = cx.ink if bk.is_dark(cx.ink) else "#111214"
    sbg = cx.brand if bk.is_dark(cx.brand) else screen
    p = [R(0, 0, W, H, cx.ground), R(0, 820, W, 180, bk.mix(cx.ground, cx.ink, 0.15)),
         R(160, 90, 1280, 720, "#16171A", 28, 'filter="url(#sh)"'), R(190, 120, 1220, 660, sbg, 12),
         asset(cx.lockup(sbg), 800, 440 if cx.tx.get("tagline") else 450, 680, 300)]
    if cx.tx.get("tagline"):
        p.append(T(cx, 800, 640, cx.tx["tagline"], 34, "#FFFFFF", 400, "middle"))
    p += [R(770, 810, 60, 40, "#16171A"), R(660, 846, 280, 22, "#16171A", 11)]
    return W, H, "".join(p)


def deck_cover(cx):
    W, H = 1600, 900
    bgc = cx.brand
    fg = "#FFFFFF" if bk.is_dark(bgc) else cx.ink
    p = [R(0, 0, W, H, cx.ground), R(80, 45, 1440, 810, bgc, 14, 'filter="url(#sh)"'),
         asset(cx.lockup(bgc), 340, 170, 440, 100), R(160, 560, 120, 8, cx.accent if cx.accent != bgc else fg, 4),
         line(cx, 160, 650, "deckTitle", 72, fg, 700, 760),
         line(cx, 160, 710, "deckSubtitle", 30, bk.mix(fg, bgc, 0.25), 400, 520)]
    return W, H, "".join(p)


CATALOGUE = {
    "website-hero": website_hero, "launcher": launcher, "browser-tab": browser_tab,
    "business-card": business_card, "social-avatar": social_avatar, "social-post": social_post,
    "email-signature": email_signature, "sticker": sticker, "signage": signage, "deck-cover": deck_cover,
}


def main():
    ap = argparse.ArgumentParser(description="Render mockup scenes for a logo. Catalogue: " + " ".join(CATALOGUE))
    ap.add_argument("spec", help="SPEC.json")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--scale", type=float, default=2.0, help="resolution multiplier (default 2)")
    ap.add_argument("--verbose", action="store_true")
    a = ap.parse_args()
    bk.require_rsvg()
    spec, base = bk.load_spec(a.spec)
    names = spec.get("scenes") or list(CATALOGUE)
    bad = [n for n in names if n not in CATALOGUE]
    if bad:
        bk.die(f"unknown scene(s): {', '.join(map(str, bad))}; catalogue: {' '.join(CATALOGUE)}")
    cx = Ctx(spec, base)
    out = bk.Out(a.out)
    for n in names:
        w, h, body = CATALOGUE[n](cx)
        svg = bk.doc(w, h, body, defs=SHADOW)
        out.write(f"{n}.png", bk.rsvg_bytes(svg, w * a.scale, h * a.scale))
        if a.verbose:
            print(f"{n}: {int(w*a.scale)}x{int(h*a.scale)}", file=sys.stderr)


if __name__ == "__main__":
    main()
