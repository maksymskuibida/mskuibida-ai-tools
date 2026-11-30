#!/usr/bin/env python3
"""Create a logo project's folder layout. Never overwrites an existing file.

    project.py init DIR --name NAME [--lang LANG]

Creates README.md (working notes, stage table 0-10), brief.md, research.md, stage-log.md and the folders
source/ exports/ boards/ delivery/ assets/screenshots/ tools/. Prints each path it created. Exit 0 ok, 2 bad input.
"""
import argparse
import sys
from pathlib import Path

STAGES = ["Kick-off", "Discovery", "Directions", "Thumbnails", "Concepts", "Shape", "Colour",
          "Real world", "Delivery", "Present", "Retro"]
FOLDERS = ["source", "exports", "boards", "delivery", "assets/screenshots", "tools"]


def readme(name, lang):
    rows = "\n".join(f"| {i} | {s} | todo | |" for i, s in enumerate(STAGES))
    return f"""# {name}

Working notes. Client language: {lang}.

Plan: <link to the published plan page>

## Stages

| # | Stage | Status | Outcome |
|---|-------|--------|---------|
{rows}

## Where things live

- [brief.md](brief.md): the agreed brief
- [research.md](research.md): discovery and competitor findings
- [stage-log.md](stage-log.md): what happened, stage by stage
- source/: working vector files
- exports/: renders and exports
- boards/: presentation and review boards
- delivery/: the final package
- assets/screenshots/: screenshots from the app
- tools/: project scripts
"""


def main(argv=None):
    p = argparse.ArgumentParser(description="logo project scaffold")
    sub = p.add_subparsers(dest="cmd", required=True)
    i = sub.add_parser("init"); i.add_argument("dir"); i.add_argument("--name", required=True); i.add_argument("--lang", default="en")
    try:
        args = p.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    root = Path(args.dir)
    if root.exists() and not root.is_dir():
        print(f"project.py: {root} is a file", file=sys.stderr)
        return 2
    files = {
        "README.md": readme(args.name, args.lang),
        "brief.md": f"# Brief: {args.name}\n\n",
        "research.md": f"# Research: {args.name}\n\n",
        "stage-log.md": "# Stage log\n\n",
    }
    created = []
    root.mkdir(parents=True, exist_ok=True)
    for f in FOLDERS:
        d = root / f
        if not d.exists():
            d.mkdir(parents=True)
            created.append(d)
    for f, text in files.items():
        path = root / f
        if not path.exists():
            path.write_text(text, encoding="utf-8")
            created.append(path)
    for c in created:
        print(c)
    return 0


if __name__ == "__main__":
    sys.exit(main())
