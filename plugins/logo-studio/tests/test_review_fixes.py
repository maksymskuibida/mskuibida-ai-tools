import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / "scripts"


def run(script, *args, env=None):
    e = dict(os.environ)
    e.pop("CLAUDE_PLUGIN_DATA", None)
    e.update(env or {})
    r = subprocess.run([sys.executable, str(S / script), *args], capture_output=True, text=True, env=e)
    return r.returncode, r.stdout, r.stderr


class QuestionsOnlyGate(unittest.TestCase):
    def gate(self, spec):
        with tempfile.TemporaryDirectory() as d:
            sp = os.path.join(d, "s.json")
            out = os.path.join(d, "o.html")
            json.dump(spec, open(sp, "w"))
            code, _, err = run("gatepage.py", sp, "--out", out)
            return code, err, (open(out, encoding="utf-8").read() if code == 0 else "")

    def test_questions_without_sections(self):
        q = [{"id": "q1", "type": "text", "label": "Name?"}]
        for extra in ({}, {"sections": []}):
            code, err, html = self.gate(dict(gateId="kick", title="Kickoff", questions=q, **extra))
            self.assertEqual(code, 0, err)
            self.assertIn('"q1"', html)

    def test_needs_sections_or_questions(self):
        for extra in ({}, {"sections": []}, {"questions": []}):
            code, err, _ = self.gate(dict(gateId="kick", title="Kickoff", **extra))
            self.assertEqual(code, 2)
            self.assertIn("at least one", err)


class DataDir(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.home = self.t.name
        self.base = Path(self.home, ".claude", "plugins", "data")
        self.base.mkdir(parents=True)
        self.env = {"HOME": self.home}

    def tearDown(self):
        self.t.cleanup()

    def path(self, *a, env=None):
        return run("settings.py", *a, "path", env=env or self.env)[1].strip()

    def test_default_when_nothing_exists(self):
        self.assertEqual(self.path(), str(self.base / "logo-studio" / "settings.md"))

    def test_single_marketplace_dir(self):
        (self.base / "logo-studio-mskuibida-tooling").mkdir()
        self.assertEqual(self.path(), str(self.base / "logo-studio-mskuibida-tooling" / "settings.md"))

    def test_newest_of_several(self):
        a, b = self.base / "logo-studio-a", self.base / "logo-studio-b"
        a.mkdir()
        b.mkdir()
        os.utime(a, (1, 1))
        self.assertEqual(self.path(), str(b / "settings.md"))

    def test_env_and_flag_win(self):
        (self.base / "logo-studio-x").mkdir()
        env = dict(self.env, CLAUDE_PLUGIN_DATA=str(self.base / "envdir"))
        self.assertEqual(self.path(env=env), str(self.base / "envdir" / "settings.md"))
        self.assertEqual(run("settings.py", "--data", str(self.base / "flag"), "path", env=env)[1].strip(),
                         str(self.base / "flag" / "settings.md"))
        env["CLAUDE_PLUGIN_DATA"] = ""
        self.assertEqual(self.path(env=env), str(self.base / "logo-studio-x" / "settings.md"))

    def test_stagelog_reads_same_dir(self):
        d = self.base / "logo-studio-m"
        d.mkdir()
        (d / "settings.md").write_text("stageLog.rotateKB: 1\n")
        proj = Path(self.home, "proj")
        proj.mkdir()
        (proj / "stage-log.md").write_text("x" * 2048)
        code, out, _ = run("stagelog.py", str(proj), "rotate", env=self.env)
        self.assertEqual(code, 0)
        self.assertIn("rotated", out)
        self.assertEqual(run("stagelog.py", "--data", str(d), str(proj), "parts", env=self.env)[0], 0)
        self.assertEqual(run("vc.py", "--help", env=self.env)[0], 0)


class NoHardcodedCopy(unittest.TestCase):
    def test_plan_title_empty_when_absent(self):
        with tempfile.TemporaryDirectory() as d:
            sp = os.path.join(d, "PLAN.json")
            json.dump({"stages": [{"name": "a", "status": "done"}]}, open(sp, "w"))
            o = os.path.join(d, "o.html")
            code, _, err = run("planpage.py", sp, "--out", o)
            self.assertEqual(code, 0, err)
            self.assertNotIn("<title", open(o, encoding="utf-8").read())

    def test_no_blickmahl_defaults(self):
        for f in S.glob("*.py"):
            self.assertNotIn("0B0B0C", f.read_text().upper(), f.name)


class Suggest(unittest.TestCase):
    def test_pair_suggests_passing_shade(self):
        code, out, _ = run("contrast.py", "pair", "#777777", "#ffffff", "--suggest")
        self.assertEqual(code, 0)
        self.assertIn("text #", out)
        sugg = out.split("nearest passing: text ")[1].split()[0]
        _, o2, _ = run("contrast.py", "pair", sugg, "#ffffff")
        self.assertIn("AA text 4.5: PASS", o2)

    def test_pair_pass_prints_nothing_extra(self):
        out = run("contrast.py", "pair", "#000000", "#ffffff", "--suggest")[1]
        self.assertNotIn("nearest", out)

    def test_table_suggest(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "p.json")
            json.dump({"grey": "#222222", "gold": "#8a7a30"}, open(p, "w"))
            code, out, _ = run("contrast.py", "table", "--palette", p, "--grounds", "#ffffff,#111111", "--suggest")
            self.assertEqual(code, 0)
            self.assertIn("grey #222222 on #111111", out)
            self.assertIn("text #", out)
            self.assertIn("gfx #", out)
            self.assertNotIn("grey #222222 on #ffffff", out)
            self.assertNotIn("nearest", run("contrast.py", "table", "--palette", p)[1])


if __name__ == "__main__":
    unittest.main()
