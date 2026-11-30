#!/usr/bin/env python3
"""WCAG contrast checks.

Usage:
  contrast.py pair FG BG [--suggest]
  contrast.py table --palette palette.json [--grounds '#fff,#111111'] [--all-pairs] [--md] [--suggest]

Colours: #rgb, #rrggbb, #rrggbbaa (alpha is composited over the ground).
palette.json is {"name": "#hex", ...}. 'pair' prints the ratio and pass/fail for
AA text (4.5) and AA graphics/large text (3.0).
--suggest: for each failing pairing, the nearest shade of the same hue (HSL lightness moved, hue and
saturation kept) that passes 4.5 (text) and 3.0 (graphics). Exit 0 ok, 2 bad input.
"""
import argparse
import colorsys
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _imaging as im


def over(fg, bg):
    """Composite fg (with alpha) over opaque bg -> rgb."""
    a = fg[3] / 255.0
    return tuple(round(fg[i] * a + bg[i] * (1 - a)) for i in range(3))


def ratio(fg_s, bg_s):
    bg = im.parse_color(bg_s)[:3]
    return im.contrast_ratio(over(im.parse_color(fg_s), bg), bg)


def verdict(r):
    return "text:%s gfx:%s" % ("PASS" if r >= 4.5 else "fail", "PASS" if r >= 3.0 else "fail")


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(rgb)


def nearest_passing(fg_s, bg_s, threshold):
    """(hex, ratio) of the same-hue shade closest in lightness to fg that reaches threshold, else None.

    fg alpha is composited over bg first. Lightness is moved in HSL, toward whichever end gives the
    higher achievable contrast on bg, falling back to the other end."""
    bg = im.parse_color(bg_s)[:3]
    base = over(im.parse_color(fg_s), bg)
    h, l, s = colorsys.rgb_to_hls(*(c / 255.0 for c in base))
    best = None
    for k in range(0, 1001):
        for sign in (1, -1):
            nl = l + sign * k / 1000.0
            if not 0.0 <= nl <= 1.0:
                continue
            rgb = tuple(round(c * 255) for c in colorsys.hls_to_rgb(h, nl, s))
            r = im.contrast_ratio(rgb, bg)
            if r >= threshold and (best is None or k < best[0]):
                best = (k, _hex(rgb), r)
        if best:
            return best[1], best[2]
    return None


def suggestion(name, fg_s, bg_s, label=None):
    """One compact line for a failing pairing, or None when it already passes both thresholds."""
    r = ratio(fg_s, bg_s)
    bits = []
    for thr, tag in ((4.5, "text"), (3.0, "gfx")):
        if r >= thr:
            continue
        n = nearest_passing(fg_s, bg_s, thr)
        bits.append("%s %s (%.2f)" % (tag, n[0], n[1]) if n else "%s none" % tag)
    if not bits:
        return None
    return "%s on %s %.2f -> %s" % (name, label or bg_s, r, "; ".join(bits))


def cmd_pair(a):
    r = ratio(a.fg, a.bg)
    print("%.2f  AA text 4.5: %s  AA graphics/large 3.0: %s" % (
        r, "PASS" if r >= 4.5 else "FAIL", "PASS" if r >= 3.0 else "FAIL"))
    if a.suggest:
        line = suggestion(a.fg, a.fg, a.bg)
        if line:
            print("nearest passing: " + line.split(" -> ", 1)[1])


def cmd_table(a):
    try:
        with open(a.palette) as f:
            pal = json.load(f)
    except (OSError, ValueError) as e:
        im.die("cannot read palette: %s" % e)
    if not isinstance(pal, dict) or not pal:
        im.die("palette must be a non-empty {name: hex} object")
    for v in pal.values():
        im.parse_color(v)
    grounds = [g.strip() for g in a.grounds.split(",") if g.strip()]
    for g in grounds:
        im.parse_color(g)
    cols = [(g, g) for g in grounds]
    if a.all_pairs:
        cols += [(n, h) for n, h in pal.items()]
    head = ["colour"] + ["on " + n for n, _ in cols]
    rows = []
    for name, hx in pal.items():
        row = [name + " " + hx]
        for cn, ch in cols:
            if a.all_pairs and cn == name:
                row.append("-")
                continue
            r = ratio(hx, ch)
            row.append("%.2f %s" % (r, "AA" if r >= 4.5 else ("G" if r >= 3.0 else "x")))
        rows.append(row)
    if a.md:
        print("| " + " | ".join(head) + " |")
        print("|" + "|".join(["---"] * len(head)) + "|")
        for r in rows:
            print("| " + " | ".join(r) + " |")
    else:
        w = [max(len(r[i]) for r in [head] + rows) for i in range(len(head))]
        for r in [head] + rows:
            print("  ".join(c.ljust(w[i]) for i, c in enumerate(r)).rstrip())
    if a.suggest:
        lines = []
        for name, hx in pal.items():
            for cn, ch in cols:
                if a.all_pairs and cn == name:
                    continue
                line = suggestion(name + " " + hx, hx, ch, cn)
                if line:
                    lines.append(line)
        if lines:
            print("nearest passing shade, same hue:")
            print("\n".join(lines))
    print("AA = passes 4.5 (text); G = passes 3.0 only (graphics/large text); x = fails")


def main(argv=None):
    ap = argparse.ArgumentParser(description="WCAG contrast ratios.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("pair", help="one foreground on one background")
    p.add_argument("fg")
    p.add_argument("bg")
    p.add_argument("--suggest", action="store_true", help="nearest passing shade of the same hue")
    t = sub.add_parser("table", help="palette against grounds")
    t.add_argument("--palette", required=True)
    t.add_argument("--grounds", default="#ffffff,#000000")
    t.add_argument("--all-pairs", action="store_true", help="also every colour against every colour")
    t.add_argument("--md", action="store_true", help="markdown table")
    t.add_argument("--suggest", action="store_true", help="for each failing pairing, the nearest passing shade of the same hue")
    a = ap.parse_args(argv)
    (cmd_pair if a.cmd == "pair" else cmd_table)(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
