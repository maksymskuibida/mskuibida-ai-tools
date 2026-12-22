"""The guard in a Claude cloud session, which has `mcp__claude-artifacts__*` instead of `ArtifactData`: the tests of the desktop
tool once more with cloud-shaped events (shared/artifact-tools/cloud_events.py), and what only the cloud has."""

import json
import os
import sys
import unittest

import test_guard
from test_guard import FORM, REL, URL, Case

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "shared", "artifact-tools"))
import cloud_events  # noqa: E402

cloud_events.replay(globals(), test_guard, "question_guard.py")

P = "mcp__claude-artifacts__"


class TestOnlyInTheCloud(Case):
    def test_the_form_and_its_link_end_the_turn(self):
        self.script("set", "--value", "always")
        self.written()
        self.assertEqual(self.stop().get("decision"), "block")
        self.post(P + "db_write", {"slug": "forms", "ops": [{"op": "set", "path": f"forms/{FORM}", "data": {"file": REL}}]},
                  cloud_events.result({"ok": True}))
        self.assertEqual(self.stop().get("decision"), "block")  # the link is still owed
        self.say(f"{URL}#{FORM}")
        self.assertEqual(self.stop(), {})


if __name__ == "__main__":
    unittest.main()
