import json, os, re, shutil, struct, subprocess, sys, tempfile, unittest, zlib

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = os.path.join(ROOT, "scripts", "gatepage.py")
TEMPLATE = os.path.join(ROOT, "scripts", "templates", "gate-page.html")
EN = os.path.join(ROOT, "scripts", "strings", "en.json")


def tiny_png(path, rgb=(200, 40, 40)):
    def chunk(t, d):
        c = struct.pack(">I", len(d)) + t + d
        return c + struct.pack(">I", zlib.crc32(t + d) & 0xffffffff)
    row = b"\x00" + bytes(rgb) * 4
    raw = zlib.compress(row * 4)
    with open(path, "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", 4, 4, 8, 2, 0, 0, 0))
                + chunk(b"IDAT", raw) + chunk(b"IEND", b""))


SVG = '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"><circle cx="5" cy="5" r="4"/></svg>'


class GatePageTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp()
        tiny_png(os.path.join(cls.dir, "a.png"))
        with open(os.path.join(cls.dir, "b.svg"), "w") as f:
            f.write(SVG)
        cls.spec = {
            "gateId": "gate3-r1", "title": "Concepts </script><b>x</b>", "project": "Demo", "stage": "Concepts",
            "round": 1, "intro": "Pick what you like.",
            "revisions": [{"rev": 2, "date": "2026-11-30", "text": "Thicker stroke"}],
            "compare": [{"label": "Approved", "image": "a.png"}],
            "sections": [
                {"title": "Marks", "hint": "h", "pick": "each", "cards": [
                    {"id": "R3-1", "label": "One", "images": ["a.png", "b.svg"], "caption": "c", "rev": 2},
                    {"id": "R3-2", "label": "Two", "images": ["b.svg"], "proposed": True, "proposedWhy": "Clearest at 16 px"}]},
                {"title": "Pick one", "pick": "one", "cards": [{"id": "C-1", "label": "C", "images": ["a.png"]}]}],
            "questions": [{"id": "q1", "type": "single", "label": "Q", "options": [{"k": "a", "label": "A"}], "proposed": "a", "proposedWhy": "Because"},
                          {"id": "q2", "type": "text", "label": "T", "proposed": "Suggested words", "proposedWhy": "Short"}],
        }
        cls.spec_path = os.path.join(cls.dir, "spec.json")
        with open(cls.spec_path, "w") as f:
            json.dump(cls.spec, f)
        cls.out = os.path.join(cls.dir, "page.html")
        cls.proc = subprocess.run([sys.executable, SCRIPT, cls.spec_path, "--out", cls.out], capture_output=True, text=True)
        with open(cls.out, encoding="utf-8") as f:
            cls.html = f.read()

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.dir, ignore_errors=True)

    def block(self, ident):
        m = re.search(r'<script type="application/json" id="%s">(.*?)</script>' % ident, self.html, re.S)
        self.assertIsNotNone(m, ident)
        return m.group(1)

    def test_spec_embedded_and_escaped(self):
        raw = self.block("spec")
        self.assertNotIn("<", raw)
        self.assertIn("\\u003c/script>", raw)
        data = json.loads(raw)
        self.assertEqual(data["gateId"], "gate3-r1")
        self.assertEqual(data["title"], self.spec["title"])
        self.assertEqual(data["strings"]["send"], json.load(open(EN))["send"])
        self.assertIn("<title>Concepts &lt;/script&gt;&lt;b&gt;x&lt;/b&gt;</title>", self.html)

    def test_images_are_data_uris(self):
        raw = self.block("imgs")
        self.assertNotIn("<", raw)
        imgs = json.loads(raw)
        self.assertEqual(sorted(imgs), ["a.png", "b.svg"])
        self.assertTrue(imgs["a.png"].startswith("data:image/png;base64,"))
        self.assertTrue(imgs["b.svg"].startswith("data:image/svg+xml;base64,"))

    def test_capabilities_last_stdout_line(self):
        self.assertEqual(self.proc.returncode, 0, self.proc.stderr)
        self.assertEqual(json.loads(self.proc.stdout.strip().splitlines()[-1]), {"db": {}, "user": {}, "comments": {}})

    def test_template_keys_match_en_json(self):
        tpl = open(TEMPLATE, encoding="utf-8").read()
        en = json.load(open(EN, encoding="utf-8"))
        used = set(re.findall(r"\bS\('([a-z0-9_]+)'", tpl))
        used |= set(re.findall(r'data-s[ap]?="([a-z0-9_]+)"', tpl))
        self.assertTrue(used)
        self.assertEqual(sorted(used - set(en)), [], "template uses keys missing from en.json")
        self.assertEqual(sorted(set(en) - used), [], "en.json has keys the template never uses")

    def test_no_hardcoded_copy_in_template(self):
        tpl = open(TEMPLATE, encoding="utf-8").read()
        body = re.sub(r"<(script|style)\b.*?</\1>", "", tpl, flags=re.S)
        body = body.replace("__TITLE__", "")
        for text in re.findall(r">([^<>]+)<", body):
            self.assertFalse(re.search(r"[A-Za-z]{2}", text), "hardcoded text: %r" % text)
        self.assertIsNone(re.search(r"\bS\([^)]*\)\s*(\|\||\?\?)\s*['\"`]", tpl), "string fallback in code")
        self.assertIsNone(re.search(r"localisedOr|\?\?\s*['\"][A-Z]", tpl))

    def test_missing_string_hides_element(self):
        tpl = open(TEMPLATE, encoding="utf-8").read()
        self.assertIn("if(t) e.textContent=t; else e.hidden=true;", tpl)
        self.assertIn("typeof STR[k]==='string'?STR[k]:''", tpl)
        out = os.path.join(self.dir, "p2.html")
        spec = dict(self.spec, strings={"send": ""})
        sp = os.path.join(self.dir, "s2.json")
        json.dump(spec, open(sp, "w"))
        r = subprocess.run([sys.executable, SCRIPT, sp, "--out", out], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)
        raw = re.search(r'id="spec">(.*?)</script>', open(out, encoding="utf-8").read(), re.S).group(1)
        self.assertEqual(json.loads(raw)["strings"]["send"], "")

    def test_question_proposals_embedded_not_preselected(self):
        data = json.loads(self.block("spec"))
        self.assertEqual(data["questions"][0]["proposed"], "a")
        self.assertEqual(data["questions"][1]["proposedWhy"], "Short")
        tpl = open(TEMPLATE, encoding="utf-8").read()
        self.assertIn("S('take_proposed')", tpl)
        self.assertNotRegex(tpl, r"st\.answers\s*=\s*\{[^}]*proposed")

    def test_missing_image_fails(self):
        spec = json.loads(json.dumps(self.spec))
        spec["sections"][0]["cards"][0]["images"] = ["nope.png"]
        sp = os.path.join(self.dir, "s3.json")
        json.dump(spec, open(sp, "w"))
        r = subprocess.run([sys.executable, SCRIPT, sp, "--out", os.path.join(self.dir, "p3.html")], capture_output=True, text=True)
        self.assertEqual(r.returncode, 2)
        self.assertIn("image not found", r.stderr)

    def test_inline_script_parses(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("node not installed")
        scripts = re.findall(r"<script>(.*?)</script>", self.html, re.S)
        self.assertEqual(len(scripts), 1)
        p = os.path.join(self.dir, "inline.js")
        open(p, "w", encoding="utf-8").write(scripts[0])
        r = subprocess.run([node, "--check", p], capture_output=True, text=True)
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
