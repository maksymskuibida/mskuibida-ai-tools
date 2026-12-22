"""Tests for a TAKEN Unit (AI-DLC 2.12.0, "work teams build"): there is no claim stamp, the Unit's build is the active
record, its rhythm is in that record's state, and its end gate is the engine's Construction checkpoint. The command shapes
and outputs are the ones the real 2.12.0 engine printed.
Run: python3 -m unittest discover -s plugins/approval-gates/tests"""

import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_gate_guard import INTENT, URL, gate_question  # noqa: E402
from test_unit_rhythm_guard import UNIT, UnitCase  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "scripts", "unit_rhythm.py")
ASKED = {"stdout": json.dumps({"kind": "unit", "unit": UNIT, "verified": True, "approved": False, "human_required": True,
                               "evidence": {"error": None}})}
REFUSED = {"stdout": json.dumps({"error": "checkpoint-approval requires the person's reply to this question"})}
VERIFIED = f"Verified with `bun test` (exit 0). Approve this completed {UNIT}?"


class TakenCase(UnitCase):
    def setUp(self):
        super().setUp()
        self.take()

    def stamp(self, rhythm, unit=UNIT):
        """A taken build has no stamp."""

    def take(self, iteration="unit-major", checkpoints="enabled", unit=UNIT):
        with open(os.path.join(self.project, "aidlc", "active-space"), "w", encoding="utf-8") as f:
            f.write("default\n")
        with open(os.path.join(self.project, "aidlc", "spaces", "default", "intents", "active-intent"), "w", encoding="utf-8") as f:
            f.write(INTENT + "\n")
        path = os.path.join(self.record, "aidlc-state.md")
        if not hasattr(self, "plain"):
            self.plain = ""
            if os.path.exists(path):
                with open(path, encoding="utf-8") as f:
                    self.plain = f.read()
        with open(path, "w", encoding="utf-8") as f:
            f.write(self.plain + f"\n- **Unit Build**: {unit}\n- **Construction Iteration**: {iteration}\n"
                                 f"- **Construction Checkpoints**: {checkpoints}\n")

    def write_stamp(self, *parts, rhythm="unit-end", unit=UNIT):
        path = os.path.join(self.project, *parts)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"unit": unit, "gate_rhythm": rhythm}, f)

    def checkpoint(self, action, more="", kind="--kind unit", unit=f"--unit {UNIT}"):
        return {"command": f"aidlc engine bolt checkpoint --action {action} {unit} {kind} {more}".strip()}

    def open_checkpoint(self, response=None, **kw):
        code, out, err = self.post("Bash", self.checkpoint("ask", **kw), response or ASKED)
        self.assertEqual(code, 0, err)
        return out

    def end_question(self, labels=("Approve", "Request Changes")):
        return self.pre("AskUserQuestion", gate_question(VERIFIED, labels=labels))

    def publish_end(self):
        self.write_bundle(self.end_id)
        self.said(f"**Read:** {URL}#{self.end_id}")


class TestRhythm(TakenCase):
    def read(self):
        done = subprocess.run([sys.executable, SCRIPT, "--project-dir", self.project], capture_output=True, text=True, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout)

    def test_a_taken_unit(self):
        self.assertEqual(self.read(), {"unit": UNIT, "rhythm": "unit-end", "source": "take"})
        for pair in (("stage-major", "disabled"), ("unit-major", "disabled"), ("stage-major", "enabled")):
            self.take(*pair)
            self.assertEqual(self.read()["rhythm"], "per-stage", pair)

    def test_the_build_wins_over_a_stamp(self):
        self.write_stamp("aidlc", ".aidlc-unit-scope.json", rhythm="per-stage", unit="u9-other")
        self.assertEqual(self.read()["unit"], UNIT)

    def test_a_claim_at_both_places(self):
        self.take(unit="")
        self.assertEqual(self.read(), {"unit": None, "rhythm": "per-stage", "source": None})
        self.write_stamp("aidlc", ".aidlc-unit-scope.json")
        self.assertEqual(self.read(), {"unit": UNIT, "rhythm": "unit-end", "source": "claim"})
        self.write_stamp("aidlc", ".aidlc-engine", "units", "claimed.json", unit="u3-new")
        self.assertEqual(self.read()["unit"], "u3-new")


class TestTakenPlanPage(TakenCase):
    def test_the_plan_page_is_the_unit_end_one(self):
        out = self.context(self.open_plan())
        self.assertIn(f"draft --page plan --unit {UNIT}", out)
        self.assertEqual(self.plan_question()[0], 2)
        self.write_bundle(self.plan_id)
        self.said(f"**Read:** {URL}#{self.plan_id}")
        code, _out, err = self.plan_question()
        self.assertEqual(code, 0, err)

    def test_a_per_stage_take_keeps_the_page_per_stage(self):
        self.take("stage-major", "disabled")
        self.open_plan()
        self.assertEqual(self.state_of()["pending"]["rhythm"], "per-stage")


class TestCheckpoint(TakenCase):
    def test_ask_opens_the_unit_end_gate(self):
        out = self.context(self.open_checkpoint())
        self.assertIn(f"draft --page unit-end --unit {UNIT}", out)
        pending = self.state_of()["pending"]
        self.assertEqual((pending["kind"], pending["rhythm"], pending["unit"], pending["stage"]),
                         ("gate", "unit-end", UNIT, "code-generation"))

    def test_a_command_without_unit_or_kind_is_this_unit(self):
        self.open_checkpoint(unit="", kind="")
        self.assertEqual(self.state_of()["pending"]["unit"], UNIT)

    def test_question_and_answer_wait_for_the_page(self):
        self.open_checkpoint()
        answer = self.checkpoint("approve", "--user-input Approve")
        code, _out, err = self.end_question()
        self.assertEqual(code, 2)
        self.assertIn("unit-end page", err)
        self.assertEqual(self.pre("Bash", answer)[0], 2)
        self.publish_end()
        code, _out, err = self.end_question()
        self.assertEqual(code, 0, err)
        code, _out, err = self.pre("Bash", answer)
        self.assertEqual(code, 0, err)
        self.post("Bash", answer, {"stdout": json.dumps({"unit": UNIT, "approved": True, "evidence": {"error": None}})})
        self.assertIsNone(self.state_of()["pending"])

    def test_a_reject_closes_the_gate_only_when_the_engine_took_it(self):
        self.open_checkpoint()
        reject = self.checkpoint("reject", "--user-input 'Request Changes' --reason 'Rename it'")
        self.assertEqual(self.pre("Bash", reject)[0], 2)
        self.publish_end()
        self.assertEqual(self.pre("Bash", reject)[0], 0)
        self.post("Bash", reject, REFUSED)
        self.assertIsNotNone(self.state_of()["pending"])
        self.post("Bash", reject, {"stdout": json.dumps({"unit": UNIT, "approved": False})})
        self.assertIsNone(self.state_of()["pending"])

    def test_an_answer_with_no_gate_seen_still_needs_the_page(self):
        code, _out, err = self.pre("Bash", self.checkpoint("approve", "--user-input Approve"))
        self.assertEqual(code, 2)
        self.assertIn("unit-end page", err)

    def test_an_approval_the_engine_gives_itself_needs_no_page(self):
        code, _out, err = self.pre("Bash", self.checkpoint("approve"))
        self.assertEqual(code, 0, err)

    def test_an_ask_the_engine_refused_opens_nothing(self):
        self.assertEqual(self.open_checkpoint(REFUSED), "")
        self.assertIsNone((self.state_of() or {}).get("pending"))

    def test_other_checkpoints_are_left_alone(self):
        self.assertEqual(self.open_checkpoint(kind="--kind skeleton"), "")
        self.assertEqual(self.pre("Bash", self.checkpoint("approve", "--user-input Approve", kind="--kind skeleton"))[0], 0)
        self.take("stage-major", "disabled")
        self.assertEqual(self.open_checkpoint(), "")
        self.assertEqual(self.pre("Bash", self.checkpoint("approve", "--user-input Approve"))[0], 0)

    def test_the_command_inside_a_longer_line(self):
        self.open_checkpoint()
        line = {"command": f"cd . && FOO=1 aidlc engine bolt checkpoint --action approve --unit {UNIT} --kind unit --user-input Approve; echo ok"}
        self.assertEqual(self.pre("Bash", line)[0], 2)


class TestVerificationCommandQuestion(TakenCase):
    def ask(self, question, header):
        q = gate_question(question, labels=("Approve", "Request Changes"))
        q["questions"][0]["header"] = header
        return self.pre("AskUserQuestion", q)

    def test_it_is_no_gate(self):
        code, _out, err = self.ask("Use this command to verify each completed Unit? `bun test`", "Verification")
        self.assertEqual(code, 0, err)

    def test_the_header_alone_does_not_hide_a_gate(self):
        self.open_checkpoint()
        self.assertEqual(self.ask(VERIFIED, "Verification")[0], 2)


del UnitCase

if __name__ == "__main__":
    unittest.main()
