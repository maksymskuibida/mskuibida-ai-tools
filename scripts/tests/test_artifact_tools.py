"""Tests for shared/artifact-tools/artifact_tools.py: a cloud session's artifact calls read as the desktop ones.

The inside of `ops` and `files` and the results of the cloud tools were not documented when this was written, so these tests
hold the reader to every likely form, and to the safe side for the rest."""

import importlib.util
import json
import os
import shutil
import tempfile
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
spec = importlib.util.spec_from_file_location("artifact_tools", os.path.join(ROOT, "shared", "artifact-tools", "artifact_tools.py"))
at = importlib.util.module_from_spec(spec)
spec.loader.exec_module(at)

P = "mcp__claude-artifacts__"
URL = "https://claude.ai/artifact/abc123"
ROW = {"op": "set", "collection": "gates", "doc_id": "x-1", "data": {"title": "t"}}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        env = {k: v for k, v in os.environ.items() if k != "CLAUDE_CODE_REMOTE"}
        patch = mock.patch.dict(os.environ, {**env, "AIDLC_ARTIFACTS_DIR": self.tmp}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        at.SEEN_CLOUD[0] = False

    def writes(self, tool, **ti):
        name, out = at.as_desktop_call(P + tool, {"slug": "s", **ti})
        self.assertEqual((name, out["action"]), ("ArtifactData", "batch"))
        return out["writes"]


class TestDesktop(Base):
    def test_every_other_event_is_the_same_object(self):
        for name in ("ArtifactData", "Artifact", "Bash", "mcp__other__db_write", None):
            event = {"tool_name": name, "tool_input": {"action": "get"}, "tool_response": {"a": 1}}
            self.assertIs(at.desktop(event), event)
        self.assertEqual(at.for_cloud("Send ArtifactData get."), "Send ArtifactData get.")
        self.assertEqual(os.listdir(self.tmp), [])


class TestCalls(Base):
    def test_the_likely_forms_of_ops(self):
        data = {"title": "t"}
        for ops in ([{"op": "set", "path": "gates/x-1", "data": data}], [{"type": "put", "path": "/gates/x-1", "value": data}],
                    [{"action": "create", "collection": "gates", "doc_id": "x-1", "data": data}],
                    [{"op": "set", "collection": "gates", "id": "x-1", "fields": data}],
                    [{"set": {"path": "gates/x-1", "data": data}}], [{"set": "gates/x-1", "data": data}],
                    [{"path": "gates/x-1", "data": json.dumps(data)}], {"gates/x-1": data},
                    json.dumps([{"op": "set", "path": "gates/x-1", "data": data}])):
            with self.subTest(ops=ops):
                self.assertEqual(self.writes("db_write", ops=ops), [ROW])

    def test_update_delete_and_nested_rows(self):
        self.assertEqual(self.writes("db_write", ops=[{"op": "merge", "path": "forms/f", "data": {"status": "open"}},
                                                      {"op": "remove", "path": "gates/x"},
                                                      {"op": "set", "path": "forms/f/questions/Q1", "data": {"n": 1}}]),
                         [{"op": "update", "collection": "forms", "doc_id": "f", "data": {"status": "open"}},
                          {"op": "delete", "collection": "gates", "doc_id": "x"},
                          {"op": "set", "collection": "forms/f/questions", "doc_id": "Q1", "data": {"n": 1}}])

    def test_a_write_that_cannot_be_read_stays_an_unknown_write(self):
        for ops in ([{"op": "set", "path": "gates/x-1"}], [{"weird": ["gates/x-1", "?"]}], "set gates/x-1 to something"):
            with self.subTest(ops=ops):
                self.assertEqual(self.writes("db_write", ops=ops),
                                 [{"op": "set", "collection": "gates", "doc_id": "x-1", "file_path": at.UNREADABLE}])
        self.assertFalse(os.path.exists(at.UNREADABLE))

    def test_files(self):
        want = [{"op": "set", "collection": "gates", "doc_id": "x-1", "file_path": "/tmp/row.json"}]
        for files in ([{"path": "gates/x-1", "file_path": "/tmp/row.json"}], [{"path": "/tmp/row.json", "doc_path": "gates/x-1"}],
                      [{"collection": "gates", "doc_id": "x-1", "path": "/tmp/row.json"}], {"gates/x-1": "/tmp/row.json"}):
            with self.subTest(files=files):
                self.assertEqual(self.writes("db_write_files", files=files), want)
        self.assertEqual(self.writes("db_write_files", files=[{"path": "gates/x-1", "content": '{"title": "t"}'}]), [ROW])

    def test_reads(self):
        self.assertEqual(at.as_desktop_call(P + "db_get", {"slug": URL, "path": "gates/x-1"}),
                         ("ArtifactData", {"action": "get", "url": URL, "collection": "gates", "doc_id": "x-1"}))
        for where in ([["status", "==", "done"]], ["status", "eq", "done"], {"status": "done"},
                      [{"field": "status", "op": "==", "value": "done"}]):
            with self.subTest(where=where):
                self.assertEqual(at.as_desktop_call(P + "db_query", {"slug": "s", "collection": "forms", "where": where})[1]["query"],
                                 {"where": [["status", "eq", "done"]]})
        self.assertEqual(at.as_desktop_call(P + "publish_version", {"content": "x"})[0], "Artifact")
        self.assertEqual(at.as_desktop_call(P + "list_artifacts", {})[1]["action"], "list")


class TestResults(Base):
    def test_content_blocks_become_the_document(self):
        doc = {"id": "x", "data": {"status": "done"}}
        blocks = [{"type": "text", "text": json.dumps(doc)}]
        for response in (blocks, {"content": blocks}, json.dumps(doc), doc, {"content": blocks, "structuredContent": doc}):
            with self.subTest(response=response):
                self.assertEqual(at.result_of(response), doc)
        self.assertTrue(at.result_of({"content": [{"type": "text", "text": "no"}], "isError": True})["is_error"])

    def test_a_row_named_by_its_path_gets_its_id(self):
        self.assertEqual(at.result_of([{"type": "text", "text": '{"docs": [{"path": "forms/f1", "status": "done"}]}'}]),
                         {"docs": [{"id": "f1", "path": "forms/f1", "status": "done"}]})


class TestAddresses(Base):
    def seen(self, tool, ti, result):
        at.desktop({"hook_event_name": "PostToolUse", "tool_name": P + tool, "tool_input": ti,
                    "tool_response": [{"type": "text", "text": result if isinstance(result, str) else json.dumps(result)}]})

    def url(self, slug):
        return at.as_desktop_call(P + "db_get", {"slug": slug, "path": "gates/x"})[1]["url"]

    def test_a_slug_gets_the_address_a_result_gave(self):
        self.assertEqual(self.url("ai-dlc-gates"), "")
        self.seen("list_artifacts", {}, {"artifacts": [{"slug": "ai-dlc-gates", "url": URL}, {"slug": "b", "url": URL + "b"}]})
        self.assertEqual((self.url("ai-dlc-gates"), self.url("b")), (URL, URL + "b"))
        self.seen("publish_version", {"slug": "maps"}, "Published version 2: https://claude.ai/code/artifact/11-22.")
        self.assertEqual(self.url("maps"), "https://claude.ai/code/artifact/11-22")
        self.seen("publish_version", {"title": "new"}, "https://claude.ai/artifact/zz9")
        self.assertEqual(self.url("zz9"), "https://claude.ai/artifact/zz9")

    def test_a_link_inside_a_rows_text_is_not_the_pages_address(self):
        self.seen("db_get", {"slug": "gates", "path": "gates/x"}, {"data": {"text": "see https://claude.ai/artifact/other"}})
        self.assertEqual(self.url("gates"), "")


class TestHelp(Base):
    def test_a_cloud_session_is_told_which_tool_stands_for_which(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_REMOTE": "true"}):
            self.assertIn("db_write", at.for_cloud("Send it with ArtifactData batch."))
            self.assertEqual(at.for_cloud("Commit first."), "Commit first.")
        at.desktop({"tool_name": P + "db_get", "tool_input": {"slug": "s", "path": "gates/x"}})
        self.assertIn("db_get", at.for_cloud("Read it with ArtifactData get."))


class TestTheHooksSeeTheTools(unittest.TestCase):
    def test_every_event_of_the_desktop_tool_is_registered_for_the_cloud_too(self):
        for plugin in ("approval-gates", "question-forms", "review-findings"):
            with open(os.path.join(ROOT, "plugins", plugin, "hooks", "hooks.json"), encoding="utf-8") as f:
                hooks = json.load(f)["hooks"]
            for event, groups in hooks.items():
                desktop = [g for g in groups if "ArtifactData" in g.get("matcher", "").split("|")]
                cloud = [g for g in groups if g.get("matcher") == "mcp__claude-artifacts__.*"]
                self.assertEqual([g["hooks"] for g in desktop], [g["hooks"] for g in cloud], (plugin, event))


if __name__ == "__main__":
    unittest.main()
