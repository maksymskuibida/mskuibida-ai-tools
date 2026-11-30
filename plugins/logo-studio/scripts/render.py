#!/usr/bin/env python3
"""Rasterise SVGs to square PNGs.

Usage:
  render.py SVG [SVG...] --sizes 16,32,64,512 --out DIR [--bg '#hex'] [--pad PCT]

Writes DIR/<stem>-<size>.png, square, the SVG fitted inside (with --pad percent
of the side as margin on every edge). Transparent unless --bg is given.
Prints one absolute path per file. Exit 0 ok, 2 bad input.
"""
import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _imaging as im


def render_square(svg, size, pad=0.0, bg=None):
    inner = max(1, round(size * (1 - 2 * pad / 100.0)))
    art = im.rasterize(svg, inner, inner)
    canvas = im.new_canvas(size, size, bg) if bg else im.Image.new("RGBA", (size, size), (0, 0, 0, 0))
    canvas.alpha_composite(art, ((size - art.width) // 2, (size - art.height) // 2))
    return canvas


def main(argv=None):
    ap = argparse.ArgumentParser(description="Rasterise SVGs to square PNGs.")
    ap.add_argument("svg", nargs="+")
    ap.add_argument("--sizes", default="512", help="comma list of pixel sizes (default 512)")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--bg", help="background colour, e.g. '#ffffff' (default transparent)")
    ap.add_argument("--pad", type=float, default=0.0, help="padding percent per edge (0-45)")
    a = ap.parse_args(argv)
    try:
        sizes = [int(s) for s in a.sizes.split(",") if s.strip()]
    except ValueError:
        im.die("--sizes must be comma-separated integers")
    if not sizes or min(sizes) < 1:
        im.die("--sizes must be positive integers")
    if not 0 <= a.pad < 45:
        im.die("--pad must be in 0..45")
    im.need_rsvg()
    for svg in a.svg:
        stem = os.path.splitext(os.path.basename(svg))[0]
        for s in sizes:
            print(im.save(render_square(svg, s, a.pad, a.bg), os.path.join(a.out, "%s-%d.png" % (stem, s))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
