"""For tests: a desktop artifact event given as a Claude cloud session makes it, so the tests written for a computer run on
both. The parameter names are those a cloud session listed. The inside of `ops` and `files`, and the results, are assumed."""

import json
import subprocess
from unittest import mock


def call(name, ti):
    """(tool name, tool input) of an ArtifactData call as the cloud tools take it; any other call as it is."""
    if name != "ArtifactData":
        return name, ti
    slug, action = str(ti.get("url") or "").rstrip("/").rsplit("/", 1)[-1], ti.get("action")
    path = f"{ti.get('collection', '')}/{ti.get('doc_id', '')}"
    if action == "get":
        return "mcp__claude-artifacts__db_get", {"slug": slug, "path": path}
    if action in ("list", "query"):
        return "mcp__claude-artifacts__db_" + action, {"slug": slug, "collection": ti.get("collection", ""),
                                                       **({"where": (ti.get("query") or {}).get("where")} if action == "query" else {})}
    if action == "str_replace":
        return "mcp__claude-artifacts__db_str_replace", {"slug": slug, "path": path, **{k: ti.get(k) for k in ("field", "old_str", "new_str")}}
    entries = []
    for w in ti.get("writes") or [] if action == "batch" else [dict(ti, op=action)]:
        entry = {"op": w.get("op"), "path": w.get("path") or f"{w.get('collection', '')}/{w.get('doc_id', '')}"}
        entry.update({k: w[k] for k in ("data", "file_path") if k in w})
        entries.append(entry)
    files = any("file_path" in e for e in entries)
    return "mcp__claude-artifacts__db_write" + ("_files" if files else ""), {"slug": slug, "files" if files else "ops": entries}


def result(value):
    return [{"type": "text", "text": value if isinstance(value, str) else json.dumps(value)}]


def event(desktop):
    """A hook event in the cloud's form."""
    if desktop.get("tool_name") != "ArtifactData":
        return desktop
    out = dict(desktop)
    out["tool_name"], out["tool_input"] = call("ArtifactData", desktop["tool_input"])
    if "tool_response" in out:
        out["tool_response"] = result(out["tool_response"])
    return out


def listing(url):
    """The PostToolUse event of a `list_artifacts` that shows the page: what gives a slug its web address."""
    return {"hook_event_name": "PostToolUse", "tool_name": "mcp__claude-artifacts__list_artifacts", "tool_input": {"query": "AI-DLC"},
            "tool_response": result({"artifacts": [{"slug": url.rsplit("/", 1)[-1], "title": "AI-DLC", "url": url}]})}


def replay(namespace, module, hook, only=()):
    """Put the test classes of `module` (those named in `only`, else all) into `namespace` once more, with the artifact events its hook gets in the cloud's form.
    Before the first write to a page its address is shown once, as `list_artifacts` does at the start of the flow."""
    real = subprocess.run

    def run(cmd, *args, **kw):
        try:
            desktop = json.loads(kw.get("input") or "") if isinstance(cmd, list) and str(cmd[-1]).endswith(hook) else None
        except ValueError:
            desktop = None
        if isinstance(desktop, dict) and desktop.get("tool_name") == "ArtifactData" and isinstance(desktop.get("tool_input"), dict):
            url = str(desktop["tool_input"].get("url") or "")
            if url:
                real(cmd, *args, **{**kw, "input": json.dumps({**desktop, **listing(url)})})
            kw["input"] = json.dumps(event(desktop))
        return real(cmd, *args, **kw)

    def in_the_cloud(case):
        class Cloud(case):
            def setUp(self):
                patch = mock.patch.object(subprocess, "run", run)
                patch.start()
                self.addCleanup(patch.stop)
                super().setUp()
        Cloud.__name__ = Cloud.__qualname__ = "Cloud" + case.__name__
        Cloud.__module__ = namespace["__name__"]
        return Cloud

    for name, value in list(vars(module).items()):
        if isinstance(value, type) and value.__module__ == module.__name__ and any(n.startswith("test") for n in dir(value)) \
                and (not only or name in only):
            namespace["Cloud" + name] = in_the_cloud(value)
