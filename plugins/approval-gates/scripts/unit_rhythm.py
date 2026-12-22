#!/usr/bin/env python3
"""The Unit a checkout builds and its approval rhythm, wherever the engine keeps them.

    unit_rhythm.py [--project-dir <dir>]     {"unit": "...", "rhythm": "unit-end" | "per-stage", "source": "take" | "claim"},
                                             or {"unit": null, "rhythm": "per-stage", "source": null} with no team Unit here

Two places say it, by how the Unit was started:

  take    (AI-DLC 2.12.0, work teams build) the Unit's build is an intent record of its own; the active record's
          aidlc-state.md says `Unit Build: <unit>`, and its rhythm is the pair Construction Iteration and Construction
          Checkpoints: `unit-major` with `enabled` is unit-end, anything else is per-stage. There is no claim stamp.
  claim   the checkout's stamp: `aidlc/.aidlc-engine/units/claimed.json`, before 2.12.0 `aidlc/.aidlc-unit-scope.json`,
          with `unit` and `gate_rhythm`.

The active record's own Unit wins over a stamp. Standard library only.
"""

import argparse
import json
import os
import re
import sys

STAMPS = (("aidlc", ".aidlc-engine", "units", "claimed.json"), ("aidlc", ".aidlc-unit-scope.json"))


def text_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return ""


def active_record(project):
    """The folder of the active intent's record, or None."""
    space = text_of(os.path.join(project, "aidlc", "active-space")).strip()
    if not space:
        return None
    intents = os.path.join(project, "aidlc", "spaces", space, "intents")
    intent = text_of(os.path.join(intents, "active-intent")).strip()
    return os.path.join(intents, intent) if intent else None


def field(state, name):
    found = re.search(rf"^\s*-\s*\*\*{re.escape(name)}\*\*:[ \t]*(.*?)[ \t]*$", state, re.M)
    return found.group(1) if found else ""


def taken(project):
    """(unit, rhythm) of the taken Unit whose build is the active record, or None."""
    root = active_record(project)
    state = text_of(os.path.join(root, "aidlc-state.md")) if root else ""
    unit = field(state, "Unit Build")
    if not unit:
        return None
    ends = field(state, "Construction Iteration") == "unit-major" and field(state, "Construction Checkpoints") == "enabled"
    return unit, "unit-end" if ends else "per-stage"


def claimed(project):
    """(unit, rhythm) of the checkout's claim stamp, or None."""
    for parts in STAMPS:
        try:
            stamp = json.loads(text_of(os.path.join(project, *parts)))
        except ValueError:
            continue
        unit = stamp.get("unit") if isinstance(stamp, dict) else None
        if isinstance(unit, str) and unit.strip():
            return unit.strip(), "unit-end" if stamp.get("gate_rhythm") == "unit-end" else "per-stage"
    return None


def unit_here(project):
    """(unit, rhythm, source) of the team Unit this checkout builds, or None."""
    for source, read in (("take", taken), ("claim", claimed)):
        found = read(project)
        if found:
            return (*found, source)
    return None


def main(argv=None):
    ap = argparse.ArgumentParser(prog="unit_rhythm.py", description="The Unit a checkout builds and its approval rhythm.")
    ap.add_argument("--project-dir", default=None)
    args = ap.parse_args(argv)
    unit, rhythm, source = unit_here(args.project_dir or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd()) or (None, "per-stage", None)
    print(json.dumps({"unit": unit, "rhythm": rhythm, "source": source}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
