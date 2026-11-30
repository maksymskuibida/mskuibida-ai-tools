"""Shared helpers for the logo-studio scripts (deliver.py, scenes.py, deck.py).

Python 3 stdlib + Pillow only. SVG rasterising and PDF go through `rsvg-convert`
(`brew install librsvg`). Nothing in here carries user-facing copy or project values.
"""
import base64
import io
import json
import os
import re
import shutil
import struct
import subprocess
import sys
from html import escape

from PIL import Image, ImageChops, ImageDraw

RSVG = shutil.which("rsvg-convert") or (
    "/opt/homebrew/bin/rsvg-convert" if os.path.exists("/opt/homebrew/bin/rsvg-convert") else None
)


# ---------------------------------------------------------------- errors

def die(msg, code=2):
    print(f"error: {msg}", file=sys.stderr)
    sys.exit(code)


def warn(msg):
    print(f"warning: {msg}", file=sys.stderr)


def require_rsvg():
    if not RSVG:
        die("rsvg-convert not found: brew install librsvg")


# ---------------------------------------------------------------- spec / files

def load_spec(path):
    """Return (spec dict, base dir). Relative paths in the spec resolve against the spec's folder."""
    if not os.path.isfile(path):
        die(f"spec not found: {path}")
    try:
        with open(path, encoding="utf-8") as fh:
            spec = json.load(fh)
    except ValueError as exc:
        die(f"spec is not valid JSON: {exc}")
    if not isinstance(spec, dict):
        die("spec must be a JSON object")
    return spec, os.path.dirname(os.path.abspath(path))


def resolve(base, p):
    return p if os.path.isabs(p) else os.path.normpath(os.path.join(base, p))


def read_text(base, src):
    """src is a path (relative to base) or literal SVG/markup text."""
    if not isinstance(src, str):
        die(f"expected a file path or SVG text, got {type(src).__name__}")
    if src.lstrip().startswith("<"):
        return src
    p = resolve(base, src)
    if not os.path.isfile(p):
        die(f"file not found: {p}")
    with open(p, encoding="utf-8") as fh:
        return fh.read()


def slug(s, default="x"):
    s = re.sub(r"[^a-zA-Z0-9]+", "-", str(s)).strip("-").lower()
    return s or default


class Out:
    """Writes files under a root and prints one absolute path per file."""

    def __init__(self, root):
        self.root = os.path.abspath(root)
        self.files = []  # relative paths

    def path(self, rel):
        return os.path.join(self.root, rel)

    def write(self, rel, data, quiet=False):
        p = self.path(rel)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb" if isinstance(data, (bytes, bytearray)) else "w",
                  **({} if isinstance(data, (bytes, bytearray)) else {"encoding": "utf-8"})) as fh:
            fh.write(data)
        self.files.append(rel)
        if not quiet:
            print(p)
        return p


# ---------------------------------------------------------------- colour

def hexcol(v, default=None):
    """Validate a #rgb / #rrggbb colour and return #rrggbb (upper-case)."""
    if isinstance(v, str):
        m = re.fullmatch(r"#([0-9a-fA-F]{3}|[0-9a-fA-F]{6})", v.strip())
        if m:
            h = m.group(1)
            if len(h) == 3:
                h = "".join(c * 2 for c in h)
            return "#" + h.upper()
    return default


def rgb(h):
    h = hexcol(h) or "#000000"
    return tuple(int(h[i:i + 2], 16) for i in (1, 3, 5))


def luminance(h):
    def ch(c):
        c /= 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = rgb(h)
    return 0.2126 * ch(r) + 0.7152 * ch(g) + 0.0722 * ch(b)


def is_dark(h):
    return luminance(h) < 0.25


def mix(a, b, t):
    """t=0 -> a, t=1 -> b."""
    ra, rb = rgb(a), rgb(b)
    return "#%02X%02X%02X" % tuple(round(x + (y - x) * t) for x, y in zip(ra, rb))


# ---------------------------------------------------------------- svg

def svg_tag(text):
    m = re.search(r"<svg\b[^>]*>", text, re.S)
    if not m:
        die("input is not an SVG (no <svg> element)")
    return m


def _num(v):
    m = re.match(r"\s*(-?[0-9.]+)", v or "")
    return float(m.group(1)) if m else None


def svg_info(text):
    """(minx, miny, w, h) of the SVG's coordinate system."""
    tag = svg_tag(text).group(0)
    vb = re.search(r'viewBox\s*=\s*["\']([^"\']+)["\']', tag)
    if vb:
        parts = [float(x) for x in re.split(r"[ ,]+", vb.group(1).strip())]
        if len(parts) == 4 and parts[2] > 0 and parts[3] > 0:
            return tuple(parts)
    w = re.search(r'\swidth\s*=\s*["\']([^"\']+)["\']', tag)
    h = re.search(r'\sheight\s*=\s*["\']([^"\']+)["\']', tag)
    w, h = _num(w.group(1)) if w else None, _num(h.group(1)) if h else None
    if w and h:
        return (0.0, 0.0, w, h)
    die("SVG has neither a viewBox nor width/height")


def svg_inner(text):
    m = svg_tag(text)
    end = text.rfind("</svg>")
    return text[m.end():end if end > 0 else len(text)]


def fmt(v):
    return ("%.3f" % v).rstrip("0").rstrip(".")


def embed(text, x, y, w, h, par="xMidYMid meet"):
    """An SVG document placed as a nested <svg> at x,y,w,h (keeps its own viewBox)."""
    mx, my, sw, sh = svg_info(text)
    return (f'<svg x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" '
            f'viewBox="{fmt(mx)} {fmt(my)} {fmt(sw)} {fmt(sh)}" preserveAspectRatio="{par}" '
            f'overflow="visible">{svg_inner(text)}</svg>')


def fit(sw, sh, bw, bh):
    """Contain (sw x sh) in (bw x bh); returns (w, h)."""
    s = min(bw / sw, bh / sh)
    return sw * s, sh * s


def doc(w, h, body, bg=None, defs=""):
    r = f'<rect width="{fmt(w)}" height="{fmt(h)}" fill="{bg}"/>' if bg else ""
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{fmt(w)}" height="{fmt(h)}" '
            f'viewBox="0 0 {fmt(w)} {fmt(h)}"><defs>{defs}</defs>{r}{body}</svg>')


def place_fit(text, cx, cy, bw, bh):
    """Embed an SVG contained in a box of bw x bh centred on cx,cy."""
    _, _, sw, sh = svg_info(text)
    w, h = fit(sw, sh, bw, bh)
    return embed(text, cx - w / 2, cy - h / 2, w, h)


def colours_used(text):
    found = set()
    for m in re.finditer(r'(?:fill|stroke|stop-color)\s*[:=]\s*["\']?\s*([#a-zA-Z0-9(),.% ]+?)\s*(?:["\';}>]|$)', text):
        v = m.group(1).strip().lower()
        if v and v not in ("none", "transparent", "inherit", "currentcolor") and not v.startswith("url("):
            found.add(v)
    return found


# ---------------------------------------------------------------- rasterising

def rsvg_bytes(svg, width=None, height=None, fmt_="png", bg=None):
    require_rsvg()
    cmd = [RSVG, "-f", fmt_]
    if width:
        cmd += ["-w", str(int(round(width)))]
    if height:
        cmd += ["-h", str(int(round(height)))]
    if bg:
        cmd += ["-b", bg]
    r = subprocess.run(cmd, input=svg.encode("utf-8"), capture_output=True)
    if r.returncode != 0:
        die("rsvg-convert failed: " + r.stderr.decode("utf-8", "replace").strip()[:300])
    return r.stdout


def png_image(svg, width=None, height=None):
    return Image.open(io.BytesIO(rsvg_bytes(svg, width, height))).convert("RGBA")


def png_bytes(img):
    b = io.BytesIO()
    img.save(b, "PNG", optimize=True)
    return b.getvalue()


def longest_side_args(svg, size):
    """width/height kwargs so that the longest side of the SVG renders at `size` px."""
    _, _, w, h = svg_info(svg)
    return ({"width": size} if w >= h else {"height": size})


def ico_bytes(pngs):
    """Build a .ico from {size: png_bytes}; PNG-compressed entries (16..256)."""
    sizes = sorted(pngs)
    out = struct.pack("<HHH", 0, 1, len(sizes))
    offset = 6 + 16 * len(sizes)
    data = b""
    for s in sizes:
        b = pngs[s]
        out += struct.pack("<BBBBHHII", s % 256, s % 256, 0, 0, 1, 32, len(b), offset + len(data))
        data += b
    return out + data


def outside_circle(img, cx, cy, r, threshold=8):
    """True when any pixel with alpha above `threshold` lies outside the circle."""
    a = img.getchannel("A").point(lambda v: 255 if v > threshold else 0)
    mask = Image.new("L", img.size, 255)
    ImageDraw.Draw(mask).ellipse((cx - r, cy - r, cx + r, cy + r), fill=0)
    return ImageChops.multiply(a, mask).getbbox() is not None


# ---------------------------------------------------------------- raster/svg assets (scenes, deck)

class Asset:
    """An SVG or raster image that can be embedded into a scene."""

    def __init__(self, path):
        self.path = path
        low = path.lower()
        if low.endswith(".svg"):
            self.kind = "svg"
            with open(path, encoding="utf-8") as fh:
                self.text = fh.read()
            _, _, self.w, self.h = svg_info(self.text)
        else:
            self.kind = "raster"
            self.img = Image.open(path)
            self.img.load()
            self.w, self.h = self.img.size
        self._uri = None

    @classmethod
    def load(cls, base, p):
        if not p:
            return None
        full = resolve(base, p)
        if not os.path.isfile(full):
            die(f"file not found: {full}")
        try:
            return cls(full)
        except Exception as exc:  # noqa: BLE001
            die(f"cannot read image {full}: {exc}")

    @property
    def aspect(self):
        return self.w / self.h

    def data_uri(self, max_dim=1600):
        if self._uri is None:
            im = self.img
            if max(im.size) > max_dim:
                im = im.copy()
                im.thumbnail((max_dim, max_dim), Image.LANCZOS)
            b = io.BytesIO()
            (im if im.mode in ("RGBA", "LA", "P") else im.convert("RGBA")).save(b, "PNG", optimize=True)
            self._uri = "data:image/png;base64," + base64.b64encode(b.getvalue()).decode()
        return self._uri

    def embed(self, x, y, w, h, par="xMidYMid meet", extra=""):
        if self.kind == "svg":
            return embed(self.text, x, y, w, h, par)
        return (f'<image x="{fmt(x)}" y="{fmt(y)}" width="{fmt(w)}" height="{fmt(h)}" '
                f'preserveAspectRatio="{par}" {extra} href="{self.data_uri()}"/>')

    def place_fit(self, cx, cy, bw, bh):
        w, h = fit(self.w, self.h, bw, bh)
        return self.embed(cx - w / 2, cy - h / 2, w, h)


def xml(s):
    return escape(str(s), quote=True)
