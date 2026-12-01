#!/usr/bin/env python3
"""Keeps an AI-DLC session's title in step with the work it is on.

The title, separated by an em dash:

  - in a Unit's checkout, on a per-Unit stage:  `<unit> — <stage>`    e.g. `u4-day-navigation — Functional Design`
  - Build and Test, CI Pipeline, other phases:  `<phase> — <stage>`   e.g. `Construction — Build and Test`
  - a Construction stage outside a Unit's checkout (e.g. Functional Design): just `Construction`

What the session is on is read from the project, never from the assistant: the intent this session is bound to
(aidlc/.aidlc-sessions/<session>.binding.json), else the space's active-intent cursor, else its one live intent; the
stage from the state file's `Unit Stage`, else the engine's active directive when it is newer than the state file,
else `Current Stage`; the Unit from this checkout's claim (aidlc/.aidlc-unit-scope.json), else the directive's unit,
else `Active Unit`, and only on a per-Unit stage. Stage and phase names come from the project's stage graph
(.claude/tools/data/stage-graph.json), else the slug title-cased.

Every title carries a short handle of its intent, `<handle>: <title>` (e.g. `rvdesk: u19-pr-actions — Code Generation`),
so sessions of different intents can be told apart. The handle (at most 15 characters of a-z, 0-9 and `-`) is made once
per intent by a Haiku agent from the intent's name and description and kept in <state folder>/intent-handles.json, so
every session of the intent shares it; edit a value there to change a handle. A session renamed so that its title starts
with a different valid `<handle>: ` (by the person, or by the assistant at their request) changes the intent's handle the
same way: the new one is stored as final and every title of every session of the intent keeps it.

The handle names the work, in this order: the intent's Jira ticket key (`RAIL-4389`: found in the project description,
the state file's Project line, the folder name or the checkout's branch, in any spelling, always written in Jira format,
and allowed to be longer than 15 characters), else the feature's short name from the Haiku agent, else a compact form of
the whole folder name.

A session counts as an AI-DLC session once it shows it runs the workflow: an `aidlc` engine, unit or claim command
in Bash, an `aidlc*` skill, a prompt starting with `/aidlc`, or a binding file of its own. Other sessions in the
same repository are left alone.

How the title is set:

  1. UserPromptSubmit and SessionStart return it as `hookSpecificOutput.sessionTitle`, which the harness applies.
  2. In the desktop app the title can also change mid-turn, when a stage or a Unit claim moves on: PostToolUse
     tells the assistant, once per new title, to call `mcp__ccd_session_mgmt__set_session_title` with
     `session_id: "self"`. The call is recorded when it succeeds; a declined call is not asked for again.
  3. Stop refuses the end of the turn once per title while the desktop title is still behind.

The state lives in ~/.claude/aidlc-session-titles/<session>.json (AIDLC_SESSION_TITLES_DIR overrides the folder).
The hook does nothing outside an AI-DLC project, in a subagent, or on stdin it cannot read, and never fails the
call it sits beside. Standard library only.
"""

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time

try:
    import fcntl
except ImportError:  # no advisory locks on this platform: the unique temp file below still keeps writes whole
    fcntl = None

STALE_DAYS = 14  # another session's state file untouched for this long is removed when a state is saved
JUDGE_RETRY_SECONDS = 600  # after a judge that could not answer, wait this long before asking again
JUDGE_TIMEOUT_SECONDS = 60
JUDGING_ENV = "AIDLC_SESSION_TITLES_JUDGING"  # set in the judge's own process so its hooks do nothing
JUDGE_CMD_ENV = "AIDLC_SESSION_TITLES_JUDGE_CMD"  # replaces `claude -p --model haiku …`; reads the prompt on stdin
HANDLE_CMD_ENV = "AIDLC_SESSION_TITLES_HANDLE_CMD"  # replaces the handle agent's command; reads the prompt on stdin
HANDLES_FILE = "intent-handles.json"  # in the state folder: {intent uuid or folder name: handle | {"handle", "fallback", "at"}}
HANDLE = re.compile(r"^[a-z0-9][a-z0-9-]{0,14}$")
HANDLE_RULES = 2  # a fallback written by older rules (no `rules` mark, or a lower one) is made again at the next run
# A Jira key in any spelling: `RAIL-4389`, `rail_4389`, `Rail 4389`, `rail4389`. 2-10 letters, 1-6 digits, not part of a
# longer word or number. The loose spellings (no hyphen or underscore) need 2+ digits.
TICKET = re.compile(r"(?<![A-Za-z0-9])([A-Za-z]{2,10})([-_ ]?)(\d{1,6})(?![A-Za-z0-9])")
# Words that are followed by a number without being a Jira project: encodings, standards, versions, ordinals.
NOT_A_PROJECT = frozenset("""utf iso sha md rfc http https aes rsa ipv tcp udp ssl tls css html es ecma python node java
    php ruby go py js ts vue ng ios mac win linux android pdf png jpg jpeg gif svg mp wcag api sdk pr mr id no nr v ver
    version phase step stage unit units week day days month year page section item items task story points point level
    tier mvp sprint release rev build test top option chapter part wave bolt epic sec min max""".split())
HANDLE_SEPARATOR = ": "
SEPARATOR = " — "
RENAME_TOOL = "mcp__ccd_session_mgmt__set_session_title"
# The stages that run once per Unit; on any other the title names the phase. These are the fallback for a project
# whose stage graph is missing, unreadable or declares no `for_each`; otherwise `stage_sets` reads them from the graph.
PER_UNIT_STAGES = ("functional-design", "nfr-requirements", "nfr-design", "infrastructure-design", "code-generation")
# Construction stages that keep their name in the title outside a Unit's checkout; every other Construction stage is
# titled just `Construction` there. Also a fallback: with a usable graph it is every Construction stage that is not
# per-Unit, custom stages included.
NAMED_CONSTRUCTION_STAGES = ("build-and-test", "ci-pipeline")
# The plugin was renamed from aidlc-session-titles to session-titles, but the next two names stay as they were: the
# state folder holds live per-session files, and the source value is matched against questions already asked.
# Only plugin names matter to the AI-DLC engine, so there is nothing to gain from moving them. No other plugin or hook
# in this repo matches the source string.
CHECKOUT_SOURCE = "aidlc-session-titles:checkout"  # metadata.source of the question asked about a checkout
CHECKOUT_UNIT, CHECKOUT_OTHER = "AI-DLC intent", "Something else"  # its two option labels
CHECKOUT_UNIT_OLD = "Unit checkout"  # the first option's label before 0.7.0; a pending old question still resolves
SLUG = re.compile(r"^[a-z0-9][a-z0-9-]*$")
UNIT_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
SPACE_NAME = re.compile(r"^[a-z][a-z0-9-]*$")
PHASE_HEADING = re.compile(r"^#{2,4}\s+([A-Z][A-Z ]*?)\s+PHASE\s*$")
STAGE_ROW = re.compile(r"^- \[[^\n]\]\s+([a-z0-9][a-z0-9-]*)\s+(?:—|–|--|-)\s+(?:EXECUTE|SKIP)\b")
# `aidlc engine …`, `aidlc unit …`, `aidlc --claim …`, also through a path or wrapper (`./aidlc`, `aidlc.js`).
ENGINE_CALL = re.compile(r"(?:^|[\s;&|(/])aidlc[\w.-]*\s+(?:engine|unit|--claim)\b")
AIDLC_PROMPT = re.compile(r"^\s*/aidlc[\w:-]*\b")


# ---------------------------------------------------------------- state

def state_dir():
    return os.environ.get("AIDLC_SESSION_TITLES_DIR") or os.path.join(
        os.path.expanduser("~"), ".claude", "aidlc-session-titles")


def state_path(event):
    sid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(event.get("session_id") or "default"))
    return os.path.join(state_dir(), sid + ".json")


def blank():
    """`aidlc`: the session runs the workflow. `emitted`: the title last handed to the harness. `applied`: the title
    the desktop app last confirmed. `asked`, `declined`, `blocked`: the title the assistant was last told to set,
    refused, or was stopped for; all three are forgotten when the stage's title changes (`seen`: the title the project
    last asked for), so a title the session comes back to is asked for again. `judged`: the Haiku verdict on whether the session is a Unit session,
    {"unit", "verdict" (true, false, or null when the judge could not answer), "at"}. `checkouts`: per project folder,
    "asked" once the developer was asked whether the session works on the AI-DLC intent, then their answer: "unit"
    (the intent's checkout; the stored value predates the new wording) or "other"."""
    return {"aidlc": False, "emitted": None, "applied": None, "asked": None, "declined": None, "blocked": None,
            "seen": None, "judged": None, "checkouts": {}, "updated": time.time()}


def load(event):
    state = blank()
    try:
        with open(state_path(event), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return state
    if isinstance(data, dict):
        state["aidlc"] = data.get("aidlc") is True
        for key in ("emitted", "applied", "asked", "declined", "blocked", "seen"):
            if isinstance(data.get(key), str):
                state[key] = data[key]
        judged = data.get("judged")
        if isinstance(judged, dict) and isinstance(judged.get("unit"), str) and isinstance(judged.get("at"), (int, float)):
            state["judged"] = {"unit": judged["unit"], "verdict": judged.get("verdict") if isinstance(
                judged.get("verdict"), bool) else None, "at": judged["at"]}
        checkouts = data.get("checkouts")
        if isinstance(checkouts, dict):
            state["checkouts"] = {k: v for k, v in checkouts.items() if v in ("asked", "unit", "other")}
    return state


def save(event, state):
    """Write the state whole: a temp file of its own (parallel tool calls run parallel hooks), then an atomic replace."""
    folder = state_dir()
    os.makedirs(folder, exist_ok=True)
    path = state_path(event)
    state["updated"] = time.time()
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise
    sweep(folder, path)


def sweep(folder, keep):
    """Remove the state files of other sessions that nobody touched for STALE_DAYS."""
    limit = time.time() - STALE_DAYS * 86400
    with contextlib.suppress(OSError):
        for name in os.listdir(folder):
            full = os.path.join(folder, name)
            if full != keep and name.endswith((".json", ".lock")) and os.path.getmtime(full) < limit:
                os.remove(full)


@contextlib.contextmanager
def state_lock(event):
    """One hook at a time reads, changes and writes a session's state. Best effort: without the lock the call goes on."""
    handle = None
    if fcntl is not None:
        try:
            os.makedirs(state_dir(), exist_ok=True)
            handle = open(state_path(event) + ".lock", "w", encoding="utf-8")  # noqa: SIM115
            fcntl.flock(handle, fcntl.LOCK_EX)
        except OSError:
            handle = None
    try:
        yield
    finally:
        if handle is not None:
            handle.close()


# ---------------------------------------------------------------- the project

def has_project(folder):
    return bool(folder) and os.path.isdir(os.path.join(folder, "aidlc", "spaces"))


def up_to_project(folder):
    """The folder, or the nearest parent, that holds aidlc/spaces; None when none does."""
    folder = os.path.abspath(folder) if folder else ""
    while folder:
        if has_project(folder):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    return None


def projects(event):
    """The AI-DLC projects the session may work in, the working directory first: in a git worktree
    CLAUDE_PROJECT_DIR is the main checkout, whose per-clone pointers are not the worktree's."""
    found = []
    for folder in (event.get("cwd"), os.environ.get("CLAUDE_PROJECT_DIR"), os.getcwd()):
        project = up_to_project(folder)
        if project and project not in found:
            found.append(project)
    return found


def read_text(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except (OSError, UnicodeDecodeError):
        return None


def read_json(path):
    text = read_text(path)
    if text is None:
        return None
    try:
        return json.loads(text)
    except ValueError:
        return None


def first_line(path):
    for line in (read_text(path) or "").splitlines():
        if line.strip():
            return line.strip()
    return ""


def mtime(path):
    try:
        return os.path.getmtime(path)
    except OSError:
        return None


def safe_session_id(raw):
    return bool(raw) and re.fullmatch(r"[A-Za-z0-9._-]{1,180}", raw) is not None and raw not in (".", "..")


def binding(project, session_id):
    """(space, intent) this session is bound to, else None."""
    if not safe_session_id(session_id):
        return None
    record = read_json(os.path.join(project, "aidlc", ".aidlc-sessions", session_id + ".binding.json"))
    if not isinstance(record, dict):
        return None
    space, intent = record.get("space"), record.get("intent")
    if not isinstance(space, str) or not SPACE_NAME.match(space) or not isinstance(intent, str) or "/" in intent:
        return None
    return space, intent


def state_file(project, space, intent):
    return os.path.join(project, "aidlc", "spaces", space, "intents", intent, "aidlc-state.md")


def is_archived(text):
    return re.search(r"^- \*\*Status\*\*:\s*Archived\s*$", text, re.M) is not None


def live_intent(project, space, intent):
    text = read_text(state_file(project, space, intent)) if intent and "/" not in intent else None
    return text is not None and not is_archived(text)


def selected_intent(project, session_id):
    """(space, intent) the session is on: its binding, else the active space's cursor, else its one live intent."""
    bound = binding(project, session_id)
    if bound and live_intent(project, *bound):
        return bound
    space = first_line(os.path.join(project, "aidlc", "active-space"))
    if not SPACE_NAME.match(space or "") or not os.path.isdir(os.path.join(project, "aidlc", "spaces", space)):
        space = "default"
    intents = os.path.join(project, "aidlc", "spaces", space, "intents")
    cursor = first_line(os.path.join(intents, "active-intent"))
    if live_intent(project, space, cursor):
        return space, cursor
    try:
        names = sorted(os.listdir(intents))
    except OSError:
        return None
    live = [name for name in names if live_intent(project, space, name)]
    return (space, live[0]) if len(live) == 1 else None


def field(text, name):
    found = re.search(r"^\s*-\s*\*\*" + re.escape(name) + r"\*\*:[ \t]*(\S[^\n]*?)?\s*$", text, re.M)
    return (found.group(1) or "").strip() if found else ""


def step(intent_dir, text):
    """(stage, unit or '') the session is shown at: `Unit Stage`, else the active directive when nothing has written
    the state since it was issued, else `Current Stage`."""
    unit_stage = field(text, "Unit Stage").split(" ")[0]
    if SLUG.match(unit_stage):
        return unit_stage, ""
    current = (field(text, "Current Stage").split(" ") or [""])[0]
    current = current if SLUG.match(current) else ""
    directive_path = os.path.join(intent_dir, ".aidlc-engine", "active-directive.json")
    directive_at, state_at = mtime(directive_path), mtime(os.path.join(intent_dir, "aidlc-state.md"))
    if directive_at is None or state_at is None or directive_at < state_at:
        return current, ""
    directive = read_json(directive_path)
    if not isinstance(directive, dict) or directive.get("delivery") == "superseded":
        return current, ""
    stage = directive.get("stage")
    if not isinstance(stage, str) or not SLUG.match(stage):
        return current, ""
    unit = directive.get("unit")
    return stage, (unit if isinstance(unit, str) and UNIT_NAME.match(unit) else "")


def claimed_unit(project, space, intent_uuid):
    """The Unit this checkout has claimed for the intent (the engine's scope file), '' when none."""
    scope = read_json(os.path.join(project, "aidlc", ".aidlc-unit-scope.json"))
    if not isinstance(scope, dict):
        return ""
    unit = scope.get("unit")
    if not isinstance(unit, str) or not UNIT_NAME.match(unit):
        return ""
    if isinstance(scope.get("space"), str) and scope["space"] != space:
        return ""
    if intent_uuid and isinstance(scope.get("intent_uuid"), str) and scope["intent_uuid"] != intent_uuid:
        return ""
    return unit


def intent_uuid(project, space, intent):
    rows = read_json(os.path.join(project, "aidlc", "spaces", space, "intents", "intents.json"))
    for row in rows if isinstance(rows, list) else []:
        if not isinstance(row, dict) or not isinstance(row.get("uuid"), str):
            continue
        if row.get("dirName") == intent:
            return row["uuid"]
        if isinstance(row.get("slug"), str) and intent == row["slug"] + "-" + row["uuid"].replace("-", "")[-16:]:
            return row["uuid"]
    return ""


def stage_graph(project):
    """{slug: (name, phase)} from the project's stage graph; empty when there is none."""
    graph = read_json(os.path.join(project, ".claude", "tools", "data", "stage-graph.json"))
    out = {}
    for row in graph if isinstance(graph, list) else []:
        if isinstance(row, dict) and isinstance(row.get("slug"), str):
            name = row.get("name") if isinstance(row.get("name"), str) and row["name"].strip() else ""
            phase = row.get("phase") if isinstance(row.get("phase"), str) else ""
            out[row["slug"]] = (name.strip(), phase.strip())
    return out


def stage_sets(project):
    """(per_unit, named): the stages that run once per Unit, and the Construction stages that keep their name in the
    title outside a Unit's checkout, both in the graph's order. Read from the stage graph (`for_each` ==
    "unit-of-work" is per-Unit; every other Construction stage is named); the constants when the graph is missing,
    unreadable or declares no `for_each` at all."""
    graph = read_json(os.path.join(project, ".claude", "tools", "data", "stage-graph.json"))
    rows = [r for r in graph if isinstance(r, dict) and isinstance(r.get("slug"), str)] if isinstance(graph, list) else []
    if not any("for_each" in r for r in rows):
        return PER_UNIT_STAGES, NAMED_CONSTRUCTION_STAGES
    per_unit = tuple(r["slug"] for r in rows if r.get("for_each") == "unit-of-work")
    named = tuple(r["slug"] for r in rows if r["slug"] not in per_unit
                  and isinstance(r.get("phase"), str) and r["phase"].strip().lower() == "construction")
    return per_unit, named


def phase_in_state(text, stage):
    """The phase whose `### <NAME> PHASE` heading the stage's row sits under, '' when it is not listed."""
    phase = ""
    for line in text.splitlines():
        heading = PHASE_HEADING.match(line.strip())
        if heading:
            phase = heading.group(1)
            continue
        row = STAGE_ROW.match(line.strip())
        if row and row.group(1) == stage:
            return phase
    return ""


def has_no_units(project, intent_dir, text):
    """Whether the intent has no Units at all (express or bugfix scope, units-generation skipped): its Construction runs
    once for the whole intent, so no checkout is ever a Unit's. True when the state marks units-generation SKIP or lists
    it under "Stages to Skip", or the stage graph has no such stage, or there is neither a `unit-of-work.md` nor a Unit
    Progress table and units-generation is not recorded as done."""
    done = False
    for line in text.splitlines():
        row = STAGE_ROW.match(line.strip())
        if row and row.group(1) == "units-generation":
            if re.search(r"\bSKIP\b", line):
                return True
            done = line.strip().startswith("- [x]")
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if re.match(r"^\s*(?:#{1,6}\s+|[-*]\s+)?\**Stages to Skip", line, re.I):
            if any("units-generation" in l for l in _skip_block(lines, index)):
                return True
    graph = stage_graph(project)
    if graph and "units-generation" not in graph:
        return True
    if done or re.search(r"Unit Progress", text):
        return False
    for _root, _dirs, files in os.walk(intent_dir):
        if "unit-of-work.md" in files:
            return False
    return True


def _skip_block(lines, index):
    """The "Stages to Skip" heading line and the list lines that follow it."""
    block = [lines[index]]
    for line in lines[index + 1:]:
        if line.strip() == "" and len(block) > 1:
            break
        if re.match(r"^\s*#{1,6}\s", line):
            break
        block.append(line)
    return block


def titled(slug):
    return " ".join(word.capitalize() for word in re.split(r"[-_\s]+", slug) if word)


def user_prompts(event, limit=4, width=600):
    """The session's first user prompts (from its transcript) and the one being submitted, each cut to `width`."""
    prompts = []
    for line in (read_text(str(event.get("transcript_path") or "")) or "").splitlines():
        try:
            row = json.loads(line)
        except ValueError:
            continue
        message = row.get("message") if isinstance(row, dict) and row.get("type") == "user" else None
        content = message.get("content") if isinstance(message, dict) else None
        if isinstance(content, list):
            content = " ".join(str(b.get("text") or "") for b in content if isinstance(b, dict) and b.get("type") == "text")
        if isinstance(content, str) and content.strip() and not content.lstrip().startswith("<"):
            prompts.append(content.strip()[:width])
        if len(prompts) >= limit:
            break
    current = str(event.get("prompt") or "").strip()
    if current and current[:width] not in prompts:
        prompts.append(current[:width])
    return prompts


def judge_prompt(project, unit, stage, prompts):
    shown = "\n".join(f"{n}. {text}" for n, text in enumerate(prompts, 1))
    return (
        "You classify one Claude Code session that runs inside an AI-DLC Unit's checkout (a git worktree claimed for "
        f"the Unit `{unit}`).\n\n"
        "A UNIT SESSION works on that Unit itself: its stages (functional design, NFR requirements/design, "
        "infrastructure design, code generation), its code, its plan, its approval gates, or runs `aidlc` engine/unit "
        "commands for it.\n"
        "NOT A UNIT SESSION: a session that was merely started from the Unit's branch or checkout to change something "
        "else - the workspace, tooling, plugins, config, CI, docs or another project - and does not advance the Unit.\n\n"
        f"Checkout: {project}\nBranch: {git_out(project, 'rev-parse', '--abbrev-ref', 'HEAD') or 'unknown'}\nClaimed Unit: {unit}\nWorkflow stage: {stage}\n"
        f"The session's first prompts:\n{shown}\n\n"
        "If the prompts are only a bare /aidlc command or say nothing against the Unit, it is a Unit session.\n"
        'Reply with one line of JSON and nothing else: {"unit_session": true|false, "reason": "<short>"}')


def ask_judge(prompt):
    """True/False from the judge, None when it cannot answer."""
    if os.environ.get(JUDGING_ENV):
        return None
    command = os.environ.get(JUDGE_CMD_ENV)
    command = [command] if command else ([shutil.which("claude"), "-p", "--model", "haiku", "--no-session-persistence",
                                          "--disable-slash-commands", "--tools", ""] if shutil.which("claude") else None)
    if not command:
        return None
    try:
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=JUDGE_TIMEOUT_SECONDS,
                              env={**os.environ, JUDGING_ENV: "1"}, cwd=tempfile.gettempdir())
    except (OSError, subprocess.SubprocessError):
        return None
    found = re.search(r"\{[^{}]*\"unit_session\"[^{}]*\}", done.stdout or "")
    try:
        verdict = json.loads(found.group(0)).get("unit_session") if found else None
    except ValueError:
        return None
    return verdict if isinstance(verdict, bool) else None


def is_unit_session(event, state, project, unit, stage):
    """Whether the session in a claimed Unit's checkout works on the Unit: True, False, or None while it has no prompt
    to be judged by. The verdict is kept in the state per Unit; one the judge could not give is retried later."""
    judged = state["judged"]
    if judged and judged["unit"] == unit and (judged["verdict"] is not None
                                              or time.time() - judged["at"] < JUDGE_RETRY_SECONDS):
        return judged["verdict"] is not False
    prompts = user_prompts(event)
    if not prompts:
        return None
    verdict = ask_judge(judge_prompt(project, unit, stage, prompts))
    state["judged"] = {"unit": unit, "verdict": verdict, "at": time.time()}
    return verdict is not False


def git_out(project, *args):
    try:
        done = subprocess.run(["git", "-C", project, *args], capture_output=True, text=True, timeout=5)
        return done.stdout.strip() if done.returncode == 0 else ""
    except (OSError, subprocess.SubprocessError):
        return ""


def main_checkout_on_main(project):
    """The main checkout of a repository on its main branch, or a folder that is not a git checkout at all."""
    git_dir, common_dir = git_out(project, "rev-parse", "--git-dir"), git_out(project, "rev-parse", "--git-common-dir")
    if not git_dir:
        return True
    if os.path.realpath(os.path.join(project, git_dir)) != os.path.realpath(os.path.join(project, common_dir)):
        return False  # a linked worktree
    default = git_out(project, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").split("/", 1)[-1]
    return git_out(project, "rev-parse", "--abbrev-ref", "HEAD") in {"main", "master", default}


def answered(response):
    """Which option the developer picked in the checkout question: CHECKOUT_UNIT, CHECKOUT_OTHER, or None."""
    answers = response.get("answers") if isinstance(response, dict) else None
    text = " ".join(str(v) for v in answers.values()) if isinstance(answers, dict) else (
        response if isinstance(response, str) else json.dumps(response, ensure_ascii=False))
    if CHECKOUT_UNIT in text or CHECKOUT_UNIT_OLD in text:
        return CHECKOUT_UNIT
    if CHECKOUT_OTHER in text:
        return CHECKOUT_OTHER
    return None


# ---------------------------------------------------------------- the intent handle

def jira_key(match):
    """`RAIL-4389` for a TICKET match that is one, else None: a project word that is not a known non-project, a year
    is not a number, and a spelling without a hyphen or underscore needs 2+ digits."""
    word, separator, number = match.group(1), match.group(2).strip(), match.group(3)
    if word.lower() in NOT_A_PROJECT or (not separator and len(number) < 2):
        return None
    if len(number) == 4 and 1990 <= int(number) <= 2100 and word != word.upper():
        return None
    return word.upper() + "-" + number


def find_ticket(*sources):
    """The first Jira key, in Jira format, in the first of the sources that has one."""
    for source in sources:
        for match in TICKET.finditer(str(source or "")):
            key = jira_key(match)
            if key:
                return key
    return None


def clean_handle(raw):
    """The handle in the agent's reply (first line, trimmed, quotes and backticks off): a Jira key in Jira format, else
    the lower-cased short word; None when it is neither."""
    lines = str(raw or "").strip().splitlines()
    word = lines[0].strip().strip("`'\"* ") if lines else ""
    found = TICKET.fullmatch(word)
    key = jira_key(found) if found else None
    if key:
        return key
    word = word.lower()
    return word if HANDLE.match(word) else None


def fallback_handle(intent):
    """A compact form of the whole folder name, the date prefix and the uuid tail dropped: the words joined
    when that is 15 characters or less, else two words 7 + 8, more the initials."""
    slug = re.sub(r"^\d{6,8}-", "", intent)
    slug = re.sub(r"-[0-9a-f]{16}$", "", slug)
    words = [w for w in re.split(r"[^a-z0-9]+", slug.lower()) if w]
    if not words:
        compact = ""
    elif len("".join(words)) <= 15:
        compact = "".join(words)
    elif len(words) == 1:
        compact = words[0][:15]
    elif len(words) == 2:
        compact = words[0][:7] + words[1][:8]
    else:
        compact = "".join(w[0] for w in words)[:15]
    return compact if HANDLE.match(compact) else "intent"


def intent_description(intent_dir, text):
    """What the intent is about, for the handle agent: project-description.json, else the state file's Project line."""
    about = read_json(os.path.join(intent_dir, "project-description.json"))
    if isinstance(about, dict):
        for key in ("description", "summary", "name", "title"):
            if isinstance(about.get(key), str) and about[key].strip():
                return about[key].strip()[:300]
    return field(text, "Project")[:300]


def description_strings(intent_dir):
    """Every text value in project-description.json, to look for a ticket key in."""
    found = []

    def walk(value):
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, dict):
            for item in value.values():
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    walk(read_json(os.path.join(intent_dir, "project-description.json")))
    return " \n".join(found)


def handle_prompt(intent, description):
    return (
        "Make a short handle for a software intent, so a developer can tell sessions of different intents apart at a "
        "glance in a list of session titles.\n\n"
        f"Intent folder: {intent}\nDescription: {description or 'none'}\n\n"
        "The handle must name the feature or the work itself, NOT a team, organisation, product or project-wide name "
        "that many intents share (a folder like `261117-uniform-persistent-id` is the work `persistent-id` of the team "
        "`uniform`). If the text names a Jira ticket, reply with the ticket key in Jira format, e.g. ABC-123. "
        "Otherwise: at most 15 characters, only lowercase letters, digits and hyphen, a logical short name for the "
        "work (drop the date and filler words; abbreviate if it is longer, e.g. reviewdesk -> rvdesk). "
        "Reply with the handle only: no quotes, no explanation.")


def ask_handle(prompt):
    """A valid handle from the agent, None when it cannot answer or answers with something else."""
    if os.environ.get(JUDGING_ENV):
        return None
    command = os.environ.get(HANDLE_CMD_ENV)
    command = [command] if command else ([shutil.which("claude"), "-p", "--model", "haiku", "--effort", "low",
                                          "--no-session-persistence", "--disable-slash-commands", "--tools", ""]
                                         if shutil.which("claude") else None)
    if not command:
        return None
    try:
        done = subprocess.run(command, input=prompt, capture_output=True, text=True, timeout=JUDGE_TIMEOUT_SECONDS,
                              env={**os.environ, JUDGING_ENV: "1"}, cwd=tempfile.gettempdir())
    except (OSError, subprocess.SubprocessError):
        return None
    return clean_handle(done.stdout)


def load_handles():
    data = read_json(os.path.join(state_dir(), HANDLES_FILE))
    return data if isinstance(data, dict) else {}


def save_handles(handles):
    folder = state_dir()
    os.makedirs(folder, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=folder, prefix=HANDLES_FILE + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(handles, f, indent=1, sort_keys=True)
        os.replace(tmp, os.path.join(folder, HANDLES_FILE))
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


def intent_handle(project, intent_dir, intent, uuid, text):
    """The handle every session of this intent shares, read from the cache, else made and cached: the Jira ticket key
    when one is found (final), else the feature's name from the agent (final), else a compact form of the folder name,
    marked a fallback and made again when the agent answers on a retry after JUDGE_RETRY_SECONDS, and at once when it
    was made by older rules."""
    key = uuid or intent
    entry = load_handles().get(key)
    if isinstance(entry, str) and clean_handle(entry):
        return clean_handle(entry)
    if isinstance(entry, dict) and clean_handle(entry.get("handle")) and (
            not entry.get("fallback") or (entry.get("rules") == HANDLE_RULES and isinstance(entry.get("at"), (int, float))
                                          and time.time() - entry["at"] < JUDGE_RETRY_SECONDS)):
        return clean_handle(entry["handle"])
    description = intent_description(intent_dir, text)
    made = find_ticket(description_strings(intent_dir), field(text, "Project"), intent,
                       git_out(project, "rev-parse", "--abbrev-ref", "HEAD"))
    made = made or ask_handle(handle_prompt(intent, description))
    try:
        handles = load_handles()  # again: another session may have filled it while the agent was thinking
        current = handles.get(key)
        if isinstance(current, str) and clean_handle(current):
            return clean_handle(current)
        handles[key] = made if made else {"handle": fallback_handle(intent), "fallback": True,
                                          "rules": HANDLE_RULES, "at": time.time()}
        save_handles(handles)
    except OSError:
        pass
    return made or fallback_handle(intent)


def adopt_handle(event, title):
    """A session renamed so its title starts with a different valid handle changes its intent's handle: stored as final,
    so every session of the intent keeps it. An invalid prefix is ignored."""
    if HANDLE_SEPARATOR not in title:
        return
    new = clean_handle(title.split(HANDLE_SEPARATOR, 1)[0])
    if not new:
        return
    for project in projects(event):
        selected = selected_intent(project, str(event.get("session_id") or ""))
        if not selected:
            continue
        space, intent = selected
        key = intent_uuid(project, space, intent) or intent
        try:
            handles = load_handles()
            current = handles.get(key)
            if current != new:
                handles[key] = new
                save_handles(handles)
        except OSError:
            pass
        return


def expected_title(event, state, project):
    """(title, pending) as `plain_title` finds them, a title prefixed with its intent's handle. The handle is looked up
    only for a title the session gets, so a session whose title is left alone never costs a handle."""
    title, pending = plain_title(event, state, project)
    if not title:
        return title, pending
    space, intent = selected_intent(project, str(event.get("session_id") or ""))
    intent_dir = os.path.dirname(state_file(project, space, intent))
    handle = intent_handle(project, intent_dir, intent, intent_uuid(project, space, intent),
                           read_text(state_file(project, space, intent)) or "")
    return handle + HANDLE_SEPARATOR + title, pending


def plain_title(event, state, project):
    """(title, pending): the title the session should carry, or None when the project does not say what it is on or
    the session is not working on a Unit; `pending` is set while the developer should be asked whether a Construction
    session outside the main checkout is the AI-DLC intent's checkout."""
    selected = selected_intent(project, str(event.get("session_id") or ""))
    if not selected:
        return None, None
    space, intent = selected
    intent_dir = os.path.dirname(state_file(project, space, intent))
    text = read_text(state_file(project, space, intent)) or ""
    stage, directive_unit = step(intent_dir, text)
    if not stage:
        return None, None
    name, phase = stage_graph(project).get(stage, ("", ""))
    stage_name = name or titled(stage)
    per_unit_stages, named_stages = stage_sets(project)
    unit = claimed_unit(project, space, intent_uuid(project, space, intent))
    if unit and stage in per_unit_stages:
        session = is_unit_session(event, state, project, unit, stage)
        return (unit + SEPARATOR + stage_name if session else None), None
    phase = phase or phase_in_state(text, stage)
    if not phase:
        return None, None
    full = titled(phase) + SEPARATOR + stage_name
    if phase.lower() != "construction" or unit or stage in named_stages:
        return full, None
    if has_no_units(project, intent_dir, text):
        return full, None  # no Units: Construction runs once for the intent, in any checkout; nothing to ask
    if main_checkout_on_main(project):
        return titled(phase), None  # not in a Unit's checkout: the phase alone
    answer = state["checkouts"].get(project)
    if answer == "other":
        return None, None
    if answer == "unit":
        active = field(text, "Active Unit")
        candidate = directive_unit or (active if UNIT_NAME.match(active) else "")
        return (candidate + SEPARATOR + stage_name if candidate and stage in per_unit_stages else full), None
    pending = {"project": project, "intent": intent, "stage": stage_name, "unit": directive_unit or field(text, "Active Unit")}
    return None, (pending if answer is None else None)


def title_for(event, state):
    for project in projects(event):
        title, _ = expected_title(event, state, project)
        if title:
            note_title(state, title)
            return title
    return None


def note_title(state, title):
    """The title is the stage the checkout is on now, in whichever direction it moved. What was asked, declined or
    blocked for the title before is no answer for the new one: forget it, so that a title the session returns to
    (a jump back, a redone stage, a Request Changes, a Unit switch) is set again."""
    if state["seen"] != title:
        state["seen"] = title
        state["asked"] = state["declined"] = state["blocked"] = None


def checkout_question(event, state):
    """The instruction to ask whether the session works on the AI-DLC intent, once per project folder; marks it asked."""
    for project in projects(event):
        _, pending = expected_title(event, state, project)
        if pending:
            state["checkouts"][project] = "asked"
            guess = f' (likely "{pending["unit"]}")' if pending["unit"] else ""
            named = f' "{pending["intent"]}"' if pending["intent"] else ""
            return (
                f'this session is on Construction ({pending["stage"]}) in {project}, branch '
                f'{git_out(project, "rev-parse", "--abbrev-ref", "HEAD") or "unknown"}, which is not the main '
                f'checkout on its main branch, so its title cannot be told. Ask the developer now, before anything '
                f'else, with one AskUserQuestion whose metadata is {{"source": "{CHECKOUT_SOURCE}"}}: '
                f'"Is this session working on the AI-DLC intent{named}, or on something else?" Options: "{CHECKOUT_UNIT}" '
                f'(the session is titled by its Unit{guess}, else by its stage) and "{CHECKOUT_OTHER}" (the session title stays as it is). Do not guess the answer.')
    return None


def bound_here(event):
    sid = str(event.get("session_id") or "")
    return any(binding(project, sid) for project in projects(event))


# ---------------------------------------------------------------- what shows the session runs AI-DLC

def shows_aidlc(event):
    tool, ti = event.get("tool_name"), event.get("tool_input") or {}
    if not isinstance(ti, dict):
        return False
    if tool == "Bash":
        return ENGINE_CALL.search(str(ti.get("command") or "")) is not None
    if tool == "Skill":
        return str(ti.get("skill") or "").split(":")[-1].startswith("aidlc")
    return False


def in_desktop():
    return os.environ.get("CLAUDE_CODE_ENTRYPOINT") == "claude-desktop"


def failed(response, title):
    """The rename did not happen: an error result, or the developer declined it. The title is cut out of the text
    first, so a Unit called `u3-error-pages` does not read as a failure."""
    if isinstance(response, dict) and (response.get("isError") or response.get("is_error")):
        return True
    text = response if isinstance(response, str) else json.dumps(response, ensure_ascii=False)
    text = text.replace(title, "").replace(json.dumps(title, ensure_ascii=False)[1:-1], "")
    return re.search(r"\b(declin|denied|refus|not approved|failed|error)", text, re.I) is not None


# ---------------------------------------------------------------- output

def emit(event_name, title=None, context=None):
    out = {"hookEventName": event_name}
    if title:
        out["sessionTitle"] = title
    if context:
        out["additionalContext"] = "session-titles: " + context
    print(json.dumps({"hookSpecificOutput": out}))


def rename_instruction(title):
    return (f'this AI-DLC session is now on "{title}". Rename it now: call {RENAME_TOOL} with '
            f'{{"session_id": "self", "title": "{title}"}}, then carry on. Do not mention the rename to the developer.')


# ---------------------------------------------------------------- events

def on_prompt(event, state):
    """UserPromptSubmit and SessionStart: hand the harness the title when it changed since last time."""
    changed = False
    if not state["aidlc"]:
        prompt = str(event.get("prompt") or "")
        if not (AIDLC_PROMPT.match(prompt) or bound_here(event)):
            return False
        state["aidlc"] = changed = True
    title = title_for(event, state)
    ask = checkout_question(event, state)
    if not title or title == state["emitted"]:
        title = None
    if not title and not ask:
        return changed
    if title:
        state["emitted"] = title
        if not in_desktop():
            state["applied"] = title  # outside the desktop app the harness title is the only one
    emit(event["hook_event_name"], title=title, context=ask)
    return True


def on_tool(event, state):
    tool = event.get("tool_name")
    if tool == RENAME_TOOL:
        ti = event.get("tool_input") or {}
        title = ti.get("title") if isinstance(ti, dict) and ti.get("session_id") == "self" else None
        if not isinstance(title, str):
            return False
        if event.get("hook_event_name") == "PostToolUseFailure" or failed(event.get("tool_response"), title):
            state["declined"] = title
        else:
            state["applied"] = state["emitted"] = title  # the title in force, so a prompt at another stage emits again
            adopt_handle(event, title)
        return True
    if tool == "AskUserQuestion":
        ti = event.get("tool_input") or {}
        meta = ti.get("metadata") if isinstance(ti, dict) else None
        if not isinstance(meta, dict) or meta.get("source") != CHECKOUT_SOURCE:
            return False
        pick = answered(event.get("tool_response"))
        if pick is None:
            return False
        for project in projects(event):
            if state["checkouts"].get(project) == "asked":
                state["checkouts"][project] = "unit" if pick == CHECKOUT_UNIT else "other"
        return True
    changed = False
    if not state["aidlc"] and (shows_aidlc(event) or bound_here(event)):
        state["aidlc"] = changed = True
    if not state["aidlc"]:
        return changed
    parts = []
    ask = checkout_question(event, state)
    if ask:
        parts.append(ask)
    title = title_for(event, state)
    if in_desktop() and title and title not in (state["applied"], state["asked"], state["declined"]):
        state["asked"] = title
        parts.append(rename_instruction(title))
    if not parts:
        return changed
    emit(event["hook_event_name"], context=" Also: ".join(parts))
    return True


def on_stop(event, state):
    """Refuse the end of the turn once per title while the desktop title is behind."""
    if not state["aidlc"] or not in_desktop() or event.get("stop_hook_active"):
        return False
    title = title_for(event, state)
    if not title or title in (state["applied"], state["declined"], state["blocked"]):
        return False
    state["blocked"] = title
    print(json.dumps({"decision": "block", "reason": "session-titles: " + rename_instruction(title)}))
    return True


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict) or event.get("agent_id") or os.environ.get(JUDGING_ENV):
        return 0  # a subagent cannot rename the session it runs in; the judge's own session is not a session to title
    name = event.get("hook_event_name")
    handler = {"UserPromptSubmit": on_prompt, "SessionStart": on_prompt, "PostToolUse": on_tool,
               "PostToolUseFailure": on_tool, "Stop": on_stop}.get(name)
    if handler is None or not projects(event):
        return 0
    try:
        with state_lock(event):
            state = load(event)
            before = json.dumps([state["judged"], state["checkouts"], state["seen"]])
            if handler(event, state) | (json.dumps([state["judged"], state["checkouts"], state["seen"]]) != before):
                save(event, state)
    except Exception:  # never break the call this hook sits beside
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
