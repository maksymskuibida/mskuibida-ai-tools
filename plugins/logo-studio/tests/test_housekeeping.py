import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

S = Path(__file__).resolve().parent.parent / "scripts"


def run(script, *args):
    r = subprocess.run([sys.executable, str(S / script), *args], capture_output=True, text=True)
    return r.returncode, r.stdout, r.stderr


class Settings(unittest.TestCase):
    def setUp(self):
        self.t = tempfile.TemporaryDirectory()
        self.d = self.t.name

    def tearDown(self):
        self.t.cleanup()

    def st(self, *a):
        return run("settings.py", "--data", self.d, *a)

    def test_flow(self):
        self.assertEqual(self.st("get", "options.directions")[1].strip(), "8")  # no file yet
        code, out, _ = self.st("init")
        self.assertEqual(code, 0)
        self.assertTrue(Path(out.strip()).exists())
        self.assertEqual(self.st("get", "nope")[0], 2)
        self.assertEqual(self.st("set", "nope", "1")[0], 2)
        self.assertEqual(self.st("set", "nope", "1", "--new")[0], 0)
        self.st("set", "options.directions", "5")
        self.assertEqual(self.st("get", "options.directions")[1].strip(), "5")
        self.assertEqual(self.st("get", "agents.renderer.model")[1].strip(), "sonnet")
        self.st("amend", "keep it warm")
        self.st("amend", "no gradients")
        out = self.st("amendments")[1]
        self.assertIn("keep it warm", out)
        self.assertNotIn("<!--", out)
        self.st("unamend", "1")
        out = self.st("amendments")[1]
        self.assertNotIn("keep it warm", out)
        self.assertIn("no gradients", out)
        self.assertEqual(self.st("unamend", "9")[0], 2)
        self.assertIn("options.directions: 5", self.st("fields")[1])

    def test_missing_file_set_and_amend(self):
        self.assertEqual(self.st("amendments")[1], "")
        self.st("set", "freshEyes", "never")
        self.assertEqual(self.st("get", "freshEyes")[1].strip(), "never")
        self.assertIn("## Amendments", (Path(self.d) / "settings.md").read_text())

    def test_hand_edits(self):
        (Path(self.d) / "settings.md").write_text(
            "# Logo studio settings\n\n<!-- x -->\n\nfreshEyes:   always  \n\nsome note\n\n## Amendments\n"
            "<!-- c -->\n\nAlways ask about the name first.\n\n- 2026-01-01: a\n  continued\n- 2026-01-02: b\n")
        self.assertEqual(self.st("get", "freshEyes")[1].strip(), "always")
        out = self.st("amendments")[1]
        self.assertIn("Always ask about the name first.", out)
        self.st("unamend", "1")
        out = self.st("amendments")[1]
        self.assertNotIn("continued", out)
        self.assertIn("b", out)
        self.st("set", "freshEyes", "ask")
        self.assertIn("some note", (Path(self.d) / "settings.md").read_text())


class StageLog(unittest.TestCase):
    def test_rotate_and_append(self):
        with tempfile.TemporaryDirectory() as d, tempfile.TemporaryDirectory() as data:
            def sl(*a):
                return run("stagelog.py", d, "--data", data, *a)
            self.assertEqual(sl("append", "--stage", "2", "--round", "1", "first")[0], 0)
            log = (Path(d) / "stage-log.md").read_text()
            self.assertIn("## Stage 2", log)
            self.assertIn("Stage 2 · R1 · first", log)
            sl("append", "--stage", "2", "second")
            self.assertEqual((Path(d) / "stage-log.md").read_text().count("## Stage 2"), 1)
            self.assertEqual(sl("rotate", "--max-kb", "100")[1], "")
            self.assertIn("stage-log-1.md", sl("rotate", "--max-kb", "0.01")[1])
            self.assertTrue((Path(d) / "stage-log-1.md").exists())
            self.assertIn("(stage-log-1.md)", (Path(d) / "stage-log.md").read_text())
            sl("append", "--stage", "3", "x" * 100)
            sl("rotate", "--max-kb", "0.01")
            self.assertTrue((Path(d) / "stage-log-2.md").exists())
            names = [Path(l).name for l in sl("parts")[1].split()]
            self.assertEqual(names, ["stage-log-1.md", "stage-log-2.md", "stage-log.md"])


class Project(unittest.TestCase):
    def test_init_no_overwrite(self):
        with tempfile.TemporaryDirectory() as t:
            d = Path(t) / "p"
            code, out, _ = run("project.py", "init", str(d), "--name", "Acme")
            self.assertEqual(code, 0)
            for f in ["README.md", "brief.md", "research.md", "stage-log.md"]:
                self.assertTrue((d / f).is_file())
            for f in ["source", "exports", "boards", "delivery", "assets/screenshots", "tools"]:
                self.assertTrue((d / f).is_dir())
            self.assertIn("Retro", (d / "README.md").read_text())
            (d / "brief.md").write_text("mine")
            code, out, _ = run("project.py", "init", str(d), "--name", "Other")
            self.assertEqual((d / "brief.md").read_text(), "mine")
            self.assertEqual(out.strip(), "")


class PlanPage(unittest.TestCase):
    def test_render(self):
        names = ["Kick-off", "Discovery", "Directions", "Thumbnails", "Concepts", "Shape", "Colour",
                 "Real world", "Delivery", "Present", "Retro"]
        plan = {"title": "Acme logo", "strings": {"done": "Done", "current": "Now", "gate": "Open the page"},
                "stages": [{"name": n, "status": "done" if i == 0 else "current" if i == 1 else "next",
                            "outcome": f"out {i}", "gate_url": "https://x.test/g"} for i, n in enumerate(names)],
                "revisions": [{"rev": "r1", "date": "2026-11-30", "text": "first"}],
                "links": [{"label": "Brief", "url": "https://x.test/b"}]}
        with tempfile.TemporaryDirectory() as t:
            p, o = Path(t) / "p.json", Path(t) / "o.html"
            p.write_text(json.dumps(plan))
            self.assertEqual(run("planpage.py", str(p), "--out", str(o))[0], 0)
            h = o.read_text()
            for n in names:
                self.assertIn(n, h)
            self.assertIn("Done", h)
            self.assertIn('data-theme="dark"', h)
            self.assertNotIn("Next</", h)          # no 'next' string: pill hidden
            self.assertNotIn(">Revision", h)       # no 'revisions' heading string: heading hidden
            self.assertEqual(h.count('class="pill"'), 2)
            self.assertEqual(run("planpage.py", str(Path(t) / "none.json"), "--out", str(o))[0], 2)


class Vc(unittest.TestCase):
    def test_help(self):
        self.assertEqual(run("vc.py", "--help")[0], 0)

    def test_not_listening(self):
        code, _, err = run("vc.py", "doc_inspect", "--port", "1")
        self.assertEqual(code, 2)
        self.assertIn("not listening", err)


if __name__ == "__main__":
    unittest.main()
