#!/usr/bin/env python3
"""Small-size legibility preview.

Usage:
  smallsizes.py SVG [SVG...] --out preview.png [--sizes 16,32,64]
                [--grounds '#ffffff,#111111'] [--zoom 4] [--size-label '{n} px']

Each SVG is rendered at true pixel size on each ground, next to the same pixels
enlarged by --zoom with nearest-neighbour (no smoothing) so 16 px can be judged
honestly. Labels are the file stems. Prints the output path. Exit 0 ok, 2 bad input.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _imaging as im
from PIL import Image, ImageDraw


def main(argv=None):
    ap = argparse.ArgumentParser(description="True-size and nearest-neighbour zoomed small-size preview.")
    ap.add_argument("svg", nargs="+")
    ap.add_argument("--out", required=True)
    ap.add_argument("--sizes", default="16,32,64")
    ap.add_argument("--grounds", default="#ffffff,#111111")
    ap.add_argument("--zoom", type=int, default=4)
    ap.add_argument("--font")
    ap.add_argument("--size-label", default="", help="format for the size labels, e.g. '{n} px'; empty (default) = no labels")
    a = ap.parse_args(argv)
    try:
        sizes = [int(s) for s in a.sizes.split(",") if s.strip()]
    except ValueError:
        im.die("--sizes must be comma-separated integers")
    grounds = [g.strip() for g in a.grounds.split(",") if g.strip()]
    if not sizes or not grounds or a.zoom < 1:
        im.die("need at least one size and ground, and --zoom >= 1")
    for g in grounds:
        im.parse_color(g)
    im.set_font(a.font)
    im.need_rsvg()

    M, GAP, LBL = 24, 20, 30
    # one row per (svg, ground); columns: per size -> [true][zoomed]
    row_h = max(sizes) * a.zoom + 2 * 12
    col_w = [s + GAP + s * a.zoom + 2 * GAP for s in sizes]
    left = 0
    total_w = M * 2 + sum(col_w)
    total_h = M
    rows = []
    for svg in a.svg:
        stem = os.path.splitext(os.path.basename(svg))[0]
        rows.append((stem, svg))
    total_h += len(rows) * (LBL + len(grounds) * (row_h + 6) + 16) + M
    canvas = im.new_canvas(total_w, total_h, "#8a8a8a" if len(grounds) == 0 else "#ffffff")
    d = ImageDraw.Draw(canvas)
    y = M
    for stem, svg in rows:
        d.rectangle([0, y - 8, total_w, y - 8], fill=(200, 200, 200, 255))
        im.draw_label(d, (M, y), stem, 18, (20, 20, 22, 255))
        y += LBL
        arts = {s: im.rasterize(svg, s, s) for s in sizes}
        for g in grounds:
            gc = im.parse_color(g)
            d.rectangle([M - 12, y, total_w - M + 12, y + row_h], fill=gc)
            fg = im.ink_for(g)[1]
            x = M
            for s, cw in zip(sizes, col_w):
                art = arts[s]
                tile = Image.new("RGBA", (s, s), gc)
                tile.alpha_composite(art, ((s - art.width) // 2, (s - art.height) // 2))
                cy = y + (row_h - s) // 2
                canvas.alpha_composite(tile, (x, cy))
                big = tile.resize((s * a.zoom, s * a.zoom), Image.NEAREST)
                canvas.alpha_composite(big, (x + s + GAP, y + (row_h - big.height) // 2))
                if a.size_label:
                    im.draw_label(d, (x, y + 2), a.size_label.replace("{n}", str(s)), 11, fg)
                x += cw
            y += row_h + 6
        y += 16
    print(im.save(canvas, a.out))
    return 0


if __name__ == "__main__":
    sys.exit(main())
