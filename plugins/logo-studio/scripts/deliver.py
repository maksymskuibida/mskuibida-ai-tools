#!/usr/bin/env python3
"""Build the brand delivery package from a SPEC.json.

Usage:
  deliver.py SPEC.json --out DIR [--verbose]

SPEC top-level keys (paths are relative to the spec file; an SVG value may also be literal SVG text):
  name        file-name stem (default "logo")
  displayName brand name for site.webmanifest (optional; left out when absent)
  symbol      SVG path, or {"full": svg, "one-colour": svg, "reversed": svg, ...}
  lockups     {"horizontal": svg|{variants}, "stacked": svg|{variants}, ...}
  favicon     optional SVG used as favicon.svg (default: the symbol)
  favicon16   optional simplified SVG used for the 16 px favicon (default: the symbol)
  palette     {"ink": {"hex": "#111", "role": "..."} | "#111", ...}
  type        {"family", "weights": [400, 700] | {"regular": 400}, "fallback", "source": url, "roles": {...}}
  appIcon     {"foreground": svg, "background": "#hex" | svg, "monochrome": svg, "fit": "safe"}
  social      {"background": "#hex", "og": "lockup name"}  (default background: appIcon background)
  sizes       PNG sizes, longest side in px (default 256, 512, 1024, 2048)
  strings     headings/text for README.md; keys title, intro, logo, favicon, android, social, tokens,
              clearSpace, minSize (each group value: "Heading" or {"heading", "text"})
  clearSpace, minSize   values quoted in the README next to their heading

Outputs (one absolute path per line on stdout): logo/{svg,pdf,png}, favicon/, android/, social/,
tokens/{colors.json,colors.css,type.css}, README.md. Warnings go to stderr.
Exit 0 ok, 2 bad input or rsvg-convert missing (brew install librsvg).
"""
import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import _brandkit as bk  # noqa: E402

ONE_COLOUR_HINTS = ("one", "mono", "black", "white")
FULL_KEYS = ("full", "on-light", "light", "colour", "color")
REVERSED_KEYS = ("reversed", "on-dark", "dark", "white", "negative")


def variants(val, base, what):
    if isinstance(val, str):
        return {"full": bk.read_text(base, val)}
    if isinstance(val, dict) and val:
        return {bk.slug(k): bk.read_text(base, v) for k, v in val.items()}
    bk.die(f"{what}: expected an SVG path or a {{variant: svg}} object")


def pick(vs, want_dark):
    """Choose the variant that reads on a dark (or light) background."""
    keys = REVERSED_KEYS if want_dark else FULL_KEYS
    for k in keys:
        if k in vs:
            return vs[k]
    return next(iter(vs.values()))


def square(svg, size, bg=None, pad=0.0, radius=0.0):
    """Square canvas with the artwork contained and centred; pad = fraction of the side."""
    inner = size * (1 - 2 * pad)
    body = (f'<rect width="{size}" height="{size}" rx="{radius * size:.2f}" fill="{bg}"/>' if bg else "")
    body += bk.place_fit(svg, size / 2, size / 2, inner, inner)
    return bk.doc(size, size, body)


def check_cutout(rel, svg, vname):
    """Warn when a variant is not a true transparent cut-out or a one-colour variant uses several colours."""
    img = bk.png_image(svg, **bk.longest_side_args(svg, 128))
    corners = [img.getpixel(p)[3] for p in ((0, 0), (img.width - 1, 0), (0, img.height - 1),
                                            (img.width - 1, img.height - 1))]
    if max(corners) > 8:
        bk.warn(f"{rel}: corners are opaque, so the file carries a background and is not a true cut-out")
    if any(h in vname for h in ONE_COLOUR_HINTS):
        used = bk.colours_used(svg)
        if len(used) > 1:
            bk.warn(f"{rel}: variant '{vname}' looks one-colour but uses {len(used)} colours ({', '.join(sorted(used))})")


def build_logos(out, name, assets, sizes, verbose):
    for lockup, vs in assets.items():
        for vname, svg in vs.items():
            stem = f"{name}-{lockup}-{vname}"
            check_cutout(f"logo/svg/{stem}.svg", svg, vname)
            out.write(f"logo/svg/{stem}.svg", svg if svg.rstrip().endswith("\n") else svg + "\n")
            out.write(f"logo/pdf/{stem}.pdf", bk.rsvg_bytes(svg, fmt_="pdf"))
            for s in sizes:
                out.write(f"logo/png/{stem}-{s}px.png", bk.rsvg_bytes(svg, **bk.longest_side_args(svg, s)))


def build_favicons(out, name, spec, base, symbol, bg_hex, display):
    icon_dark_bg = bool(bg_hex and bk.is_dark(bg_hex))
    sym_on_bg = pick(symbol, icon_dark_bg)
    sym_plain = pick(symbol, False)
    fav_svg = bk.read_text(base, spec["favicon"]) if spec.get("favicon") else sym_plain
    out.write("favicon/favicon.svg", fav_svg)
    f16 = bk.read_text(base, spec["favicon16"]) if spec.get("favicon16") else sym_plain
    if not spec.get("favicon16"):
        bk.warn("no favicon16 in spec: the 16 px favicon is the full symbol; check it at real size "
                "and supply a simplified favicon16 SVG if details clog")
    pngs = {}
    for s, src, pad in ((16, f16, 0.0), (32, sym_plain, 0.03), (48, sym_plain, 0.03)):
        pngs[s] = bk.rsvg_bytes(square(src, s, pad=pad), s, s)
    out.write("favicon/favicon.ico", bk.ico_bytes(pngs))
    out.write("favicon/favicon-16.png", pngs[16])
    out.write("favicon/favicon-32.png", pngs[32])
    solid = bg_hex or "#FFFFFF"
    out.write("favicon/apple-touch-icon.png",
              bk.rsvg_bytes(square(pick(symbol, bk.is_dark(solid)), 180, solid, 0.2), 180, 180))
    for s in (192, 512):
        out.write(f"favicon/android-chrome-{s}.png",
                  bk.rsvg_bytes(square(sym_on_bg, s, bg_hex, 0.15 if bg_hex else 0.05), s, s))
    out.write("favicon/maskable-512.png", bk.rsvg_bytes(square(pick(symbol, bk.is_dark(solid)), 512, solid, 0.22), 512, 512))
    manifest = {}
    if display:
        manifest["name"] = display
        manifest["short_name"] = display
    manifest["icons"] = [
        {"src": "android-chrome-192.png", "sizes": "192x192", "type": "image/png"},
        {"src": "android-chrome-512.png", "sizes": "512x512", "type": "image/png"},
        {"src": "maskable-512.png", "sizes": "512x512", "type": "image/png", "purpose": "maskable"},
    ]
    if bg_hex:
        manifest["theme_color"] = bg_hex
        manifest["background_color"] = bg_hex
    manifest["display"] = "standalone"
    out.write("favicon/site.webmanifest", json.dumps(manifest, indent=2) + "\n")
    out.write("favicon/head-snippet.html",
              '<link rel="icon" href="/favicon.ico" sizes="48x48">\n'
              '<link rel="icon" href="/favicon.svg" type="image/svg+xml">\n'
              '<link rel="apple-touch-icon" href="/apple-touch-icon.png">\n'
              '<link rel="manifest" href="/site.webmanifest">\n')


def build_android(out, spec, base, bg_hex):
    ai = spec.get("appIcon") or {}
    if not ai.get("foreground"):
        bk.warn("appIcon.foreground missing: Android adaptive layers skipped")
        return
    N = 432
    safe_r = N * 66 / 108 / 2
    fg = bk.read_text(base, ai["foreground"])
    scale = 1.0
    img = bk.png_image(bk.doc(N, N, bk.embed(fg, 0, 0, N, N)))
    if bk.outside_circle(img, N / 2, N / 2, safe_r):
        if ai.get("fit") == "safe":
            bbox = img.getchannel("A").point(lambda v: 255 if v > 8 else 0).getbbox()
            far = max(((x - N / 2) ** 2 + (y - N / 2) ** 2) ** 0.5
                      for x in (bbox[0], bbox[2]) for y in (bbox[1], bbox[3]))
            scale = (safe_r * 0.98) / far
            sz = N * scale
            img = bk.png_image(bk.doc(N, N, bk.embed(fg, (N - sz) / 2, (N - sz) / 2, sz, sz)))
            if bk.outside_circle(img, N / 2, N / 2, safe_r):
                bk.warn("android foreground still leaves the safe circle after fit=safe")
        else:
            bk.warn(f"android foreground leaves the {int(safe_r * 2)} px safe circle (66/108 of the canvas): "
                    "launcher masks will clip it; shrink the artwork or set appIcon.fit to \"safe\"")
    out.write("android/ic_launcher_foreground-432.png", bk.png_bytes(img))

    bgv = ai.get("background")
    bg_layer = None
    if isinstance(bgv, str) and bk.hexcol(bgv):
        bg_layer = bk.doc(N, N, "", bk.hexcol(bgv))
    elif isinstance(bgv, str):
        bg_layer = bk.doc(N, N, bk.embed(bk.read_text(base, bgv), 0, 0, N, N, "xMidYMid slice"))
    elif bg_hex:
        bg_layer = bk.doc(N, N, "", bg_hex)
    bgimg = None
    if bg_layer:
        bgimg = bk.png_image(bg_layer, N, N)
        out.write("android/ic_launcher_background-432.png", bk.png_bytes(bgimg))
    else:
        bk.warn("appIcon.background missing: Android background layer skipped")
    if ai.get("monochrome"):
        mono = bk.read_text(base, ai["monochrome"])
        mimg = bk.png_image(bk.doc(N, N, bk.embed(mono, 0, 0, N, N)))
        if bk.outside_circle(mimg, N / 2, N / 2, safe_r):
            bk.warn("android monochrome layer leaves the safe circle")
        out.write("android/ic_launcher_monochrome-432.png", bk.png_bytes(mimg))
    if bgimg:
        comp = bgimg.copy()
        comp.alpha_composite(img)
        out.write("android/play-store-icon-512.png", bk.png_bytes(comp.convert("RGB").resize((512, 512))))
    out.write("android/ic_launcher.xml",
              '<?xml version="1.0" encoding="utf-8"?>\n'
              '<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">\n'
              '    <background android:drawable="@mipmap/ic_launcher_background"/>\n'
              '    <foreground android:drawable="@mipmap/ic_launcher_foreground"/>\n'
              + ('    <monochrome android:drawable="@mipmap/ic_launcher_monochrome"/>\n' if ai.get("monochrome") else "")
              + '</adaptive-icon>\n')


def build_social(out, spec, symbol, lockups, bg_hex):
    soc = spec.get("social") or {}
    bg = bk.hexcol(soc.get("background")) or bg_hex
    dark = bool(bg and bk.is_dark(bg))
    og_name = soc.get("og")
    wide = lockups.get(og_name) if og_name in lockups else (
        lockups.get("horizontal") or next(iter(lockups.values()), symbol))
    og = pick(wide, dark)
    W, H = 1200, 630
    out.write("social/og-1200x630.png",
              bk.rsvg_bytes(bk.doc(W, H, bk.place_fit(og, W / 2, H / 2, W * 0.58, H * 0.42), bg), W, H))
    sym = pick(symbol, dark)
    for s in (400, 1080):
        out.write(f"social/avatar-{s}.png", bk.rsvg_bytes(square(sym, s, bg, 0.22), s, s))


def build_tokens(out, spec):
    pal = spec.get("palette") or {}
    colours = {}
    for k, v in pal.items():
        hx = bk.hexcol(v if isinstance(v, str) else (v.get("hex") or v.get("value")))
        if not hx:
            bk.die(f"palette.{k}: not a hex colour")
        entry = {"value": hx}
        if isinstance(v, dict) and v.get("role"):
            entry["role"] = v["role"]
        colours[bk.slug(k)] = entry
    if colours:
        out.write("tokens/colors.json", json.dumps(colours, indent=2, ensure_ascii=False) + "\n")
        css = ":root {\n"
        for k, e in colours.items():
            css += f"  --color-{k}: {e['value']};" + (f" /* {e['role'].replace('*/', '')} */" if e.get("role") else "") + "\n"
        out.write("tokens/colors.css", css + "}\n")
    ty = spec.get("type") or {}
    if ty.get("family"):
        fam = str(ty["family"]).replace('"', "")
        fallback = ty.get("fallback") or "sans-serif"
        css = ""
        src = ty.get("source")
        if src and "fonts.googleapis.com" in src:
            css += f'@import url("{src}");\n\n'
        elif src:
            css += f"/* font source: {src} */\n\n"
        css += f':root {{\n  --font-family: "{fam}", {fallback};\n'
        w = ty.get("weights")
        items = w.items() if isinstance(w, dict) else [(x, x) for x in (w or [])]
        for k, v in items:
            css += f"  --font-weight-{bk.slug(k)}: {v};\n"
        for role, fam2 in (ty.get("roles") or {}).items():
            css += f'  --font-{bk.slug(role)}: "{str(fam2).replace(chr(34), "")}", {fallback};\n'
        out.write("tokens/type.css", css + "}\n")


def readme(out, spec):
    st = spec.get("strings") or {}
    L = []

    def head(key):
        v = st.get(key)
        if isinstance(v, dict):
            return v.get("heading"), v.get("text")
        return v, None

    if st.get("title"):
        L += [f"# {st['title']}", ""]
    if st.get("intro"):
        L += [st["intro"], ""]
    groups = {}
    for rel in out.files:
        top = rel.split("/")[0] if "/" in rel else ""
        groups.setdefault(top, []).append(rel)
    for g in ("logo", "favicon", "android", "social", "tokens"):
        files = groups.get(g)
        if not files:
            continue
        h, text = head(g)
        if h:
            L += [f"## {h}", ""]
        if text:
            L += [text, ""]
        L += [f"- [{f}]({f})" for f in files] + [""]
    rules = []
    for key in ("clearSpace", "minSize"):
        val = spec.get(key)
        if val is None or val == "":
            continue
        if isinstance(val, dict):
            val = "; ".join(f"{k}: {v}" for k, v in val.items())
        h, _ = head(key)
        rules.append(f"- **{h}**: {val}" if h else f"- {val}")
    if rules:
        L += rules + [""]
    out.write("README.md", "\n".join(L).rstrip() + "\n")


def main():
    ap = argparse.ArgumentParser(description="Build the brand delivery package (logos, favicons, Android layers, "
                                             "social images, tokens, README). See the module docstring for SPEC keys.")
    ap.add_argument("spec", help="SPEC.json")
    ap.add_argument("--out", required=True, help="output directory")
    ap.add_argument("--verbose", action="store_true", help="print progress notes")
    a = ap.parse_args()
    bk.require_rsvg()
    spec, base = bk.load_spec(a.spec)
    if "symbol" not in spec:
        bk.die("spec.symbol is required")
    name = bk.slug(spec.get("name", "logo"), "logo")
    symbol = variants(spec["symbol"], base, "symbol")
    lockups = {bk.slug(k): variants(v, base, f"lockups.{k}") for k, v in (spec.get("lockups") or {}).items()}
    sizes = spec.get("sizes") or [256, 512, 1024, 2048]
    if not all(isinstance(s, int) and 16 <= s <= 8192 for s in sizes):
        bk.die("sizes must be integers between 16 and 8192")
    ai = spec.get("appIcon") or {}
    bg_hex = (bk.hexcol(ai.get("background")) if isinstance(ai.get("background"), str) else None) \
        or bk.hexcol((spec.get("social") or {}).get("background"))
    out = bk.Out(a.out)
    assets = {"symbol": symbol, **lockups}
    build_logos(out, name, assets, sizes, a.verbose)
    build_favicons(out, name, spec, base, symbol, bg_hex, spec.get("displayName"))
    build_android(out, spec, base, bg_hex)
    build_social(out, spec, symbol, lockups, bg_hex)
    build_tokens(out, spec)
    readme(out, spec)
    if a.verbose:
        print(f"{len(out.files)} files", file=sys.stderr)


if __name__ == "__main__":
    main()
