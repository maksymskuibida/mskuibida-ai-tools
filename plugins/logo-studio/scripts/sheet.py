#!/usr/bin/env python3
"""Contact sheets and forwardable logo sheets.

Usage:
  sheet.py grid --items items.json --out sheet.png [--cols N] [--cell 360]
                [--bg '#fff'] [--title TEXT] [--current-label TEXT]
                [--rows-from-field round]
  sheet.py logosheet --lockup L.svg --symbol S.svg --out sheet.jpg
                [--light '#fff'] [--dark '#111111'] [--title TEXT] [--size-label '{n}']
                [--sizes 512,128,64,32,16]

items.json: [{"id":"R3-1","label":"short description","svg":"p.svg"} | {..,"png":"p.png"},
  optional "current":true (placed first, outlined/tagged), optional "note":"..."].
Caption is "<id> · <label>". Prints the output path. Exit 0 ok, 2 bad input.
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _imaging as im
from PIL import ImageDraw

ACCENT = (230, 90, 30, 255)


def cmd_grid(a):
    try:
        with open(a.items) as f:
            items = json.load(f)
    except (OSError, ValueError) as e:
        im.die("cannot read items: %s" % e)
    if not isinstance(items, list) or not items:
        im.die("items.json must be a non-empty list")
    base = os.path.dirname(os.path.abspath(a.items))
    for it in items:
        if not isinstance(it, dict) or not (it.get("svg") or it.get("png")):
            im.die("every item needs an svg or png path")
    items = [i for i in items if i.get("current")] + [i for i in items if not i.get("current")]
    # rows
    if a.rows_from_field:
        groups, last = [], object()
        for it in items:
            k = it.get(a.rows_from_field)
            if not groups or k != last:
                groups.append([])
                last = k
            groups[-1].append(it)
        cols = max(len(g) for g in groups)
        if a.cols:
            cols = a.cols
        rows = []
        for g in groups:
            rows += [g[i:i + cols] for i in range(0, len(g), cols)]
    else:
        cols = a.cols or min(len(items), 4)
        rows = [items[i:i + cols] for i in range(0, len(items), cols)]
    im.set_font(a.font)
    im.need_rsvg()
    cell, pad, cap = a.cell, 16, max(36, a.cell // 8)
    has_note = any(i.get("note") for i in items)
    cap_h = cap + (int(cap * 0.7) if has_note else 0)
    title_h = 60 if a.title else 0
    W = pad + cols * (cell + pad)
    H = title_h + pad + len(rows) * (cell + cap_h + pad)
    text, muted = im.ink_for(a.bg)
    canvas = im.new_canvas(W, H, a.bg)
    d = ImageDraw.Draw(canvas)
    if a.title:
        im.draw_label(d, (pad, 16), a.title, 30, text + (255,), W - 2 * pad)
    csz = max(10, a.cell // 22)
    for r, row in enumerate(rows):
        for c, it in enumerate(row):
            x = pad + c * (cell + pad)
            y = title_h + pad + r * (cell + cap_h + pad)
            cur = bool(it.get("current"))
            d.rectangle([x, y, x + cell - 1, y + cell - 1], outline=(ACCENT if cur else (*muted, 90)), width=4 if cur else 1)
            path = it.get("svg") or it.get("png")
            path = path if os.path.isabs(path) else os.path.join(base, path)
            img = im.load_image(path, (cell - 2 * pad, cell - 2 * pad))
            im.paste_fit(canvas, img, x + pad, y + pad, cell - 2 * pad, cell - 2 * pad)
            cap_txt = "%s · %s" % (it.get("id", ""), it.get("label", "")) if it.get("label") else str(it.get("id", ""))
            tag = a.current_label if cur and a.current_label else ""
            tag_w = 0
            if tag:
                f = im.font(max(11, cap // 3))
                tag_w = int(im.text_w(d, tag, f)) + 14
                d.rectangle([x, y, x + tag_w, y + max(11, cap // 3) + 8], fill=ACCENT)
                d.text((x + 7, y + 3), tag, font=f, fill=(255, 255, 255, 255))
            im.draw_label(d, (x, y + cell + 6), cap_txt, max(12, cap // 2.4), text + (255,), cell)
            if it.get("note"):
                im.draw_label(d, (x, y + cell + 6 + cap * 0.5), str(it["note"]), max(11, cap // 3.2), muted + (255,), cell)
    print(im.save(canvas, a.out))


def cmd_logosheet(a):
    try:
        sizes = [int(s) for s in a.sizes.split(",") if s.strip()]
    except ValueError:
        im.die("--sizes must be comma-separated integers")
    if not sizes:
        im.die("--sizes empty")
    im.set_font(a.font)
    im.need_rsvg()
    W = 2400
    half = W // 2
    title_h = 90 if a.title else 0
    lock_h = 640
    strip_h = max(sizes) + 140
    H = title_h + 2 * lock_h + strip_h
    canvas = im.new_canvas(W, H, a.light)
    d = ImageDraw.Draw(canvas)
    lock = im.rasterize(a.lockup, W - 400, lock_h - 200)
    sym_cache = {s: im.rasterize(a.symbol, s, s) for s in sizes}
    if a.title:
        t, _ = im.ink_for(a.light)
        im.draw_label(d, (60, 28), a.title, 34, t + (255,), W - 120)
    y = title_h
    for gi, g in enumerate((a.light, a.dark)):
        d.rectangle([0, y, W, y + lock_h - 1], fill=im.parse_color(g))
        im.paste_fit(canvas, lock, 200, y + 100, W - 400, lock_h - 200)
        y += lock_h
    # symbol strips at real pixel size: left half on light, right half on dark
    for gi, g in enumerate((a.light, a.dark)):
        x0 = gi * half
        d.rectangle([x0, y, x0 + half, y + strip_h], fill=im.parse_color(g))
        fg = im.ink_for(g)[1] + (255,)
        gap = 48
        total = sum(sizes) + gap * (len(sizes) - 1)
        x = x0 + (half - total) // 2
        base = y + 50 + max(sizes)
        for s in sizes:
            art = sym_cache[s]
            canvas.alpha_composite(art, (x + (s - art.width) // 2, base - s + (s - art.height) // 2))
            if a.size_label:
                im.draw_label(d, (x + s / 2, base + 22), a.size_label.replace("{n}", str(s)), 18, fg, anchor="m")
            x += s + gap
    print(im.save(canvas, a.out))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Contact sheet and forwardable logo sheet.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    g = sub.add_parser("grid", help="contact sheet from items.json")
    g.add_argument("--items", required=True)
    g.add_argument("--out", required=True)
    g.add_argument("--cols", type=int)
    g.add_argument("--cell", type=int, default=360)
    g.add_argument("--bg", default="#ffffff")
    g.add_argument("--title")
    g.add_argument("--current-label", default="", help="tag text on the current item (default: outline only)")
    g.add_argument("--rows-from-field", help="start a new row whenever this item field changes (e.g. round)")
    g.add_argument("--font")
    l = sub.add_parser("logosheet", help="forwardable JPEG: lockup + symbol at real sizes, light and dark")
    l.add_argument("--lockup", required=True)
    l.add_argument("--symbol", required=True)
    l.add_argument("--out", required=True)
    l.add_argument("--light", default="#ffffff")
    l.add_argument("--dark", default="#111111")
    l.add_argument("--title")
    l.add_argument("--sizes", default="512,128,64,32,16")
    l.add_argument("--size-label", default="", help="format for the symbol size captions, e.g. '{n}'; empty (default) = none")
    l.add_argument("--font")
    a = ap.parse_args(argv)
    if a.cmd == "grid":
        im.parse_color(a.bg)
        if a.cell < 40:
            im.die("--cell too small")
        cmd_grid(a)
    else:
        im.parse_color(a.light)
        im.parse_color(a.dark)
        cmd_logosheet(a)
    return 0


if __name__ == "__main__":
    sys.exit(main())
