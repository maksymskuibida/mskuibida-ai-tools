"""Shared helpers for the logo-studio scripts: rsvg call, colours, fonts, fit/paste, labels."""
import io
import os
import shutil
import subprocess
import sys

try:
    from PIL import Image, ImageDraw, ImageFont
except ImportError:  # pragma: no cover
    sys.stderr.write("Pillow is required: python3 -m pip install pillow\n")
    sys.exit(2)

RSVG_PATHS = ["/opt/homebrew/bin", "/usr/local/bin", "/usr/bin"]


def die(msg, code=2):
    sys.stderr.write(str(msg).strip().splitlines()[0] + "\n")
    sys.exit(code)


def rsvg_bin():
    p = shutil.which("rsvg-convert") or next(
        (os.path.join(d, "rsvg-convert") for d in RSVG_PATHS if os.path.exists(os.path.join(d, "rsvg-convert"))), None)
    return p


def need_rsvg():
    p = rsvg_bin()
    if not p:
        die("rsvg-convert not found: brew install librsvg")
    return p


def parse_color(s):
    """'#rgb' | '#rrggbb' | '#rrggbbaa' -> (r,g,b,a) ints."""
    h = str(s).strip().lstrip("#")
    if len(h) in (3, 4):
        h = "".join(c * 2 for c in h)
    if len(h) not in (6, 8):
        die("bad colour: %s" % s)
    try:
        v = [int(h[i:i + 2], 16) for i in range(0, len(h), 2)]
    except ValueError:
        die("bad colour: %s" % s)
    if len(v) == 3:
        v.append(255)
    return tuple(v)


def rgb(s):
    return parse_color(s)[:3]


def luminance(c):
    def f(x):
        x /= 255.0
        return x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4
    r, g, b = c[:3]
    return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b)


def contrast_ratio(a, b):
    la, lb = luminance(a), luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def ink_for(bg):
    """Readable caption colours (text, muted) for a background."""
    return ((20, 20, 22), (110, 112, 118)) if luminance(rgb(bg)) > 0.4 else ((238, 238, 240), (150, 152, 160))


def rasterize(svg, width, height=None):
    """Render an SVG to an RGBA PIL image fitted inside width x height (aspect kept)."""
    exe = need_rsvg()
    if not os.path.isfile(svg):
        die("not found: %s" % svg)
    cmd = [exe, "-f", "png", "-w", str(int(width)), "-h", str(int(height or width)), "--keep-aspect-ratio", svg]
    r = subprocess.run(cmd, capture_output=True)
    if r.returncode != 0:
        die("rsvg-convert failed on %s: %s" % (svg, r.stderr.decode(errors="replace")))
    return Image.open(io.BytesIO(r.stdout)).convert("RGBA")


def load_image(path, svg_box=None):
    """Load a PNG/JPG, or an SVG fitted into svg_box=(w,h)."""
    if path.lower().endswith(".svg"):
        w, h = svg_box or (512, 512)
        return rasterize(path, w, h)
    if not os.path.isfile(path):
        die("not found: %s" % path)
    return Image.open(path).convert("RGBA")


def fit(img, box_w, box_h, resample=Image.LANCZOS):
    w, h = img.size
    s = min(box_w / w, box_h / h)
    nw, nh = max(1, round(w * s)), max(1, round(h * s))
    return img.resize((nw, nh), resample)


def paste_fit(canvas, img, x, y, w, h, resample=Image.LANCZOS):
    """Fit img into the box (x,y,w,h), centred, alpha-composited."""
    im = fit(img, w, h, resample)
    canvas.alpha_composite(im, (int(x + (w - im.width) // 2), int(y + (h - im.height) // 2)))
    return im


FONT_CANDIDATES = [
    "/System/Library/Fonts/Helvetica.ttc", "/System/Library/Fonts/HelveticaNeue.ttc",
    "/Library/Fonts/Arial.ttf", "/System/Library/Fonts/Supplemental/Arial.ttf",
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf", "/usr/share/fonts/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/TTF/DejaVuSans.ttf", "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
]
_font_override = [None]


def set_font(path):
    if path:
        if not os.path.isfile(path):
            die("font not found: %s" % path)
        _font_override[0] = path


def find_font():
    if _font_override[0]:
        return _font_override[0]
    return next((p for p in FONT_CANDIDATES if os.path.isfile(p)), None)


def font(size):
    p = find_font()
    size = max(6, int(size))
    if p:
        try:
            return ImageFont.truetype(p, size)
        except Exception:
            pass
    try:
        return ImageFont.load_default(size)
    except TypeError:  # old Pillow
        return ImageFont.load_default()


def text_w(draw, text, f):
    return draw.textlength(text, font=f)


def ellipsize(draw, text, f, max_w):
    if text_w(draw, text, f) <= max_w:
        return text
    while text and text_w(draw, text + "…", f) > max_w:
        text = text[:-1]
    return text + "…"


def draw_label(draw, xy, text, size, fill, max_w=None, anchor="l"):
    """Draw single-line text; anchor l|m (left/middle). Returns height used."""
    f = font(size)
    if max_w:
        text = ellipsize(draw, text, f, max_w)
    x, y = xy
    if anchor == "m":
        x -= text_w(draw, text, f) / 2
    draw.text((x, y), text, font=f, fill=fill)
    return size


def new_canvas(w, h, bg):
    return Image.new("RGBA", (int(w), int(h)), parse_color(bg))


def save(img, path, quality=92):
    path = os.path.abspath(path)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if path.lower().endswith((".jpg", ".jpeg")):
        img.convert("RGB").save(path, quality=quality)
    else:
        img.save(path)
    return path
