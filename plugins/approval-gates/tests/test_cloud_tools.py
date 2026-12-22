"""The guard in a Claude cloud session, which has `mcp__claude-artifacts__*` instead of `ArtifactData`: the tests of the desktop
tool once more with cloud-shaped events (shared/artifact-tools/cloud_events.py), and what only the cloud has."""

import json
import os
import sys
import unittest

import test_findings_round
import test_gate_guard
import test_maps_guard
import test_plan_link_guard
import test_unit_rhythm_guard
from test_gate_guard import INTENT, JUDGED, URL, Case, gate_question, report

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "shared", "artifact-tools"))
import cloud_events  # noqa: E402

for module, only in ((test_gate_guard, ("TestGateRows", "TestRequestChanges")), (test_findings_round, ()), (test_maps_guard, ()),
                     (test_plan_link_guard, ()), (test_unit_rhythm_guard, ())):
    cloud_events.replay(globals(), module, "gate_guard.py", only)

P = "mcp__claude-artifacts__"
GATE = f"{INTENT}-user-stories-20260101T0900"
OPS = {"slug": "never-listed", "ops": [{"op": "set", "path": f"gates/{GATE}", "data": dict({"title": "t"}, **JUDGED)}]}


class TestOnlyInTheCloud(Case):
    def opened(self):
        self.post("Bash", {"command": report("awaiting-approval")}, {"stdout": "{}"})

    def test_without_the_pages_address_any_web_address_with_the_row_id_is_the_link(self):
        self.opened()
        self.assertEqual(self.pre(P + "db_write", OPS)[0], 0)
        _code, out, _err = self.post(P + "db_write", OPS, cloud_events.result({"ok": True}))
        self.assertIn(f"<artifact url>#{GATE}", json.loads(out)["hookSpecificOutput"]["additionalContext"])
        question = gate_question("User Stories complete. How would you like to proceed?")
        for text in (f"Page: #{GATE}", f"Page: <artifact url>#{GATE}", f"Page: never-listed#{GATE}"):
            self.said(text)
            self.assertEqual(self.pre("AskUserQuestion", question)[0], 2, text)
        self.said(f"Page: {URL}#{GATE}")
        code, _out, err = self.pre("AskUserQuestion", question)
        self.assertEqual(code, 0, err)

    def test_a_write_in_an_unknown_form_is_refused(self):
        self.assertEqual(self.pre(P + "db_write", {"slug": "s", "ops": [{"strange": f"gates/{GATE}"}]})[0], 2)

    def test_a_failed_write_publishes_nothing(self):
        self.opened()
        self.post(P + "db_write", OPS, {"content": [{"type": "text", "text": "version conflict"}], "isError": True})
        self.assertEqual((self.state_of() or {}).get("published") or {}, {})


class TestTheSortInTheCloud(test_findings_round.FindingsCase):
    def read(self, gate_id, response, **ti):
        self.post(P + "db_get", {"slug": "s", "path": f"gates/{gate_id}", **ti}, response)

    def test_an_answer_without_the_whole_row_is_no_sort(self):
        gate_id = self.open_with_page()
        picks = {"R-02": {"pick": "accept", "note": "a\u2028b"}, "R-03": {"pick": "accept"}}
        doc = {"id": gate_id, "version": 2, "data": {"findingPicks": picks}}
        whole = cloud_events.read_result([doc], exists=True)
        self.read(gate_id, whole)
        self.assertEqual(self.state_of()["findings"]["picks"]["R-02"]["note"], "a b")
        for response, ti in ((cloud_events.read_result([], exists=False), {}), (whole[:1], {}), (whole, {"cursor": "c"}),
                             (cloud_events.read_result([doc], exists=True, nextCursor="c"), {})):
            with self.subTest(response=response, ti=ti):
                self.read(gate_id, response, **ti)
                self.assertIsNone(self.state_of()["findings"]["picks"])


if __name__ == "__main__":
    unittest.main()
