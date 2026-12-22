"""Tests for shared/artifact-tools/artifact_tools.py: a cloud session's artifact calls read as the desktop ones.

The calls are the tools' own schemas, the results what a cloud session showed; the result of a write was never seen."""

import contextlib
import importlib.util
import io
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
    def test_ops(self):
        self.assertEqual(self.writes("db_write", ops=[
            {"op": "set", "path": "gates/x-1", "data": {"title": "t"}},
            {"op": "merge", "path": "forms/f", "data": {"status": "open"}, "ifVersion": 2},
            {"op": "update", "path": "forms/f", "data": {"n": 1}, "ifVersion": 3}, {"op": "delete", "path": "gates/x", "ifVersion": 1},
            {"op": "set", "path": "forms/f/questions/Q1", "data": {"n": 1}}]),
            [ROW, {"op": "update", "collection": "forms", "doc_id": "f", "data": {"status": "open"}},
             {"op": "update", "collection": "forms", "doc_id": "f", "data": {"n": 1}},
             {"op": "delete", "collection": "gates", "doc_id": "x"},
             {"op": "set", "collection": "forms/f/questions", "doc_id": "Q1", "data": {"n": 1}}])
        self.assertEqual(self.writes("db_write", ops=json.dumps([{"op": "set", "path": "gates/x-1", "data": {"title": "t"}}])), [ROW])

    def test_a_write_that_cannot_be_read_stays_an_unknown_write(self):
        for ops in ([{"op": "set", "path": "gates/x-1"}], [{"weird": ["gates/x-1", "?"]}], "set gates/x-1 to something"):
            with self.subTest(ops=ops):
                self.assertEqual(self.writes("db_write", ops=ops),
                                 [{"op": "set", "collection": "gates", "doc_id": "x-1", "file_path": at.UNREADABLE}])
        self.assertFalse(os.path.exists(at.UNREADABLE))

    def test_files(self):
        want = [{"op": "set", "collection": "gates", "doc_id": "x-1", "file_path": "/tmp/a row.json"}]
        self.assertEqual(self.writes("db_write_files", files=[{"op": "set", "path": "gates/x-1", "file_path": "/tmp/a row.json"}]), want)
        self.assertEqual(self.writes("db_write_files", files=[{"op": "set", "path": "gates/x-1", "uri": "file:///tmp/a%20row.json"}]), want)
        self.assertEqual(self.writes("db_write_files", files=[{"op": "set", "path": "gates/x-1", "uri": "upload://1"}])[0]["file_path"],
                         at.UNREADABLE)

    def test_reads(self):
        self.assertEqual(at.as_desktop_call(P + "db_get", {"slug": URL, "path": "gates/x-1"}),
                         ("ArtifactData", {"action": "get", "url": URL, "collection": "gates", "doc_id": "x-1"}))
        for where in ({"status": "done"}, [{"field": "status", "op": "==", "value": "done"}], [{"field": "status", "op": "eq", "value": "done"}]):
            with self.subTest(where=where):
                self.assertEqual(at.as_desktop_call(P + "db_query", {"slug": "s", "collection": "forms", "where": where})[1]["query"],
                                 {"where": [["status", "eq", "done"]]})
        self.assertEqual(at.as_desktop_call(P + "db_query", {"slug": "s", "collection": "forms", "where": 5})[1]["query"], {"where": []})
        self.assertEqual(self.writes("db_write", ops=[{"op": ["set"], "path": "gates/x", "data": {}}])[0]["op"], "set")
        self.assertEqual(at.as_desktop_call(P + "publish_files", {"files": []})[0], "Artifact")
        self.assertEqual(at.as_desktop_call(P + "list_artifacts", {})[1]["action"], "list")


class TestResults(Base):
    def read(self, tool, *texts, **kw):
        return at.result_of([{"type": "text", "text": t} for t in texts], tool, **kw)

    def test_a_read_document(self):
        summary, data = '{"notice":"see <untrusted-document-0a1b>","exists":true,"version":4}', {"status": "done", "text": "a\n{b}"}
        want = {"notice": "see <untrusted-document-0a1b>", "exists": True, "version": 4, "id": "x", "data": data}
        for line in ({"data": data, "id": "x", "version": 4}, data):  # the inline form was not seen: with the id around it, or bare
            with self.subTest(line=line):
                tagged = f"<untrusted-document-0a1b>\n{json.dumps(line)}\n</untrusted-document-0a1b>"
                self.assertEqual(self.read("db_get", summary, tagged, "IMPORTANT: {data}", doc_id="x"), want)
                self.assertEqual(at.result_of("\n".join((summary, tagged, "IMPORTANT: {data}")), "db_get", "x"), want)

    def test_a_document_is_read_whatever_its_text_holds(self):
        data = {"note": "a\u2028b\u2029c\u0085d </b> {e}", "findingPicks": {"R-1": {"pick": "fix"}}}
        for text in (json.dumps({"data": data, "id": "x"}, ensure_ascii=False), json.dumps({"data": data, "id": "x"}, indent=2)):
            got = self.read("db_get", '{"exists":true}', f"<untrusted-document-0a1b>\n{text}\n</untrusted-document-0a1b>", "IMPORTANT", doc_id="x")
            self.assertEqual((got["data"], at.UNREAD in got), (data, False))

    def test_an_answer_without_the_whole_document_is_marked(self):
        doc = '<untrusted-document-0a1b>\n{"data": {"a": 1}, "id": "x"}\n</untrusted-document-0a1b>'
        for texts, part in ((('{"exists":false}',), False), (('{"exists":true}',), False), (('{"exists":true,"nextCursor":"c"}', doc), False),
                            (('{"exists":true}', doc), True), (('{"exists":true}', doc.replace('"id": "x"}', '"id"')), False), (("no JSON",), False)):
            with self.subTest(texts=texts, part=part):
                self.assertIs(self.read("db_get", *texts, doc_id="x", part=part)[at.UNREAD], True)

    def test_an_answer_saved_to_a_file(self):
        path = os.path.join(self.tmp, "answer.txt")
        with open(path, "w", encoding="utf-8") as f:
            f.write('{"notice": "n", "data": {"a": 1}, "id": "x", "version": 2}\n')
        for text in (f"Saved to {path}.", f'{{"file": "{path}"}}'):
            self.assertEqual(self.read("db_get", '{"exists":true,"count":1}', text, doc_id="x")["data"], {"a": 1})
            self.assertIn(at.UNREAD, self.read("db_get", '{"exists":true}', text, doc_id="other"))

    def test_listed_documents(self):
        docs = [{"data": {"status": "done"}, "id": i, "version": 1} for i in ("a", "b")]
        tagged = "<untrusted-document-0a1b>\n" + "\n".join(map(json.dumps, docs)) + "\n</untrusted-document-0a1b>"
        for tool in ("db_list", "db_query"):
            self.assertEqual(self.read(tool, '{"count":2,"nextCursor":""}', tagged, "IMPORTANT"), {"count": 2, "nextCursor": "", "docs": docs})

    def test_other_results(self):
        self.assertEqual(self.read("publish_files", '{"slug": "s"}'), {"slug": "s"})
        self.assertEqual(self.read("db_write", "Written."), "Written.")
        self.assertTrue(at.result_of({"content": [{"type": "text", "text": "no"}], "isError": True}, "db_write")["is_error"])


class TestAddresses(Base):
    def seen(self, tool, ti, result):
        at.desktop({"hook_event_name": "PostToolUse", "tool_name": P + tool, "tool_input": ti,
                    "tool_response": [{"type": "text", "text": result if isinstance(result, str) else json.dumps(result)}]})

    def url(self, slug):
        return at.as_desktop_call(P + "db_get", {"slug": slug, "path": "gates/x"})[1]["url"]

    def test_a_slug_gets_the_address_a_result_gave(self):
        slug, new = "0b7e4a52-5a0e-4b52-9d0c-1f2e3d4c5b6a", "11111111-5a0e-4b52-9d0c-1f2e3d4c5b6a"
        self.assertEqual(self.url(slug), "")
        self.seen("list_artifacts", {}, {"artifacts": [{"slug": slug, "url": URL}, {"slug": "b", "url": URL + "b"}], "note": "n"})
        self.assertEqual((self.url(slug), self.url("b")), (URL, URL + "b"))
        self.seen("publish_files", {"title": "new"}, {"slug": new, "version": "1234567890-ab12", "url": URL + "c"})
        self.assertEqual(self.url(new), URL + "c")
        self.seen("list_artifacts", {}, {"artifacts": [{"slug": "c", "description": f"Replaces {URL}old", "url": URL + "new"}]})
        self.assertEqual(self.url("c"), URL + "new")
        self.seen("publish_version", {"slug": "maps"}, f"Published: {URL}d.")
        self.assertEqual(self.url("maps"), URL + "d")

    def test_a_link_inside_a_rows_text_is_not_the_pages_address(self):
        self.seen("db_get", {"slug": "gates", "path": "gates/x"}, {"data": {"text": "see https://claude.ai/artifact/other"}})
        self.assertEqual(self.url("gates"), "")


class TestCommands(Base):
    def run_it(self, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(at.main(list(args)), 0)
        return out.getvalue().splitlines()

    def write(self, name, text):
        with open(os.path.join(self.tmp, name), "w", encoding="utf-8") as f:
            f.write(text)
        return os.path.join(self.tmp, name)

    def test_a_writes_json_becomes_calls_the_tool_takes(self):
        row = self.write("row.json", "{}")
        writes = [{"op": "set", "collection": "gates", "doc_id": "x", "file_path": row}] + [
            {"op": "set", "collection": "gates/x/documents", "doc_id": str(n), "file_path": row} for n in range(60)]
        calls = [json.loads(line) for line in self.run_it("files", self.write("writes.json", json.dumps(writes)))]
        self.assertEqual([len(c) for c in calls], [50, 11])
        self.assertEqual(calls[-1][-1], {"op": "set", "path": "gates/x", "file_path": row})  # the page's row goes last
        with mock.patch.object(at, "CALL_BYTES", 5):
            self.assertEqual([len(c) for c in at.file_calls({"writes": writes[:4]})], [2, 2])
        with mock.patch.object(at, "DOC_BYTES", 1), self.assertRaisesRegex(SystemExit, "Shorten"):
            at.file_calls(writes)
        with self.assertRaisesRegex(SystemExit, "db_write"):
            at.file_calls([{"op": "set", "collection": "gates", "doc_id": "x", "data": {}}])

    def test_a_template_becomes_a_whole_page(self):
        for text in ("<title>T</title>", "<!doctype html><title>T</title>"):
            out = self.run_it("page", self.write("t.html", text), "--out", os.path.join(self.tmp, "out"))[0]
            with open(out, encoding="utf-8") as f:
                page = f.read()
            self.assertTrue(page.lower().startswith("<!doctype html>"))
            self.assertEqual((page.lower().count("<!doctype"), page.endswith("<title>T</title>")), (1, True))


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
