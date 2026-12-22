"""The guard in a Claude cloud session, which has `mcp__claude-artifacts__*` instead of `ArtifactData`: the tests of the desktop
tool once more with cloud-shaped events (shared/artifact-tools/cloud_events.py), and what only the cloud has."""

import json
import os
import shutil
import sys
import tempfile
import unittest

import test_findings_guard
from test_findings_guard import FORM_ID, URL, GuardCase, context

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "..", "..", "shared", "artifact-tools"))
import cloud_events  # noqa: E402

os.environ["AIDLC_ARTIFACTS_DIR"] = TEMP = tempfile.mkdtemp(prefix="cloud-addresses-test-")  # never the developer's own
unittest.addModuleCleanup(shutil.rmtree, TEMP, ignore_errors=True)

cloud_events.replay(globals(), test_findings_guard, "findings_guard.py", ("Form", "CodeReview"))

P = "mcp__claude-artifacts__"


class OnlyInTheCloud(GuardCase):
    def setUp(self):
        super().setUp()
        self.h.brief()
        self.h.triage("Open in form")

    def test_done_is_refused_in_every_form_of_a_write(self):
        path, done = f"forms/{FORM_ID}", {"status": "done"}
        for tool, ti in (("db_write", {"ops": [{"op": "update", "path": path, "data": done}]}),
                         ("db_write", {"ops": [{"op": "merge", "path": path, "data": done, "ifVersion": 2}]}),
                         ("db_write", {"ops": [{"strange": path, "to": "done"}]}),
                         ("db_write_files", {"files": [{"path": path, "file_path": "/nonexistent/row.json"}]}),
                         ("db_str_replace", {"path": path, "field": "status", "old_str": "open", "new_str": "done"})):
            with self.subTest(tool=tool, ti=ti):
                self.assertRefused(self.h.pre(P + tool, {"slug": "forms", **ti}), "pressing Done")

    def test_the_link_is_the_pages_address_once_known(self):
        write = {"slug": "forms", "ops": [{"op": "set", "path": f"forms/{FORM_ID}", "data": {"status": "open"}}]}
        self.h.post(P + "db_write", write, cloud_events.result({"ok": True}))
        read = (P + "db_get", {"slug": "forms", "path": f"forms/{FORM_ID}"}, cloud_events.read_result([{"status": "open"}], exists=True))
        self.assertIn(f"<artifact url>#{FORM_ID}", context(self.h.post(*read)[1]))


if __name__ == "__main__":
    unittest.main()
