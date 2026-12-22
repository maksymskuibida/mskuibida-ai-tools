#!/usr/bin/env python3
"""Guard for claiming a team Unit: the developer chooses the design stages and the rhythm before the claim.

The order, for the session that claims a Unit:

 1. `/aidlc --claim <unit>` (UserPromptSubmit): the assistant is told how the claim dialog is opened, or, when the
    Unit already has a recorded answer, which one is in force.
 2. `aidlc unit claim <unit>` (or `aidlc --claim <unit>`, `aidlc-unit.ts claim <unit>`) is refused until the Unit has a
    recorded answer no earlier claim has used (each claim asks afresh; a claim that goes through marks its answer
    used), and unless it carries `--rhythm <the chosen rhythm>` and, where the project's engine takes it,
    `--skip-stages <the stages left out>` (exactly those; none when every stage runs). The refusal says how to open the dialog: an
    AskUserQuestion with `metadata.source` "unit-claim:<unit>", which the plugin's mod (hooks/register.tsx) fills with
    its own questions, shows the recommendation above, resolves and records with claim_choice.py.
 3. `claim_choice.py record` from Bash, and writing an answer file by hand, are refused: an answer is the developer's,
    recorded by the mod.
 4. After the claim, the assistant is told the left-out stages are skipped (an engine with --skip-stages) or which to
    report skipped as the directive reaches them (an older one); `aidlc engine state unit start` of a left-out stage is
    refused either way.

 5. A TAKE (`aidlc engine unit take <unit> --plan <id> --from <address>`, AI-DLC 2.12.0: how a team's Unit is started) waits
    for the same answer. It accepts no rhythm or stage flag and starts a build with the lead's rhythm, so right after it
    the assistant is given the engine commands that bring the build to the answer (claim_choice.apply_commands), and
    `aidlc engine orchestrate next` is refused in that build until its state matches. A take that carries on a build that
    exists (it is in this checkout, or the Unit's claim is this git user's) asks nothing: that build keeps its own.
 6. Where the mod does not run, the dialog the assistant opens (`claim_choice.py questions`) is answered as it is; this
    hook records its answers after the AskUserQuestion call. The mod's own dialog is told apart by its "Suggested stages".

Fires on PreToolUse (refuses with exit 2 and the reason on stderr), PostToolUse and UserPromptSubmit. It does nothing
outside an AI-DLC project, and never fails a PostToolUse or UserPromptSubmit call. It reads no transcript. Standard
library only.
"""

import json
import os
import re
import shlex
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "scripts"))

import claim_choice as cc  # noqa: E402

SCRIPT = os.path.join(os.path.dirname(HERE), "scripts", "claim_choice.py")
OPS = re.compile(r"^[();<>|&]+$")
REDIRECT = re.compile(r"^[();|&]*[<>]")  # `>`, `>>`, `>&`, `<`, `&>`, `&>>`, `<&`, `>|`: takes the next token as its target
GLUED_REDIRECT = re.compile(r"^(\d*|&)[<>]")  # `2>&1`, `&>log` that the lexer could not split
HINT = "(Refused by the unit-claim plugin.)"
HELP_NOTE = ("The engine claims despite `--help`/`-h` on `unit claim <unit>`: this is a real claim. To read the help, run "
             "`aidlc unit claim --help` without a Unit (or `aidlc unit --help`).")


class Refusal(Exception):
    pass


def say(event, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event, "additionalContext": "unit-claim: " + text}}))


# ---------------------------------------------------------------- commands

def tokens_of(line):
    lexer = shlex.shlex(line, posix=True, punctuation_chars=True)
    lexer.whitespace_split = True
    return list(lexer)


def segments(command):
    out = []
    for line in re.sub(r"\\\r?\n", " ", command).splitlines():  # a backslash at a line's end goes on with the command
        try:
            toks = tokens_of(line)
        except ValueError:
            toks = [t for t in line.split() if not GLUED_REDIRECT.match(t)]
        seg = []
        target = False  # the next token is a redirection's target
        for tok in toks + [";"]:
            if target:
                target = False
                if not OPS.match(tok):
                    continue
            if OPS.match(tok):
                if REDIRECT.match(tok):
                    # A redirection is not a new command: drop it, the fd number before it and its target.
                    if seg and seg[-1].isdigit():
                        seg.pop()
                    target = True
                    continue
                if seg:
                    out.append(seg)
                seg = []
            else:
                seg.append(tok)
    return out


def option(seg, name):
    for i, tok in enumerate(seg):
        if tok == f"--{name}" and i + 1 < len(seg):
            return seg[i + 1]
        if tok.startswith(f"--{name}="):
            return tok.split("=", 1)[1]
    return None


VALUE_OPTIONS = {"--plan", "--from", "--home", "--home-space", "--request-file", "--person-words", "--project-dir", "--team", "--rhythm", "--skip-stages", "--space", "--intent", "--owner", "--label", "--user-input"}


def positional(tokens):
    """The first argument that is neither an option nor the value of one of the claim's value options."""
    skip = False
    for tok in tokens:
        if skip:
            skip = False
            continue
        if tok.startswith("-"):
            skip = tok in VALUE_OPTIONS
            continue
        return tok
    return None


def routed(rest):
    """The words after `aidlc` without the options before them (`--quiet`, `--project-dir <dir>`) and without `engine`."""
    while rest and rest[0].startswith("-"):
        rest = rest[2:] if rest[0] in VALUE_OPTIONS else rest[1:]
    return rest[1:] if rest[:1] == ["engine"] else rest


def unit_args(base, rest, verb):
    """The arguments of `aidlc-unit.ts <verb> ...`, `aidlc unit <verb> ...` or `aidlc engine unit <verb> ...`, else None."""
    if base.startswith("aidlc-unit") and rest[:1] == [verb]:
        return rest[1:]
    rest = routed(rest)
    return rest[2:] if rest[:2] == ["unit", verb] else None


def takes(command):
    """[(unit or None, plan id or None)] of the Unit takes in a command line. `--help` on a take only prints its usage."""
    found = []
    if "take" not in command:
        return found
    for seg in segments(command):
        for i, tok in enumerate(seg):
            base = os.path.basename(tok)
            args = unit_args(base, seg[i + 1:], "take") if base.startswith("aidlc") else None
            if args is None:
                continue
            if "--help" not in args and "-h" not in args:
                found.append((positional(args), option(args, "plan")))
            break
    return found


def goes_on(command):
    """Whether a command asks the engine for its next step (`aidlc [engine orchestrate] next` or
    `continue`, or `aidlc-orchestrate.ts ...`)."""
    for seg in segments(command) if "next" in command or "continue" in command else []:
        for i, tok in enumerate(seg):
            base, rest = os.path.basename(tok), seg[i + 1:]
            if base.startswith("aidlc-orchestrate") and rest[:1] and rest[0] in ("next", "continue"):
                return True
            words = routed(rest) if base == "aidlc" else []
            if words[:1] == ["orchestrate"]:
                words = words[1:]
            if words[:1] in (["next"], ["continue"]):
                return True
    return False


def claims(command):
    """[(unit or None, rhythm or None, skip-stages or None, helped)] of the Unit claims (takes are `takes`) in a command line; a Unit of None
    when the claim names no Unit that can be read (the claim is then refused). The engine ignores `--help`/`-h` on a
    claim and claims for real, so a claim that names a Unit is a claim with or without them (`helped` says it had one);
    only a help call with no Unit (`aidlc unit claim --help`) is left out."""
    found = []
    if "claim" not in command:
        return found
    for seg in segments(command):
        for i, tok in enumerate(seg):
            base = os.path.basename(tok)
            if not base.startswith("aidlc"):
                continue
            rest = seg[i + 1:]
            helped = "--help" in rest or "-h" in rest
            args = unit_args(base, rest, "claim")
            if args is not None:
                unit = positional(args)
            elif any(t == "--claim" or t.startswith("--claim=") for t in rest):
                unit = option(rest, "claim")
            else:
                continue
            if helped and not unit:
                break
            found.append((unit, option(rest, "rhythm"), option(rest, "skip-stages"), helped))
            break
    return found


def unit_starts(command):
    """[(stage, unit)] of `aidlc engine state unit start --stage S --unit U` calls."""
    out = []
    if "unit" not in command or "start" not in command:
        return out
    for seg in segments(command):
        for i, tok in enumerate(seg):
            if os.path.basename(tok).startswith("aidlc") and seg[i + 1:i + 5] == ["engine", "state", "unit", "start"]:
                stage, unit = option(seg, "stage"), option(seg, "unit")
                if stage and unit:
                    out.append((stage, unit))
    return out


def ask_line(unit):
    return (f"Open the claim dialog: run `python3 \"{SCRIPT}\" questions --unit {unit}` and call AskUserQuestion once with exactly "
            f"the questions and the metadata ({{\"source\": \"unit-claim:{unit}\"}}) it prints. Do not answer it or ask anything else. "
            "Then follow the `unit-claim:` line you get after it.")


# ---------------------------------------------------------------- the events

def records(command):
    return "claim_choice" in command and any(
        os.path.basename(tok) == "claim_choice.py" and seg[i + 1:i + 2] == ["record"]
        for seg in segments(command) for i, tok in enumerate(seg))


def check_claim(project, unit, rhythm, skip):
    if not unit or unit.startswith("-"):
        raise Refusal("This claim names no Unit that can be read. Write it as `aidlc unit claim <unit> --team \"<label>\" "
                      "--rhythm <rhythm>`, the Unit first.")
    choice = cc.open_choice_for(project, unit)
    if not choice:
        used = cc.choice_for(project, unit)
        again = (" Its earlier answer was used by an earlier claim; every claim asks afresh." if used else "")
        raise Refusal(f"Before {unit} is claimed, the developer chooses its design stages and rhythm.{again} {ask_line(unit)}")
    eng = cc.engine(project)
    flags = cc.claim_flags(choice, eng)
    if rhythm != choice["rhythm"]:
        raise Refusal(f"Claim {unit} with the chosen rhythm: add `--rhythm {choice['rhythm']}`"
                      + (f" (not {rhythm})" if rhythm else "") + f". Its flags are `{flags}`.")
    given = sorted(s for s in (skip or "").split(",") if s)
    wanted = sorted(cc.left_out(choice)) if eng["skipStages"] else []
    if not eng["skipStages"] and given:
        raise Refusal("This project's engine has no `--skip-stages` at the claim. Claim with `--rhythm "
                      f"{choice['rhythm']}` alone; the left-out stages are reported skipped as the directive reaches them.")
    if given != wanted:
        raise Refusal(f"Claim {unit} with the stages the developer left out: its flags are `{flags}`"
                      + (f" (not --skip-stages {skip})" if skip else "") + ".")


def check_take(project, unit, plan):
    if not unit:
        raise Refusal("This take names no Unit that can be read. Run the engine's own take command as its offer gives it, the Unit first.")
    if cc.open_choice_for(project, unit):
        cc.mark(project, unit, taking=cc.now())
        return
    if cc.carries_on(project, unit, plan):
        return
    raise Refusal(f"Before {unit} is taken, the developer chooses its design stages and rhythm. {ask_line(unit)}")


def to_apply(project):
    """(unit, choice, commands) of the taken build in hand while it does not match the answer it was taken with, else None."""
    build = cc.active_build(project)
    choice = cc.choice_for(project, build["unit"]) if build else None
    if not choice or not choice.get("take") or choice.get("appliedAt"):
        return None
    return build["unit"], choice, cc.apply_commands(project, build["unit"], choice)


def in_order(commands):
    return "; ".join(f"({n}) `{c}`" for n, c in enumerate(commands, 1))


def check_applied(project, command):
    """`next` in a taken build waits until the build has the rhythm and the stages the developer chose."""
    if not goes_on(command):
        return
    found = to_apply(project)
    if not found or not found[2] or all(c in command for c in found[2]):
        return
    unit, _choice, commands = found
    raise Refusal(f"{unit} was taken with the lead's settings, and the developer's choice is not in its build yet. Run, one by one: "
                  f"{in_order(commands)}. Then run this command again. If the engine refuses one of them for naming no message, run it "
                  "with `--message <id>`, the id it names for the developer's answer to the claim dialog. If it refuses for "
                  "another reason, tell the developer what it said; only when they say to go on without it, run "
                  f"`python3 \"{SCRIPT}\" forget --unit {unit}`.")


def pre(event, project):
    tool, ti = event.get("tool_name"), event.get("tool_input") or {}
    if tool in ("Write", "Edit", "MultiEdit", "NotebookEdit"):
        path = os.path.abspath(str(ti.get("file_path") or ti.get("notebook_path") or ""))
        if path.startswith(os.path.abspath(cc.data_dir()) + os.sep):
            raise Refusal("A claim answer is the developer's, recorded by the unit-claim mod after the claim dialog; "
                          "never written by hand.")
        return
    if tool != "Bash":
        return
    command = str(ti.get("command", ""))
    if records(command):
        raise Refusal("`claim_choice.py record` is run by the unit-claim mod with the developer's answer, never from "
                      "Bash. Open the claim dialog instead.")
    for unit, plan in takes(command):
        check_take(project, unit, plan)
    for unit, rhythm, skip, helped in claims(command):
        if helped and cc.engine(project)["takes"]:
            continue  # an engine that knows `take` prints the claim's help for --help
        if unit and cc.carries_on(project, unit):
            continue  # the Unit's build is here: the claim carries it on
        try:
            check_claim(project, unit, rhythm, skip)
        except Refusal as why:
            if helped:
                raise Refusal(f"{HELP_NOTE} {why}")
            raise
    check_applied(project, command)
    for stage, unit in unit_starts(command):
        choice = cc.choice_for(project, unit)
        if choice and stage in cc.left_out(choice):
            if cc.engine(project)["skipStages"]:
                raise Refusal(f"{cc.name_of(project, stage)} was left out for {unit} and skipped at the claim. Don't start "
                              "it; run `aidlc engine orchestrate next` for the next stage that runs.")
            raise Refusal(f"{cc.name_of(project, stage)} was left out for {unit} at the claim. Report it skipped for this "
                          f"Unit instead, then run `next`: {cc.skip_command(stage, unit)}")


def post(event, project):
    tool, ti = event.get("tool_name"), event.get("tool_input") or {}
    response = event.get("tool_response")
    if tool == "AskUserQuestion":
        record_dialog(project, ti, response)
        return
    if tool != "Bash":
        return
    if isinstance(response, dict) and (response.get("is_error") or response.get("interrupted")):
        return
    command = str(ti.get("command", ""))
    if re.search(r'"ask_type"\s*:\s*"unit-take"', response_text(response)):
        say("PostToolUse", "the engine offers Units to take. When the developer picks one, open its claim dialog before you run its take "
                           f"command (the take is refused until then): run `python3 \"{SCRIPT}\" questions --unit <unit>` and call "
                           "AskUserQuestion once with exactly what it prints.")
    taken = {unit for unit, _plan in takes(command)} if claim_went_through(response) else set()
    for unit in taken:
        after_take(project, unit, response)
    if not taken:
        note_applied(project)
    for unit, rhythm, skip, _helped in claims(command):
        if claim_went_through(response) and cc.active_build(project, unit):
            after_take(project, unit, response)  # 2.12.0 answers a claim outside the lead's checkout as a take
            continue
        choice = cc.open_choice_for(project, unit)
        if not choice or not claim_went_through(response):
            continue
        mismatch = claim_mismatch(project, choice, response, rhythm, skip)
        if mismatch:
            # The answer stays open: the re-claim with the chosen flags is the claim it was given for.
            flags = cc.claim_flags(choice, cc.engine(project))
            say("PostToolUse", f"the claim of {unit} does not match the developer's choice: {mismatch}. Stop: do not run "
                               "`aidlc engine orchestrate next`. Ask the developer whether to release the claim "
                               f"(`aidlc unit release {unit}`, from the unscoped main checkout) and claim again with `{flags}`.")
            continue
        cc.mark_claimed(project, unit)
        out = cc.left_out(choice)
        names = ", ".join(cc.name_of(project, s) for s in out)
        if not out:
            say("PostToolUse", f"{unit} is claimed with the {choice['rhythm']} rhythm; every design stage runs.")
        elif skip:
            say("PostToolUse", f"{unit} is claimed with the {choice['rhythm']} rhythm, and {names} "
                               f"{'is' if len(out) == 1 else 'are'} skipped for this Unit only. Run "
                               "`aidlc engine orchestrate next`: the Unit starts at its first stage that runs.")
        else:
            say("PostToolUse", f"{unit} is claimed with the {choice['rhythm']} rhythm. When the engine's directive names a "
                               f"stage left out at the claim ({names}), report it skipped for this Unit only and run "
                               "`next`: " + "; ".join(f"`{cc.skip_command(s, unit)}`" for s in out))


def after_take(project, unit, response):
    """The Unit is taken: its answer is used, and the commands that bring its build to the answer are named."""
    build = cc.active_build(project, unit)
    if re.search(r'"resumed"\s*:\s*true', response_text(response)):
        before = cc.choice_for(project, unit)
        if before and before.get("take"):
            return  # the build taken here with this answer: check_applied still holds it to the answer
        unused = cc.mark_claimed(project, unit)
        if unused:
            say("PostToolUse", f"{unit} was taken before, so the engine carried on that build: it keeps the rhythm "
                               f"({(build or {}).get('rhythm') or 'its own'}) and the stages it was started with, and the claim dialog's "
                               "answer was not applied. Tell the developer in one line.")
        return
    choice = cc.mark_claimed(project, unit, take=True)
    if not choice:
        say("PostToolUse", f"{unit} is taken, and the developer has not chosen its design stages and rhythm yet. {ask_line(unit)}")
        return
    commands = cc.apply_commands(project, unit, choice)
    if not commands:
        cc.mark(project, unit, appliedAt=cc.now())
        say("PostToolUse", f"{unit} is taken, and its build has the developer's choice: the {choice['rhythm']} rhythm, and "
                           f"{'every stage of the plan' if not cc.left_out(choice) else 'none of the left-out stages'}. Run `aidlc engine orchestrate next`.")
        return
    say("PostToolUse", f"{unit} is taken with the lead's settings. Apply the developer's choice (the {choice['rhythm']} rhythm"
                       + (f"; left out: {', '.join(cc.name_of(project, s) for s in cc.left_out(choice))}" if cc.left_out(choice) else "")
                       + f") to this build now, one by one, before anything else: {in_order(commands)}. Then run "
                         "`aidlc engine orchestrate next`, which is refused until then.")


def note_applied(project):
    """The taken build came to match its answer: say so once, and stop holding it to the answer."""
    found = to_apply(project)
    if found and not found[2]:
        unit, choice, _none = found
        cc.mark(project, unit, appliedAt=cc.now())
        say("PostToolUse", f"{unit}'s build now has the developer's choice: the {choice['rhythm']} rhythm"
                           + (f", without {', '.join(cc.name_of(project, s) for s in cc.left_out(choice))}" if cc.left_out(choice) else "")
                           + ". Run `aidlc engine orchestrate next`.")


def record_dialog(project, ti, response):
    """The claim dialog was answered. The mod records its own dialog; one shown as the assistant opened it (no mod ran)
    is recorded here, from the answers the harness returned."""
    source = ti.get("metadata") if isinstance(ti.get("metadata"), dict) else {}
    found = re.fullmatch(r"unit-claim:([A-Za-z0-9][A-Za-z0-9._-]*)", str(source.get("source") or ""))
    if not found or not isinstance(response, dict) or response.get("is_error"):
        return
    unit, answers = found.group(1), response.get("answers")
    asked = [q for part in (ti, response) for q in (part.get("questions") or []) if isinstance(q, dict)]
    if any(o.get("label") == cc.SUGGESTED for q in asked for o in (q.get("options") or []) if isinstance(o, dict)):
        return
    if not isinstance(answers, dict) or not answers:
        return
    if not any(str(q).startswith(cc.rhythm_question(unit)) for q in answers):
        say("PostToolUse", f"the claim dialog was not filled in (the plugin's mod does not run here), so nothing is recorded. {ask_line(unit)}")
        return
    stages, rhythm, problems = cc.read_dialog(project, unit, answers)
    if problems:
        say("PostToolUse", f"nothing is recorded for {unit}: {'; '.join(problems)}. Tell the developer so in one line, then open the same dialog "
                           f"again (`python3 \"{SCRIPT}\" questions --unit {unit}`).")
        return
    choice, notes = cc.record_answer(project, unit, stages, rhythm)
    names = ", ".join(cc.name_of(project, s) for s in choice["stages"]) or "no design stage"
    say("PostToolUse", f"Recorded for {unit}: {names}; rhythm {rhythm}. "
                       + (f"Tell the developer in one line: {' '.join(notes)} " if notes else "") + cc.next_step(project, unit, choice))


def response_text(response):
    text = response if isinstance(response, str) else json.dumps(response) if response is not None else ""
    if isinstance(response, dict):
        text = str(response.get("stdout", "")) + str(response.get("output", ""))
    return text


def claim_went_through(response):
    """Whether the engine's output says the Unit was claimed (`"claimed": true`) or taken (`"taken": true`): a command that only routes to the
    claim, or failed, leaves the answer open for the claim that follows."""
    return re.search(r'"(?:claimed|taken)"\s*:\s*true', response_text(response)) is not None


def claim_mismatch(project, choice, response, rhythm, skip):
    """What differs between the claim that went through and the developer's choice, or "". The engine's own output
    (`"gate_rhythm": ...`, found by pattern so output cut by `head`/`tail` still reads) wins over the command's flags."""
    found = re.search(r'"gate_rhythm"\s*:\s*"([^"]*)"', response_text(response))
    got = found.group(1) if found else rhythm
    problems = []
    if got != choice["rhythm"]:
        problems.append(f"it was claimed with the {got or 'default'} rhythm, the developer chose {choice['rhythm']}")
    if cc.engine(project)["skipStages"]:
        given = sorted(s for s in (skip or "").split(",") if s)
        wanted = sorted(cc.left_out(choice))
        if given != wanted:
            problems.append("the stages skipped were " + (", ".join(given) or "none")
                            + "; the developer left out " + (", ".join(wanted) or "none"))
    return "; ".join(problems)


def prompt(event, project):
    text = str(event.get("prompt") or "")
    found = re.search(r"(?:^|\s)/aidlc\b[^\n]*?--claim[ =](\S+)", text) or re.search(r"\baidlc (?:engine )?unit (?:claim|take) (\S+)", text)
    if not found:
        return
    unit = found.group(1).strip("`'\"()[]{}<>,.:;!?")
    if not re.fullmatch(r"[A-Za-z0-9_-]+", unit):
        return
    choice = cc.open_choice_for(project, unit)
    if choice:
        say("UserPromptSubmit", f"{unit} has a recorded claim choice: "
                                f"{', '.join(cc.name_of(project, s) for s in choice['stages']) or 'no design stage'}; rhythm {choice['rhythm']}. "
                                f"Say so in one line. {cc.next_step(project, unit, choice)}")
        return
    if cc.active_build(project, unit):
        return
    say("UserPromptSubmit", f"before claiming {unit}: {ask_line(unit)} The claim is refused until it is answered.")


def guarded(command):
    return bool(claims(command) or takes(command))


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict):
        return 0
    name = event.get("hook_event_name")
    try:
        project = cc.project_dir(cwd=event.get("cwd"))
        if not os.path.isdir(os.path.join(project, "aidlc", "spaces")):
            return 0
        if name == "PreToolUse":
            pre(event, project)
        elif name == "PostToolUse":
            post(event, project)
        elif name == "UserPromptSubmit":
            prompt(event, project)
    except Refusal as why:
        print(f"{why} {HINT}", file=sys.stderr)
        return 2
    except Exception as why:  # never break the call; a guarded claim that cannot be checked is refused
        if name == "PreToolUse" and event.get("tool_name") == "Bash" and guarded(str((event.get("tool_input") or {}).get("command", ""))):
            print(f"The claim could not be checked ({type(why).__name__}: {why}). {HINT}", file=sys.stderr)
            return 2
        return 0
    return 0


if __name__ == "__main__":
    sys.exit(main())
