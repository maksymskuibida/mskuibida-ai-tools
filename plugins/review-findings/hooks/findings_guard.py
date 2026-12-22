#!/usr/bin/env python3
"""Guard for the order in which review findings reach the developer.

Whenever findings reach the session, the developer decides what happens to them before anything else
does: the agent shows a short summary and asks one question (header "Findings"; options Fix, Accept,
Open in form), and the hook refuses everything else until that question is answered.

Sources
  * An AI-DLC stage review: the review brief printed at an approval gate (PostToolUse of
    `aidlc engine review-brief review --stage S`). Open findings are the rows with Status New or
    Unresolved; Critical and Major block. Applies only in a project with `aidlc/spaces`.
  * A code review: the `ReportFindings` tool (PostToolUse). Anywhere; CONFIRMED findings block.

What it enforces (PreToolUse, exit code 2 and the reason on stderr)
  * While findings are pending and unanswered: no other question, no approval gate, no edit
    (code review), no `git commit|push` (code review), no `aidlc engine orchestrate report --result
    approved|rejected`.
  * The triage question itself is checked: Accept is offered only when no finding blocks.
  * Answer Open in form: the gate (and the report) waits until the form reads status done.
  * Answer Fix: a rejected report must name every open finding id in `--reason`.
  * An agent never writes status done on a findings form.
  * Once Fix or Accept is answered in chat, the gate, the reports and (code review) edits and commits wait until
    `findings.py answers` printed the summary of the answers and it matches what was recorded. Answers from a done
    form need no summary. With the plugin option `answerSummary` false (env CLAUDE_PLUGIN_OPTION_answerSummary) no
    summary is required: the answer settles at once.
  * A done form with cards in Fix (a stage review) is Request Changes: the Approval question and an approved report
    are refused, and the rejected report's --reason names every Fix card. Fixing the cards in place and getting a
    later review pass of the same stage (and Unit) back READY settles them: the PostToolUse of
    `aidlc engine log review … --verdict READY` that emitted REVIEW_COMPLETED (also when the log command is
    piped, `| head -c 800`) clears the round. That holds whatever the round's state: asked or not, opened
    as a form or never put to the developer, with an answer or without. A READY pass from the engine's reviewer
    means nothing is open any more. A round whose brief was cut off (truncated) is the exception, and so is a
    round from another source (a code review).
  * The review brief is printed unpiped and in full: a Bash call that pipes `aidlc engine review-brief`
    (`| head`, `| tail`, `| grep`, …) or redirects its output is refused, and a brief whose table lists
    open findings without their `> R-NN Finding:` lines (a cut-off output) is not recorded as findings:
    the state stays "cut off" and refuses the questions, the gate and the reports until a complete brief
    has been printed.

Memory of answers (AI-DLC stage reviews): the engine keeps an Accepted finding "New" until the Unit is approved, so
every new brief lists it again. The answers (Accept, Reject, Fix) are kept per project + stage + Unit in
<state dir>/memory/, across rounds and sessions; a later brief's finding with the same id and the same text and place
and an answer of Accept or Reject is not asked again ("Already answered: R-07 (accepted)"); a Fix answered finding that
is still New is asked again. When nothing is left to ask, no question is asked. The memory is cleared when the
stage's approved report runs, when the Unit is released and by /review-findings:release.

Stop: a turn that ends on the findings summary without the Findings question (the summary was written, nothing asked)
is blocked once per round, so the developer is not made to answer twice. A Findings question for a round that already
has an answer (typed in chat or clicked) is refused: "The developer answered the findings question in chat: X."
The prompt hook ignores <system-reminder> blocks the harness puts in front of a typed answer.

A typed answer: when the Findings question comes back as "the user sent a message instead" and that message (or a
prompt sent while the question waits) is just one option ("accept", "fix all", "open in form", "form", ...), it is
recorded as that answer.

What it records (PostToolUse), from what the harness reports: the triage answer, the form the
agent wrote, a read that shows the form done, the engine's approved/rejected report. UserPromptSubmit
`/review-findings:release` clears the state. State: ~/.claude/review-findings/<session>.json
(REVIEW_FINDINGS_DIR). Fails open on malformed input, outside the sources above, and on any error in
PostToolUse/UserPromptSubmit. Standard library only.
"""

import contextlib
import datetime
import hashlib
import importlib.util
import json
import os
import re
import shlex
import sys
import tempfile
import time

try:
    import fcntl
except ImportError:  # no advisory locks: the unique temp file below still keeps writes whole
    fcntl = None

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPTS = os.path.realpath(os.path.join(HERE, "..", "scripts"))
sys.path.insert(0, SCRIPTS)
import artifact_tools  # noqa: E402  (a cloud session's artifact tools, read as the desktop ones)

EDIT_TOOLS = {"Edit", "MultiEdit", "Write", "NotebookEdit"}
GATE_LABELS = {"approve", "approve plan", "accept as-is"}
# `#12` names a pull request; the `#261006-demo-…` of a form link and a URL's `#fragment` do not.
PULL_REQUEST = re.compile(r"(?<![\w/.#-])#\d+(?![\w-])|/pull/\d+")
FORM_ID = re.compile(r"(?:-findings-|^code-review-)\d{8}t\d{4}$", re.I)
RELEASE_PROMPT = re.compile(r"^\s*/review-findings:release\b")
RESULTS_DONE = {"approved", "rejected", "accepted"}
LAUNCHERS = {"env", "exec", "nohup", "time", "command", "nice", "sudo"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
GIT_VALUE_OPTIONS = {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path"}
RELEASE = "(Blocked by the review-findings plugin. The developer can release it by typing /review-findings:release.)"


class Refusal(Exception):
    pass


def library():
    spec = importlib.util.spec_from_file_location("findings", os.path.join(SCRIPTS, "findings.py"))
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


F = library()


# ---------------------------------------------------------------- state

def state_dir():
    return F.state_dir()


def state_path(event):
    sid = re.sub(r"[^A-Za-z0-9_.-]", "_", str(event.get("session_id") or "default"))
    return os.path.join(state_dir(), sid + ".json")


def findings_path(event):
    """The pending findings as a findings document, for `findings.py summary|question|dialog|board --findings` (and
    `dialog --session`, which the mod runs)."""
    return F.session_findings(event.get("session_id"))


def load(event):
    """The session's state, None when there is none; a state that cannot be read refuses."""
    try:
        with open(state_path(event), encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise Refusal(f"the findings state of this session cannot be read ({exc})") from None
    return data if isinstance(data, dict) else None


def save(event, state):
    """Write the state whole: a temp file of its own, then an atomic replace."""
    os.makedirs(state_dir(), exist_ok=True)
    path = state_path(event)
    fd, tmp = tempfile.mkstemp(dir=state_dir(), prefix=os.path.basename(path) + ".", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(state, f, indent=1)
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(tmp)
        raise


@contextlib.contextmanager
def state_lock(event):
    """One hook at a time reads, changes and writes a session's state. Best effort."""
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


def drop(event):
    for path in (state_path(event), findings_path(event), state_path(event) + ".lock"):
        with contextlib.suppress(OSError):
            os.remove(path)


def pending_of(state):
    pend = (state or {}).get("pending")
    return pend if isinstance(pend, dict) else None


def project_dir(event):
    return os.environ.get("CLAUDE_PROJECT_DIR") or event.get("cwd") or os.getcwd()


def aidlc_project(event):
    return os.path.isdir(os.path.join(project_dir(event), "aidlc", "spaces"))


# ---------------------------------------------------------------- memory of answers

def memory_dir():
    return os.path.join(state_dir(), "memory")


def memory_key(event, stage, unit):
    return hashlib.sha1("\0".join((os.path.realpath(project_dir(event)), stage or "", unit or "")).encode()).hexdigest()[:20]


def memory_path(event, stage, unit):
    return os.path.join(memory_dir(), memory_key(event, stage, unit) + ".json")


def fingerprint(finding):
    text = norm(finding.get("where") or "") + "\0" + norm(finding.get("finding") or "")
    return hashlib.sha1(text.encode()).hexdigest()[:16]


def memory_load(event, stage, unit):
    try:
        with open(memory_path(event, stage, unit), encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    answers = data.get("answers") if isinstance(data, dict) else None
    return answers if isinstance(answers, dict) else {}


def remember(event, pend, picks):
    """Keep the developer's answers of a stage review: picks is {finding id: (answer, note)}, answer fix, accept or
    reject. Never raises: a memory that cannot be written only means the question is asked again."""
    if pend.get("source") != "aidlc" or not pend.get("stage"):
        return
    try:
        answers = memory_load(event, pend["stage"], pend.get("unit"))
        for f in pend.get("findings") or []:
            if f["id"] in picks:
                answer, note = picks[f["id"]]
                answers[f["id"]] = {"fp": fingerprint(f), "answer": answer, "note": note or ""}
        os.makedirs(memory_dir(), exist_ok=True)
        path = memory_path(event, pend["stage"], pend.get("unit"))
        fd, tmp = tempfile.mkstemp(dir=memory_dir(), prefix="m.", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump({"project": os.path.realpath(project_dir(event)), "stage": pend["stage"],
                       "unit": pend.get("unit") or "", "answers": answers}, fh, indent=1)
        os.replace(tmp, path)
    except OSError:
        pass


def forget(event, stage="", unit=""):
    """Clear the remembered answers of a stage (and Unit) of this project; an empty stage or unit matches any."""
    root = os.path.realpath(project_dir(event))
    try:
        names = os.listdir(memory_dir())
    except OSError:
        return
    for name in names:
        path = os.path.join(memory_dir(), name)
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        if isinstance(data, dict) and data.get("project") == root and (not stage or data.get("stage") == stage) \
                and (not unit or data.get("unit") == unit):
            with contextlib.suppress(OSError):
                os.remove(path)


def split_answered(event, doc):
    """Take the findings answered earlier (Accept or Reject, same id and same text and place) out of the document;
    they are kept under `carried`. Returns the document."""
    if doc.get("source") != "aidlc" or not doc.get("stage"):
        return doc
    known = memory_load(event, doc["stage"], doc.get("unit"))
    left, carried = [], []
    for f in doc["findings"]:
        got = known.get(f["id"])
        if isinstance(got, dict) and got.get("answer") in ("accept", "reject") and got.get("fp") == fingerprint(f):
            carried.append({"id": f["id"], "answer": got["answer"], "note": got.get("note", "")})
        else:
            left.append(f)
    doc["findings"], doc["carried"] = left, carried
    return doc


# ---------------------------------------------------------------- helpers copied from the pr-review flow guard

def questions_of(tool_input):
    qs = (tool_input or {}).get("questions")
    return [q for q in qs if isinstance(q, dict)] if isinstance(qs, list) else []


def norm(text):
    return re.sub(r"\s+", " ", str(text)).strip().strip('"').lower()


def labels(question):
    return {norm(o.get("label", "")) for o in question.get("options") or [] if isinstance(o, dict)}


def flat(response):
    if isinstance(response, str):
        return response
    if isinstance(response, list):
        return "\n".join(flat(r) for r in response)
    if isinstance(response, dict):
        if isinstance(response.get("text"), str):
            return response["text"]
        return json.dumps(response, ensure_ascii=False)
    return ""


def answers_of(response):
    """{question: answer} from an AskUserQuestion tool response (`answers`, or the text form)."""
    if isinstance(response, dict):
        ans = response.get("answers")
        if isinstance(ans, dict):
            return {str(q): (", ".join(map(str, a)) if isinstance(a, list) else str(a)) for q, a in ans.items()}
    text = flat(response)
    return {m.group(1): m.group(2) for m in re.finditer(r'"((?:[^"\\]|\\.)*)"="((?:[^"\\]|\\.)*)"', text)}


def payload(w):
    if isinstance(w.get("data"), dict):
        return w["data"]
    path = w.get("file_path")
    if path:
        try:
            with open(path, encoding="utf-8") as f:
                data = json.load(f)
            return data if isinstance(data, dict) else {}
        except (OSError, ValueError):
            return None  # unreadable: the caller treats an unknown payload as unsafe
    return {}


def writes_of(tool_input):
    """[(op, collection, doc_id, data or None, url)] for an ArtifactData write call."""
    action = (tool_input or {}).get("action")
    url = (tool_input or {}).get("url", "")
    if action == "batch":
        return [(w.get("op"), w.get("collection", ""), w.get("doc_id", ""), payload(w), url)
                for w in tool_input.get("writes") or [] if isinstance(w, dict)]
    if action in ("set", "update", "delete"):
        return [(action, tool_input.get("collection", ""), tool_input.get("doc_id", ""), payload(tool_input), url)]
    if action == "str_replace" and tool_input.get("cloud"):  # a cloud session's db_str_replace
        return [(action, tool_input.get("collection", ""), tool_input.get("doc_id", ""),
                 {str(tool_input.get("field", "")): tool_input.get("new_str", "")}, url)]
    return []


def bash_output(resp):
    if isinstance(resp, dict):
        return "\n".join(str(resp.get(k) or "") for k in ("stdout", "output"))
    return resp if isinstance(resp, str) else ""


def say(event_name, text):
    print(json.dumps({"hookSpecificOutput": {"hookEventName": event_name, "additionalContext": artifact_tools.for_cloud("review-findings: " + text)}}))


def refuse(why):
    print(artifact_tools.for_cloud(why + "\n" + RELEASE), file=sys.stderr)
    return 2


# ---------------------------------------------------------------- shell commands

def commands(command):
    """The simple commands of a shell command line as token lists, also inside `bash -c '…'`.
    Raises ValueError when the line cannot be split."""
    lex = shlex.shlex(str(command).replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    out, current = [], []
    for tok in list(lex) + [";"]:
        if tok and set(tok) <= set("&|;()"):
            if current:
                out.append(current)
            current = []
        else:
            current.append(tok)
    for seg in list(out):
        seg = strip_prefix(seg)
        if seg and os.path.basename(seg[0]) in SHELLS and "-c" in seg[1:-1]:
            out += commands(seg[seg.index("-c") + 1])
    return out


def strip_prefix(seg):
    """The command itself: without env assignments and launchers (`env`, `sudo`, `nohup`, …) in front."""
    while seg and (os.path.basename(seg[0]) in LAUNCHERS or re.fullmatch(r"[A-Za-z_]\w*=.*", seg[0], re.S)):
        seg = seg[1:]
        while seg and seg[0].startswith("-") and seg[0] != "-":
            seg = seg[1:]
    return seg


def aidlc_words(seg, words):
    """True when an `aidlc` command carries the words in order (`aidlc engine orchestrate report`)."""
    seg = strip_prefix(seg)
    at = next((i for i, tok in enumerate(seg) if os.path.basename(tok) == "aidlc"), None)
    if at is None:
        return False
    k = 0
    for tok in seg[at + 1:]:
        if k < len(words) and tok == words[k]:
            k += 1
    return k == len(words)


def option(seg, name):
    for i, tok in enumerate(seg):
        if tok == name and i + 1 < len(seg):
            return seg[i + 1]
        if tok.startswith(name + "="):
            return tok[len(name) + 1:]
    return ""


def git_subcommand(seg):
    seg = strip_prefix(seg)
    if not seg or os.path.basename(seg[0]) != "git":
        return ""
    i = 1
    while i < len(seg) and seg[i].startswith("-"):
        i += 2 if seg[i] in GIT_VALUE_OPTIONS else 1
    return seg[i] if i < len(seg) else ""


def reports_of(command):
    """[{stage, unit, result, reason}] for each `aidlc engine orchestrate report` in a command line."""
    try:
        segs = commands(command)
    except ValueError:  # an unbalanced quote: read the raw text rather than let the call through
        if not re.search(r"orchestrate\s+report\b", command):
            return []
        def raw(name):
            found = re.search(rf"--{name}[ =]+[\"']?([^\s\"']+)", command)
            return found.group(1) if found else ""
        reason = re.search(r"--reason[ =]+(.*)$", command, re.S)
        return [{"stage": raw("stage"), "unit": raw("unit"), "result": raw("result").lower(),
                 "reason": reason.group(1) if reason else ""}]
    return [{"stage": option(seg, "--stage"), "unit": option(seg, "--unit"), "result": option(seg, "--result").lower(),
             "reason": option(seg, "--reason")}
            for seg in segs if aidlc_words(seg, ["engine", "orchestrate", "report"])]


def briefs_of(command):
    """[{stage, unit}] for each `aidlc engine review-brief` in a command line."""
    try:
        segs = commands(command)
    except ValueError:
        return []
    return [{"stage": option(seg, "--stage"), "unit": option(seg, "--unit")}
            for seg in segs if aidlc_words(seg, ["engine", "review-brief"])]


def review_logs_of(command):
    """[{stage, unit, verdict}] for each `aidlc engine log review … --verdict V` in a command line."""
    try:
        segs = commands(command)
    except ValueError:
        return []
    return [{"stage": option(seg, "--stage"), "unit": option(seg, "--unit"), "verdict": option(seg, "--verdict").strip().lower()}
            for seg in segs if aidlc_words(seg, ["engine", "log", "review"]) and option(seg, "--verdict")]


def cut_briefs(command):
    """True when a `aidlc engine review-brief` in the command line has its output piped to another command or
    redirected to a file, so the hook (and the agent) would see only part of it, or none."""
    return any(cut_segments(command))


def cut_segments(command):
    lex = shlex.shlex(str(command).replace("\n", " ; "), posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    try:
        tokens = list(lex) + [";"]
    except ValueError:  # an unbalanced quote: read the raw text
        return [bool(re.search(r"review-brief\b[^;&\n]*\|(?!\|)", str(command)))]
    out, seg = [], []
    for tok in tokens:
        if tok and set(tok) <= set("&|;()"):
            seg_ = strip_prefix(seg)
            if aidlc_words(seg_, ["engine", "review-brief"]):
                redirected = any(t in (">", ">>", ">|", "&>", "&>>") and not (i and seg[i - 1] == "2")
                                 for i, t in enumerate(seg))
                out.append(tok in ("|", "|&") or redirected)
            elif seg_ and os.path.basename(seg_[0]) in SHELLS and "-c" in seg_[1:-1]:
                out += cut_segments(seg_[seg_.index("-c") + 1])
            seg = []
        else:
            seg.append(tok)
    return out


def git_writes(command):
    try:
        return any(git_subcommand(seg) in ("commit", "push") for seg in commands(command))
    except ValueError:
        return bool(re.search(r"\bgit\b.*\b(?:commit|push)\b", command))


def names_id(text, fid):
    return re.search(r"(?<![A-Za-z0-9-])" + re.escape(fid) + r"(?![0-9])", text or "") is not None


# ---------------------------------------------------------------- classification

def is_triage(question):
    return norm(question.get("header", "")) == "findings" and {"fix", "open in form"} <= labels(question)


def epoch_of(stamp):
    try:
        return datetime.datetime.fromisoformat(str(stamp).replace("Z", "+00:00")).timestamp()
    except (TypeError, ValueError):
        return None


def summary_sent(event, pend):
    """True when a message of the assistant, written since these findings were saved, shows their summary: it names
    the review ("Review findings", the stage) and carries a suggested action per open finding. Tool results, the
    developer's prompts, thinking and subagent transcripts do not count. An unreadable transcript counts as sent: the
    question is not held on what cannot be checked."""
    path = event.get("transcript_path")
    if not path:
        return True
    label = (pend.get("stage_name") or pend.get("stage") or "").lower() if pend.get("source") != "code-review" else ""
    since, total = pend.get("at"), len(pend.get("findings") or [])
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"assistant"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict) or entry.get("type") != "assistant" or entry.get("isSidechain"):
                    continue
                stamp = epoch_of(entry.get("timestamp"))
                if isinstance(since, (int, float)) and stamp is not None and stamp < since - 1:
                    continue
                content = (entry.get("message") or {}).get("content") if isinstance(entry.get("message"), dict) else None
                for block in content if isinstance(content, list) else [{"type": "text", "text": content}]:
                    text = str(block.get("text", "")) if isinstance(block, dict) and block.get("type") == "text" else ""
                    low = text.lower()
                    if "review findings" in low and (not label or label in low) and low.count("suggested") >= total:
                        return True
    except OSError:
        return True
    return False


SUMMARY_CAP = 4000


def transcript_since(event, pend):
    """(texts, bash_summary): the text blocks of the assistant's own messages written since these findings were saved,
    and whether a Bash call that ran `findings.py summary` was made in that time. Unreadable: ([], False)."""
    path, since = event.get("transcript_path"), pend.get("at")
    texts, ran = [], False
    if not path:
        return texts, ran
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"assistant"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict) or entry.get("type") != "assistant" or entry.get("isSidechain"):
                    continue
                stamp = epoch_of(entry.get("timestamp"))
                if isinstance(since, (int, float)) and stamp is not None and stamp < since - 1:
                    continue
                message = entry.get("message")
                content = message.get("content") if isinstance(message, dict) else None
                for block in content if isinstance(content, list) else []:
                    if not isinstance(block, dict):
                        continue
                    if block.get("type") == "text" and str(block.get("text", "")).strip():
                        texts.append(str(block["text"]))
                    elif block.get("type") == "tool_use" and block.get("name") == "Bash":
                        command = str((block.get("input") or {}).get("command", ""))
                        ran = ran or ("findings.py" in command and re.search(r"\bsummary\b", command) is not None)
    except OSError:
        pass
    return texts, ran


def summary_text(pend):
    """The summary as `findings.py summary` prints it, rendered from the saved findings file (which holds the titles the
    agent set, not the older ones of the pending state); "" when it cannot be rendered or would be too long."""
    try:
        text = F.summary(F.load_findings(pend.get("file")))
    except Exception:  # noqa: BLE001
        return ""
    return text if len(text) <= SUMMARY_CAP else ""


def summary_diagnosis(event, pend):
    """What the transcript shows about the summary, in words the agent can act on: why what it sent does not count."""
    texts, ran = transcript_since(event, pend)
    since = pend.get("at")
    when = (datetime.datetime.fromtimestamp(since).strftime("%H:%M:%S") if isinstance(since, (int, float)) else "")
    saved = f"Since the findings were saved{' at ' + when if when else ''}, "
    if not texts:
        ran_note = (" The summary you printed with `findings.py summary` in Bash is a tool result, which the developer "
                    "never sees." if ran else " A tool result and thinking are not seen by the developer.")
        return saved + "none of your messages had any text." + ran_note
    label = (pend.get("stage_name") or pend.get("stage") or "").lower() if pend.get("source") != "code-review" else ""
    total = len(pend.get("findings") or [])

    def score(text):
        low = text.lower()
        return ("review findings" in low) + (bool(label) and label in low) + min(low.count("suggested"), total) / (total or 1)

    best = max(texts, key=score)
    low = best.lower()
    missing = []
    if "review findings" not in low:
        missing.append('the "Review findings" heading')
    if label and label not in low:
        missing.append(f'the stage name "{pend.get("stage_name") or pend.get("stage")}"')
    if low.count("suggested") < total:
        missing.append(f'{total} "Suggested:" line{"s" if total != 1 else ""} (found {low.count("suggested")})')
    quote = " ".join(best.split())[:80]
    return (saved + f'the closest of your messages is "{quote}{"…" if len(" ".join(best.split())) > 80 else ""}", '
            "which is not the summary: it lacks " + ", ".join(missing or ["the summary's wording"]) + ".")


def bump_refusals(event):
    """Count one more refusal of the same pending set, in the state; returns the count."""
    with state_lock(event):
        try:
            state = load(event)
        except Refusal:
            return 1
        pend = pending_of(state)
        if pend is None:
            return 1
        pend["refused"] = int(pend.get("refused") or 0) + 1
        with contextlib.suppress(OSError):
            save(event, state)
        return pend["refused"]


def summary_refusal(event, pend):
    count = bump_refusals(event)
    command = f"python3 {os.path.join(SCRIPTS, 'findings.py')} summary --findings {pend.get('file') or '<the saved findings file>'}"
    text = summary_text(pend)
    titles = ("Write the missing titles first with `findings.py titles` (see the saved findings). "
              if missing_titles(pend) else "")
    body = (("Write this as the text of your next response, word for word, and call AskUserQuestion in that same "
             "response:\n\n" + text) if text else
            f"Run `{command}` and write its output as the text of your next response, word for word, and call "
            "AskUserQuestion in that same response.")
    return ("Refused again for the same reason: " if count > 1 else "") + (
        "The developer has not been shown the summary of the findings. " + summary_diagnosis(event, pend) + " "
        + titles + body + "\n\nThinking is not output and a tool result is not a message.")


def summary_flush_wait():
    try:
        return max(0.0, float(os.environ.get("REVIEW_FINDINGS_SUMMARY_WAIT", "3")))
    except ValueError:
        return 3.0


def call_written(event):
    """True when the transcript already holds this very tool call: the response that makes it is then on disk whole."""
    call_id, path = event.get("tool_use_id"), event.get("transcript_path")
    if not call_id or not path:
        return False
    try:
        with open(path, encoding="utf-8") as f:
            return any(call_id in line for line in f if '"tool_use"' in line)
    except OSError:
        return False


def wait_for_summary(event, pend):
    """summary_sent, tried again for a moment when the summary is missing. Claude Code writes the blocks of a response
    to the transcript as they stream, and the hook of a tool call can run before the text block of the same response
    (one entry per block, one message id) has reached the file; a summary sent in the response that asks the question
    would be refused for good. It waits for the text to land, and stops waiting once the question's own tool call is
    on disk."""
    deadline = time.time() + summary_flush_wait()
    while True:
        sent = summary_sent(event, pend)
        if sent or time.time() >= deadline or call_written(event):
            return sent
        time.sleep(0.2)


def is_gate(question):
    return (norm(question.get("header", "")) == "approval" and bool(labels(question) & GATE_LABELS)
            and not PULL_REQUEST.search(str(question.get("question", ""))))


def same_stage(pend, stage, unit):
    """True when a report is for the stage of the pending AI-DLC review."""
    if pend.get("source") != "aidlc":
        return False
    if pend.get("stage") and stage and pend["stage"] != stage:
        return False
    return not (pend.get("unit") and unit and pend["unit"] != unit)


def form_link(pend):
    form = pend.get("form") or {}
    return f"{form['url'].rstrip('/')}#{form['id']}" if form.get("url") else "<artifact url>#" + form.get("id", "")


def form_wait(pend):
    """Why the gate waits for the form, or None."""
    if pend.get("answer") != "form":
        return None
    form = pend.get("form")
    if not form:
        return ("The developer chose Open in form, so the findings are sorted in a form before the gate. Write the "
                "board with `findings.py board` and ask the form check (\"Look at the form and pick one from above: "
                "<artifact url>#<form id>\", header Form).")
    if not form.get("done"):
        return "Answer the form to continue: " + form_link(pend)
    if form.get("answers") is None:
        return (f"The form is done, but its answers have not been read. Read them with ArtifactData get of "
                f"forms/{form.get('id', '<id>')}.")
    return None


def answer_summary_on():
    """The plugin option `answerSummary` (userConfig, default true). Claude Code hands a plugin's options to its hook
    commands as CLAUDE_PLUGIN_OPTION_<name> environment variables; false/0/off/no turns the summary of the answers
    off, anything else (or unset) keeps it."""
    for name in ("CLAUDE_PLUGIN_OPTION_answerSummary", "CLAUDE_PLUGIN_OPTION_ANSWERSUMMARY",
                 "CLAUDE_PLUGIN_OPTION_ANSWER_SUMMARY"):
        value = os.environ.get(name)
        if value is not None:
            return value.strip().lower() not in ("false", "0", "off", "no")
    return True


def summary_wait(pend):
    """Why the next step waits for the summary of the developer's answers, or None: once Fix or Accept is answered in
    chat the agent prints it with `findings.py answers` and sends it as written. Answers from a done form need no
    summary: the developer wrote them in the form themselves."""
    if not pend.get("asked") or pend.get("summarized") or pend.get("answer") == "form" or not answer_summary_on():
        return None
    return ("Send the summary of the developer's answers first: run `python3 "
            f"{os.path.join(SCRIPTS, 'findings.py')} answers --findings {pend.get('file') or '<the saved findings file>'}` "
            "and send its output in chat exactly as printed (it starts \"" + F.ANSWERS_HEADING + "\"). Nothing is fixed, "
            "and the gate is not asked, before that.")


def form_fix_ids(pend):
    """The findings the developer put in the Fix box of a done form (a stage review), in order; [] otherwise."""
    form = pend.get("form") or {}
    if pend.get("answer") != "form" or not form.get("done") or pend.get("source") == "code-review":
        return []
    answers = form.get("answers") or {}
    return [f["id"] for f in pend.get("findings") or []
            if "fix" in ((answers.get(f["id"]) or {}).get("k") or [])]


REQUEST_CHANGES_NOW = ("Do not ask the Approval question: report rejected now, with --reason naming every Fix card by id "
                       "with its action items and the developer's note, and --reject-finding \"<review artifact "
                       "path>#R-NN=<note>\" for each Reject card. Then say in chat which findings go back for fixing.")


REVIEW_AGAIN = ("If the fixes are already made, run the next review pass: `aidlc engine log review --stage <stage> "
                "[--unit <unit>] --reviewer <reviewer> --iteration <N+1>`, dispatch the reviewer, then record its verdict with "
                "`aidlc engine log review … --iteration <N+1> --verdict READY` (or its real verdict): after READY the approved "
                "report goes through; otherwise report rejected as above. Never ask the developer to release unless both "
                "are impossible.")


def blocked(pend):
    """True while a code review's edits and commits wait: unanswered, the form not done, or the summary not sent."""
    return not pend.get("asked") or form_wait(pend) is not None or summary_wait(pend) is not None


def form_id_of(collection, doc_id):
    """The findings form a write belongs to (`forms/<id>` or `forms/<id>/questions/<qid>`), or ""."""
    if collection == "forms":
        form_id = doc_id
    elif str(collection).startswith("forms/"):
        form_id = collection.split("/")[1]
    else:
        return ""
    return form_id if FORM_ID.search(form_id or "") else ""


def sets_done(tool_input):
    """True when an ArtifactData write would mark a findings form done, or cannot be read to prove it does not."""
    for op, collection, doc_id, data, _ in writes_of(tool_input):
        if op != "delete" and form_id_of(collection, doc_id):
            if data is None or str(data.get("status", "")).lower() == "done":
                return True
    return False


# ---------------------------------------------------------------- PreToolUse

def guarded(tool, ti, command):
    """True for a call the guard may refuse; a call it cannot classify is let through."""
    try:
        if tool == "AskUserQuestion":
            return bool(questions_of(ti))
        if tool in EDIT_TOOLS:
            return True
        if tool == "Bash":
            return bool(reports_of(command) or git_writes(command))
        if tool == "ArtifactData":
            return any(form_id_of(w[1], w[2]) for w in writes_of(ti))
    except Exception:  # noqa: BLE001
        return False
    return False


def pre(event):
    tool, ti = event.get("tool_name"), event.get("tool_input") or {}
    command = ti.get("command", "") if tool == "Bash" else ""
    if tool == "Bash" and "review-brief" in command and aidlc_project(event):
        try:
            if cut_briefs(command):
                return refuse("The review brief must be printed unpiped and in full: this call pipes or redirects "
                              "`aidlc engine review-brief`, which cuts its per-finding detail off. Run the command "
                              "again as the only command, without `|` (head, tail, grep, …) or `>`.")
        except Exception:  # noqa: BLE001
            pass
    if not guarded(tool, ti, command):
        return 0
    try:
        state = load(event)
    except Refusal as why:
        return refuse(f"{why}, so this call cannot be checked.")
    pend = pending_of(state)
    if pend is None:
        return 0
    try:
        guard(event, tool, ti, command, pend)
    except Refusal as why:
        return refuse(str(why))
    return 0


def cut_off_text(pend):
    ids = ", ".join((pend.get("truncated") or {}).get("ids") or [])
    return (f"{F.CUT_OFF}. The brief listed open findings without their detail ({ids or 'no rows readable'}), so "
            "nothing is recorded: no question, no approval gate and no approved/rejected report goes on until a "
            "complete brief has been printed.")


def guard(event, tool, ti, command, pend):
    if pend.get("truncated"):
        if tool in ("AskUserQuestion", "ArtifactData") or any(
                rep["result"] in RESULTS_DONE and same_stage(pend, rep["stage"], rep["unit"])
                for rep in reports_of(command)):
            raise Refusal(cut_off_text(pend))
        return
    total, blocking = len(pend.get("findings") or []), pend.get("blocking", 0)
    if tool == "AskUserQuestion":
        qs = questions_of(ti)
        for q in qs:
            if is_triage(q):
                if blocking and "accept" in labels(q):
                    raise Refusal("Accept is offered only when no finding is blocking. "
                                  f"{blocking} of the {total} open findings block: ask with Fix and Open in form only.")
                if not blocking and "accept" not in labels(q):
                    raise Refusal("No finding is blocking, so the triage question offers Accept too: "
                                  "Fix, Accept, Open in form (in that order).")
        if not pend.get("asked"):
            if any(is_triage(q) for q in qs) and not wait_for_summary(event, pend):
                raise Refusal(summary_refusal(event, pend))
            if not all(is_triage(q) for q in qs):
                raise Refusal(
                    f"{total} review finding(s) are open and the developer has not been asked what to do with them. "
                    "Show the summary of the findings, then ask one AskUserQuestion, header \"Findings\", question "
                    f"\"{F.question_text(total, blocking)}\", options Fix"
                    f"{'' if blocking else ', Accept'}, Open in form. Nothing else comes before it.")
            return
        if any(is_triage(q) for q in qs) and pend.get("answer") in ("fix", "accept", "form"):
            word = {"fix": "Fix", "accept": "Accept", "form": "Open in form"}[pend["answer"]]
            raise Refusal(f"The developer answered the findings question in chat: {word}. Do not ask the Findings "
                          f"question; act on {word}.")
        why = form_wait(pend) or summary_wait(pend)
        if why and any(is_gate(q) for q in qs):
            raise Refusal(why)
        fixes = form_fix_ids(pend)
        if fixes and any(is_gate(q) for q in qs):
            raise Refusal(f"The developer marked {', '.join(fixes)} for Fix in the form, which already is Request Changes. "
                          + REQUEST_CHANGES_NOW + " " + REVIEW_AGAIN)
        return
    if tool in EDIT_TOOLS:
        if pend.get("source") == "code-review" and blocked(pend) and inside_project(event, ti):
            raise Refusal(blocked_text(pend))
        return
    if tool == "ArtifactData":
        if sets_done(ti):
            raise Refusal("A findings form is marked done only by the developer pressing Done in the page; an agent "
                          "never writes status done (and a write whose data cannot be read is refused).")
        return
    if git_writes(command) and pend.get("source") == "code-review" and blocked(pend):
        raise Refusal(blocked_text(pend))
    for rep in reports_of(command):
        if rep["result"] in RESULTS_DONE and same_stage(pend, rep["stage"], rep["unit"]):
            report_guard(pend, rep)


def inside_project(event, ti):
    """True unless the edit's path is outside the project (a scratch file cannot change the reviewed code)."""
    path = ti.get("file_path") or ti.get("notebook_path") or ""
    if not path:
        return True
    root = os.path.realpath(project_dir(event))
    target = os.path.realpath(os.path.join(event.get("cwd") or root, os.path.expanduser(path)))
    return target == root or target.startswith(root + os.sep)


def blocked_text(pend):
    if not pend.get("asked"):
        return ("The code review reported findings and the developer has not been asked what to do with them. Ask "
                "first (Fix / Accept / Open in form); edits and commits wait for the answer.")
    return form_wait(pend) or summary_wait(pend) or ""


def report_guard(pend, rep):
    ids = [f["id"] for f in pend.get("findings") or []]
    if not pend.get("asked"):
        raise Refusal("The developer has not been asked what to do with the open review findings "
                      f"({', '.join(ids)}). Ask the Findings question first.")
    why = form_wait(pend) or summary_wait(pend)
    if why:
        raise Refusal(why)
    fixes = form_fix_ids(pend)
    if rep["result"] != "rejected":
        if fixes:
            raise Refusal(f"The developer marked {', '.join(fixes)} for Fix in the form, so the stage is not approved. "
                          + REQUEST_CHANGES_NOW + " " + REVIEW_AGAIN)
        return
    if fixes:
        missing = [i for i in fixes if not names_id(rep["reason"], i)]
        if missing:
            raise Refusal("The rejected report's --reason names every finding the developer marked for Fix in the form, "
                          "with its action items. Missing: " + ", ".join(missing) + ".")
    elif pend.get("answer") == "fix":
        missing = [i for i in ids if not names_id(rep["reason"], i)]
        if missing:
            raise Refusal("The developer chose Fix, so the rejected report's --reason names every open finding with "
                          "its required action. Missing: " + ", ".join(missing) + ".")
    elif pend.get("answer") == "form" and ids and not any(names_id(rep["reason"], i) for i in ids):
        raise Refusal("The rejected report's --reason names the findings the developer sorted into Fix in the form "
                      "(by id, with the required action). It names none of: " + ", ".join(ids) + ".")


# ---------------------------------------------------------------- PostToolUse

def relevant(event):
    """True when the finished call can start, change or end the pending findings (so a call that cannot
    leaves no lock file behind in every project)."""
    tool, ti = event.get("tool_name"), event.get("tool_input") or {}
    name = str(tool or "")
    if name == "ReportFindings" or name.endswith("__ReportFindings"):
        return True
    if tool == "Bash":
        command = str(ti.get("command", ""))
        return ("review-brief" in command or "orchestrate" in command or "findings.py" in command or "release" in command
                or "log review" in command or re.search(r"\blog\s+review\b", command) is not None)
    return tool in ("AskUserQuestion", "ArtifactData") and os.path.exists(state_path(event))


def post(event):
    if not relevant(event):
        return 0
    with state_lock(event):
        try:
            state = load(event)
        except Refusal:
            state = None  # an unreadable state is rebuilt from the call that follows
        state = state or {}
        try:
            note = record(event, state)
        except Exception as exc:  # a marker that cannot be recorded stays unrecorded
            say("PostToolUse", f"the step could not be recorded ({exc!r}).")
            return 0
        if pending_of(state):
            save(event, state)
        else:
            drop(event)
        if note:
            say("PostToolUse", note)
    return 0


def record(event, state):
    """Record what the finished call proves; returns text for the agent, or None."""
    tool, ti, resp = event.get("tool_name"), event.get("tool_input") or {}, event.get("tool_response")
    name = str(tool or "")
    if name == "ReportFindings" or name.endswith("__ReportFindings"):
        return on_report(event, state, ti)
    if tool == "Bash":
        return on_bash(event, state, ti, resp)
    if tool == "AskUserQuestion":
        return on_answers(event, state, ti, resp)
    if tool == "ArtifactData":
        return on_data(event, state, ti, resp)
    return None


def signature(pend):
    return [(f["id"], f.get("where"), f.get("finding")) for f in pend.get("findings") or []]


def adopt(event, state, doc):
    """Make the document's findings the pending ones; an unchanged set keeps its answer."""
    open_ = doc["findings"]
    pend = {"source": doc["source"], "stage": doc.get("stage", ""), "unit": doc.get("unit", ""),
            "stage_name": doc.get("stage_name", ""), "artifact": doc.get("artifact", ""), "findings": open_,
            "blocking": sum(1 for f in open_ if f.get("blocking")), "open": len(open_), "at": time.time(),
            "asked": False, "answer": None, "form": None, "summarized": False, "file": findings_path(event)}
    old = pending_of(state)
    if old and old.get("source") == pend["source"] and old.get("stage") == pend["stage"] \
            and old.get("unit") == pend["unit"] and signature(old) == signature(pend):
        for key in ("asked", "answer", "form", "summarized"):
            pend[key] = old.get(key)
    state["pending"] = pend
    os.makedirs(state_dir(), exist_ok=True)
    with open(findings_path(event), "w", encoding="utf-8") as f:
        json.dump(doc, f, indent=1, ensure_ascii=False)
    return pend


def missing_titles(pend):
    """The ids of the saved findings that have no short title yet; none when the file cannot be read."""
    try:
        return F.needs_title(F.load_findings(pend.get("file"))) if pend.get("file") else []
    except (OSError, ValueError):
        return []


def title_note(event, doc):
    """A sentence telling the agent to write the card titles first, when some findings have none yet."""
    missing = F.needs_title(doc)
    if not missing:
        return ""
    return (f" Before the summary and the board, write a short title for {', '.join(missing)}: `python3 "
            f"{os.path.join(SCRIPTS, 'findings.py')} titles --findings {findings_path(event)} --set '{{\"<id>\": \"<title>\"}}'` "
            f"(at most {F.TITLE_TARGET} characters, {F.TITLE_LIMIT} at the most, a whole phrase, balanced backticks, no \"…\"; "
            "a Haiku subagent can write them when there are many; a refused title says what to fix: write it again), "
            "then print the summary again with `summary`.")


def instruction(event, doc, pend):
    total, blocking = pend["open"], pend["blocking"]
    options = "Fix, Open in form" if blocking else "Fix, Accept, Open in form"
    label = "code review" if doc["source"] == "code-review" else (doc.get("stage_name") or doc.get("stage") or "review")
    return (
        f"{total} finding(s) of the {label} are open ({blocking} blocking). Show this summary in chat (the output of `summary` is a tool result: copy it into your reply text), then ask "
        f"with AskUserQuestion, header \"Findings\": \"{F.question_text(total, blocking)}\" with the options "
        f"{options} (in that order{'' if blocking else '; Accept is offered because nothing blocks'}). Nothing "
        "else comes before that question: the hook refuses every other question, the approval gate and the "
        f"approved/rejected report (code review: edits and commits) until it is answered. The findings are saved in "
        f"{findings_path(event)} (`python3 {os.path.join(SCRIPTS, 'findings.py')} question|summary|board "
        f"--findings <that file>`).{title_note(event, doc)}\n\n" + F.summary(doc))


def on_report(event, state, ti):
    doc = F.parse_report({"findings": ti.get("findings")}) if isinstance(ti.get("findings"), list) else None
    if not doc or not doc["findings"]:
        if (pending_of(state) or {}).get("source") == "code-review":
            state["pending"] = None
        return None
    return instruction(event, doc, adopt(event, state, doc))


def answers_commands(command):
    """True when the command line runs `findings.py answers`."""
    try:
        return any(any(os.path.basename(t) == "findings.py" for t in seg) and "answers" in seg for seg in commands(command))
    except ValueError:
        return False


def on_summary(state, resp):
    """The summary of the developer's answers was printed: check it covers every open finding with the recorded
    answer, then let the next step go (a code review's pending findings end here)."""
    pend = pending_of(state)
    if pend is None or not pend.get("asked") or form_wait(pend) is not None:
        return None
    text = bash_output(resp)
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines or lines[0].strip() != F.ANSWERS_HEADING:
        return None
    got = dict(re.findall(r"^### (\S+): (Fix|Accept|Reject)\s*$", text, re.M))
    ids = [f["id"] for f in pend.get("findings") or []]
    want = {"fix": "Fix", "accept": "Accept"}.get(pend.get("answer"))
    answers = (pend.get("form") or {}).get("answers") or {}
    wrong = [i for i in ids if i not in got
             or (want and got[i] != want)
             or (not want and isinstance(answers.get(i), dict) and (answers[i].get("k") or [""])[0] != got[i].lower())]
    if wrong:
        return ("this summary does not match the recorded answers (" + ", ".join(wrong) + "). Run `findings.py answers "
                "--findings <the saved findings file>` with no other arguments and send its output as printed.")
    pend["summarized"] = True
    if pend.get("source") == "code-review":
        state["pending"] = None
        return ("send the summary above in chat exactly as printed, then act on it: Fix items now, Accept carried, "
                "Reject listed with the note.")
    return ("send the summary above in chat exactly as printed, then present the gate. Request Changes carries the Fix "
            "findings (by id, with their action items) in --reason, and each Reject as --reject-finding \"<review "
            "artifact path>#R-NN=<note>\".")


def on_bash(event, state, ti, resp):
    command = ti.get("command", "")
    if answers_commands(command):
        return on_summary(state, resp)
    if not aidlc_project(event):
        return None
    for seg in bash_segments(command):
        if aidlc_words(seg, ["unit", "release"]):
            forget(event, unit=seg[-1] if not seg[-1].startswith("-") else "")
    for rep in reports_of(command):
        if rep["result"] in ("approved", "accepted") and rep["stage"]:
            forget(event, rep["stage"], rep["unit"])
        pend = pending_of(state)
        if pend and rep["result"] in RESULTS_DONE and same_stage(pend, rep["stage"], rep["unit"]):
            state["pending"] = None
            return None
    text = bash_output(resp)
    if "REVIEW_COMPLETED" in text:
        for log in review_logs_of(command):
            pend = pending_of(state)
            if pend and not pend.get("truncated") and log["verdict"] == "ready" \
                    and pend.get("source") == "aidlc" and pend.get("stage") == log["stage"] \
                    and (pend.get("unit") or "") == log["unit"]:
                state["pending"] = None  # the findings were fixed in place and a later pass of this review came back READY
                return (f"the {log['stage']} review came back READY after the findings were picked, so "
                        f"{ids_text(pend)} are settled. Present the gate; the approved report goes through.")
    for brief in briefs_of(command):
        if "**Stage:**" not in text and "| ID |" not in text:
            continue
        doc = F.parse_brief(text, brief["stage"])
        doc["unit"] = brief["unit"]
        pend = pending_of(state)
        if not doc["findings"]:
            if pend and same_stage(pend, doc["stage"], doc["unit"]):
                state["pending"] = None
            return None
        if F.unfilled(doc):
            return cut_off(event, state, doc, brief)
        doc = split_answered(event, doc)
        if not doc["findings"]:  # every open finding was answered in an earlier round: nothing to ask
            if pend and same_stage(pend, doc["stage"], doc["unit"]):
                state["pending"] = None
            return (f"{F.answered_line(doc)}. The engine still lists them as New until the Unit is approved; there is "
                    "nothing new to ask. Do not ask the Findings question: go on with the gate (on Approve the engine "
                    "records them as accepted risks). Say in the completion message that these findings were answered earlier.")
        return instruction(event, doc, adopt(event, state, doc))
    return None


def bash_segments(command):
    try:
        return commands(command)
    except ValueError:
        return []


def cut_off(event, state, doc, brief):
    """A brief whose open findings have no detail lines was cut off (piped through head/tail/grep): record
    that, not the findings, so the next step is refused until a complete brief arrives."""
    old = pending_of(state)
    if old and not old.get("truncated") and same_stage(old, doc["stage"], doc["unit"]):
        return ("this output of the review brief is cut off and was ignored; the findings recorded before stand. "
                + F.CUT_OFF + ".")
    open_ = doc["findings"]
    state["pending"] = {"source": "aidlc", "stage": doc.get("stage", ""), "unit": doc.get("unit", ""),
                        "stage_name": doc.get("stage_name", ""), "artifact": doc.get("artifact", ""),
                        "findings": open_, "blocking": sum(1 for f in open_ if f.get("blocking")), "open": len(open_),
                        "at": time.time(), "asked": False, "answer": None, "form": None,
                        "truncated": {"ids": F.unfilled(doc)}}
    with contextlib.suppress(OSError):
        os.remove(findings_path(event))
    return cut_off_text(state["pending"]) + " Do not show a findings summary from it."


def choice_of(answer):
    return {"fix": "fix", "accept": "accept", "open in form": "form"}.get(norm(answer))


TYPED_ANSWERS = {"accept": "Accept", "accept all": "Accept", "accept them": "Accept", "accept them all": "Accept",
                 "fix": "Fix", "fix all": "Fix", "fix them": "Fix", "fix them all": "Fix",
                 "open in form": "Open in form", "form": "Open in form", "open form": "Open in form"}
NOT_ANSWERED = "[user did not answer"


REMINDERS = re.compile(r"<system-reminder>.*?</system-reminder>", re.S)


def typed_choice(text):
    """The option a short message names ("Accept all." -> Accept), or None for anything longer or ambiguous. The
    harness may put <system-reminder> blocks in front of what the developer typed: they are not part of the answer."""
    text = REMINDERS.sub(" ", str(text or ""))
    return TYPED_ANSWERS.get(re.sub(r"\s+", " ", re.sub(r"[^\w\s]", " ", text.lower())).strip())


def last_prompt(event):
    """The text of the developer's latest message in the session transcript, "" when it cannot be read."""
    path, last = event.get("transcript_path"), ""
    if not path:
        return last
    try:
        with open(path, encoding="utf-8") as f:
            for line in f:
                if '"user"' not in line:
                    continue
                try:
                    entry = json.loads(line)
                except ValueError:
                    continue
                if not isinstance(entry, dict) or entry.get("type") != "user" or entry.get("isSidechain") or entry.get("isMeta"):
                    continue
                message = entry.get("message")
                content = message.get("content") if isinstance(message, dict) else None
                if isinstance(content, list):
                    content = "\n".join(str(b.get("text", "")) for b in content if isinstance(b, dict) and b.get("type") == "text")
                if isinstance(content, str) and content.strip():
                    last = content
    except OSError:
        pass
    return last


def on_answers(event, state, ti, resp):
    pend = pending_of(state)
    if pend is None or pend.get("truncated"):
        return None
    answers = answers_of(resp)
    asked = questions_of(ti)
    notes = []
    for q in asked:
        triage, gate = is_triage(q), is_gate(q)
        if not (triage or gate):
            continue
        if not answers:
            if triage:
                notes.append("the answer could not be read from the question's result, so no step is recorded. Ask "
                             "the question again.")
            continue
        answer = next((a for k, a in answers.items() if norm(k) == norm(q.get("question", ""))), None)
        if answer is None:
            continue
        if triage:
            if str(answer).strip().lower().startswith(NOT_ANSWERED):
                typed = typed_choice(last_prompt(event))
                if pend.get("asked") and pend.get("answer"):
                    notes.append("the answer to the Findings question is already recorded; nothing to ask again.")
                    continue
                if typed:
                    notes.append(f"the developer typed \"{typed}\" in chat instead of clicking; recorded as {typed}. "
                                 + on_triage(event, state, pend, typed))
                    continue
            notes.append(on_triage(event, state, pend, answer))
        elif pend.get("asked"):
            notes.append(on_gate_answer(pend, answer))
    return " ".join(n for n in notes if n) or None


def ids_text(pend):
    return ", ".join(f["id"] for f in pend.get("findings") or [])


def on_triage(event, state, pend, answer):
    choice = choice_of(answer)
    if choice is None:
        return (f"the answer \"{str(answer).strip()[:120]}\" is not one of the options, so nothing is decided yet. "
                "Ask in chat what the developer wants for the findings, or ask the Findings question again; until "
                "it is answered, every other step stays refused.")
    if choice == "accept" and pend.get("blocking"):
        return "Accept is not allowed while a finding is blocking, so nothing is decided. Ask the question again."
    code = pend.get("source") == "code-review"
    pend["asked"], pend["answer"] = True, choice
    if choice in ("fix", "accept"):
        remember(event, pend, {f["id"]: (choice, "") for f in pend.get("findings") or []})
    first = (summary_wait(pend) or "") + " "
    if choice in ("fix", "accept") and not answer_summary_on():
        # answerSummary is off: the answer settles as it would after the summary, with nothing printed first
        pend["summarized"] = True
        first = "No summary of the answers is sent (the answerSummary option is off): act on the answer now."
        if code:
            state["pending"] = None
    if choice == "fix":
        if code:
            return (f"the developer chose Fix. {first}Then apply the fixes (the --fix flow) and say what changed, finding "
                    "by finding.")
        return (f"the developer chose Fix for {ids_text(pend)}. {first}Then present the gate as the protocol requires (the "
                "awaiting-approval report may already be done); do NOT edit the reviewed documents before the gate, "
                "the engine's review-freeze refuses it. Say in the completion message that Request Changes carries "
                "these findings. When the developer picks Request Changes, the --reason names every one of them "
                f"({ids_text(pend)}) with its required action; the hook refuses a rejected report that misses an id.")
    if choice == "accept":
        if code:
            return f"the developer chose Accept. {first}Then go on; no fix."
        return (f"the developer chose Accept. {first}Then present the gate; on Approve the engine records every open finding as "
                "Accepted risk by itself. Say in the completion message that these findings are carried as accepted.")
    where = "the question-forms artifact (AI-DLC question forms)"
    return (f"the developer chose Open in form. Write a BOARD form in {where}: run `python3 "
            f"{os.path.join(SCRIPTS, 'findings.py')} board --findings <the saved findings file> --out <scratch dir>` "
            "and write the resulting writes.json with one ArtifactData batch, then ask the form check (header Form, "
            "\"Look at the form and pick one from above: <artifact url>#<form id>\", options Saved in the form / "
            "Something is wrong in the form). The gate"
            + ("" if not code else " and every edit or commit")
            + " waits until forms/<id> reads status done (read it with ArtifactData get or query; you never write "
            "done). The answers come from the form, so no summary of them is sent in chat.")


def on_gate_answer(pend, answer):
    a = norm(answer)
    ids = ids_text(pend)
    if "request changes" in a:
        if pend.get("answer") == "fix":
            return f"Request Changes after Fix: name every finding in --reason with its required action: {ids}."
        if pend.get("answer") == "form":
            return (f"Request Changes after the form: read forms/{(pend.get('form') or {}).get('id', '<id>')} (ArtifactData "
                    f"get); name every card in the Fix box by id with its required action in --reason (open ids: {ids}), "
                    "and add --reject-finding \"<review artifact path>#R-NN=<note>\" for each card in Reject.")
        return "Request Changes: put the developer's feedback and the open finding ids (" + ids + ") in --reason."
    if a in GATE_LABELS:
        return ("the developer approved with open findings: the engine records them as Accepted risk. Carry on with "
                "the approved report as the protocol says.")
    return None


def on_data(event, state, ti, resp):
    pend = pending_of(state)
    if pend is None:
        return None
    url = (ti.get("url") or "").rstrip("/")
    for op, collection, doc_id, _data, _ in writes_of(ti):
        if op in ("set", "update") and collection == "forms" and form_id_of(collection, doc_id):
            form = pend.get("form")
            if form and form.get("id") == doc_id:
                form["done"] = False  # a changed form is open again
            else:
                pend["form"] = {"id": doc_id, "url": url, "done": False}
    form = pend.get("form")
    if not form:
        return None
    if isinstance(resp, dict) and resp.get("cloud_unread"):  # a cloud answer without the whole form says nothing about it
        if ti.get("collection") != "forms" or ti.get("doc_id") != form["id"]:
            return None
        return (f"the answer did not hold the whole form {form['id']}. Read it again: check the path, and when the answer has a "
                "nextCursor, use db_get with as_file: true.")
    text = flat(resp)
    action, listed = ti.get("action"), re.search(r'"id"\s*:\s*"' + re.escape(form["id"]) + r'"', text) is not None
    done = False
    if action == "get" and ti.get("collection") == "forms" and ti.get("doc_id") == form["id"]:
        done = re.search(r'"status"\s*:\s*"done"', text) is not None
    elif action == "query" and ti.get("collection") == "forms":
        where = (ti.get("query") or {}).get("where") or []
        done = listed and any(isinstance(c, list) and len(c) == 3 and c[0] == "status" and c[1] in ("eq", "==")
                              and c[2] == "done" for c in where)
    else:
        return None
    if not done:
        return f"the form {form_link(pend)} is not marked Done. Tell the developer to press Done in it, then read it again."
    form["done"] = True
    found = F.answers_in(resp if not isinstance(resp, str) else text)
    if found is None and action == "query":
        found = F.answers_in(text)
    if found is not None:
        form["answers"] = {k: {"k": v.get("k") or [], "note": v.get("note") or ""} for k, v in found.items()
                           if isinstance(v, dict)}
    else:
        return (f"the form {form['id']} is done, but its answers were not in this result. Read it with ArtifactData get "
                f"of forms/{form['id']}: the next steps use them.")
    remember(event, pend, {i: (v["k"][0], v.get("note")) for i, v in form["answers"].items()
                           if v.get("k") and v["k"][0] in ("fix", "accept", "reject")})
    if pend.get("source") == "code-review":
        state["pending"] = None  # the developer's answers are in the form: nothing more to wait for
        return (f"the form {form['id']} is done. Fix cards are fixed now; Accept cards are "
                "carried; Reject cards are listed with the note.")
    fixes = form_fix_ids(pend)
    if fixes:
        return (f"the form {form['id']} is done and the developer marked {', '.join(fixes)} for Fix: that is Request "
                f"Changes. {REQUEST_CHANGES_NOW}")
    return (f"the form {form['id']} is done with nothing marked for Fix. Present the gate; Accept cards are recorded as "
            "accepted risks on Approve. A Request Changes there carries each Reject card as --reject-finding "
            "\"<review artifact path>#R-NN=<note>\".")


# ---------------------------------------------------------------- UserPromptSubmit

def prompt(event):
    text = (event.get("prompt") or "").strip()
    if RELEASE_PROMPT.match(text):
        with state_lock(event):
            drop(event)
            forget(event)
        say("UserPromptSubmit", "findings guard state cleared for this session.")
        return 0
    typed = typed_choice(text)
    if typed and os.path.exists(state_path(event)):
        with state_lock(event):
            try:
                state = load(event)
            except Refusal:
                return 0
            pend = pending_of(state)
            if pend and not pend.get("truncated") and not pend.get("asked") and summary_sent(event, pend):
                note = on_triage(event, state, pend, typed)
                if pend.get("asked"):
                    save(event, state)
                    say("UserPromptSubmit", f"The developer answered the findings question in chat: {typed}. Do not ask "
                                            f"the Findings question; act on {typed}. {note}")
    return 0


def stop(event):
    """A turn that ends on the findings summary without the Findings question makes the developer answer twice
    (the typed answer comes after the turn ended). Block the end of such a turn once per round."""
    if not os.path.exists(state_path(event)) or not event.get("transcript_path"):
        return 0
    with state_lock(event):
        try:
            state = load(event)
        except Refusal:
            return 0
        pend = pending_of(state)
        if not pend or pend.get("truncated") or pend.get("asked") or pend.get("stop_blocked") \
                or not summary_sent(event, pend):
            return 0
        pend["stop_blocked"] = True
        save(event, state)
    print(json.dumps({"decision": "block", "reason": "review-findings: Ask the Findings question now with "
                      "AskUserQuestion (metadata.source review-findings), in this same turn: the summary alone ends "
                      "the turn and the developer has to answer twice."}))
    return 0


OWNER_FRESH_DAYS = 7  # approval-gates refreshes its owner file at least hourly while it runs


def approval_gates_handles(event):
    """True when the approval-gates plugin (1.22.0 and later) handles the AI-DLC findings of this project: its hook
    refreshes <its state dir>/findings-owner.json while it runs. A file older than a week means it is gone."""
    if not aidlc_project(event):
        return False
    folder = os.environ.get("APPROVAL_GATES_DIR") or os.path.join(os.path.expanduser("~"), ".claude", "approval-gates")
    try:
        return time.time() - os.path.getmtime(os.path.join(folder, "findings-owner.json")) < OWNER_FRESH_DAYS * 86400
    except OSError:
        return False


def steps_aside(event):
    """This plugin is deprecated for AI-DLC findings: when approval-gates handles them, it does nothing for them (and
    drops a round of them it still holds). A code review (ReportFindings) still goes through here."""
    name = str(event.get("tool_name") or "")
    if name == "ReportFindings" or name.endswith("__ReportFindings") or not approval_gates_handles(event):
        return False
    command = str((event.get("tool_input") or {}).get("command", "")) if name == "Bash" else ""
    if "review-brief" in command or re.search(r"\blog\s+review\b", command):
        return True  # an AI-DLC review is approval-gates' even while a code review waits here
    if not os.path.exists(state_path(event)):
        return True
    with state_lock(event):
        try:
            pend = pending_of(load(event))
        except Refusal:
            pend = None
        if pend and pend.get("source") == "code-review":
            return False
        drop(event)
    return True


def main():
    try:
        event = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(event, dict):
        return 0
    event = artifact_tools.desktop(event)
    name = event.get("hook_event_name")
    try:
        if name != "UserPromptSubmit" and steps_aside(event):
            return 0
        if name == "PreToolUse":
            return pre(event)
        if name == "PostToolUse":
            return post(event)
        if name == "UserPromptSubmit":
            return prompt(event)
        if name == "Stop":
            return stop(event)
    except Refusal as why:
        return refuse(str(why)) if name == "PreToolUse" else 0
    except Exception as exc:  # fail closed on a guarded call that reached the checks
        if name == "PreToolUse":
            return refuse(f"internal error ({exc!r}).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
