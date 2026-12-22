#!/usr/bin/env python3
"""The claim choice of a team Unit: which design stages run and which approval rhythm it is claimed with.

    claim_choice.py stages   [--unit <u>] [--project-dir <dir>]    the per-Unit stages a claim can leave out (the stage graph's, else the
                                                                   four design stages) and their `condition:`; with --unit, only
                                                                   those the lead's plan still runs for a Unit that is taken
    claim_choice.py brief    --unit <u> [--project-dir <dir>]      what the recommendation reads: the stages, the
                                                                   Unit's entry in unit-of-work.md and its stories
    claim_choice.py status   --unit <u> [--project-dir <dir>]      the choice recorded for the Unit, or null; whether a
                                                                   claim already used it (`used`) and so the dialog is
                                                                   asked again (`ask`); the flags its claim takes
    claim_choice.py engine   [--project-dir <dir>]                 what the project's pinned engine accepts at a claim:
                                                                   its rhythms, and whether it takes --skip-stages
    claim_choice.py questions --unit <u> [--project-dir <dir>]     the claim dialog as AskUserQuestion takes it (metadata and
                                                                   questions): what the agent passes, word for word
    claim_choice.py apply    --unit <u> [--project-dir <dir>]      the commands that bring a taken Unit's build to the
                                                                   recorded choice, one per line (none when it matches)
    claim_choice.py record   --unit <u> --stages <a,b|none> --rhythm <r> [--project-dir <dir>]
                             record the developer's answer; run by the plugin's mod after the claim dialog, never by
                             the agent (the hook refuses it from Bash). Where the mod does not run, the hook records
                             the answers of the plain dialog (`questions`) itself.
    claim_choice.py skips    --unit <u> [--project-dir <dir>]      the skip report of every stage the choice leaves out
    claim_choice.py forget   --unit <u> [--project-dir <dir>]      drop the answer recorded for the Unit

The answer of each Unit is kept in <data>/answers/<project key>/<intent>/<unit>.json, where <data> is $UNIT_CLAIM_DIR,
else ~/.claude/plugins/data/unit-claim, and the project key is the main checkout's, shared by its git worktrees.
Nothing is saved across Units: every claim is asked, and an answer serves the one claim it was given for: once that claim goes through it is marked used
(`claimedAt`), and a later claim of the same Unit asks again. Standard library only.

Claim and take (AI-DLC 2.12.0): work teams build is TAKEN from the lead's shared plan (`aidlc engine unit take <unit> --plan
<id> --from <address>`). A take accepts neither --rhythm nor --skip-stages: it starts a record of its own for the Unit (its
aidlc-state.md says `Unit Build: <unit>`), with the rhythm of the lead's plan. So for a take the choice is applied right
after it, with the engine's own commands in that record (`apply_commands`): the two Construction setters for the rhythm,
`recompose --skip` for the left-out stages still ahead, a skip report for the one the build is at.
"""

import argparse
import datetime
import hashlib
import json
import os
import re
import subprocess
import sys

DESIGN_STAGES = ("functional-design", "nfr-requirements", "nfr-design", "infrastructure-design")
NAMES = {
    "functional-design": "Functional Design",
    "nfr-requirements": "NFR Requirements",
    "nfr-design": "NFR Design",
    "infrastructure-design": "Infrastructure Design",
}
# The engine's own `condition:` lines (core/aidlc-common/stages/construction/*.md), used when the project's stage graph
# does not carry them.
CONDITIONS = {
    "functional-design": "New data models, complex business logic, or business rules need design. Skip if simple logic changes with no new business logic.",
    "nfr-requirements": "Performance, security, scalability, reliability, or observability requirements needed, or tech stack selection needed. Skip if no NFR requirements and tech stack already determined.",
    "nfr-design": "NFR Requirements was executed and NFR patterns need design. Skip if NFR Requirements was skipped.",
    "infrastructure-design": "Infrastructure services need mapping, deployment architecture required, or cloud resources needed. Skip if no infrastructure changes and infrastructure already defined.",
}
# A stage that needs another: picking the first without the second adds the second back.
NEEDS = {"nfr-design": "nfr-requirements"}
# The rhythms this plugin knows; the mod asks the pinned engine (`aidlc unit claim --help`) for the ones it accepts.
RHYTHMS = ("per-stage", "unit-end")
SKIP_REASON = "the person asked to skip it at claim"
# A rhythm as a taken Unit's own state holds it: (Construction Iteration, Construction Checkpoints).
BUILD_RHYTHM = {"unit-end": ("unit-major", "enabled"), "per-stage": ("stage-major", "disabled")}
RHYTHM_NOTES = {
    "unit-end": "Design stages run without a stop; you look at the plan page, then the unit-end page",
    "per-stage": "An approval after every stage",
}
SUGGESTED = "Suggested stages"  # the option only the mod's own dialog has
COUNTS = ("no", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten")


class ChoiceError(Exception):
    pass


# ---------------------------------------------------------------- places

def data_dir():
    """One folder for the hook and the mod alike. Not $CLAUDE_PLUGIN_DATA: the hook is given it, the processes the mod
    starts are not, so the two would read and write different folders."""
    return os.environ.get("UNIT_CLAIM_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "plugins", "data", "unit-claim")


def first_line(path):
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if line.strip():
                    return line.strip()
    except OSError:
        pass
    return ""


def has_project(folder):
    return bool(folder) and os.path.isdir(os.path.join(folder, "aidlc", "spaces"))


def up_to_project(folder):
    folder = os.path.abspath(folder) if folder else ""
    while folder:
        if has_project(folder):
            return folder
        parent = os.path.dirname(folder)
        if parent == folder:
            break
        folder = parent
    return None


def project_dir(cwd=None, given=None):
    """The AI-DLC project: --project-dir, else the working directory (or its nearest parent) that holds aidlc/spaces,
    else CLAUDE_PROJECT_DIR. In a git worktree the working directory wins: its per-checkout pointers are its own."""
    if given:
        return os.path.abspath(given)
    for folder in (cwd, os.getcwd(), os.environ.get("CLAUDE_PROJECT_DIR")):
        found = up_to_project(folder)
        if found:
            return found
    return os.path.abspath(cwd or os.environ.get("CLAUDE_PROJECT_DIR") or os.getcwd())


def main_checkout(folder):
    """The repository's main checkout when `folder` is a linked git worktree (its `.git` is a file pointing into the
    main checkout's `.git/worktrees/`), else `folder`. A session in a worktree may have its hooks run from the main
    checkout and its mod's processes from the worktree: both must find the same answer."""
    try:
        with open(os.path.join(folder, ".git"), encoding="utf-8") as f:
            line = f.readline().strip()
    except OSError:
        return folder
    if not line.startswith("gitdir:"):
        return folder
    gitdir = os.path.join(folder, line[len("gitdir:"):].strip())
    common = first_line(os.path.join(gitdir, "commondir"))
    common = os.path.normpath(os.path.join(gitdir, common)) if common else ""
    if os.path.basename(common) == ".git" and has_project(os.path.dirname(common)):
        return os.path.dirname(common)
    return folder


def cursor(project, *parts):
    """A gitignored AI-DLC cursor (active-space, active-intent): the checkout's own, else the main checkout's."""
    for place in (project, main_checkout(project)):
        found = first_line(os.path.join(place, "aidlc", *parts))
        if found:
            return found
    return ""


def active_space(project):
    return cursor(project, "active-space") or "default"


NO_INTENT = "no-intent"


def intent_of(project):
    return cursor(project, "spaces", active_space(project), "intents", "active-intent") or NO_INTENT


def project_key(project):
    return hashlib.sha256(os.path.realpath(main_checkout(project)).encode("utf-8")).hexdigest()[:12]


def answer_path(project, unit):
    safe = re.sub(r"[^A-Za-z0-9._-]", "_", unit)
    return os.path.join(data_dir(), "answers", project_key(project), intent_of(project), safe + ".json")


def stored_path(project, unit):
    """Where the Unit's answer is read from: the active intent's folder, else (the dialog was answered before an intent
    was active, so the answer sits under `no-intent`) the `no-intent` answer when it is still open. A used `no-intent`
    answer is never picked up: one answer serves one claim."""
    path = answer_path(project, unit)
    if os.path.exists(path) or intent_of(project) == NO_INTENT:
        return path
    early = os.path.join(os.path.dirname(os.path.dirname(path)), NO_INTENT, os.path.basename(path))
    answer = load(early)
    return early if answer and not answer.get("claimedAt") else path


# ---------------------------------------------------------------- reading and writing

def load(path):
    try:
        with open(path, encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def write(path, value):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(value, f, indent=2)
        f.write("\n")
    os.replace(tmp, path)


def now():
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def choice_for(project, unit):
    """{"unit", "stages": [...], "rhythm", "at", "claimedAt"?} recorded for the Unit, or None. A used answer (one whose
    claim went through, `claimedAt` set) is still the Unit's choice for the rest of that claim: its skips and refusals."""
    answer = load(stored_path(project, unit))
    if answer and isinstance(answer.get("stages"), list) and answer.get("rhythm") in RHYTHMS:
        return answer
    return None


def open_choice_for(project, unit):
    """The Unit's answer a claim may still use: recorded and not yet used by a claim that went through. Each claim asks
    the developer afresh: an answer belongs to the one claim it was given for."""
    choice = choice_for(project, unit)
    return choice if choice and not choice.get("claimedAt") else None


def mark_claimed(project, unit, **more):
    """Record that the Unit's answer was used by a claim that went through, so a later claim asks again. `more` is kept
    with it (`take`: the Unit was taken, so the choice is applied after it)."""
    path, choice = stored_path(project, unit), choice_for(project, unit)
    if more.get("take") or not choice or choice.get("claimedAt"):  # a take selects a new intent: only its mark tells the answer
        path = taken_answer(project, unit) or path
        choice = load(path)
    if choice and not choice.get("claimedAt"):
        choice.pop("taking", None)
        choice.update(more, claimedAt=now())
        write(answer_path(project, unit), choice)  # into the active intent's folder, where a no-intent answer moves
        if path != answer_path(project, unit):
            try:
                os.remove(path)
            except OSError:
                pass
        return choice
    return None


def mark(project, unit, **more):
    """Keep `more` with the Unit's answer where it is."""
    choice = choice_for(project, unit)
    if choice:
        choice.update(more)
        write(stored_path(project, unit), choice)


def taken_answer(project, unit):
    """Where the open answer of a Unit just taken is, or None. A take selects a record of its own, so the answer sits
    under the intent (or no-intent) that was active at the dialog: the one the take was let through with (`taking`)."""
    folder = os.path.dirname(os.path.dirname(answer_path(project, unit)))
    found = []
    try:
        intents = sorted(os.listdir(folder))
    except OSError:
        return None
    for intent in intents:
        path = os.path.join(folder, intent, os.path.basename(answer_path(project, unit)))
        answer = load(path)
        if answer and not answer.get("claimedAt") and isinstance(answer.get("stages"), list) and answer.get("rhythm") in RHYTHMS:
            found.append((str(answer.get("taking") or ""), str(answer.get("at") or ""), path))
    return max(found)[2] if found else None


# ---------------------------------------------------------------- a taken Unit's own build, and the lead's plan

def git(project, *args):
    try:
        done = subprocess.run(["git", "-C", project, *args], capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.SubprocessError):
        return ""
    return done.stdout if done.returncode == 0 else ""


def text_of(path):
    try:
        with open(path, encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def field(state, name):
    found = re.search(rf"^\s*-\s*\*\*{re.escape(name)}\*\*:[ \t]*(.*?)[ \t]*$", state, re.M)
    return found.group(1) if found else ""


def build_in(folder):
    """The taken Unit a record is the build of: {"unit", "home", "rhythm", "state"}, or None. The rhythm is None when
    the record's two settings are neither rhythm's."""
    state = text_of(os.path.join(folder, "aidlc-state.md"))
    unit = field(state, "Unit Build")
    if not unit:
        return None
    pair = (field(state, "Construction Iteration"), field(state, "Construction Checkpoints"))
    rhythm = next((name for name, values in BUILD_RHYTHM.items() if values == pair), None)
    return {"unit": unit, "home": field(state, "Home Work"), "rhythm": rhythm, "state": state}


def active_build(project, unit=None):
    """The taken build the checkout has selected (of `unit`, when given), or None."""
    if intent_of(project) == NO_INTENT:
        return None
    build = build_in(intent_dir(project))
    return build if build and (unit is None or build["unit"] == unit) else None


def records(project):
    """Every intent record folder in the checkout, the most recently changed first."""
    out = []
    spaces = os.path.join(project, "aidlc", "spaces")
    try:
        for space in os.listdir(spaces):
            intents = os.path.join(spaces, space, "intents")
            if os.path.isdir(intents):
                out += [os.path.join(intents, name) for name in os.listdir(intents)
                        if os.path.isfile(os.path.join(intents, name, "aidlc-state.md"))]
    except OSError:
        pass
    return sorted(out, key=lambda p: os.path.getmtime(os.path.join(p, "aidlc-state.md")), reverse=True)


def carries_on(project, unit, plan=None):
    """True when a take of the Unit carries on a build that exists: it is in this checkout, or the Unit's claim, as last
    fetched, is held by this git user (the engine's own test). That build has its rhythm and stages, so nothing is asked."""
    for folder in records(project):
        build = build_in(folder)
        if build and build["unit"] == unit and (not plan or build["home"].replace("-", "").endswith(plan)):
            return True
    if not plan:
        return False
    me, email = git(project, "config", "user.name").strip(), git(project, "config", "user.email").strip()
    for ref in git(project, "for-each-ref", "--format=%(refname)", f"refs/aidlc/home/{plan}/").split():
        if not ref.endswith(f"/claims/{unit}"):
            continue
        try:
            claim = json.loads(git(project, "show", f"{ref}:unit.json"))
        except ValueError:
            continue
        if not isinstance(claim, dict) or claim.get("status") != "claimed" or claim.get("open_again") is not None:
            continue
        if claim.get("taken_by") and (claim["taken_by"] == me or (email and git(project, "log", "-1", "--format=%ae", ref).strip() == email)):
            return True
    return False


def plan_of(project, unit):
    """(ref, plan.json) of the lead's shared plan that holds the Unit, as the engine last fetched it; the newest when
    several do. (None, None) without one."""
    for ref in git(project, "for-each-ref", "--sort=-committerdate", "--format=%(refname)", "refs/aidlc/home/").split():
        if not ref.endswith("/plan"):
            continue
        try:
            plan = json.loads(git(project, "show", f"{ref}:plan.json"))
        except ValueError:
            continue
        if isinstance(plan, dict) and any(isinstance(u, dict) and u.get("name") == unit for u in plan.get("units") or []):
            return ref, plan
    return None, None


def rows_of(state):
    """{stage: (box, plan)} of a state file's Stage Progress: `- [ ] nfr-design — EXECUTE` is (" ", "EXECUTE")."""
    return {m.group(2): (m.group(1), m.group(3)) for m in
            re.finditer(r"^- \[(.)\] ([a-z0-9][a-z0-9-]*)\b[^\n]*?\b(EXECUTE|SKIP)\b", state, re.M)}


def stages_question(unit):
    return f"Which design stages run for `{unit}`?"


def rhythm_question(unit):
    return f"Which approval rhythm for `{unit}`?"


def answer_message(project, unit):
    """The id of the message the engine keeps the developer's dialog answer in, or "". The engine changes a rhythm only
    with the message in which the person asked for it, and the dialog's answer is that message."""
    folder = os.path.join(project, "aidlc", ".aidlc-engine", "sessions", "messages")
    best = ("", "")
    try:
        names = os.listdir(folder)
    except OSError:
        return ""
    for name in names:
        message = load(os.path.join(folder, name)) if name.endswith(".json") else None
        picks = message.get("picker") if message else None
        if isinstance(picks, list) and any(isinstance(p, dict) and str(p.get("question", "")).startswith(rhythm_question(unit)) for p in picks):
            best = max(best, (str(message.get("at", "")), str(message.get("id") or name[:-5])))
    return best[1] if re.fullmatch(r"[0-9a-f]{8,}", best[1]) else ""


def apply_commands(project, unit, choice):
    """The engine commands that bring the taken Unit's build to the choice, in the order they are run; [] when it matches.
    `recompose` skips stages still ahead and refuses the one the build is at, and skipping that one moves the build on to
    the next: so the stages ahead come first and the skip report last."""
    build = active_build(project, unit)
    if not build or not choice:
        return []
    out = []
    iteration, checkpoints = BUILD_RHYTHM[choice["rhythm"]]
    said = answer_message(project, unit)
    said = f" --message {said}" if said else ""
    if field(build["state"], "Construction Iteration") != iteration:
        out.append(f"aidlc engine state set-construction-iteration {iteration}{said}")
    if field(build["state"], "Construction Checkpoints") != checkpoints:
        out.append(f"aidlc engine state set-construction-checkpoints {checkpoints}{said}")
    rows = rows_of(build["state"])
    left = [(s, rows[s][0]) for s in left_out(choice) if s in rows and rows[s][1] == "EXECUTE"]
    ahead = [s for s, box in left if box == " "]
    if ahead:
        out.append(f'aidlc engine recompose --skip {",".join(ahead)} --reason "{SKIP_REASON}"')
    out += [skip_command(s, unit) for s, box in left if box in "-?R"]
    return out


# ---------------------------------------------------------------- the choice itself

def norm(text):
    return re.sub(r"[^a-z0-9]+", " ", str(text).lower()).strip()


def slug_of(text, stages=None):
    """A per-Unit stage's slug from a label such as "NFR Design (Recommended)", or None. `stages` is the project's list
    ([{slug, name, ...}], see stage_list); the four design stages without it."""
    stages = stages or fallback_stages()
    text = norm(re.sub(r"\(recommended\)", "", str(text), flags=re.I))
    for stage in stages:
        if text in (norm(stage["name"]), norm(stage["slug"])):
            return stage["slug"]
    known = {s["slug"] for s in stages}
    if text in ("infrastructure", "infra design", "infra") and "infrastructure-design" in known:
        return "infrastructure-design"
    if text in ("functional",) and "functional-design" in known:
        return "functional-design"
    return None


def parse_stages(text, stages=None):
    """[slugs] from a dialog answer ("Functional Design, NFR Design"), [] for none, None when it cannot be read."""
    order = [s["slug"] for s in stages or fallback_stages()]
    if isinstance(text, list):
        parts = text
    else:
        if re.fullmatch(r"\s*(none|no (design )?stages?|skip (them )?all|nothing)\s*\.?\s*", str(text), re.I):
            return []
        parts = re.split(r"\s*(?:,|;|\band\b|\n)\s*", str(text))
    found = []
    for part in parts:
        if not str(part).strip():
            continue
        slug = slug_of(part, stages)
        if slug is None:
            return None
        if slug not in found:
            found.append(slug)
    return [s for s in order if s in found]


def with_needs(stages, listed=None):
    """(stages in the graph's order, [note]) with every stage a chosen stage needs added back."""
    listed = listed or fallback_stages()
    order = [s["slug"] for s in listed]
    names = {s["slug"]: s["name"] for s in listed}
    chosen, notes = list(stages), []
    for stage, need in NEEDS.items():
        if stage in chosen and need not in chosen and need in order:
            chosen.append(need)
            notes.append(f"{names[need]} was added back: {names[stage]} needs it.")
    return [s for s in order if s in chosen], notes


def record_answer(project, unit, stages, rhythm):
    """Write the Unit's answer. Returns (choice, notes). The answer keeps the stages it was asked about (`offered`), so
    what it leaves out stays the same even if the stage graph changes before the claim."""
    listed = stage_list(project, unit)
    stages, notes = with_needs(stages, listed)
    choice = {"unit": unit, "stages": stages, "offered": [s["slug"] for s in listed], "rhythm": rhythm, "at": now()}
    if active_build(project, unit):
        choice.update(take=True, claimedAt=now())  # answered after its take: it belongs to the build in hand
    write(answer_path(project, unit), choice)
    return choice, notes


def left_out(choice):
    offered = (choice or {}).get("offered")
    offered = list(DESIGN_STAGES) if offered is None else offered
    return [s for s in offered if s not in (choice or {}).get("stages", [])]


def skip_command(stage, unit):
    return f'aidlc engine orchestrate report --stage {stage} --unit {unit} --result skipped --reason "{SKIP_REASON}"'


def fallback_stages():
    return [{"slug": s, "name": NAMES[s], "condition": CONDITIONS[s], "execution": "CONDITIONAL", "custom": False}
            for s in DESIGN_STAGES]


def short(text, limit=160):
    """A condition as a reason of one line: its first sentence, cut at a word when it is still long."""
    text = " ".join(str(text or "").split())
    first = re.match(r".*?[.!?](?=\s|$)", text)
    text = first.group(0) if first else text
    if len(text) <= limit:
        return text
    return text[:limit].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def title_of(slug):
    return NAMES.get(slug) or slug.replace("-", " ").title()


def name_of(project, slug):
    for stage in stage_list(project):
        if stage["slug"] == slug:
            return stage["name"]
    return title_of(slug)


def read_graph(project):
    try:
        with open(os.path.join(project, ".claude", "tools", "data", "stage-graph.json"), encoding="utf-8") as f:
            data = json.load(f)
        return [s for s in data if isinstance(s, dict) and isinstance(s.get("slug"), str)]
    except (OSError, ValueError, TypeError):
        return []


def stage_list(project, unit=None):
    """The stages of `graph_stages`; with `unit`, only those that can still run for it when it is a taken Unit: the ones
    its build runs, else the ones the lead's plan gives every Unit (none, when the plan starts Units at the code)."""
    listed = graph_stages(project)
    if not unit:
        return listed
    build = active_build(project, unit)
    if build:
        rows = rows_of(build["state"])
        return [s for s in listed if rows.get(s["slug"], ("", ""))[1] == "EXECUTE"]
    if active_build(project) or not entry_in(intent_dir(project), unit):
        plan = plan_of(project, unit)[1]
        if plan and isinstance(plan.get("unit_stages"), list):
            return [s for s in listed if s["slug"] in plan["unit_stages"]]
    return listed


def graph_stages(project):
    """[{slug, name, condition, execution, custom}] of the per-Unit stages a claim can leave out, in the project's stage
    graph's order: the stages with for_each "unit-of-work" except code-generation, the project's own among them. The
    engine's `claim --skip-stages` takes any of them, an ALWAYS one too (only code-generation stays), so they are all
    offered; `execution` tells which run unless left out. A graph with no such stage, or none, gives the four design
    stages with their names and conditions (the graph's, where it has them)."""
    graph = read_graph(project)
    per_unit = [s for s in graph if s.get("for_each") == "unit-of-work" and s["slug"] != "code-generation"]
    out = []
    if per_unit:
        for g in per_unit:
            slug = g["slug"]
            known = slug in NAMES
            condition = g.get("condition") or CONDITIONS.get(slug, "")
            out.append({"slug": slug, "name": g.get("name") or title_of(slug),
                        "condition": condition if known else short(condition),
                        "execution": str(g.get("execution") or "CONDITIONAL").upper(), "custom": not known})
        return out
    by_slug = {s["slug"]: s for s in graph}
    for slug in DESIGN_STAGES:
        g = by_slug.get(slug) or {}
        out.append({"slug": slug, "name": g.get("name") or NAMES[slug], "condition": g.get("condition") or CONDITIONS[slug],
                    "execution": "CONDITIONAL", "custom": False})
    return out


def engine(project):
    """What the project's pinned engine accepts at a claim, from the claim's usage line in its harness
    (`<harness>/tools/aidlc-unit.ts`): {"rhythms": [...], "skipStages": bool, "takes": bool, "usage": str}. Read from
    the file, not by running `aidlc`, which fails while the project's pin is not registered on the machine. `takes`: the
    engine knows `unit take` (2.12.0); it prints a claim's help for `--help`, where older ones claim despite it."""
    usage, takes = "", False
    for harness in (".claude", ".kiro", ".codex"):
        try:
            with open(os.path.join(project, harness, "tools", "aidlc-unit.ts"), encoding="utf-8") as f:
                source = f.read()
        except OSError:
            continue
        takes = takes or re.search(r"\bfunction takeUnit\b", source) is not None
        found = re.search(r"Usage: aidlc-unit claim[^\"'`\n]*", source)
        if found:
            usage = found.group(0).strip()
            break
    rhythms = re.search(r"--rhythm\s+([a-z|-]+)", usage)
    return {"rhythms": [r for r in rhythms.group(1).split("|") if r] if rhythms else list(RHYTHMS),
            "skipStages": "--skip-stages" in usage, "takes": takes, "usage": usage}


def claim_flags(choice, eng):
    """The flags a claim of the Unit carries: its rhythm and, where the engine takes it, the stages left out."""
    flags = f"--rhythm {choice['rhythm']}"
    out = left_out(choice)
    if eng["skipStages"] and out:
        flags += " --skip-stages " + ",".join(out)
    return flags


def intent_dir(project):
    return os.path.join(project, "aidlc", "spaces", active_space(project), "intents", intent_of(project))


def section(text, heading):
    """The section of a Markdown text whose heading matches `heading` (a regex), down to the next heading of its level or above."""
    out, level = [], None
    for line in text.splitlines():
        mark = re.match(r"^(#{1,6})\s", line)
        if level is None:
            if mark and re.search(heading, line, re.I):
                level, out = len(mark.group(1)), [line]
        elif mark and len(mark.group(1)) <= level:
            break
        else:
            out.append(line)
    return "\n".join(out).strip()


UNIT_OF_WORK = "inception/units-generation/unit-of-work.md"
STORIES = "inception/user-stories/stories.md"


def entry_in(folder, unit):
    return section(text_of(os.path.join(folder, *UNIT_OF_WORK.split("/"))), rf"\b{re.escape(unit)}\b")


def brief(project, unit):
    """What the stage recommendation reads: the stages and their conditions, the Unit's entry, its stories. They come
    from the active intent; before a take that is no intent, or another Unit's build, so then from the lead's shared plan
    as the engine fetched it, else from any record in the checkout that holds the Unit."""
    active = intent_dir(project)
    sources = [lambda rel: text_of(os.path.join(active, *rel.split("/")))]
    ref = plan_of(project, unit)[0]
    if ref:
        shared = lambda rel: git(project, "show", f"{ref}:inputs/{rel}")  # noqa: E731
        sources.insert(0 if active_build(project) else 1, shared)
    sources += [lambda rel, folder=folder: text_of(os.path.join(folder, *rel.split("/"))) for folder in records(project)]
    entry, stories = "", []
    for read in sources:
        entry = section(read(UNIT_OF_WORK), rf"\b{re.escape(unit)}\b")
        if entry:
            told = read(STORIES)
            stories = [s for s in (section(told, rf"\b{re.escape(story)}\b") for story in
                                   sorted(set(re.findall(r"\bUS\d+(?:\.\d+)*\b", entry)))) if s]
            break
    return {"unit": unit, "stages": stage_list(project, unit), "entry": entry, "stories": stories}


# ---------------------------------------------------------------- the dialog without the mod

def all_label(stages):
    return f"All {COUNTS[len(stages)] if len(stages) < len(COUNTS) else len(stages)} stages"


def dialog(project, unit):
    """The claim dialog as AskUserQuestion takes it. The plugin's mod replaces the questions with its own and adds its
    recommendation; where no mod runs, the developer answers these, and the hook records them (`read_dialog`)."""
    stages = stage_list(project, unit)
    questions = []
    if 2 <= len(stages) <= 4:
        questions.append({"question": stages_question(unit) + ' Pick each one that runs; for none, type "none" under Other.',
                          "header": "Stages", "multiSelect": True,
                          "options": [{"label": s["name"], "description": short(s["condition"])} for s in stages]})
    elif stages:
        questions.append({"question": stages_question(unit), "header": "Stages", "multiSelect": False, "options": [
            {"label": all_label(stages) if len(stages) > 1 else stages[0]["name"], "description": ", ".join(s["name"] for s in stages)},
            {"label": "No design stages", "description": "Start at the code plan"}]})
    rhythms = sorted(engine(project)["rhythms"], key=lambda r: r != "unit-end")
    questions.append({"question": rhythm_question(unit), "header": "Rhythm", "multiSelect": False,
                      "options": [{"label": r, "description": RHYTHM_NOTES.get(r, f"The engine's {r} rhythm")} for r in rhythms[:4]]})
    return {"questions": questions, "metadata": {"source": f"unit-claim:{unit}"}}


def read_dialog(project, unit, answers):
    """(stages, rhythm, [problem]) from the plain dialog's answers ({question: answer})."""
    listed = stage_list(project, unit)
    problems = []

    def answer_to(question):
        return next((a for q, a in answers.items() if str(q).startswith(question)), None)

    picked = answer_to(stages_question(unit))
    if not listed:
        stages = []
    elif isinstance(picked, str) and norm(picked) == norm(all_label(listed)):
        stages = [s["slug"] for s in listed]
    else:
        stages = parse_stages(picked, listed) if picked not in (None, "", []) else None
        if stages is None:
            problems.append(f"the stages {picked!r} could not be read; the stages are {', '.join(s['name'] for s in listed)}, or none")
    rhythm = norm(answer_to(rhythm_question(unit)) or "").replace(" ", "-")
    if rhythm not in RHYTHMS:
        problems.append(f"the rhythm {answer_to(rhythm_question(unit))!r} could not be read; it is one of {', '.join(RHYTHMS)}")
    return stages, rhythm, problems


def next_step(project, unit, choice):
    """What the agent does once the answer is recorded, as one sentence."""
    if active_build(project, unit):
        commands = apply_commands(project, unit, choice)
        if not commands:
            return f"{unit} is already taken and its build matches the choice: run `aidlc engine orchestrate next`."
        return f"{unit} is already taken: apply the choice to its build, in this order, then run `aidlc engine orchestrate next`: " + "; ".join(f"`{c}`" for c in commands)
    eng = engine(project)
    flags = claim_flags(choice, eng)
    if not eng["takes"]:
        return f"Claim with `{flags}` added to the engine's claim command."
    return (f"Now take {unit} with the engine's own take command, exactly as its offer gives it (`aidlc engine unit take {unit} --plan "
            "<id> --from <address>`): a take has no rhythm or stage flag, and the unit-claim hook names the commands that apply this "
            f"choice right after it. Only if you run `unit claim` instead, add `{flags}` to it.")


# ---------------------------------------------------------------- command line

def main(argv=None):
    ap = argparse.ArgumentParser(prog="claim_choice.py", description="The claim choice of a team Unit.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("stages", "engine", "brief", "questions", "status", "record", "apply", "skips", "forget"):
        p = sub.add_parser(name)
        p.add_argument("--project-dir")
        if name != "engine":
            p.add_argument("--unit", required=name != "stages")
        if name == "record":
            p.add_argument("--stages", required=True)
            p.add_argument("--rhythm", choices=RHYTHMS, required=True)
    args = ap.parse_args(argv)
    project = project_dir(given=args.project_dir)
    try:
        if args.cmd == "stages":
            print(json.dumps(stage_list(project, args.unit), indent=2))
        elif args.cmd == "engine":
            print(json.dumps(engine(project), indent=2))
        elif args.cmd == "brief":
            print(json.dumps(brief(project, args.unit), indent=2))
        elif args.cmd == "questions":
            print(json.dumps(dialog(project, args.unit), indent=2))
        elif args.cmd == "apply":
            print("\n".join(apply_commands(project, args.unit, choice_for(project, args.unit))))
        elif args.cmd == "status":
            choice = choice_for(project, args.unit)
            usable = open_choice_for(project, args.unit)
            flags = claim_flags(usable, engine(project)) if usable else None
            print(json.dumps({"unit": args.unit, "choice": choice, "used": bool(choice and choice.get("claimedAt")),
                              "ask": usable is None, "claimFlags": flags,
                              "next": next_step(project, args.unit, usable) if usable else None,
                              "apply": apply_commands(project, args.unit, choice)}, indent=2))
        elif args.cmd == "record":
            stages = parse_stages(args.stages, stage_list(project, args.unit) or None)
            if stages is None:
                raise ChoiceError(f"cannot read the stages {args.stages!r}; name them by slug, comma-separated, or none")
            choice, notes = record_answer(project, args.unit, stages, args.rhythm)
            eng = engine(project)
            skips = [] if eng["skipStages"] else [skip_command(s, args.unit) for s in left_out(choice)]
            print(json.dumps({"choice": choice, "notes": notes, "claimFlags": claim_flags(choice, eng), "skips": skips,
                              "next": next_step(project, args.unit, choice)}, indent=2))
        elif args.cmd == "skips":
            choice = choice_for(project, args.unit)
            if not choice:
                raise ChoiceError(f"no claim choice for {args.unit} yet")
            print("\n".join(skip_command(s, args.unit) for s in left_out(choice)))
        elif args.cmd == "forget":
            for path in {answer_path(project, args.unit), stored_path(project, args.unit)}:
                try:
                    os.remove(path)
                except FileNotFoundError:
                    pass
            print(json.dumps({"forgotten": args.unit}))
    except ChoiceError as why:
        print(f"claim_choice.py: {why}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
