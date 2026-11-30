#!/usr/bin/env python3
"""The project's stage log, kept small: stage-log.md rotates into stage-log-<k>.md parts.

    stagelog.py PROJECT_DIR rotate [--max-kb N]
    stagelog.py PROJECT_DIR append --stage S [--round R] TEXT
    stagelog.py PROJECT_DIR parts

rotate: when stage-log.md is over N KB (default: settings stageLog.rotateKB, else 40) it becomes the next free
stage-log-<k>.md and a new stage-log.md starts with a title and links to every earlier part. Prints the action, or nothing.
append: rotates first, then adds `- <date> · Stage S · R<R> · TEXT` under `## Stage S` (heading created if missing).
parts: the log files in order, one per line. Settings data dir: --data / $CLAUDE_PLUGIN_DATA (see settings.py).
Exit 0 ok, 2 bad input.
"""
import argparse
import datetime
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import settings  # noqa: E402

LOG = "stage-log.md"
PART = re.compile(r"^stage-log-(\d+)\.md$")


def part_files(d):
    nums = sorted(int(m.group(1)) for f in d.iterdir() if (m := PART.match(f.name)))
    return [d / f"stage-log-{n}.md" for n in nums]


def default_kb(data):
    try:
        return float(settings.get("stageLog.rotateKB", data))
    except (ValueError, settings.Refused):
        return 40.0


def rotate(d, max_kb):
    log = d / LOG
    if not log.exists() or log.stat().st_size <= max_kb * 1024:
        return None
    k = (max(int(PART.match(f.name).group(1)) for f in part_files(d)) + 1) if part_files(d) else 1
    target = d / f"stage-log-{k}.md"
    log.rename(target)
    lines = ["# Stage log", "", "Earlier parts:"]
    lines += [f"- [{f.name}]({f.name})" for f in part_files(d)]
    log.write_text("\n".join(lines) + "\n\n", encoding="utf-8")
    return f"rotated {LOG} -> {target.name}"


def append(d, kb, stage, rnd, text):
    rotate_msg = rotate(d, kb)
    log = d / LOG
    lines = log.read_text(encoding="utf-8").split("\n") if log.exists() else ["# Stage log", ""]
    bits = [datetime.date.today().isoformat(), f"Stage {stage}"] + ([f"R{rnd}"] if rnd else []) + [text.strip()]
    entry = "- " + " · ".join(bits)
    heading = f"## Stage {stage}"
    idx = next((i for i, l in enumerate(lines) if l.strip() == heading), None)
    if idx is None:
        while lines and not lines[-1].strip():
            lines.pop()
        lines += ["", heading, entry, ""]
    else:
        end = next((j for j in range(idx + 1, len(lines)) if lines[j].startswith("## ")), len(lines))
        at = end
        while at > idx + 1 and not lines[at - 1].strip():
            at -= 1
        lines.insert(at, entry)
        if end == len(lines) - 1 or lines[-1].strip():
            lines.append("")
    log.write_text("\n".join(lines), encoding="utf-8")
    return rotate_msg



def main(argv=None):
    p = argparse.ArgumentParser(description="logo-studio stage log")
    p.add_argument("project_dir")
    p.add_argument("--data", default="")
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("rotate"); r.add_argument("--max-kb", type=float)
    a = sub.add_parser("append"); a.add_argument("--stage", required=True); a.add_argument("--round"); a.add_argument("text")
    sub.add_parser("parts")
    try:
        args = p.parse_args(argv)
    except SystemExit as e:
        return 0 if e.code == 0 else 2
    d = Path(args.project_dir)
    if not d.is_dir():
        print(f"stagelog.py: {d} is not a directory", file=sys.stderr)
        return 2
    kb = getattr(args, "max_kb", None) or default_kb(args.data)
    if args.cmd == "rotate":
        msg = rotate(d, kb)
        if msg:
            print(msg)
    elif args.cmd == "append":
        msg = append(d, kb, args.stage, args.round, args.text)
        if msg:
            print(msg)
    else:
        for f in part_files(d) + ([d / LOG] if (d / LOG).exists() else []):
            print(f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
