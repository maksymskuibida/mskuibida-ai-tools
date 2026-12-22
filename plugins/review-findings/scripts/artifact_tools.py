#!/usr/bin/env python3
"""One reading of the two sets of artifact tools, so a hook written for one works with both.

On a computer Claude Code has `Artifact` (publish, list, open) and `ArtifactData` (the page's rows). A Claude cloud session
has neither: it has the tools of an MCP server, `mcp__claude-artifacts__*`. `desktop(event)` gives a hook event of a cloud
tool as the event the desktop tool would have made, and returns every other event as it is:

    db_get, db_list, db_query             ArtifactData get, list, query
    db_write, db_write_files              ArtifactData batch
    db_str_replace                        ArtifactData str_replace
    publish_*, list_artifacts, the rest   Artifact

A cloud tool names a row by its path (`gates/<id>`) and the page by its `slug`, a UUID that is not in the page's web address,
which is what the developer opens. `list_artifacts`, `get_artifact` and a publish give both, so `desktop` remembers the address of
each slug it sees in a result (`<data>/cloud-addresses.json`), and a row write gets the address its slug has there, or "" while
none was seen.

The calls are read as the tools' own schemas describe them, and the results as a cloud session showed them. The result of a write
or a publish was never seen: of a publish it is only documented that it carries `slug`, `version` and `url`. A write that cannot be
read never looks like an empty one: its document is given as a file that does not exist, which every guard treats as unknown.

Command line, for the agent in a cloud session:

    artifact_tools.py files <writes.json>            the `files` of db_write_files for a writes.json, a list per call
    artifact_tools.py page <template.html> --out <dir>   the template as a whole page, <dir>/index.html, for publish_files

This file is shared: the canonical copy is shared/artifact-tools/artifact_tools.py in mskuibida-ai-tools, copied into each
plugin by scripts/sync-shared.py. Edit it there. Standard library only.
"""

import argparse
import json
import os
import re
import sys
import tempfile
from urllib.parse import unquote

CLOUD = re.compile(r"^mcp__claude-artifacts__([A-Za-z_]+)$")
ADDRESS = re.compile(r"https?://[^\s\"'\\<>()\[\]#`]*/artifacts?/[A-Za-z0-9_-]+")
UNREADABLE = "(this write could not be read)"
ROW = re.compile(r"\b(gates|bundles|plans|maps|forms)/([A-Za-z0-9][A-Za-z0-9._-]*)(?![A-Za-z0-9._/-])")
OPS = {"set": "set", "merge": "update", "update": "update", "delete": "delete"}
CALL_WRITES, CALL_BYTES = 50, 900 * 1024  # db_write_files takes 50 files and 960 KiB of documents a call
DOC_BYTES = 256 * 1024  # and 256 KiB a document, without its white space
UNREAD = "cloud_unread"  # set on a db_get answer that did not hold the whole document
TAGGED = re.compile(r"^<(untrusted-document-[0-9A-Za-z]+)>(.*?)</\1>", re.S | re.M)  # at a line's start: the summary names the tag too
SAVED = re.compile(r"(?:file://)?(/[^\s\"'<>]+)")


def data_dir():
    return os.environ.get("AIDLC_ARTIFACTS_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "plugins", "data", "aidlc-artifacts")


HELP = ("(This is a cloud session: `ArtifactData` and `Artifact` are the `mcp__claude-artifacts__` tools here. ArtifactData batch is "
        "`db_write`, or `db_write_files` for entries with a `file_path`; get is `db_get`; update is a merge op of `db_write`. A row is "
        "named by its path, `<collection>/<doc_id>`, and the page by its `slug`; a write to a row that exists needs its version as "
        "`ifVersion`. Artifact list is `list_artifacts`, publish is `publish_files`. `<artifact url>` is the `url` those two give, never "
        "the slug.)")


SEEN_CLOUD = [False]


def in_cloud():
    """Whether this is a Claude cloud session, which has the cloud tools only: Claude Code says so, or this event is of one."""
    return SEEN_CLOUD[0] or os.environ.get("CLAUDE_CODE_REMOTE", "").lower() in ("true", "1")


def for_cloud(text):
    """A guard's text as the agent can follow it: in a cloud session, one that names the desktop tools says which stand for them."""
    return f"{text}\n{HELP}" if "artifact" in text.lower() and in_cloud() else text


def cloud_tool(name):
    """The cloud tool's own name (`db_write`), or None for any other tool."""
    found = CLOUD.match(str(name or ""))
    return found.group(1) if found else None


# ---------------------------------------------------------------- calls

def split_path(path):
    """(collection, doc_id) of a row's path; ("", "") when it names no row."""
    parts = [p for p in str(path or "").strip().strip("/").split("/") if p]
    return ("/".join(parts[:-1]), parts[-1]) if len(parts) >= 2 else ("", "")


def parsed(value):
    """A value given as JSON text, read; anything else as it is."""
    if isinstance(value, str) and value.lstrip()[:1] in ("{", "["):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def write_of(item):
    """One entry of `ops` (op, path, data) or `files` (op, path, file_path) as an ArtifactData batch entry. None when it names
    no row."""
    item = parsed(item)
    known = isinstance(item, dict)
    collection, doc_id = split_path(item.get("path")) if known else ("", "")
    if not doc_id:  # an unknown form that still names a page's row: the write is known, its document is not
        named = ROW.search(json.dumps(item))
        return {"op": "set", "collection": named.group(1), "doc_id": named.group(2), "file_path": UNREADABLE} if named else None
    out = {"op": OPS.get(str(item.get("op")), "set"), "collection": collection, "doc_id": doc_id}
    if out["op"] == "delete":
        return out
    data, uri = parsed(item.get("data")), str(item.get("uri") or "")
    if isinstance(data, dict):
        out["data"] = data
    else:
        out["file_path"] = str(item.get("file_path") or "") or (unquote(uri[7:]) if uri.startswith("file:///") else UNREADABLE)
    return out


def query_of(ti):
    """`where`: an object of field: value pairs, or a list of {field, op, value}."""
    where = parsed(ti.get("where"))
    clauses = [{"field": k, "op": "==", "value": v} for k, v in where.items()] if isinstance(where, dict) else where
    return {"where": [[c["field"], "eq" if c.get("op") in ("==", "eq") else c.get("op"), c.get("value")]
                      for c in (clauses if isinstance(clauses, list) else []) if isinstance(c, dict) and c.get("field")]}


def as_desktop_call(name, tool_input):
    """(tool, tool_input) of a cloud call as the desktop tool would have been called; any other call as it is."""
    tool, ti = cloud_tool(name), tool_input if isinstance(tool_input, dict) else {}
    if tool is None:
        return name, tool_input
    url = address_of(ti.get("slug"))
    if tool in ("db_write", "db_write_files"):
        given = parsed(ti.get("ops" if tool == "db_write" else "files"))
        writes = [w for w in map(write_of, given if isinstance(given, list) else [given]) if w]
        return "ArtifactData", {"action": "batch", "url": url, "writes": writes}
    if tool in ("db_get", "db_str_replace"):
        collection, doc_id = split_path(ti.get("path"))
        out = {"action": "get" if tool == "db_get" else "str_replace", "url": url, "collection": collection, "doc_id": doc_id}
        if tool == "db_str_replace":
            out.update({k: ti[k] for k in ("field", "old_str", "new_str") if k in ti}, cloud=True)
        return "ArtifactData", out
    if tool in ("db_list", "db_query"):
        out = {"action": tool[3:], "url": url, "collection": str(ti.get("collection") or "").strip("/")}
        return "ArtifactData", {**out, "query": query_of(ti)} if tool == "db_query" else out
    action = {"list_artifacts": "list", "get_artifact": "read", "read_artifact": "read"}.get(tool, "publish")
    return "Artifact", {**ti, "action": action, "url": url}


# ---------------------------------------------------------------- results

def is_blocks(value):
    """Whether a value is a list of MCP content blocks."""
    return isinstance(value, list) and bool(value) and all(isinstance(b, dict) and b.get("type") in ("text", "image", "resource", "resource_link")
                                                          for b in value)


def objects_in(text):
    """The JSON objects of a text: the one it is, or each line that is one. Lines end at "\\n" only: a JSON string may hold any other
    line separator as it is."""
    whole = parsed(text.strip())
    return [whole] if isinstance(whole, dict) else [d for d in map(parsed, text.split("\n")) if isinstance(d, dict)]


def document_in(line):
    """A read document with its id and version around it: some answers give its fields alone."""
    return line if isinstance(line.get("data"), dict) and ("id" in line or "version" in line) else {"data": line}


def saved_document(text, doc_id):
    """The document of an answer given `as_file`: the one with this id in the file the answer names, or None."""
    for path in SAVED.findall(text):
        try:
            with open(unquote(path.rstrip(".,;:)")), encoding="utf-8") as f:
                found = [d for d in objects_in(f.read()) if d.get("id") == doc_id and isinstance(d.get("data"), dict)]
        except (OSError, ValueError):
            continue
        if found:
            return found[0]
    return None


def result_of(response, tool="", doc_id="", part=False):
    """A cloud result as the document it holds. db_get: {id, exists, version, data}, marked UNREAD when the document is missing, or
    is only a part of one (`part`: the call asked for a later part); db_list and db_query: {count, docs}; any other: its JSON when
    it is one, else its text."""
    if isinstance(response, dict) and is_blocks(response.get("content")):
        value = result_of(response["content"], tool, doc_id, part)
        return {"is_error": True, "result": value} if response.get("isError") or response.get("is_error") else value
    blocks = is_blocks(response)
    if not blocks and not isinstance(response, str):
        return response
    text = "\n".join(str(b.get("text") or b.get("uri") or (b.get("resource") or {}).get("uri") or "") for b in response) if blocks else response
    if tool not in ("db_get", "db_list", "db_query"):
        found = objects_in(text)
        return found[0] if len(found) == 1 else text
    docs = [d for m in TAGGED.finditer(text) for d in objects_in(m.group(2))]
    summary = next(iter(objects_in(TAGGED.sub("", text))), {})
    if tool != "db_get":
        return {**summary, "docs": docs}
    doc = document_in(docs[0]) if docs else saved_document(text, doc_id)
    if doc is None or part or summary.get("nextCursor"):
        return {"id": doc_id, **summary, UNREAD: True}
    return {"id": doc_id, **summary, **doc}


# ---------------------------------------------------------------- the web address of a slug

def _addresses():
    try:
        with open(os.path.join(data_dir(), "cloud-addresses.json"), encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def address_of(slug):
    """The page's web address: the slug itself when it is one, the one seen in a result, or ""."""
    slug = str(slug or "").strip()
    if ADDRESS.match(slug):
        return ADDRESS.match(slug).group(0)
    known = _addresses().get(slug) if slug else ""
    return known if isinstance(known, str) else ""


def addresses_in(value, slug=""):
    """{slug: address} a result says: an address beside the slug it belongs to; the call's own slug takes the only other one."""
    found, loose = {}, set()

    def walk(item):
        if isinstance(item, dict):
            named = [item["url"]] if isinstance(item.get("url"), str) and ADDRESS.search(item["url"]) else item.values()
            own = [m.group(0) for v in named if isinstance(v, str) for m in [ADDRESS.search(v)] if m]
            if own and isinstance(item.get("slug"), str) and item["slug"]:
                found[item["slug"]] = own[0]
            else:
                loose.update(own)
            for v in item.values():
                if isinstance(v, (dict, list)):
                    walk(v)
        elif isinstance(item, list):
            for v in item:
                walk(v)
        elif isinstance(item, str):
            loose.update(m.group(0) for m in ADDRESS.finditer(item))
    walk(value)
    if slug and slug not in found and len(loose) == 1:
        found[slug] = loose.pop()
    return found


def remember(seen):
    known = _addresses()
    if all(known.get(k) == v for k, v in seen.items()):
        return
    try:
        os.makedirs(data_dir(), exist_ok=True)
        fd, tmp = tempfile.mkstemp(dir=data_dir(), suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump({**known, **seen}, f, indent=1)
        os.replace(tmp, os.path.join(data_dir(), "cloud-addresses.json"))
    except OSError:
        pass


def desktop(event):
    """The hook event as the desktop tool would have made it. An event of any other tool is returned untouched."""
    if not isinstance(event, dict) or cloud_tool(event.get("tool_name")) is None:
        return event
    SEEN_CLOUD[0] = True
    out, ti = dict(event), event.get("tool_input") if isinstance(event.get("tool_input"), dict) else {}
    if "tool_response" in event:
        tool, slug = cloud_tool(event["tool_name"]), str(ti.get("slug") or "")
        out["tool_response"] = result_of(event["tool_response"], tool, split_path(ti.get("path"))[1], bool(ti.get("cursor")))
        if not tool.startswith("db_") and tool != "read_artifact":  # those hold a page's own text, whose links are not its address
            remember(addresses_in(out["tool_response"], slug))
    out["tool_name"], out["tool_input"] = as_desktop_call(event["tool_name"], ti)
    out["cloud_tool"] = event["tool_name"]
    return out


# ---------------------------------------------------------------- command line

PAGE_HEAD = ('<!DOCTYPE html>\n<html lang="en">\n<meta charset="utf-8">\n'
             '<meta name="viewport" content="width=device-width, initial-scale=1">\n')


def file_calls(writes):
    """The entries of a writes.json as db_write_files takes them, split where one call would be too large. The page's own row, the
    first entry, goes last, so the page never shows a row whose documents are not there yet."""
    writes = writes.get("writes") if isinstance(writes, dict) else writes
    if not isinstance(writes, list) or not all(isinstance(w, dict) and w.get("file_path") for w in writes):
        raise SystemExit("artifact_tools.py: every entry needs a file_path. Send entries that hold their data with db_write.")
    calls, size = [[]], 0
    for w in writes[1:] + writes[:1]:
        path = os.path.abspath(w["file_path"])
        with open(path, encoding="utf-8") as f:
            weight = len(json.dumps(json.load(f), ensure_ascii=False, separators=(",", ":")).encode())
        if weight > DOC_BYTES:
            raise SystemExit(f"artifact_tools.py: {path} is {weight // 1024} KiB, and a cloud session can write {DOC_BYTES // 1024} KiB a "
                             "document. Nothing was printed. Shorten the longest texts and build the page again.")
        if calls[-1] and (len(calls[-1]) == CALL_WRITES or size + weight > CALL_BYTES):
            calls.append([])
            size = 0
        calls[-1].append({"op": w["op"], "path": f"{w['collection']}/{w['doc_id']}", "file_path": path})
        size += weight
    return calls


def main(argv=None):
    ap = argparse.ArgumentParser(prog="artifact_tools.py", description="For a Claude cloud session: what its artifact tools take.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("files").add_argument("writes")
    page = sub.add_parser("page")
    page.add_argument("template")
    page.add_argument("--out", required=True)
    args = ap.parse_args(argv)
    if args.command == "files":
        with open(args.writes, encoding="utf-8") as f:
            for call in file_calls(json.load(f)):
                print(json.dumps(call))
        return 0
    with open(args.template, encoding="utf-8") as f:
        text = f.read()
    os.makedirs(args.out, exist_ok=True)
    out = os.path.join(os.path.abspath(args.out), "index.html")
    with open(out, "w", encoding="utf-8") as f:
        f.write(text if text.lstrip()[:9].lower() == "<!doctype" else PAGE_HEAD + text)
    print(out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
