"""Offline tests for the logo-studio scripts. Run: python3 -m unittest discover tests"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

from PIL import Image

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.join(os.path.dirname(HERE), "scripts")
HAVE_RSVG = bool(shutil.which("rsvg-convert") or os.path.exists("/opt/homebrew/bin/rsvg-convert"))
SVG = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 100 100">'
       '<circle cx="50" cy="50" r="40" fill="#e0301e"/></svg>')
WIDE = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 300 100">'
        '<rect width="300" height="100" fill="#123456"/></svg>')


def run(script, *args):
    return subprocess.run([sys.executable, os.path.join(SCRIPTS, script), *args], capture_output=True, text=True)


class Base(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.t, True)
        self.svg = self.w("mark.svg", SVG)
        self.wide = self.w("wide.svg", WIDE)

    def w(self, name, data):
        p = os.path.join(self.t, name)
        with open(p, "w") as f:
            f.write(data)
        return p


class Contrast(Base):
    def test_pair_black_white(self):
        r = run("contrast.py", "pair", "#000", "#fff")
        self.assertEqual(r.returncode, 0)
        self.assertTrue(r.stdout.startswith("21.00"), r.stdout)

    def test_pair_777(self):
        r = run("contrast.py", "pair", "#777", "#ffffff")
        self.assertAlmostEqual(float(r.stdout.split()[0]), 4.48, places=2)
        self.assertIn("text 4.5: FAIL", r.stdout)

    def test_alpha(self):
        r = run("contrast.py", "pair", "#00000000", "#fff")  # fully transparent = ground
        self.assertTrue(r.stdout.startswith("1.00"))

    def test_table_md(self):
        p = self.w("pal.json", json.dumps({"ink": "#111", "sun": "#f6bc3f"}))
        r = run("contrast.py", "table", "--palette", p, "--grounds", "#fff,#0B0B0C", "--all-pairs", "--md")
        self.assertEqual(r.returncode, 0)
        self.assertIn("| ink #111 |", r.stdout)
        self.assertIn("on sun", r.stdout)

    def test_bad_colour(self):
        self.assertEqual(run("contrast.py", "pair", "nope", "#fff").returncode, 2)


@unittest.skipUnless(HAVE_RSVG, "rsvg-convert missing")
class Raster(Base):
    def test_render(self):
        out = os.path.join(self.t, "out")
        r = run("render.py", self.svg, self.wide, "--sizes", "16,64", "--out", out, "--pad", "10", "--bg", "#ffffff")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(len(r.stdout.split()), 4)
        for n, s in (("mark", 16), ("mark", 64), ("wide", 64)):
            self.assertEqual(Image.open(os.path.join(out, "%s-%d.png" % (n, s))).size, (s, s))

    def test_render_transparent(self):
        out = os.path.join(self.t, "o")
        run("render.py", self.svg, "--sizes", "32", "--out", out)
        self.assertEqual(Image.open(os.path.join(out, "mark-32.png")).convert("RGBA").getpixel((0, 0))[3], 0)

    def test_render_bad(self):
        self.assertEqual(run("render.py", "/nope.svg", "--out", self.t).returncode, 2)

    def test_grid(self):
        items = [{"id": "A", "label": "one", "svg": self.svg},
                 {"id": "B", "label": "two", "svg": self.wide, "round": 2},
                 {"id": "C", "label": "cur", "svg": self.svg, "current": True, "round": 1}]
        ip = self.w("items.json", json.dumps(items))
        out = os.path.join(self.t, "g.png")
        r = run("sheet.py", "grid", "--items", ip, "--out", out, "--cols", "3", "--cell", "100", "--title", "T")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Image.open(out).size, (16 + 3 * 116, 60 + 16 + 100 + 36 + 16))

    def test_grid_rows_from_field(self):
        items = [{"id": "A", "svg": self.svg, "round": 1}, {"id": "B", "svg": self.svg, "round": 2}]
        ip = self.w("i.json", json.dumps(items))
        out = os.path.join(self.t, "g.png")
        self.assertEqual(run("sheet.py", "grid", "--items", ip, "--out", out, "--cell", "100",
                             "--rows-from-field", "round").returncode, 0)
        self.assertEqual(Image.open(out).height, 16 + 2 * (100 + 36 + 16))

    def test_logosheet(self):
        out = os.path.join(self.t, "s.jpg")
        r = run("sheet.py", "logosheet", "--lockup", self.wide, "--symbol", self.svg, "--out", out, "--sizes", "128,32,16")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertEqual(Image.open(out).width, 2400)

    def test_smallsizes(self):
        out = os.path.join(self.t, "p.png")
        r = run("smallsizes.py", self.svg, self.wide, "--out", out, "--zoom", "4")
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(os.path.getsize(out) > 0)


if __name__ == "__main__":
    unittest.main()
