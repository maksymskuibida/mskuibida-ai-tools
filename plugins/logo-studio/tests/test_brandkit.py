"""Offline tests for deliver.py, scenes.py and deck.py. Run: python3 -m unittest tests/test_brandkit.py -v"""
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

SCRIPTS = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "scripts")
HAVE_RSVG = bool(shutil.which("rsvg-convert") or os.path.exists("/opt/homebrew/bin/rsvg-convert"))

SYMBOL = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100"><circle cx="50" cy="50" r="30" fill="#112233"/></svg>'
SYMBOL_ONE = SYMBOL.replace("#112233", "#000000")
SYMBOL_REV = SYMBOL.replace("#112233", "#FFFFFF")
HORIZ = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100"><circle cx="50" cy="50" r="30" fill="#112233"/>'
         '<rect x="110" y="40" width="160" height="20" fill="#112233"/></svg>')
HORIZ_REV = HORIZ.replace("#112233", "#FFFFFF")
FG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 108 108"><circle cx="54" cy="54" r="40" fill="#FFFFFF"/></svg>')
FG_OK = FG.replace('r="40"', 'r="25"')
MONO = FG_OK.replace("#FFFFFF", "#000000")


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], capture_output=True, text=True)


def size(path):
    with Image.open(path) as im:
        return im.size


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def w(self, name, data):
        p = os.path.join(self.tmp, name)
        os.makedirs(os.path.dirname(p), exist_ok=True)
        with open(p, "wb" if isinstance(data, bytes) else "w") as fh:
            fh.write(data)
        return p

    def spec(self, d, name="spec.json"):
        return self.w(name, json.dumps(d))


@unittest.skipUnless(HAVE_RSVG, "rsvg-convert not installed")
class Deliver(Base):
    def make(self, fg=FG_OK, extra=None):
        for n, t in (("sym.svg", SYMBOL), ("sym1.svg", SYMBOL_ONE), ("symr.svg", SYMBOL_REV), ("h.svg", HORIZ),
                     ("hr.svg", HORIZ_REV), ("fg.svg", fg), ("mono.svg", MONO), ("f16.svg", SYMBOL_ONE)):
            self.w(n, t)
        d = {"name": "Test Brand", "displayName": "Tester",
             "symbol": {"full": "sym.svg", "one-colour": "sym1.svg", "reversed": "symr.svg"},
             "lockups": {"horizontal": {"full": "h.svg", "reversed": "hr.svg"}},
             "favicon16": "f16.svg",
             "palette": {"ink": {"hex": "#112233", "role": "text"}, "paper": "#FFF"},
             "type": {"family": "Test Sans", "weights": [400, 700], "source": "https://fonts.googleapis.com/css2?family=Test+Sans"},
             "appIcon": {"foreground": "fg.svg", "background": "#112233", "monochrome": "mono.svg"},
             "social": {"background": "#112233"}, "sizes": [64, 128],
             "strings": {"title": "T", "logo": "L", "favicon": "F", "android": "A", "social": "S", "tokens": "K",
                         "clearSpace": "CS", "minSize": "MS"},
             "clearSpace": "1x", "minSize": "16 px"}
        d.update(extra or {})
        return self.spec(d)

    def test_package(self):
        out = os.path.join(self.tmp, "out")
        r = run("deliver.py", self.make(), "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        for line in r.stdout.splitlines():
            self.assertTrue(os.path.isabs(line) and os.path.isfile(line), line)
        for rel in ("logo/svg/test-brand-horizontal-full.svg", "logo/pdf/test-brand-symbol-one-colour.pdf",
                    "favicon/favicon.svg", "favicon/site.webmanifest", "favicon/apple-touch-icon.png",
                    "tokens/colors.json", "tokens/colors.css", "tokens/type.css", "README.md"):
            self.assertTrue(os.path.isfile(os.path.join(out, rel)), rel)
        self.assertEqual(size(os.path.join(out, "logo/png/test-brand-horizontal-full-128px.png")), (128, round(128 / 3)))
        self.assertEqual(size(os.path.join(out, "logo/png/test-brand-symbol-full-64px.png")), (64, 64))
        ico = Image.open(os.path.join(out, "favicon/favicon.ico"))
        self.assertEqual(sorted(ico.info["sizes"]), [(16, 16), (32, 32), (48, 48)])
        self.assertEqual(size(os.path.join(out, "favicon/apple-touch-icon.png")), (180, 180))
        self.assertEqual(size(os.path.join(out, "favicon/android-chrome-512.png")), (512, 512))
        for layer in ("foreground", "background", "monochrome"):
            self.assertEqual(size(os.path.join(out, f"android/ic_launcher_{layer}-432.png")), (432, 432))
        self.assertEqual(size(os.path.join(out, "social/og-1200x630.png")), (1200, 630))
        self.assertEqual(size(os.path.join(out, "social/avatar-400.png")), (400, 400))
        self.assertEqual(size(os.path.join(out, "social/avatar-1080.png")), (1080, 1080))
        css = open(os.path.join(out, "tokens/colors.css")).read()
        self.assertIn("--color-ink: #112233;", css)
        self.assertIn("--color-paper: #FFFFFF;", css)
        self.assertIn("--font-weight-700", open(os.path.join(out, "tokens/type.css")).read())
        readme = open(os.path.join(out, "README.md")).read()
        self.assertIn("## L", readme)
        self.assertIn("favicon/favicon.ico", readme)
        self.assertIn("**CS**: 1x", readme)

    def test_transparent_cutout(self):
        out = os.path.join(self.tmp, "out")
        run("deliver.py", self.make(), "--out", out)
        im = Image.open(os.path.join(out, "logo/png/test-brand-symbol-one-colour-64px.png")).convert("RGBA")
        self.assertEqual(im.getpixel((0, 0))[3], 0)

    def test_safe_zone_warning_and_fit(self):
        out = os.path.join(self.tmp, "out")
        r = run("deliver.py", self.make(fg=FG), "--out", out)
        self.assertEqual(r.returncode, 0)
        self.assertIn("safe circle", r.stderr)
        r2 = run("deliver.py", self.make(fg=FG, extra={"appIcon": {"foreground": "fg.svg", "background": "#112233", "fit": "safe"}}),
                 "--out", os.path.join(self.tmp, "out2"))
        self.assertNotIn("safe circle", r2.stderr)

    def test_bad_input(self):
        r = run("deliver.py", self.spec({"name": "x"}), "--out", os.path.join(self.tmp, "o"))
        self.assertEqual(r.returncode, 2)
        r = run("deliver.py", os.path.join(self.tmp, "nope.json"), "--out", self.tmp)
        self.assertEqual(r.returncode, 2)


@unittest.skipUnless(HAVE_RSVG, "rsvg-convert not installed")
class Scenes(Base):
    def test_scenes(self):
        self.w("l.svg", HORIZ)
        self.w("d.svg", HORIZ_REV)
        self.w("s.svg", SYMBOL)
        shot = self.w("shot.png", b"")
        Image.new("RGB", (800, 600), "#cccccc").save(shot)
        names = ["website-hero", "launcher", "browser-tab", "business-card", "social-avatar", "social-post",
                 "email-signature", "sticker", "signage", "deck-cover"]
        spec = self.spec({"logos": {"lockupLight": "l.svg", "lockupDark": "d.svg", "symbol": "s.svg"},
                          "colors": {"ink": "#112233", "brand": "#112233", "accent": "#CC5500"},
                          "screenshots": {"website": "shot.png"}, "texts": {"name": "Zed", "url": "zed.test"},
                          "scenes": names})
        out = os.path.join(self.tmp, "sc")
        r = run("scenes.py", spec, "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.splitlines()), len(names))
        self.assertEqual(size(os.path.join(out, "website-hero.png")), (3200, 2000))
        self.assertEqual(size(os.path.join(out, "launcher.png")), (2000, 3400))

    def test_unknown_scene(self):
        self.w("s.svg", SYMBOL)
        r = run("scenes.py", self.spec({"logos": {"symbol": "s.svg"}, "scenes": ["nope"]}), "--out", self.tmp)
        self.assertEqual(r.returncode, 2)


class Deck(Base):
    def test_deck(self):
        img = self.w("a.png", b"")
        Image.new("RGB", (2400, 1200), "#336699").save(img)
        titles = ["Alpha <1>", "Beta", "Gamma"]
        spec = self.spec({"title": "Deck Name", "lang": "uk",
                          "slides": [{"title": titles[0], "text": "one\n\ntwo", "images": ["a.png"], "layout": "hero"},
                                     {"title": titles[1], "images": ["a.png", "a.png"], "layout": "grid"},
                                     {"title": titles[2], "text": "x", "images": ["a.png"], "layout": "split"}]})
        out = os.path.join(self.tmp, "deck.html")
        r = run("deck.py", spec, "--out", out)
        self.assertEqual(r.returncode, 0, r.stderr)
        html = open(out, encoding="utf-8").read()
        self.assertIn("<title>Deck Name</title>", html)
        self.assertIn('lang="uk"', html)
        self.assertIn("Alpha &lt;1&gt;", html)
        for t in titles[1:]:
            self.assertIn(t, html)
        self.assertIn('prefers-color-scheme: dark', html)
        self.assertIn(':root:not([data-theme="light"])', html)
        self.assertIn(':root[data-theme="dark"]', html)
        self.assertIn("background: var(--bg)", html)
        allowed = ("fonts.googleapis.com", "fonts.gstatic.com", "cdnjs.cloudflare.com", "cdn.jsdelivr.net", "unpkg.com")
        for url in re.findall(r"https?://([^/\s\"'<>)]+)", html):
            self.assertIn(url, allowed)
        self.assertLess(os.path.getsize(out), 12 * 1024 * 1024)
        # standalone variant
        out2 = os.path.join(self.tmp, "deck2.html")
        self.assertEqual(run("deck.py", spec, "--out", out2, "--standalone").returncode, 0)
        self.assertTrue(open(out2).read().startswith("<!doctype html>"))

    def test_bad_input(self):
        r = run("deck.py", self.spec({"title": "x", "slides": []}), "--out", os.path.join(self.tmp, "d.html"))
        self.assertEqual(r.returncode, 2)


if __name__ == "__main__":
    unittest.main()
