"""Tests for a Unit that is TAKEN (AI-DLC 2.12.0, `aidlc engine unit take`): the dialog before the take, the commands that
bring the build to the answer after it, and the dialog without the plugin's mod. The outputs and the state file are the
shapes the real 2.12.0 engine wrote.
Run: python3 -m unittest discover -s plugins/unit-claim/tests"""

import json
import os
import subprocess
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from test_claim import CLAIMED, INTENT, STORIES, UNIT, UNIT_OF_WORK, Case, cc, guard  # noqa: E402

PLAN = "00000001"
TAKE = f"aidlc engine unit take {UNIT} --plan {PLAN} --from 'git@example.com:team/repo.git'"
BUILD = "261222-day-navigation"
TAKEN = {"stdout": json.dumps({"taken": True, "unit": UNIT, "team": "default", "space": "default", "record": BUILD})}
RESUMED = {"stdout": json.dumps({"taken": True, "resumed": True, "unit": UNIT, "record": BUILD})}
NEXT = {"command": "aidlc engine orchestrate next"}
STAGES_Q = f"Which design stages run for `{UNIT}`?"
RHYTHM_Q = f"Which approval rhythm for `{UNIT}`?"
DESIGN = ("functional-design", "nfr-requirements", "nfr-design", "infrastructure-design")


class TakeCase(Case):
    def setUp(self):
        super().setUp()
        tools = os.path.join(self.project, ".claude", "tools")
        os.makedirs(tools)
        with open(os.path.join(tools, "aidlc-unit.ts"), "w") as f:
            f.write('const u = "Usage: aidlc-unit claim <unit> [--team <label>] [--rhythm per-stage|unit-end] [--skip-stages <s>]";\n'
                    "async function takeUnit(args) {}\n")

    def build(self, rhythm=("stage-major", "disabled"), rows=None, unit=UNIT, select=True):
        """The build a take leaves: a record of its own, selected, with the lead's settings."""
        rows = rows or {"functional-design": ("-", "EXECUTE"), "nfr-requirements": (" ", "EXECUTE"),
                        "nfr-design": (" ", "EXECUTE"), "infrastructure-design": (" ", "SKIP"), "code-generation": (" ", "EXECUTE")}
        intents = os.path.join(self.project, "aidlc", "spaces", "default", "intents")
        os.makedirs(os.path.join(intents, BUILD), exist_ok=True)
        with open(os.path.join(intents, BUILD, "aidlc-state.md"), "w", encoding="utf-8") as f:
            f.write(f"# State\n\n- **Unit Build**: {unit}\n- **Home Work**: 11111111-2222-4333-8444-5555{PLAN}\n"
                    f"- **Construction Iteration**: {rhythm[0]}\n- **Construction Checkpoints**: {rhythm[1]}\n\n## Stage Progress\n\n"
                    + "".join(f"- [{box}] {slug} — {plan}\n" for slug, (box, plan) in rows.items()))
        if select:
            with open(os.path.join(intents, "active-intent"), "w") as f:
                f.write(BUILD + "\n")

    def ref(self, name, files):
        """A ref of the shared plan as the engine fetches it: one commit holding `files`."""
        env = dict(os.environ, GIT_INDEX_FILE=os.path.join(self.tmp, "index-" + name.replace("/", "-")),
                   GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_SYSTEM=os.devnull)

        def git(*args, text=None):
            return subprocess.run(["git", "-C", self.project, *args], input=text, capture_output=True, text=True, check=True, env=env).stdout.strip()
        if not os.path.isdir(os.path.join(self.project, ".git")):
            git("init", "-q")
            git("config", "user.name", "dana")
            git("config", "user.email", "dana@example.com")
        for path, text in files.items():
            git("update-index", "--add", "--cacheinfo", f"100644,{git('hash-object', '-w', '--stdin', text=text)},{path}")
        git("update-ref", name, git("commit-tree", git("write-tree"), "-m", "x"))

    def bash(self, command):
        return self.pre("Bash", {"command": command})

    def took(self, response=None, command=TAKE):
        code, out, err = self.post("Bash", {"command": command}, response or TAKEN)
        self.assertEqual(code, 0, err)
        return self.context(out) if out.strip() else ""

    def dialog(self, answers, options=("unit-end", "per-stage"), source=f"unit-claim:{UNIT}"):
        ti = {"questions": [{"question": RHYTHM_Q, "options": [{"label": o} for o in options]}], "metadata": {"source": source}}
        code, out, err = self.post("AskUserQuestion", ti, {"questions": ti["questions"], "answers": answers})
        self.assertEqual(code, 0, err)
        return self.context(out) if out.strip() else ""

    def status(self):
        return json.loads(self.run_script("status", "--unit", UNIT).stdout)


class TestBeforeTheTake(TakeCase):
    def test_every_spelling_is_refused_until_the_answer(self):
        for command in (TAKE, TAKE.replace("aidlc engine unit", "aidlc unit"), f"bun .claude/tools/aidlc-unit.ts take {UNIT} --plan {PLAN}",
                        f"cd x && {TAKE} 2>&1 | head -5", f"aidlc engine unit take --plan {PLAN} {UNIT}",
                        TAKE.replace("aidlc ", "aidlc --quiet "), TAKE.replace("aidlc ", "aidlc --project-dir . "),
                        f"aidlc engine unit take \\\n  {UNIT} --plan {PLAN}"):
            code, _out, err = self.bash(command)
            self.assertEqual(code, 2, command)
            self.assertIn(f"questions --unit {UNIT}", err)
        self.answer()
        self.assertEqual(self.bash(TAKE)[0], 0)

    def test_help_is_help(self):
        self.assertEqual(self.bash(f"aidlc engine unit take {UNIT} --help")[0], 0)
        self.assertEqual(self.bash(f"aidlc engine unit claim {UNIT} --help")[0], 0)

    def test_a_take_that_names_no_unit(self):
        code, _out, err = self.bash(f"aidlc engine unit take --plan {PLAN}")
        self.assertEqual(code, 2)
        self.assertIn("names no Unit", err)

    def test_the_offer_says_to_open_the_dialog(self):
        said = self.took({"stdout": json.dumps({"kind": "ask", "ask_type": "unit-take"})}, NEXT["command"])
        self.assertIn("open its claim dialog before you run its take", said)

    def test_the_prompt_names_a_take(self):
        code, out, _err = self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": f"run {TAKE}"})
        self.assertEqual(code, 0)
        self.assertIn(f"questions --unit {UNIT}", self.context(out))

    def test_the_next_step_after_the_answer_is_a_take(self):
        said = self.answer()["next"]
        self.assertIn(f"aidlc engine unit take {UNIT}", said)

    def test_parsing(self):
        self.assertEqual(guard.takes(TAKE), [(UNIT, PLAN)])
        self.assertEqual(guard.takes("echo take it"), [])
        for command, goes in (("aidlc engine orchestrate next", True), ("bun x/aidlc-orchestrate.ts continue abc", True),
                              ("aidlc next", True), ("aidlc continue abc", True), ("aidlc --project-dir . engine orchestrate next", True),
                              ("aidlc engine unit list next", False), ("ls aidlc/next", False),
                              ("aidlc engine orchestrate report --stage x --result skipped --reason next", False)):
            self.assertEqual(guard.goes_on(command), goes, command)


class TestAfterTheTake(TakeCase):
    def test_the_commands_come_in_the_order_the_engine_accepts(self):
        self.answer("none", "unit-end")
        self.build()
        said = self.took()
        order = [said.index(c) for c in ("set-construction-iteration unit-major", "set-construction-checkpoints enabled",
                                         "recompose --skip nfr-requirements,nfr-design ", "report --stage functional-design")]
        self.assertEqual(order, sorted(order))
        self.assertNotIn("infrastructure-design --", said)  # the lead's plan skips it already

    def test_next_waits_until_the_build_matches(self):
        self.answer("functional-design", "unit-end")
        self.build()
        self.took()
        code, _out, err = self.pre("Bash", NEXT)
        self.assertEqual(code, 2)
        self.assertIn("set-construction-iteration unit-major", err)
        self.assertIn(f"forget --unit {UNIT}", err)
        self.build(("unit-major", "enabled"), {"functional-design": ("-", "EXECUTE"), "nfr-requirements": (" ", "SKIP"),
                                               "nfr-design": (" ", "SKIP"), "code-generation": (" ", "EXECUTE")})
        self.assertEqual(self.pre("Bash", NEXT)[0], 0)
        said = self.took({"stdout": "{}"}, "aidlc engine recompose --skip nfr-requirements,nfr-design")
        self.assertIn("now has the developer's choice: the unit-end rhythm, without NFR Requirements, NFR Design", said)
        self.build()  # later changes to the build are the developer's own
        self.assertEqual(self.pre("Bash", NEXT)[0], 0)

    def test_the_commands_and_next_in_one_line(self):
        self.answer("functional-design,nfr-design", "unit-end")
        self.build()
        self.took()
        commands = cc.apply_commands(self.project, UNIT, cc.choice_for(self.project, UNIT))
        self.assertEqual(self.bash(" && ".join([*commands, NEXT["command"]]))[0], 0)
        self.assertEqual(self.bash(" && ".join([commands[0], NEXT["command"]]))[0], 2)

    def test_forget_lets_the_build_go_on(self):
        self.answer("none", "unit-end")
        self.build()
        self.took()
        self.run_script("forget", "--unit", UNIT)
        self.assertEqual(self.pre("Bash", NEXT)[0], 0)

    def test_a_build_that_already_matches(self):
        self.answer("functional-design,nfr-requirements,nfr-design,infrastructure-design", "per-stage")
        self.build()
        self.assertIn("its build has the developer's choice", self.took())
        self.assertEqual(self.pre("Bash", NEXT)[0], 0)

    def test_the_answers_message_goes_with_the_rhythm(self):
        messages = os.path.join(self.project, "aidlc", ".aidlc-engine", "sessions", "messages")
        os.makedirs(messages)
        for ident, at, question in (("aaaaaaaa1", "2026-12-22T10:00:00Z", RHYTHM_Q), ("bbbbbbbb2", "2026-12-22T11:00:00Z", "Other?")):
            with open(os.path.join(messages, ident + ".json"), "w") as f:
                json.dump({"id": ident, "at": at, "source": "picker", "picker": [{"question": question, "reply": "unit-end"}]}, f)
        self.answer("functional-design", "unit-end")
        self.build()
        self.assertIn("set-construction-iteration unit-major --message aaaaaaaa1", self.took())

    def test_a_claim_the_engine_answers_as_a_take(self):
        self.answer("functional-design", "unit-end")
        self.build()
        said = self.took(command=f"aidlc engine unit claim {UNIT} --rhythm unit-end --skip-stages nfr-requirements")
        self.assertIn("recompose --skip nfr-requirements,nfr-design", said)

    def test_taken_with_no_answer(self):
        self.build()
        self.assertIn("has not chosen its design stages and rhythm yet", self.took())
        self.answer("none", "unit-end")  # answered after the take: it belongs to this build
        self.assertEqual(self.pre("Bash", NEXT)[0], 2)

    def test_a_take_that_failed_uses_no_answer(self):
        self.answer()
        self.took({"stdout": '{"error":"someone has it"}'})
        self.assertFalse(self.status()["used"])


    def test_the_newest_answer_is_the_one_applied(self):
        """An answer left open under `no-intent` by a take that failed is not used for a later take."""
        intents = os.path.join(self.project, "aidlc", "spaces", "default", "intents")
        os.remove(os.path.join(intents, "active-intent"))
        self.answer("none", "unit-end")
        self.assertEqual(self.bash(TAKE)[0], 0)
        self.took({"stdout": '{"error":"waits for another Unit"}'})
        os.makedirs(os.path.join(intents, "261220-other"))
        with open(os.path.join(intents, "active-intent"), "w") as f:
            f.write("261220-other\n")
        self.answer(",".join(DESIGN), "per-stage")
        path = os.path.join(self.data, "answers", cc.project_key(self.project), cc.NO_INTENT, UNIT + ".json")
        cc.write(path, dict(cc.load(path), taking="2020-01-01T00:00:00Z"))  # the first take was let through a while ago
        self.assertEqual(self.bash(TAKE)[0], 0)
        self.build(rhythm=("stage-major", "disabled"))
        self.assertNotIn("unit-end", self.took())


class TestCarryOn(TakeCase):
    def test_a_build_in_this_checkout_asks_nothing(self):
        self.build(select=False)
        self.assertEqual(self.bash(TAKE)[0], 0)
        self.assertEqual(self.bash(f"aidlc unit claim {UNIT}")[0], 0)
        self.assertEqual(self.bash(TAKE.replace(PLAN, "00000002"))[0], 2)  # the Unit of another plan

    def test_a_claim_this_person_holds(self):
        ref = f"refs/aidlc/home/{PLAN}/key/claims/{UNIT}"
        for claim, code in (({"status": "claimed", "taken_by": "dana"}, 0), ({"status": "claimed", "taken_by": "dana", "open_again": "x"}, 2),
                            ({"status": "released", "taken_by": "dana"}, 2)):
            self.ref(ref, {"unit.json": json.dumps(claim)})
            self.assertEqual(self.bash(TAKE)[0], code, claim)

    def test_an_answer_the_carried_on_build_does_not_use(self):
        self.answer("none", "unit-end")
        self.build()
        self.assertIn("was not applied", self.took(RESUMED))
        self.assertEqual(self.pre("Bash", NEXT)[0], 0)

    def test_carrying_on_the_build_taken_here_still_holds_it(self):
        self.answer("none", "unit-end")
        self.build()
        self.took()
        self.assertEqual(self.took(RESUMED), "")
        self.assertEqual(self.pre("Bash", NEXT)[0], 2)


class TestTheLeadsPlan(TakeCase):
    def setUp(self):
        super().setUp()
        os.remove(os.path.join(self.project, "aidlc", "spaces", "default", "intents", "active-intent"))
        self.plan(["functional-design", "nfr-design", "code-generation"])

    def plan(self, stages):
        self.ref(f"refs/aidlc/home/{PLAN}/key/plan", {
            "plan.json": json.dumps({"units": [{"name": UNIT}], "unit_stages": stages}),
            "inputs/inception/units-generation/unit-of-work.md": UNIT_OF_WORK.replace("Day navigation:", "From the lead:"),
            "inputs/inception/user-stories/stories.md": STORIES})

    def test_the_brief_is_the_leads(self):
        brief = cc.brief(self.project, UNIT)
        self.assertIn("From the lead:", brief["entry"])
        self.assertEqual(len(brief["stories"]), 2)

    def test_only_the_plans_stages_are_offered(self):
        self.assertEqual([s["slug"] for s in cc.stage_list(self.project, UNIT)], ["functional-design", "nfr-design"])
        self.plan(["code-generation"])
        self.assertEqual(cc.stage_list(self.project, UNIT), [])
        self.assertEqual([q["header"] for q in cc.dialog(self.project, UNIT)["questions"]], ["Rhythm"])
        self.assertIn("no design stage; rhythm unit-end", self.dialog({RHYTHM_Q: "unit-end"}))


class TestDialogWithoutTheMod(TakeCase):
    def test_the_questions(self):
        got = json.loads(self.run_script("questions", "--unit", UNIT).stdout)
        self.assertEqual(got["metadata"], {"source": f"unit-claim:{UNIT}"})
        stages, rhythm = got["questions"]
        self.assertTrue(stages["question"].startswith(STAGES_Q))
        self.assertTrue(stages["multiSelect"])
        self.assertEqual(len(stages["options"]), 4)
        self.assertEqual([o["label"] for o in rhythm["options"]], ["unit-end", "per-stage"])
        for q in got["questions"]:
            self.assertTrue(all(o["description"] for o in q["options"]))
            self.assertLessEqual(len(q["header"]), 12)

    def test_the_hook_records_the_answers(self):
        full = cc.dialog(self.project, UNIT)["questions"][0]["question"]
        for picked, stages in (("Functional Design, NFR Requirements", ["functional-design", "nfr-requirements"]), ("none", []),
                               ("All four stages", list(DESIGN)), ("No design stages", [])):
            self.assertIn("Recorded for", self.dialog({full: picked, RHYTHM_Q: "unit-end"}))
            choice = self.status()["choice"]
            self.assertEqual((choice["stages"], choice["rhythm"]), (stages, "unit-end"), picked)
        self.assertEqual(self.bash(TAKE)[0], 0)

    def test_an_answer_that_cannot_be_read_records_nothing(self):
        for answers in ({STAGES_Q: "the good ones", RHYTHM_Q: "unit-end"}, {STAGES_Q: "none", RHYTHM_Q: "weekly"}, {RHYTHM_Q: "unit-end"}):
            self.assertIn("nothing is recorded", self.dialog(answers))
            self.assertIsNone(self.status()["choice"])

    def test_the_placeholder_answered_as_it_is(self):
        self.assertIn("not filled in", self.dialog({f"Claim `{UNIT}`?": "Yes"}))
        self.assertIsNone(self.status()["choice"])

    def test_the_mods_own_dialog_and_other_questions_are_left_alone(self):
        self.assertEqual(self.dialog({STAGES_Q: "Suggested stages", RHYTHM_Q: "unit-end"}, options=("Suggested stages", "All four stages")), "")
        self.assertEqual(self.dialog({RHYTHM_Q: "unit-end"}, source="something-else"), "")
        self.assertIsNone(self.status()["choice"])


class TestAnOlderEngine(Case):
    def test_the_claim_flow_has_no_take(self):
        self.assertFalse(cc.engine(self.project)["takes"])
        self.assertIn("Claim with `--rhythm unit-end", self.answer()["next"])
        _code, out, _err = self.post("Bash", {"command": f"aidlc unit claim {UNIT} --rhythm unit-end"}, {"stdout": CLAIMED})
        self.assertNotIn("set-construction", self.context(out))
        self.assertEqual(self.pre("Bash", NEXT)[0], 0)
        self.assertTrue(os.path.isdir(os.path.join(self.project, "aidlc", "spaces", "default", "intents", INTENT)))


del Case

if __name__ == "__main__":
    unittest.main()
