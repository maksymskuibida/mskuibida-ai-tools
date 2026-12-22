# unit-claim

Before a team AI-DLC Unit is taken (AI-DLC 2.12.0) or claimed (older engines), you choose which per-Unit stages it runs and how it is approved. You choose in
one dialog, with a recommendation for each stage shown above it.

The agent opens the dialog, and the plugin's mod fills it in:

- **Above the dialog**: suggested design stages. A model (Sonnet by default) reads the Unit's entry in
  `unit-of-work.md`, its stories and each stage's own `condition:` from the project's stage graph. It splits the stages
  into **Recommended stages** and **Skip these**, with a reason under each.
- **Stages**: "Suggested stages", "All four stages" (or "All N stages" when the project has its own), or type your own
  under Other.
- **Rhythm**: the rhythms the project's pinned engine accepts (`aidlc unit claim --help`): today `unit-end` (one plan
  page before the code and one page at the end, through the approval-gates plugin) and `per-stage` (an approval after
  every stage). No default is picked for you.

What you type under Other is read by a second model (Haiku by default), so typos and short forms work ("funtional
desgn, nfr reqs", "infra", "per stag"). An answer that names something that isn't a stage or rhythm, or names a stage
twice, is refused. The refusal and a suggestion of what you probably meant are shown above the same two questions,
asked again.

## Taking a Unit (AI-DLC 2.12.0)

In 2.12.0 a session takes a Unit from the lead's plan: `aidlc engine unit take <unit> --plan <id> --from <address>`. A take has
no rhythm or stage flag and starts the build with the lead's settings. So the plugin works in two steps:

1. **Before the take**, the dialog, as above. The Unit's entry and stories are read from the lead's shared plan, and only the
   stages that plan gives its Units are offered (just the rhythm, when it starts Units at the code).
2. **After the take**, the hook names the engine's own commands that bring this Unit's build to your choice:
   `state set-construction-iteration` and `set-construction-checkpoints` for the rhythm, `recompose --skip` for the left-out
   stages ahead, and a skip report for the one the build is at. `aidlc engine orchestrate next` is refused until the build
   matches. The lead's plan and the other Units are untouched.

Taking a Unit whose build is already in the checkout, or that you already hold, carries that build on: nothing is asked, and it
keeps its rhythm and stages. A `unit claim` that 2.12.0 answers as a take is handled as one.

## Claiming a Unit (older engines)

The Unit is then claimed with `--rhythm <your choice> --skip-stages <the stages you left out>`. The claim itself
skips those stages **for that Unit only**, and the Unit starts at its first stage that runs. This needs AI-DLC engine
2.11.2-preview.20261026.101 or later. The plugin reads the claim's usage line from the project's own harness
(`.claude/tools/aidlc-unit.ts`) to tell. On an older engine the Unit is claimed with `--rhythm` alone, and each
left-out stage is skipped when the engine's directive reaches it:

```
aidlc engine orchestrate report --stage <slug> --unit <unit> --result skipped --reason "the person asked to skip it at claim"
```

## The stages come from the project's stage graph

The dialog lists the per-Unit stages of the project's own stage graph (`.claude/tools/data/stage-graph.json`): the
stages with `for_each: "unit-of-work"`, except code-generation, in the graph's order. A stage a plugin adds to the
project (say a `demo-assessment` stage that runs right after Code Generation) is listed with the graph's name, and its
reason is the first sentence of its `condition`, shortened. The four known design stages keep their wording, and the
recommendation for them is the same as before. A custom stage with `execution: ALWAYS` is offered too: the engine's
`claim --skip-stages` takes any per-Unit stage but code-generation, so the dialog follows it, and the recommender is
told the stage runs for every Unit unless left out. Without a graph (or one with no per-Unit stage) the dialog is
today's four design stages. The answer keeps the stages it was asked about, so the claim leaves out exactly those.

If you pick NFR Design without NFR Requirements, NFR Requirements is added back, and the agent tells you in one line.
Nothing is saved across Units or claims: every claim asks. Your answer is used by the claim it was given for; once that
claim goes through, the answer is marked used, and claiming the same Unit again later (after a release, or from another
session) shows the dialog again.

```
hooks/register.tsx           the mod: the dialog's questions, the recommendation above it, reading typed answers, recording
hooks/claim_guard.py         the guard (PreToolUse, PostToolUse, UserPromptSubmit)
hooks/hooks.json             registers both
scripts/claim_choice.py      the stage conditions, the Unit's brief, the plain dialog, the recorded answer, what the engine takes, a claim's flags, a take's commands
skills/unit-claim/SKILL.md   the procedure the agent follows before a claim
```

## How the dialog is opened

A mod can ask only one question at a time on its own (`$.ui.ask`); `AskUserQuestion` is the model's. So the agent
calls `AskUserQuestion` with `metadata.source` set to `unit-claim:<unit>` and the plain questions
`claim_choice.py questions` prints. The mod catches that call, puts its own two questions in, and draws the recommendation (or a refusal) above the dialog. Once you have
answered, it records the answer with `claim_choice.py record` and adds one line for the agent: either recorded and
claim with `--rhythm`, or refused and ask again. Nothing reads the session transcript.

**Where the mod's drawing does not appear** (it can happen in a Claude cloud session), the dialog still works:

- **The mod runs, nothing is drawn above**: the reasons are in the "Suggested stages" option, and a refusal is in the question
  it is about. If no model can be reached, the options are "All four stages" and "No design stages", and exact names typed under
  Other are read without a model.
- **The mod does not run**: you answer the plain questions (pick the stages, pick the rhythm), and the hook records them.

## What the hook refuses

- **The take**: `aidlc engine unit take <unit>` until that Unit has a recorded answer, unless it carries on a build. After it,
  `aidlc engine orchestrate next` and `continue` until the build matches the answer.
- **The claim**: `aidlc unit claim <unit>`, `aidlc --claim <unit>`, or `aidlc-unit.ts claim <unit>`. It is refused
  until that Unit has a recorded answer, and also when its `--rhythm` or `--skip-stages` differs from the answer (an
  engine without `--skip-stages` takes `--rhythm` alone). The refusal
  tells the agent how to open the dialog.
- **Recording an answer by the agent**: `claim_choice.py record` from Bash, and writing an answer file by hand. An
  answer is recorded only by the mod or the hook, after you answer.
- **`aidlc engine state unit start`** of a stage the choice leaves out for that Unit. The refusal names the skip
  report to run instead.
- **A claim whose Unit can't be read**, such as options before the Unit that the hook doesn't know.

The hook does nothing outside an AI-DLC project (no `aidlc/spaces`). It never fails an after-call or prompt hook.
The answer of each Unit is kept in `~/.claude/plugins/data/unit-claim/answers/<project>/<intent>/<unit>.json`, the
project being the main checkout, so a git worktree and its main checkout share one answer. `UNIT_CLAIM_DIR` changes
that folder; the tests use it. An answer given while no intent is active sits under `no-intent`; once an intent is
active it is still found (if no claim has used it) and moves into the intent's folder when its claim goes through.

## Settings

| Setting | Default | What it does |
|---|---|---|
| Recommendation model (`recommendModel`) | `claude-sonnet-5-5` | Writes the run or skip recommendation and a reason per stage |
| Answer resolver model (`resolveModel`) | `claude-haiku-5-5` | Reads stage names or a rhythm you typed under Other |

## Install

```bash
claude plugin marketplace add maksymskuibida/mskuibida-ai-tools
claude plugin install unit-claim@mskuibida-tooling
```

The recommendation needs a Claude Code build that loads plugin mods (`"modules"` in `hooks/hooks.json`). Without the mod you get
the plain questions, with each stage's condition but no recommendation.

## Pairs with

- **approval-gates**: under `unit-end`, it builds the plan page and the unit-end page.
- **story-points**: it checks that a Unit is estimated before it is claimed.

## Tests

```bash
python3 -m unittest discover -s plugins/unit-claim/tests
claude plugin test plugins/unit-claim
```

The first covers the hook and the script, with the Python 3 standard library only. The second runs the mod's tests
(`tests/dialog.test.ts`) against the engine, with the dialog, the processes and the two models stood in for.

Before 2.12.0 the engine ignores `--help`/`-h` on `unit claim <unit>` and claims for real, so the hook checks such a command like any claim; read the help with `aidlc unit claim --help` (no Unit). A claim that went through with a rhythm or skipped stages other than the chosen ones is flagged after the fact.

The Unit is read from the claim's own arguments: shell redirections (`2>&1`, `> file`, `&>log`) are dropped before the command is read, and `--user-input <text>` (the reason for `--reopen`) is a value option, so its text is never taken for the Unit.
