#!/usr/bin/env python3
"""The user's logo-studio settings: one Markdown file, <data>/settings.md, for humans and agents.

    settings.py [--data DIR] init              create with defaults if missing; print its path
    settings.py [--data DIR] path              print the file's path
    settings.py [--data DIR] get FIELD         print the value (default if unset); agents.*.model falls back to agents.model
    settings.py [--data DIR] set FIELD VALUE [--new]   rewrite that one line (--new allows a field not in the fixed list)
    settings.py [--data DIR] fields            every field with its value, one per line
    settings.py [--data DIR] amendments        the Amendments section body, comments removed (nothing if empty)
    settings.py [--data DIR] amend TEXT        append a dated bullet to Amendments
    settings.py [--data DIR] unamend N         remove bullet N (1-based) from Amendments

Data dir: --data, else $CLAUDE_PLUGIN_DATA, else the one existing ~/.claude/plugins/data/logo-studio-* dir
(several: the most recently modified), else ~/.claude/plugins/data/logo-studio (empty counts as unset).
Every command works when the file is missing (defaults); set/amend create it. Exit 0 ok, 2 bad input.
"""
import argparse
import datetime
import os
import re
import sys
from pathlib import Path

DEFAULTS = [
    ("vectorAppConnector", "none"),
    ("vectorcraft.port", "7979"),
    ("options.directions", "8"),
    ("options.thumbnails", "24"),
    ("options.concepts", "3"),
    ("options.liveRound", "6-12"),
    ("options.variantGrid", "3-6"),
    ("agents.model", "sonnet"),
    ("agents.researcher.model", ""),
    ("agents.renderer.model", ""),
    ("agents.freshEyes.model", ""),
    ("agents.wording.model", ""),
    ("freshEyes", "ask"),
    ("languages.default", "en"),
    ("stageLog.rotateKB", "40"),
    ("delivery.default", ""),
]
DEFAULT_MAP = dict(DEFAULTS)
DATA_NAME = "logo-studio"
HEADER = "# Logo studio settings\n<!-- fixed fields: read with settings.py get <field>; change with settings.py set -->\n"
AMEND_HEAD = "## Amendments"
AMEND_NOTE = "<!-- free-form standing instructions; every skill reads this section in full at start -->"
FIELD_RE = re.compile(r"^([A-Za-z][\w.]*):[ \t]*(.*?)\s*$")
COMMENT_RE = re.compile(r"<!--.*?-->", re.S)


class Refused(Exception):
    pass


def data_dir(arg=None):
    for value in (arg, os.environ.get("CLAUDE_PLUGIN_DATA")):
        if value and "${" not in value:
            return Path(value).expanduser()
    base = Path.home() / ".claude" / "plugins" / "data"
    try:
        found = [p for p in base.glob(DATA_NAME + "-*") if p.is_dir()]
    except OSError:
        found = []
    if found:
        return max(found, key=lambda p: p.stat().st_mtime)
    return base / DATA_NAME


def settings_path(arg=None):
    return data_dir(arg) / "settings.md"


def default_text():
    lines = [HEADER.rstrip("\n")]
    lines += [f"{k}: {v}".rstrip() if v == "" else f"{k}: {v}" for k, v in DEFAULTS]
    lines += ["", AMEND_HEAD, AMEND_NOTE, ""]
    return "\n".join(lines)


def read_text(path):
    try:
        return path.read_text(encoding="utf-8") if path.exists() else default_text()
    except OSError as e:
        raise Refused(f"cannot read {path}: {e}")


def write_text(path, text):
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    except OSError as e:
        raise Refused(f"cannot write {path}: {e}")


def split(text):
    """(field lines, amendment lines) - amendment lines exclude the heading; None if no heading."""
    lines = text.split("\n")
    for i, line in enumerate(lines):
        if line.strip().lower() == AMEND_HEAD.lower():
            end = len(lines)
            for j in range(i + 1, len(lines)):
                if lines[j].startswith("## "):
                    end = j
                    break
            return lines, i, end
    return lines, None, None


def parse_fields(text):
    lines, start, _ = split(text)
    body = lines if start is None else lines[:start]
    values = {}
    in_comment = False
    for line in body:
        if in_comment:
            in_comment = "-->" not in line
            continue
        if line.lstrip().startswith("<!--"):
            in_comment = "-->" not in line
            continue
        m = FIELD_RE.match(line)
        if m:
            values[m.group(1)] = m.group(2)
    return values


def effective(values, field):
    if field not in values and field not in DEFAULT_MAP:
        raise Refused(f"unknown field {field!r} (known: {', '.join(DEFAULT_MAP)})")
    value = values.get(field, DEFAULT_MAP.get(field, ""))
    if value == "" and re.fullmatch(r"agents\.\w+\.model", field):
        value = values.get("agents.model", DEFAULT_MAP["agents.model"])
    return value


def get(field, data=None):
    return effective(parse_fields(read_text(settings_path(data))), field)


def set_field(field, value, data=None, new=False):
    if field not in DEFAULT_MAP and not new:
        raise Refused(f"unknown field {field!r}; pass --new to add it")
    if not re.fullmatch(r"[A-Za-z][\w.]*", field):
        raise Refused(f"bad field name {field!r}")
    path = settings_path(data)
    lines, start, _ = split(read_text(path))
    limit = len(lines) if start is None else start
    new_line = f"{field}: {value}" if value != "" else f"{field}:"
    for i in range(limit):
        m = FIELD_RE.match(lines[i])
        if m and m.group(1) == field and not lines[i].lstrip().startswith("<"):
            lines[i] = new_line
            break
    else:
        at = limit
        while at > 0 and not lines[at - 1].strip():
            at -= 1
        lines.insert(at, new_line)
        if start is None:
            lines += ["", AMEND_HEAD, AMEND_NOTE, ""]
    write_text(path, "\n".join(lines))


def amendments_body(text):
    lines, start, end = split(text)
    if start is None:
        return ""
    return COMMENT_RE.sub("", "\n".join(lines[start + 1:end])).strip("\n").strip()


def bullets(lines, start, end):
    """Index ranges (a, b) of each bullet incl. indented continuation lines."""
    out = []
    i = start + 1
    while i < end:
        if lines[i].startswith("- "):
            j = i + 1
            while j < end and lines[j].startswith((" ", "\t")) and lines[j].strip():
                j += 1
            out.append((i, j))
            i = j
        else:
            i += 1
    return out


def amend(text_in, data=None):
    path = settings_path(data)
    lines, start, end = split(read_text(path))
    entry = f"- {datetime.date.today().isoformat()}: {text_in.strip()}"
    if start is None:
        lines += ["", AMEND_HEAD, AMEND_NOTE, entry, ""]
    else:
        at = end
        while at > start + 1 and not lines[at - 1].strip():
            at -= 1
        lines.insert(at, entry)
        if at == len(lines) - 1:
            lines.append("")
    write_text(path, "\n".join(lines))


def unamend(n, data=None):
    path = settings_path(data)
    lines, start, end = split(read_text(path))
    spans = bullets(lines, start, end) if start is not None else []
    if n < 1 or n > len(spans):
        raise Refused(f"no bullet {n} (there are {len(spans)})")
    a, b = spans[n - 1]
    removed = lines[a]
    del lines[a:b]
    write_text(path, "\n".join(lines))
    return removed


def main(argv=None):
    p = argparse.ArgumentParser(description="logo-studio settings")
    p.add_argument("--data", default="")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("init")
    sub.add_parser("path")
    g = sub.add_parser("get"); g.add_argument("field")
    s = sub.add_parser("set"); s.add_argument("field"); s.add_argument("value"); s.add_argument("--new", action="store_true")
    sub.add_parser("fields")
    sub.add_parser("amendments")
    a = sub.add_parser("amend"); a.add_argument("text")
    u = sub.add_parser("unamend"); u.add_argument("n", type=int)
    try:
        args = p.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    path = settings_path(args.data)
    try:
        if args.cmd == "init":
            if not path.exists():
                write_text(path, default_text())
            print(path)
        elif args.cmd == "path":
            print(path)
        elif args.cmd == "get":
            print(get(args.field, args.data))
        elif args.cmd == "set":
            set_field(args.field, args.value, args.data, args.new)
        elif args.cmd == "fields":
            values = parse_fields(read_text(path))
            for k in list(DEFAULT_MAP) + [k for k in values if k not in DEFAULT_MAP]:
                print(f"{k}: {values.get(k, DEFAULT_MAP.get(k, ''))}".rstrip())
        elif args.cmd == "amendments":
            body = amendments_body(read_text(path))
            if body:
                print(body)
        elif args.cmd == "amend":
            if not args.text.strip():
                raise Refused("empty amendment")
            amend(args.text, args.data)
        elif args.cmd == "unamend":
            print("removed:", unamend(args.n, args.data))
    except Refused as e:
        print(f"settings.py: {e}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
