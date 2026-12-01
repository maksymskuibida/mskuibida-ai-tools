"""Tests for hooks/session_titles.py and hooks/hooks.json.
Run: python3 -m unittest discover -s plugins/session-titles/tests

The hook runs as a subprocess, as the harness runs it, with AIDLC_SESSION_TITLES_DIR pointing into a temporary folder
and the event's cwd at a project built in that folder. No `aidlc` binary is needed: the hook reads the project's files
and the commands the assistant ran."""

import json
import os
import subprocess
import sys
import tempfile
import time
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "hooks"))
from session_titles import fallback_handle, find_ticket  # noqa: E402

HERE = os.path.dirname(os.path.abspath(__file__))
PLUGIN = os.path.dirname(HERE)
HOOK = os.path.join(PLUGIN, "hooks", "session_titles.py")
SID = "11111111-2222-3333-4444-555555555555"
INTENT = "261016-daily-page"
UUID = "01a145a3-19be-716a-8b04-32b5dc65032d"
RENAME = "mcp__ccd_session_mgmt__set_session_title"

GRAPH = [
    {"slug": "requirements-analysis", "name": "Requirements Analysis", "phase": "inception"},
    {"slug": "units-generation", "name": "Units Generation", "phase": "inception"},
    {"slug": "functional-design", "name": "Functional Design", "phase": "construction", "for_each": "unit-of-work"},
    {"slug": "demo-assessment-unit", "name": "Demo Assessment (Unit)", "phase": "construction",
     "for_each": "unit-of-work", "plugin": "demo-assessment"},
    {"slug": "build-and-test", "name": "Build and Test", "phase": "construction"},
    {"slug": "demo-assessment-intent", "name": "Demo Assessment (Intent)", "phase": "construction",
     "plugin": "demo-assessment"},
    {"slug": "ci-pipeline", "name": "CI Pipeline", "phase": "construction"},
]


def state_md(current, unit_stage="", active_unit=""):
    lines = ["# AI-DLC State Tracking", "", "## Current Status", f"- **Current Stage**: {current}", ""]
    if active_unit:
        lines.append(f"- **Active Unit**: {active_unit}")
    if unit_stage:
        lines.append(f"- **Unit Stage**: {unit_stage}")
    lines += ["", "## Stage Progress", "", "### INCEPTION PHASE", "- [x] requirements-analysis — EXECUTE",
              "- [x] units-generation — EXECUTE", "", "### CONSTRUCTION PHASE", "- [-] functional-design — EXECUTE",
              "- [ ] build-and-test — EXECUTE", "- [ ] code-review-sweep — EXECUTE", ""]
    return "\n".join(lines)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = self.tmp.name
        self.project = os.path.join(self.root, "project")
        self.states = os.path.join(self.root, "states")
        self.intents = os.path.join(self.project, "aidlc", "spaces", "default", "intents")
        self.intent_dir = os.path.join(self.intents, INTENT)
        os.makedirs(os.path.join(self.intent_dir, ".aidlc-engine"))
        self.write("aidlc/active-space", "default\n")
        self.write(os.path.join("aidlc/spaces/default/intents", "active-intent"), INTENT + "\n")
        self.write("aidlc/spaces/default/intents/intents.json", json.dumps([{"dirName": INTENT, "uuid": UUID}]))
        self.write(".claude/tools/data/stage-graph.json", json.dumps(GRAPH))
        self.set_state("requirements-analysis")
        # The judge is a script of the test's own: it logs the prompt it got and answers from the `verdict` file.
        self.verdict = os.path.join(self.root, "verdict")
        self.judge_log = os.path.join(self.root, "judge.log")
        self.judge = os.path.join(self.root, "judge.sh")
        with open(self.judge, "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\ncat >> "{self.judge_log}"\necho >> "{self.judge_log}"\ncat "{self.verdict}"\n')
        os.chmod(self.judge, 0o755)
        self.set_verdict(True)
        # The handle agent likewise: it logs its prompt and answers from the `handle` file.
        self.handle_reply = os.path.join(self.root, "handle")
        self.handle_log = os.path.join(self.root, "handle.log")
        self.handle_cmd = os.path.join(self.root, "handle.sh")
        with open(self.handle_cmd, "w", encoding="utf-8") as f:
            f.write(f'#!/bin/sh\ncat >> "{self.handle_log}"\necho >> "{self.handle_log}"\ncat "{self.handle_reply}"\n')
        os.chmod(self.handle_cmd, 0o755)
        self.set_handle("pgdaily")

    def set_handle(self, text):
        with open(self.handle_reply, "w", encoding="utf-8") as f:
            f.write(text)

    def handle_calls(self):
        try:
            with open(self.handle_log, encoding="utf-8") as f:
                return f.read().count("short handle")
        except OSError:
            return 0

    def set_verdict(self, value):
        with open(self.verdict, "w", encoding="utf-8") as f:
            f.write("garbled" if value is None else json.dumps({"unit_session": value, "reason": "test"}))

    def judge_calls(self):
        try:
            with open(self.judge_log, encoding="utf-8") as f:
                return f.read().count("AI-DLC Unit's checkout")
        except OSError:
            return 0

    def tearDown(self):
        self.tmp.cleanup()

    def write(self, rel, text):
        path = os.path.join(self.project, rel)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w", encoding="utf-8") as f:
            f.write(text)
        return path

    def set_state(self, current, **kw):
        path = self.write(os.path.relpath(os.path.join(self.intent_dir, "aidlc-state.md"), self.project),
                          state_md(current, **kw))
        later = time.time() + 5
        os.utime(path, (later, later))  # newer than any directive written earlier in the test

    def set_directive(self, stage, unit=None, newer=True):
        body = {"version": 2, "stage": stage}
        if unit:
            body["unit"] = unit
        path = os.path.join(self.intent_dir, ".aidlc-engine", "active-directive.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump(body, f)
        at = time.time() + (60 if newer else -60)
        os.utime(path, (at, at))

    def claim(self, unit, uuid=UUID):
        self.write("aidlc/.aidlc-unit-scope.json", json.dumps({"space": "default", "intent_uuid": uuid, "unit": unit}))

    def bind(self):
        self.write(f"aidlc/.aidlc-sessions/{SID}.binding.json",
                   json.dumps({"space": "default", "intent": INTENT, "boundAt": "2026-10-20T00:00:00Z"}))

    def run_hook(self, event, desktop=True):
        event = {"session_id": SID, "cwd": self.project, **event}
        env = {k: v for k, v in os.environ.items() if k not in ("CLAUDE_PROJECT_DIR", "CLAUDE_CODE_ENTRYPOINT")}
        env["AIDLC_SESSION_TITLES_DIR"] = self.states
        env["AIDLC_SESSION_TITLES_JUDGE_CMD"] = self.judge
        env["AIDLC_SESSION_TITLES_HANDLE_CMD"] = self.handle_cmd
        if desktop:
            env["CLAUDE_CODE_ENTRYPOINT"] = "claude-desktop"
        done = subprocess.run([sys.executable, HOOK], input=json.dumps(event), capture_output=True, text=True,
                              env=env, cwd=self.root, timeout=30)
        self.assertEqual(done.returncode, 0, done.stderr)
        return json.loads(done.stdout) if done.stdout.strip() else None

    def prompt(self, text="go on", desktop=True):
        return self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": text}, desktop)

    def bash(self, command="aidlc engine orchestrate next"):
        transcript = os.path.join(self.root, "session.jsonl")
        with open(transcript, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "/aidlc next"}}) + "\n")
        return self.run_hook({"hook_event_name": "PostToolUse", "tool_name": "Bash", "transcript_path": transcript,
                              "tool_input": {"command": command}, "tool_response": {"stdout": ""}})

    def renamed(self, title, response="Session renamed.", failure=False):
        return self.run_hook({"hook_event_name": "PostToolUseFailure" if failure else "PostToolUse",
                              "tool_name": RENAME, "tool_input": {"session_id": "self", "title": title},
                              "tool_response": response})

    def stop(self, active=False):
        return self.run_hook({"hook_event_name": "Stop", "stop_hook_active": active})

    @staticmethod
    def title_of(out):
        return (out or {}).get("hookSpecificOutput", {}).get("sessionTitle")

    @staticmethod
    def context_of(out):
        return (out or {}).get("hookSpecificOutput", {}).get("additionalContext") or ""


class TitleTests(Base):
    """What the title says, read through the prompt hook of a session that runs the workflow."""

    def title(self):
        self.bind()
        return self.title_of(self.prompt())

    def test_phase_and_stage_from_the_graph(self):
        self.assertEqual(self.title(), "pgdaily: Inception — Requirements Analysis")

    def test_claimed_unit_on_a_per_unit_stage(self):
        self.set_state("functional-design")
        self.claim("u4-day-navigation")
        self.assertEqual(self.title(), "pgdaily: u4-day-navigation — Functional Design")

    def test_per_unit_stage_outside_a_unit_checkout_names_the_phase(self):
        self.set_state("units-generation", unit_stage="functional-design", active_unit="u5-live-updates")
        self.assertEqual(self.title(), "pgdaily: Construction")

    def test_per_unit_stage_without_a_claim_names_the_phase(self):
        self.set_state("functional-design")
        self.assertEqual(self.title(), "pgdaily: Construction")

    def test_claim_wins_over_the_shared_active_unit(self):
        self.set_state("units-generation", unit_stage="functional-design", active_unit="u5-live-updates")
        self.claim("u2-blocks")
        self.assertEqual(self.title(), "pgdaily: u2-blocks — Functional Design")

    def test_claim_of_another_intent_is_ignored(self):
        self.set_state("functional-design")
        self.claim("u2-blocks", uuid="ffffffff-0000-0000-0000-000000000000")
        self.assertEqual(self.title(), "pgdaily: Construction")

    def test_construction_stage_not_per_unit_names_the_phase(self):
        self.set_state("build-and-test")
        self.claim("u2-blocks")
        self.assertEqual(self.title(), "pgdaily: Construction — Build and Test")
        self.assertEqual(self.judge_calls(), 0)

    def test_custom_per_unit_stage_gets_the_unit_title(self):
        self.set_state("demo-assessment-unit")
        self.claim("u2-blocks")
        self.assertEqual(self.title(), "pgdaily: u2-blocks — Demo Assessment (Unit)")

    def test_custom_per_unit_stage_without_a_claim_names_the_phase(self):
        self.set_state("demo-assessment-unit")
        self.assertEqual(self.title(), "pgdaily: Construction")

    def test_custom_run_once_stage_is_named(self):
        self.set_state("demo-assessment-intent")
        self.claim("u2-blocks")
        self.assertEqual(self.title(), "pgdaily: Construction — Demo Assessment (Intent)")
        self.assertEqual(self.judge_calls(), 0)

    def test_graph_without_for_each_falls_back_to_the_built_in_lists(self):
        self.write(".claude/tools/data/stage-graph.json",
                   json.dumps([{k: v for k, v in row.items() if k != "for_each"} for row in GRAPH]))
        self.set_state("functional-design")
        self.claim("u4-day-navigation")
        self.assertEqual(self.title(), "pgdaily: u4-day-navigation — Functional Design")

    def test_missing_graph_falls_back_to_the_built_in_lists(self):
        os.remove(os.path.join(self.project, ".claude", "tools", "data", "stage-graph.json"))
        self.set_state("code-generation")
        self.claim("u4-day-navigation")
        self.assertEqual(self.title(), "pgdaily: u4-day-navigation — Code Generation")

    def test_stage_sets_follow_the_graph_order(self):
        from session_titles import stage_sets
        self.assertEqual(stage_sets(self.project),
                         (("functional-design", "demo-assessment-unit"),
                          ("build-and-test", "demo-assessment-intent", "ci-pipeline")))

    def test_ci_pipeline_names_the_phase(self):
        self.set_state("ci-pipeline")
        self.claim("u2-blocks")
        self.assertEqual(self.title(), "pgdaily: Construction — CI Pipeline")

    def test_directive_unit_alone_does_not_name_the_unit(self):
        self.set_directive("functional-design", unit="u3-notes")
        self.assertEqual(self.title(), "pgdaily: Construction")

    def test_older_directive_is_ignored(self):
        self.set_directive("functional-design", unit="u3-notes", newer=False)
        self.assertEqual(self.title(), "pgdaily: Inception — Requirements Analysis")

    def test_stage_missing_from_the_graph_uses_the_state_heading(self):
        self.set_state("code-review-sweep")
        self.assertEqual(self.title(), "pgdaily: Construction")
        self.claim("u2-blocks")
        self.assertEqual(self.title_of(self.prompt("next")), "pgdaily: Construction — Code Review Sweep")

    def test_lone_intent_without_a_cursor(self):
        os.remove(os.path.join(self.intents, "active-intent"))
        self.assertEqual(self.title(), "pgdaily: Inception — Requirements Analysis")

    def test_no_title_without_a_stage(self):
        self.write(os.path.relpath(os.path.join(self.intent_dir, "aidlc-state.md"), self.project), "# empty\n")
        self.assertIsNone(self.title())


class JudgeTests(Base):
    """A claimed checkout is titled by its Unit only when a Haiku judge calls the session a Unit session."""

    def setUp(self):
        super().setUp()
        self.bind()
        self.set_state("functional-design")
        self.claim("u4-day-navigation")

    def test_unit_session_gets_the_unit_title(self):
        self.assertEqual(self.title_of(self.prompt("write the functional design")),
                         "pgdaily: u4-day-navigation — Functional Design")

    def test_judge_gets_the_unit_the_stage_and_the_prompt(self):
        self.prompt("rename the build script")
        with open(self.judge_log, encoding="utf-8") as f:
            seen = f.read()
        for text in ("u4-day-navigation", "functional-design", "rename the build script"):
            self.assertIn(text, seen)

    def test_workspace_session_keeps_its_title(self):
        self.set_verdict(False)
        self.assertIsNone(self.prompt("fix the lint config in the workspace"))
        self.assertIsNone(self.bash())
        self.assertIsNone(self.stop())

    def test_verdict_is_asked_once_per_unit(self):
        self.prompt("go")
        self.prompt("go on")
        self.bash()
        self.assertEqual(self.judge_calls(), 1)

    def test_new_unit_is_judged_again(self):
        self.prompt("go")
        self.claim("u5-live-updates")
        self.assertEqual(self.title_of(self.prompt("next")), "pgdaily: u5-live-updates — Functional Design")
        self.assertEqual(self.judge_calls(), 2)

    def test_no_prompt_yet_means_no_title_and_no_judge(self):
        out = self.run_hook({"hook_event_name": "SessionStart"})
        self.assertIsNone(out)
        self.assertEqual(self.judge_calls(), 0)

    def test_transcript_prompts_reach_the_judge(self):
        path = os.path.join(self.root, "transcript.jsonl")
        with open(path, "w", encoding="utf-8") as f:
            f.write(json.dumps({"type": "user", "message": {"role": "user", "content": "tidy the plugin folder"}}) + "\n")
        self.run_hook({"hook_event_name": "PostToolUse", "tool_name": "Bash", "transcript_path": path,
                       "tool_input": {"command": "aidlc engine orchestrate next"}})
        with open(self.judge_log, encoding="utf-8") as f:
            self.assertIn("tidy the plugin folder", f.read())

    def test_judge_that_cannot_answer_counts_as_a_unit_session_and_is_retried_later(self):
        self.set_verdict(None)
        self.assertEqual(self.title_of(self.prompt("go")), "pgdaily: u4-day-navigation — Functional Design")
        self.assertIsNone(self.prompt("again"))  # same title, not asked again yet
        self.assertEqual(self.judge_calls(), 1)
        path = os.path.join(self.states, SID + ".json")
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        data["judged"]["at"] -= 3600
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.set_verdict(False)
        self.prompt("later")
        self.assertEqual(self.judge_calls(), 2)

    def test_missing_judge_counts_as_a_unit_session(self):
        os.remove(self.judge)
        self.assertEqual(self.title_of(self.prompt("go")), "pgdaily: u4-day-navigation — Functional Design")

    def test_judge_session_itself_is_not_titled(self):
        event = {"session_id": SID, "cwd": self.project, "hook_event_name": "UserPromptSubmit", "prompt": "x"}
        env = {**os.environ, "AIDLC_SESSION_TITLES_DIR": self.states, "AIDLC_SESSION_TITLES_JUDGING": "1"}
        done = subprocess.run([sys.executable, HOOK], input=json.dumps(event), capture_output=True, text=True,
                              env=env, cwd=self.root, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, ""))


class CheckoutTests(Base):
    """A Construction session that is not in the main checkout on main is asked about, not guessed."""

    SOURCE = "aidlc-session-titles:checkout"

    def setUp(self):
        super().setUp()
        self.bind()
        self.set_state("functional-design")
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "init")

    def git(self, *args, cwd=None):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=cwd or self.project,
                       check=True, capture_output=True)

    def answer(self, label, source=None):
        return self.run_hook({"hook_event_name": "PostToolUse", "tool_name": "AskUserQuestion",
                              "tool_input": {"metadata": {"source": source or self.SOURCE}, "questions": []},
                              "tool_response": {"answers": {"Is this session working on the AI-DLC intent, or on something else?": label}}})

    def test_main_checkout_on_main_is_just_construction(self):
        out = self.prompt()
        self.assertEqual(self.title_of(out), "pgdaily: Construction")
        self.assertNotIn("AskUserQuestion", self.context_of(out))

    def test_other_branch_asks_and_sets_no_title(self):
        self.git("checkout", "-q", "-b", "feat/workspace-tweak")
        out = self.prompt()
        self.assertIsNone(self.title_of(out))
        self.assertIn("AskUserQuestion", self.context_of(out))
        self.assertIn(self.SOURCE, self.context_of(out))
        self.assertIn("AI-DLC intent", self.context_of(out))
        self.assertNotIn("Unit's checkout", self.context_of(out))
        self.assertIsNone(self.prompt())  # asked once

    def test_linked_worktree_asks_even_on_a_main_named_branch(self):
        wt = os.path.join(self.root, "wt")
        self.git("worktree", "add", "-q", "-b", "main-copy", wt)
        self.git("checkout", "-q", "--detach")  # the main checkout leaves main, so the branch name is free to reuse
        os.symlink(os.path.join(self.project, "aidlc"), os.path.join(wt, "aidlc"))
        event = {"hook_event_name": "UserPromptSubmit", "prompt": "go", "cwd": wt}
        self.assertIn("AskUserQuestion", self.context_of(self.run_hook(event)))

    def test_build_and_test_and_ci_never_ask(self):
        self.git("checkout", "-q", "-b", "feat/x")
        for stage, title in (("build-and-test", "pgdaily: Construction — Build and Test"), ("ci-pipeline", "pgdaily: Construction — CI Pipeline")):
            self.set_state(stage)
            out = self.prompt()
            self.assertEqual(self.title_of(out), title)
            self.assertNotIn("AskUserQuestion", self.context_of(out))

    def test_inception_never_asks(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.set_state("requirements-analysis")
        out = self.prompt()
        self.assertEqual(self.title_of(out), "pgdaily: Inception — Requirements Analysis")
        self.assertNotIn("AskUserQuestion", self.context_of(out))

    def test_claimed_checkout_is_not_asked(self):
        self.git("checkout", "-q", "-b", "claim/u4")
        self.claim("u4-day-navigation")
        out = self.prompt()
        self.assertEqual(self.title_of(out), "pgdaily: u4-day-navigation — Functional Design")
        self.assertNotIn("AskUserQuestion", self.context_of(out))

    def test_unit_checkout_answer_names_the_unit(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.set_directive("functional-design", unit="u3-notes")
        self.prompt()
        self.answer("AI-DLC intent")
        self.assertEqual(self.title_of(self.prompt("next")), "pgdaily: u3-notes — Functional Design")

    def test_old_unit_checkout_label_still_resolves(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.set_directive("functional-design", unit="u3-notes")
        self.prompt()
        self.answer("Unit checkout")
        self.assertEqual(self.title_of(self.prompt("next")), "pgdaily: u3-notes — Functional Design")

    def test_unit_checkout_answer_without_a_unit_names_the_stage(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.prompt()
        self.answer("AI-DLC intent")
        self.assertEqual(self.title_of(self.prompt("next")), "pgdaily: Construction — Functional Design")

    def test_something_else_keeps_the_title(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.prompt()
        self.answer("Something else")
        out = self.prompt("next")
        self.assertIsNone(out)
        self.assertIsNone(self.bash())

    def test_answer_to_another_question_is_ignored(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.prompt()
        self.answer("AI-DLC intent", source="something-else")
        self.assertIsNone(self.prompt("next"))

    def test_tool_call_also_asks(self):
        self.git("checkout", "-q", "-b", "feat/x")
        self.assertIn("AskUserQuestion", self.context_of(self.bash()))


class NoUnitsTests(Base):
    """An intent without Units (express or bugfix scope) runs Construction once, in an ordinary worktree branch: the
    checkout question is never asked and the title is the phase stage."""

    TITLE = "ABC-1: Construction — Code Generation"  # the handle is the ticket in the worktree branch name

    def setUp(self):
        super().setUp()
        self.bind()
        self.git("init", "-q", "-b", "main")
        self.git("commit", "-q", "--allow-empty", "-m", "init")

    def git(self, *args):
        subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@t", *args], cwd=self.project,
                       check=True, capture_output=True)

    def no_units_state(self, extra="", skip_row="- [-] units-generation — SKIP"):
        lines = ["# AI-DLC State Tracking", "", "## Current Status", "- **Current Stage**: code-generation", "",
                 "## Stage Progress", "", "### INCEPTION PHASE", "- [x] requirements-analysis — EXECUTE"]
        if skip_row:
            lines.append(skip_row)
        lines += ["", "### CONSTRUCTION PHASE", "- [-] code-generation — EXECUTE", "- [ ] build-and-test — EXECUTE", ""]
        path = self.write(os.path.relpath(os.path.join(self.intent_dir, "aidlc-state.md"), self.project),
                          "\n".join(lines) + extra)
        later = time.time() + 5
        os.utime(path, (later, later))

    def test_skipped_units_generation_in_a_worktree_branch_is_titled_and_not_asked(self):
        self.git("checkout", "-q", "-b", "claude/ABC-1-build-x")
        self.no_units_state()
        out = self.prompt()
        self.assertEqual(self.title_of(out), self.TITLE)
        self.assertNotIn("AskUserQuestion", self.context_of(out))

    def test_stages_to_skip_list_counts(self):
        self.git("checkout", "-q", "-b", "claude/ABC-1-x")
        self.no_units_state(extra="\n## Stages to Skip\n- 2.7 (units-generation)\n", skip_row="")
        self.assertEqual(self.title_of(self.prompt()), self.TITLE)

    def test_no_records_file_and_no_progress_table_counts(self):
        self.git("checkout", "-q", "-b", "claude/ABC-1-x")
        self.no_units_state(skip_row="")
        self.assertEqual(self.title_of(self.prompt()), self.TITLE)

    def test_records_file_keeps_the_question(self):
        self.git("checkout", "-q", "-b", "claude/ABC-1-x")
        self.no_units_state(skip_row="")
        self.write("aidlc/spaces/default/intents/%s/construction/unit-of-work.md" % INTENT, "# Units\n")
        out = self.prompt()
        self.assertIsNone(self.title_of(out))
        self.assertIn("AskUserQuestion", self.context_of(out))

    def test_scope_without_a_units_stage_in_the_graph(self):
        self.git("checkout", "-q", "-b", "claude/ABC-1-x")
        self.write(".claude/tools/data/stage-graph.json",
                   json.dumps([g for g in GRAPH if g["slug"] != "units-generation"]))
        self.no_units_state(skip_row="- [x] units-generation — EXECUTE")
        self.assertEqual(self.title_of(self.prompt()), self.TITLE)

    def test_stale_asked_state_does_not_block_the_title(self):
        self.git("checkout", "-q", "-b", "claude/ABC-1-x")
        self.set_state("functional-design")
        self.prompt()  # a Unit intent: asked
        self.no_units_state()
        self.assertEqual(self.title_of(self.prompt("next")), self.TITLE)


class SessionTests(Base):
    """When the hook acts, and how often."""

    def test_session_not_running_the_workflow_is_left_alone(self):
        self.assertIsNone(self.prompt())
        self.assertIsNone(self.bash("ls aidlc/spaces && cat aidlc/active-space"))
        self.assertIsNone(self.stop())

    def test_aidlc_command_prompt_marks_the_session(self):
        self.assertEqual(self.title_of(self.prompt("/aidlc next")), "pgdaily: Inception — Requirements Analysis")

    def test_engine_call_asks_for_the_rename_once(self):
        out = self.bash()
        self.assertIn('"title": "pgdaily: Inception — Requirements Analysis"', self.context_of(out))
        self.assertIsNone(self.bash())  # asked already

    def test_aidlc_skill_marks_the_session(self):
        out = self.run_hook({"hook_event_name": "PostToolUse", "tool_name": "Skill",
                             "tool_input": {"skill": "aidlc-functional-design"}})
        self.assertIn(RENAME, self.context_of(out))

    def test_stage_change_asks_again(self):
        self.bash()
        self.renamed("pgdaily: Inception — Requirements Analysis")
        self.assertIsNone(self.bash())
        self.set_state("functional-design")
        self.claim("u1-core")
        self.assertIn('"pgdaily: u1-core — Functional Design"', self.context_of(self.bash()))

    def test_prompt_emits_only_on_change(self):
        self.bind()
        self.assertEqual(self.title_of(self.prompt()), "pgdaily: Inception — Requirements Analysis")
        self.assertIsNone(self.prompt())
        self.set_state("units-generation")
        self.assertEqual(self.title_of(self.prompt()), "pgdaily: Inception — Units Generation")

    def test_stop_blocks_once_while_behind(self):
        self.bash()
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        self.assertIn(RENAME, out["reason"])
        self.assertIsNone(self.stop())

    def test_stop_lets_go_when_renamed(self):
        self.bash()
        self.renamed("pgdaily: Inception — Requirements Analysis")
        self.assertIsNone(self.stop())

    def test_stop_respects_stop_hook_active(self):
        self.bash()
        self.assertIsNone(self.stop(active=True))

    def test_declined_rename_is_not_asked_again(self):
        self.bash()
        self.renamed("pgdaily: Inception — Requirements Analysis", response="The user declined the new title.")
        self.assertIsNone(self.bash())
        self.assertIsNone(self.stop())

    def test_failed_rename_is_not_asked_again(self):
        self.bash()
        self.renamed("pgdaily: Inception — Requirements Analysis", response="boom", failure=True)
        self.assertIsNone(self.stop())

    def test_unit_named_error_is_a_success(self):
        self.set_state("functional-design")
        self.claim("u3-error-pages")
        self.bash()
        self.renamed("pgdaily: u3-error-pages — Functional Design", response="Renamed to u3-error-pages — Functional Design")
        self.assertIsNone(self.stop())

    def test_outside_the_desktop_app_only_the_harness_title(self):
        self.bind()
        self.assertEqual(self.title_of(self.prompt(desktop=False)), "pgdaily: Inception — Requirements Analysis")
        out = self.run_hook({"hook_event_name": "Stop"}, desktop=False)
        self.assertIsNone(out)

    def test_subagent_is_left_alone(self):
        self.assertIsNone(self.run_hook({"hook_event_name": "PostToolUse", "tool_name": "Bash", "agent_id": "a1",
                                         "tool_input": {"command": "aidlc engine orchestrate next"}}))

    def test_outside_a_project_does_nothing(self):
        out = self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "/aidlc", "cwd": self.root})
        self.assertIsNone(out)

    def test_garbage_stdin_is_ignored(self):
        done = subprocess.run([sys.executable, HOOK], input="not json", capture_output=True, text=True, timeout=30)
        self.assertEqual((done.returncode, done.stdout), (0, ""))


class BackwardTests(Base):
    """The title follows the stage the checkout is on now, whichever way it moved: back, sideways or forward."""

    EARLY = "pgdaily: Inception — Units Generation"
    LATE = "pgdaily: Construction — Build and Test"

    def settle(self, stage, title):
        """Move the project to `stage`, let the hook ask, and answer it as the assistant does."""
        self.set_state(stage)
        out = self.bash("aidlc engine orchestrate next")
        if title in self.context_of(out):
            self.renamed(title)
        return out

    def test_jump_back_after_a_later_stage_asks_for_the_earlier_title(self):
        self.settle("units-generation", self.EARLY)
        self.settle("build-and-test", self.LATE)
        self.set_state("units-generation")
        self.assertIn(f'"title": "{self.EARLY}"', self.context_of(self.bash("aidlc engine jump units-generation")))

    def test_jump_reopen_asks_for_the_earlier_title(self):
        self.settle("requirements-analysis", "pgdaily: Inception — Requirements Analysis")
        self.settle("build-and-test", self.LATE)
        self.set_state("requirements-analysis")
        out = self.bash("aidlc engine jump reopen requirements-analysis")
        self.assertIn('"title": "pgdaily: Inception — Requirements Analysis"', self.context_of(out))

    def test_jump_back_noticed_at_the_end_of_the_turn_when_no_tool_call_saw_it(self):
        out = self.bash()
        self.assertEqual(self.stop()["decision"], "block")  # the first title was asked for and blocked once
        self.renamed("pgdaily: Inception — Requirements Analysis")
        self.settle("build-and-test", self.LATE)
        self.set_state("requirements-analysis")  # moved by a tool the hook does not watch
        out = self.stop()
        self.assertEqual(out["decision"], "block")
        self.assertIn("pgdaily: Inception — Requirements Analysis", out["reason"])

    def test_declined_title_is_asked_again_when_the_stage_comes_back(self):
        self.bash()
        self.renamed("pgdaily: Inception — Requirements Analysis", response="The user declined.")
        self.settle("build-and-test", self.LATE)
        self.set_state("requirements-analysis")
        self.assertIn("pgdaily: Inception — Requirements Analysis", self.context_of(self.bash()))

    def test_prompt_after_going_back_emits_the_earlier_title(self):
        self.bind()
        self.set_state("units-generation")
        self.assertEqual(self.title_of(self.prompt()), self.EARLY)
        self.settle("build-and-test", self.LATE)  # renamed mid-turn by the assistant
        self.set_state("units-generation")  # a Request Changes goes back
        self.assertEqual(self.title_of(self.prompt()), self.EARLY)

    def test_prompt_after_going_back_outside_the_desktop_app(self):
        self.bind()
        self.set_state("build-and-test")
        self.assertEqual(self.title_of(self.prompt(desktop=False)), self.LATE)
        self.set_state("units-generation")
        self.assertEqual(self.title_of(self.prompt(desktop=False)), self.EARLY)

    def test_redo_of_an_earlier_stage_mid_construction(self):
        self.claim("u1-core")
        self.settle("functional-design", "pgdaily: u1-core — Functional Design")
        self.set_state("units-generation")  # Units Generation redone while a Unit is claimed
        self.assertIn(f'"title": "{self.EARLY}"', self.context_of(self.bash("aidlc engine jump units-generation")))

    def test_directive_that_goes_back_is_followed(self):
        self.settle("build-and-test", self.LATE)
        self.set_directive("units-generation")
        self.assertIn(self.EARLY, self.context_of(self.bash()))

    def test_unit_switch_back_and_forth(self):
        self.claim("u1-core")
        self.set_state("functional-design")
        self.assertIn("pgdaily: u1-core — Functional Design", self.context_of(self.bash()))
        self.renamed("pgdaily: u1-core — Functional Design")
        self.claim("u2-extras")
        self.assertIn("pgdaily: u2-extras — Functional Design", self.context_of(self.bash("aidlc unit claim u2-extras")))
        self.renamed("pgdaily: u2-extras — Functional Design")
        self.claim("u1-core")
        out = self.bash("aidlc unit claim u1-core")
        self.assertIn('"title": "pgdaily: u1-core — Functional Design"', self.context_of(out))

    def test_resumed_session_takes_the_title_of_the_stage_it_is_on_now(self):
        self.bind()
        self.set_state("units-generation")
        self.assertEqual(self.title_of(self.prompt()), self.EARLY)
        self.settle("build-and-test", self.LATE)
        self.set_state("units-generation")  # changed underneath the session while it was closed
        out = self.run_hook({"hook_event_name": "SessionStart", "source": "resume"})
        self.assertEqual(self.title_of(out), self.EARLY)

    def test_same_title_is_not_asked_twice_in_a_row(self):
        self.settle("units-generation", self.EARLY)
        self.assertIsNone(self.bash())
        self.assertIsNone(self.stop())


class HandleTests(Base):
    """Every title carries the intent's handle, made once by a Haiku agent and shared by the intent's sessions."""

    def setUp(self):
        super().setUp()
        self.bind()
        self.cache = os.path.join(self.states, "intent-handles.json")

    def cached(self):
        with open(self.cache, encoding="utf-8") as f:
            return json.load(f)

    def test_agent_gets_the_intent_and_its_description(self):
        self.write(f"aidlc/spaces/default/intents/{INTENT}/project-description.json",
                   json.dumps({"description": "A page that shows the day"}))
        self.prompt()
        with open(self.handle_log, encoding="utf-8") as f:
            seen = f.read()
        self.assertIn(INTENT, seen)
        self.assertIn("A page that shows the day", seen)

    def test_reply_is_cleaned_and_cached_by_the_intent_uuid(self):
        self.set_handle(' `RvDesk`\nbecause it is short\n')
        self.assertEqual(self.title_of(self.prompt()), "rvdesk: Inception — Requirements Analysis")
        self.assertEqual(self.cached(), {UUID: "rvdesk"})

    def test_title_shapes_all_carry_the_prefix(self):
        self.assertTrue(self.title_of(self.prompt()).startswith("pgdaily: Inception — "))
        self.set_state("build-and-test")
        self.assertEqual(self.title_of(self.prompt("go")), "pgdaily: Construction — Build and Test")
        self.set_state("functional-design")
        self.assertEqual(self.title_of(self.prompt("go")), "pgdaily: Construction")
        self.claim("u4-day-navigation")
        self.assertEqual(self.title_of(self.prompt("go")), "pgdaily: u4-day-navigation — Functional Design")

    def test_invalid_replies_fall_back_to_the_folder_name(self):
        for reply in ("", "far too long a handle", "has space", "bad_char", "waytoolongonehandle"):
            with self.subTest(reply=reply):
                self.set_handle(reply)
                if os.path.exists(self.cache):
                    os.remove(self.cache)
                self.assertEqual(self.title_of(self.prompt(reply or "x")), "dailypage: Inception — Requirements Analysis")
                self.assertTrue(self.cached()[UUID]["fallback"])
                self.states_reset()

    def states_reset(self):
        for name in os.listdir(self.states):
            os.remove(os.path.join(self.states, name))

    def test_fallback_is_kept_until_the_retry_time_and_then_replaced(self):
        self.set_handle("garbled reply here")
        self.assertEqual(self.title_of(self.prompt()), "dailypage: Inception — Requirements Analysis")
        self.set_handle("pgdaily")
        self.prompt("again")
        self.assertEqual(self.handle_calls(), 1)  # not asked again at once
        cache = self.cached()
        cache[UUID]["at"] -= 700
        with open(self.cache, "w", encoding="utf-8") as f:
            json.dump(cache, f)
        self.assertEqual(self.title_of(self.prompt("later")), "pgdaily: Inception — Requirements Analysis")
        self.assertEqual(self.cached(), {UUID: "pgdaily"})
        self.assertEqual(self.handle_calls(), 2)

    def test_missing_agent_falls_back(self):
        self.handle_cmd = os.path.join(self.root, "missing.sh")
        self.assertEqual(self.title_of(self.prompt()), "dailypage: Inception — Requirements Analysis")

    def test_another_session_of_the_intent_reuses_the_handle(self):
        self.prompt()
        self.set_handle("other")
        self.write("aidlc/.aidlc-sessions/second-session.binding.json",
                   json.dumps({"space": "default", "intent": INTENT, "boundAt": "2026-10-20T00:00:00Z"}))
        out = self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "go", "session_id": "second-session"})
        self.assertEqual(self.title_of(out), "pgdaily: Inception — Requirements Analysis")
        self.assertEqual(self.handle_calls(), 1)

    def test_a_hand_edited_handle_is_taken_over(self):
        self.prompt()
        with open(self.cache, "w", encoding="utf-8") as f:
            json.dump({UUID: "mine"}, f)
        self.assertEqual(self.title_of(self.prompt("go")), "mine: Inception — Requirements Analysis")
        self.assertEqual(self.handle_calls(), 1)

    def test_a_session_with_no_title_never_asks_for_a_handle(self):
        self.set_state("functional-design")
        self.claim("u4-day-navigation")
        self.set_verdict(False)
        self.assertIsNone(self.prompt("fix the workspace"))
        self.assertEqual(self.handle_calls(), 0)

    def test_no_rename_loop(self):
        self.assertIsNotNone(self.prompt())
        self.assertIsNone(self.prompt("again"))
        self.assertIn("pgdaily: Inception", self.context_of(self.bash()))
        self.renamed("pgdaily: Inception — Requirements Analysis")
        self.assertEqual(self.context_of(self.bash()), "")
        self.assertIsNone(self.stop())
        self.assertIsNone(self.prompt("and again"))
        self.assertEqual(self.handle_calls(), 1)

    def test_a_hand_set_title_stays_protected(self):
        self.prompt()
        self.bash()
        self.renamed("pgdaily: Inception — Requirements Analysis", response="Declined by the user", failure=True)
        self.assertEqual(self.context_of(self.bash()), "")
        self.assertIsNone(self.stop())

    def test_session_started_before_the_prefix_gets_it_once(self):
        state = {"aidlc": True, "emitted": "Inception — Requirements Analysis",
                 "applied": "Inception — Requirements Analysis", "seen": "Inception — Requirements Analysis"}
        os.makedirs(self.states)
        with open(os.path.join(self.states, SID + ".json"), "w", encoding="utf-8") as f:
            json.dump(state, f)
        self.assertEqual(self.title_of(self.prompt()), "pgdaily: Inception — Requirements Analysis")
        self.assertIsNone(self.prompt("again"))

    # ---- tier 1: the Jira ticket key

    def intent_with(self, description):
        self.write(f"aidlc/spaces/default/intents/{INTENT}/project-description.json",
                   json.dumps({"description": description}))

    def handle_of_prompt(self):
        return self.title_of(self.prompt()).split(": ")[0]

    def test_ticket_key_in_the_description_wins_without_asking_the_agent(self):
        self.intent_with("build ABC-123 for the shop")
        self.assertEqual(self.handle_of_prompt(), "ABC-123")
        self.assertEqual(self.handle_calls(), 0)
        self.assertEqual(self.cached(), {UUID: "ABC-123"})

    def test_other_spellings_become_jira_format(self):
        for text in ("abc-123", "ABC_123", "abc123", "Abc 123", "see (abc-123)."):
            with self.subTest(text=text):
                if os.path.exists(self.cache):
                    os.remove(self.cache)
                self.intent_with(text)
                self.assertEqual(self.handle_of_prompt(), "ABC-123")
                self.states_reset()

    def test_a_key_longer_than_eight_characters_is_kept(self):
        self.intent_with("LONGPROJ-123456")
        self.assertEqual(self.handle_of_prompt(), "LONGPROJ-123456")

    def test_a_ticket_in_the_state_file_project_line_is_found(self):
        self.write(os.path.relpath(os.path.join(self.intent_dir, "aidlc-state.md"), self.project),
                   state_md("requirements-analysis") + "\n- **Project**: fix rail-4389 in the shop\n")
        self.assertEqual(self.handle_of_prompt(), "RAIL-4389")

    def test_the_slug_and_the_branch_are_looked_at_too(self):
        self.assertEqual(find_ticket("", "", "261117-abc-12-thing", "work/XYZ-77-thing"), "ABC-12")
        self.assertEqual(find_ticket("", "", "261117-thing", "work/xyz_77-thing"), "XYZ-77")

    def test_description_beats_slug_beats_branch(self):
        self.assertEqual(find_ticket("do ABC-1", "x-def-2", "ghi-3"), "ABC-1")
        self.assertEqual(find_ticket("nothing", "x-def-2", "ghi-3"), "DEF-2")
        self.assertEqual(find_ticket("nothing", "x", "ghi-3"), "GHI-3")

    def test_things_that_only_look_like_keys_are_rejected(self):
        for text in ("261117-uniform", "u19-pr-actions", "utf-8 text", "UTF-8", "v2 and v2.1", "phase 2", "step-3",
                     "2026-11-17", "sha256", "released in 2024", "abc-1234567", "a-12", "ab1", "x12-34", "id 7",
                     "abc-12d", "ee42d1b9"):
            with self.subTest(text=text):
                self.assertIsNone(find_ticket(text))

    # ---- tier 2 and 3

    def test_agent_is_told_to_name_the_work_not_the_team(self):
        self.intent_with("make ids persistent")
        self.prompt()
        with open(self.handle_log, encoding="utf-8") as f:
            seen = f.read()
        self.assertIn("NOT a team", seen)
        self.assertIn("make ids persistent", seen)
        self.assertIn(INTENT, seen)

    def test_fallback_is_compact_over_the_whole_slug(self):
        self.assertEqual(fallback_handle("261117-uniform-persistent-id"), "upi")
        self.assertEqual(fallback_handle("261117-shop-checkout-ab"), "shopcheckoutab")
        self.assertEqual(fallback_handle("261117-averyveryverylongsingleword"), "averyveryverylo")
        self.assertEqual(fallback_handle("261117-checkout-redesignedpages"), "checkou" + "redesign")
        self.assertEqual(fallback_handle("261016-daily-page"), "dailypage")
        self.assertEqual(fallback_handle("261016-checkout"), "checkout")
        self.assertEqual(fallback_handle("261016-shop-checkout-flow-v2-redesign-extra-words-x"), "scfvrewx")
        self.assertEqual(fallback_handle("261016-"), "intent")

    def test_old_fallbacks_are_made_again_at_once_and_plain_strings_stay(self):
        self.intent_with("build ABC-123")
        os.makedirs(self.states, exist_ok=True)
        with open(self.cache, "w", encoding="utf-8") as f:
            json.dump({UUID: {"handle": "uniform", "fallback": True, "at": time.time()}}, f)
        self.assertEqual(self.handle_of_prompt(), "ABC-123")
        self.states_reset()
        with open(self.cache, "w", encoding="utf-8") as f:
            json.dump({UUID: "uniform"}, f)
        self.assertEqual(self.handle_of_prompt(), "uniform")

    def test_a_new_fallback_waits_for_the_retry_time(self):
        self.set_handle("")
        self.prompt()
        self.assertEqual(self.cached()[UUID]["rules"], 2)
        self.assertEqual(self.handle_calls(), 1)
        self.prompt("again")
        self.assertEqual(self.handle_calls(), 1)

    def test_the_agent_may_answer_with_a_ticket_key(self):
        self.set_handle("rail-4389")
        self.assertEqual(self.handle_of_prompt(), "RAIL-4389")

    # ---- the 15-character limit and a handle changed later

    def test_a_feature_name_up_to_15_characters_is_valid(self):
        self.set_handle("persistent-ids1")
        self.assertEqual(self.handle_of_prompt(), "persistent-ids1")
        self.states_reset()
        self.set_handle("persistent-ids12")
        self.assertEqual(self.handle_of_prompt(), "dailypage")

    def test_a_hand_renamed_handle_is_adopted_and_kept(self):
        self.assertEqual(self.title_of(self.prompt()), "pgdaily: Inception — Requirements Analysis")
        self.renamed("mine: Inception — Requirements Analysis")
        self.assertEqual(self.cached(), {UUID: "mine"})
        self.set_state("units-generation")
        self.assertEqual(self.title_of(self.prompt("go")), "mine: Inception — Units Generation")
        self.assertEqual(self.handle_calls(), 1)

    def test_a_second_session_of_the_intent_uses_the_adopted_handle(self):
        self.prompt()
        self.renamed("my-handle: Inception — Requirements Analysis")
        self.write("aidlc/.aidlc-sessions/second-session.binding.json",
                   json.dumps({"space": "default", "intent": INTENT, "boundAt": "2026-10-20T00:00:00Z"}))
        out = self.run_hook({"hook_event_name": "UserPromptSubmit", "prompt": "go", "session_id": "second-session"})
        self.assertEqual(self.title_of(out), "my-handle: Inception — Requirements Analysis")

    def test_a_ticket_key_prefix_is_adopted(self):
        self.prompt()
        self.renamed("xyz-9: Inception — Requirements Analysis")
        self.assertEqual(self.cached(), {UUID: "XYZ-9"})

    def test_an_invalid_prefix_is_ignored(self):
        self.prompt()
        for title in ("has space: Inception — x", "waytoolongonehandle: Inception — x", "Inception — x", ": x"):
            with self.subTest(title=title):
                self.renamed(title)
                self.assertEqual(self.cached(), {UUID: "pgdaily"})

    def test_a_declined_rename_does_not_change_the_handle(self):
        self.prompt()
        self.renamed("mine: Inception — Requirements Analysis", response="Declined by the user", failure=True)
        self.assertEqual(self.cached(), {UUID: "pgdaily"})


class ManifestTests(unittest.TestCase):
    def test_hooks_json_runs_the_script_on_each_event(self):
        with open(os.path.join(PLUGIN, "hooks", "hooks.json"), encoding="utf-8") as f:
            hooks = json.load(f)["hooks"]
        self.assertEqual(set(hooks), {"SessionStart", "UserPromptSubmit", "PostToolUse", "PostToolUseFailure", "Stop"})
        for groups in hooks.values():
            for group in groups:
                for hook in group["hooks"]:
                    self.assertIn("hooks/session_titles.py", hook["command"])
        self.assertIn(RENAME, hooks["PostToolUse"][0]["matcher"])


if __name__ == "__main__":
    unittest.main()
