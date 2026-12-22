#!/usr/bin/env python3
"""One reading of the two sets of artifact tools, so a hook written for one works with both.

On a computer Claude Code has `Artifact` (publish, list, open) and `ArtifactData` (the page's rows). A Claude cloud session
has neither: it has the tools of an MCP server, `mcp__claude-artifacts__*`. `desktop(event)` gives a hook event of a cloud
tool as the event the desktop tool would have made, and returns every other event as it is:

    db_get, db_list, db_query             ArtifactData get, list, query
    db_write, db_write_files              ArtifactData batch
    db_str_replace                        ArtifactData str_replace
    publish_*, list_artifacts, the rest   Artifact

A cloud tool names a row by its path (`gates/<id>`) and the page by a `slug`, and only some results carry the page's web
address, which is what the developer opens. So `desktop` remembers the address of each slug it sees in a result
(`<data>/cloud-addresses.json`), and a row write gets the address its slug has there, or "" while none was seen.

The parameter names are the ones a cloud session listed. The inside of `ops` and `files` and the shape of the results were
not documented, so they are read in every likely form. A write that cannot be read never looks like an empty one: its
document is given as a file that does not exist, which every guard treats as unknown.

This file is shared: the canonical copy is shared/artifact-tools/artifact_tools.py in mskuibida-ai-tools, copied into each
plugin by scripts/sync-shared.py. Edit it there. Standard library only.
"""

import json
import os
import re
import tempfile

CLOUD = re.compile(r"^mcp__claude-artifacts__([A-Za-z_]+)$")
ADDRESS = re.compile(r"https?://[^\s\"'\\<>()\[\]#`]*/artifacts?/[A-Za-z0-9_-]+")
UNREADABLE = "(this write could not be read)"
ROW = re.compile(r"\b(gates|bundles|plans|maps|forms)/([A-Za-z0-9][A-Za-z0-9._-]*)(?![A-Za-z0-9._/-])")
OPS = {"set": "set", "put": "set", "create": "set", "upsert": "set", "replace": "set", "write": "set", "add": "set", "insert": "set",
       "update": "update", "merge": "update", "patch": "update", "delete": "delete", "remove": "delete",
       "str_replace": "str_replace", "strreplace": "str_replace"}
OP_KEYS = ("op", "type", "action", "kind", "method", "mode")
PATH_KEYS = ("path", "doc_path", "docPath", "ref", "key", "doc", "document_path", "target")
ID_KEYS = ("doc_id", "docId", "id")
DATA_KEYS = ("data", "value", "fields", "content", "document", "doc", "body", "json")
FILE_KEYS = ("file_path", "filePath", "file", "local_path", "localPath", "source", "src", "from")


def data_dir():
    return os.environ.get("AIDLC_ARTIFACTS_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "plugins", "data", "aidlc-artifacts")


HELP = ("(This is a cloud session: `ArtifactData` and `Artifact` are the `mcp__claude-artifacts__` tools here. ArtifactData batch is "
        "`db_write`, or `db_write_files` for entries with a `file_path`; get is `db_get`; update is an update op of `db_write`. A row is "
        "named by its path, `<collection>/<doc_id>`, and the page by its `slug`. Artifact list is `list_artifacts`, publish is "
        "`publish_version`. `<artifact url>` is the page's web address as those two give it, never the slug alone.)")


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


def first(item, keys, kind):
    return next((item[k] for k in keys if isinstance(item.get(k), kind) and item.get(k)), None)


def parsed(value):
    """A value given as JSON text, read; anything else as it is."""
    if isinstance(value, str) and value.lstrip()[:1] in ("{", "["):
        try:
            return json.loads(value)
        except ValueError:
            pass
    return value


def row_of(item):
    """(collection, doc_id) an entry names: by a path, or by collection and id. A path of a page's row wins over any other,
    which may be the file the document is in."""
    paths = [item[k] for k in PATH_KEYS if isinstance(item.get(k), str)]
    for path in sorted(paths, key=lambda p: ROW.match(p.strip("/")) is None):
        if split_path(path)[1] and (ROW.match(path.strip("/")) or not path.startswith(("/", "~", "."))):
            return split_path(path)
    collection, doc_id = item.get("collection"), first(item, ID_KEYS, str)
    if isinstance(collection, str) and collection and doc_id:
        return collection.strip("/"), doc_id
    return "", ""


def write_of(item):
    """One entry of `ops` or `files` as an ArtifactData batch entry, or None when it names no row."""
    item = parsed(item)
    if not isinstance(item, dict):
        return None
    op = next((OPS[str(item[k]).lower()] for k in OP_KEYS if str(item.get(k, "")).lower() in OPS), None)
    if op is None:  # {"set": {"path": ..., "data": ...}}, or {"set": "gates/x", "data": ...}
        named = next((k for k in item if str(k).lower() in OPS and isinstance(item[k], (dict, str))), None)
        if named:
            inner = item[named]
            item = {**{k: v for k, v in item.items() if k != named}, **(inner if isinstance(inner, dict) else {"path": inner})}
            op = OPS[str(named).lower()]
    collection, doc_id = row_of(item)
    if not doc_id:  # an unknown form that still names a page's row: the write is known, its document is not
        named = ROW.search(json.dumps(item))
        return {"op": op or "set", "collection": named.group(1), "doc_id": named.group(2), "file_path": UNREADABLE} if named else None
    out = {"op": op or "set", "collection": collection, "doc_id": doc_id}
    if out["op"] == "delete":
        return out
    if out["op"] == "str_replace":  # one field changes: the guards read it as an update of that field
        out.update(op="update", data={str(item.get("field", "")): item.get("new_str", "")})
        return out
    data = next((d for d in (parsed(item.get(k)) for k in DATA_KEYS) if isinstance(d, dict)), None)
    if data is not None:
        out["data"] = data
    else:
        files = [item[k] for k in FILE_KEYS + ("path",) if isinstance(item.get(k), str) and split_path(item[k]) != (collection, doc_id)]
        out["file_path"] = files[0] if files else UNREADABLE
    return out


def entries_in(value):
    """The entries of `ops` or `files`: a list, a {path: entry} map, or either as JSON text."""
    value = parsed(value)
    if isinstance(value, dict):
        if row_of(value)[1]:
            return [value]
        return [{"path": path, **v} if isinstance(v, dict) and (first(v, FILE_KEYS, str) or any(isinstance(v.get(k), dict) for k in DATA_KEYS))
                else {"path": path, "data": v} if isinstance(v, dict) else {"path": path, "file_path": v} for path, v in value.items()]
    return value if isinstance(value, list) else []


def query_of(ti):
    where = parsed(ti.get("where"))
    clauses = []
    if isinstance(where, dict):
        clauses = [[k, "eq", v] for k, v in where.items()] if not first(where, ("field",), str) else [where]
    elif isinstance(where, list):
        clauses = [where] if len(where) == 3 and isinstance(where[0], str) else where
    out = []
    for c in clauses:
        if isinstance(c, dict) and c.get("field"):
            c = [c["field"], c.get("op") or c.get("operator") or "eq", c.get("value")]
        if isinstance(c, list) and len(c) == 3:
            out.append(["status" if c[0] == "status" else c[0], "eq" if c[1] in ("=", "==", "===", "eq") else c[1], c[2]])
    return {"where": out}


def as_desktop_call(name, tool_input):
    """(tool, tool_input) of a cloud call as the desktop tool would have been called; any other call as it is."""
    tool, ti = cloud_tool(name), tool_input if isinstance(tool_input, dict) else {}
    if tool is None:
        return name, tool_input
    url = address_of(ti.get("slug"))
    if tool in ("db_write", "db_write_files"):
        given = ti.get("ops" if tool == "db_write" else "files")
        writes = [w for w in (write_of(i) for i in entries_in(given)) if w]
        if given and not writes:  # not one entry was understood: every page row it names is an unknown write
            writes = [{"op": "set", "collection": c, "doc_id": d, "file_path": UNREADABLE} for c, d in ROW.findall(json.dumps(given))]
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

def with_ids(value):
    """A result with each row's `id` said where it names the row by its path only."""
    if isinstance(value, dict):
        value = {k: with_ids(v) for k, v in value.items()}
        doc_id = split_path(value.get("path"))[1] if isinstance(value.get("path"), str) else ""
        return {"id": doc_id, **value} if doc_id else value
    return [with_ids(v) for v in value] if isinstance(value, list) else value


def is_blocks(value):
    """Whether a value is a list of MCP content blocks."""
    return isinstance(value, list) and bool(value) and all(isinstance(b, dict) and b.get("type") in ("text", "image", "resource", "resource_link")
                                                          for b in value)


def result_of(response):
    """An MCP result (its content blocks, or their text) as the document it holds: the JSON when it is one, else the text."""
    failed = False
    if isinstance(response, dict) and is_blocks(response.get("content")):
        failed = bool(response.get("isError") or response.get("is_error"))
        response = response.get("structuredContent") or response["content"]
    if is_blocks(response):
        response = "\n".join(str(b.get("text") or "") for b in response)
    value = with_ids(parsed(response))
    if failed:
        return {"is_error": True, "result": value}
    return value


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
    """{slug: address} a result says: an address beside the slug it belongs to; the call's own slug takes the only one left."""
    found, loose = {}, set()

    def walk(item):
        if isinstance(item, dict):
            own = [m.group(0) for v in item.values() if isinstance(v, str) for m in [ADDRESS.search(v)] if m]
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
    for address in loose:  # the address itself often ends with the slug
        found.setdefault(address.rsplit("/", 1)[1], address)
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
        out["tool_response"] = result_of(event["tool_response"])
        slug = str(ti.get("slug") or "")
        remember(addresses_in(out["tool_response"], slug if cloud_tool(event["tool_name"])[:3] != "db_" else ""))
    out["tool_name"], out["tool_input"] = as_desktop_call(event["tool_name"], ti)
    out["cloud_tool"] = event["tool_name"]
    return out
