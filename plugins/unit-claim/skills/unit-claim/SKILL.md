---
name: unit-claim
description: Use before a team AI-DLC Unit is taken or claimed — picking a Unit at the engine's unit-take ask (`aidlc engine unit take <unit>`, AI-DLC 2.12.0), `/aidlc --claim <unit>`, `aidlc unit claim <unit>`, or the unit-claim ask. Open the claim dialog (one AskUserQuestion with the questions `claim_choice.py questions` prints and `metadata.source` "unit-claim:<unit>": which design stages run and the approval rhythm), then take the Unit and apply the choice to its build, or claim with the chosen flags; the left-out stages are skipped for that Unit only. Also when the developer wants to answer a Unit's claim dialog again.
---

# Before a Unit is taken or claimed

A team Unit can skip design stages it does not need, and can be built with the `unit-end` rhythm. Under that rhythm
the design stages run with their reviewer rounds and no approval between them. The developer then stops twice: once
at the plan page (Code Generation plan approval) and once at the unit-end page. See the approval-gates plugin. The
developer chooses both for each Unit, before its take or claim. `hooks/claim_guard.py` refuses either until they have.

The script is `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/claim_choice.py"` (written `claim_choice.py` below).

## 1. Is there an answer for this claim?

Run `claim_choice.py status --unit <unit>`.

- **`ask` is false**: the developer answered the dialog for this claim, and no claim has used that answer yet. Say in one
  line which stages run and which rhythm, then do what `next` says: take (§ 3) or claim (§ 4).
- **`ask` is true**: open the dialog (§ 2), even when `choice` is set. An answer serves the one claim it was given for;
  once that claim goes through it is marked used (`used`), and a later claim of the same Unit, after a release or in
  another session, asks the developer again.

## 2. Open the claim dialog

Run `claim_choice.py questions --unit <unit>` and call `AskUserQuestion` once with exactly the questions and the `metadata` it
prints (`{"source": "unit-claim:<unit>"}`). Don't write a recommendation of your own and don't ask anything else first.

**Which intent.** Before a *claim* (an engine older than 2.12.0), make sure an intent is active:
`aidlc/spaces/<space>/intents/active-intent` exists. If it is missing, run `aidlc engine intent switch <intent>` before the
dialog, so the answer is saved under that intent. Before a *take* switch nothing: a session that takes a Unit has no intent yet,
the plugin reads the Unit from the lead's shared plan, and the answer follows the Unit into its build.

Where the plugin's mod (`hooks/register.tsx`) runs, it replaces the questions with its own two and draws its recommendation
above them:

- **Stages**: "Suggested stages" (the stages a model recommends, each with its reason shown above the dialog), "All
  four stages" ("All N stages" when the project's stage graph has its own per-Unit stages, which the dialog lists too),
  or the developer's own list typed under Other.
- **Rhythm**: the rhythms the project's pinned engine accepts (`aidlc unit claim --help`), today `unit-end` and
  `per-stage`, with no default.

Where the mod does not run, the developer answers the printed questions as they are, and the plugin's hook records them. A
session that draws nothing above the dialog loses nothing: each suggested stage's reason is also in the "Suggested stages"
option, and a refusal is also in the question it is about.

After the dialog you get one line, starting `unit-claim:`. Do what it says:

- **Recorded**: the answer is the Unit's choice. If the line says a stage was added back (NFR Design needs NFR
  Requirements), tell the developer in one line. Then take (§ 3) or claim (§ 4), as the line says.
- **Refused**: what the developer typed could not be read clearly (a stage or rhythm name that matches nothing, or a
  stage named twice). Open the same dialog again and say nothing else. The mod shows the refusal
  and its suggestion with the same questions.

Never record an answer yourself: the hook refuses `claim_choice.py record` from Bash, and writing an answer file.

## 3. Take the Unit, then apply the choice (AI-DLC 2.12.0 and later)

In 2.12.0 a session **takes** a Unit: the engine's `next` offers the open Units (`ask_type: "unit-take"`) with the command for
each. When the developer picks one, open the dialog (§ 2) first; the take is refused until it is answered. Then run the offer's
own command, unchanged. A take has no rhythm or stage flag:

```
aidlc engine unit take <unit> --plan <id> --from '<address>'
```

The take starts a build of the Unit with the **lead's** rhythm and stages. The `unit-claim:` line after it lists the commands
that bring this build to the developer's choice (also `claim_choice.py apply --unit <unit>`). Run them one by one, in the order
given, before anything else:

1. `aidlc engine state set-construction-iteration unit-major|stage-major` and
   `aidlc engine state set-construction-checkpoints enabled|disabled`: the rhythm (`unit-major` with `enabled` is `unit-end`).
   The engine changes them only on the developer's word: `--message <id>` names the dialog's answer. When a command comes
   without it and the engine refuses, it names the id; run it again with that id.
2. `aidlc engine recompose --skip <stages> --reason "the person asked to skip it at claim"`: the left-out stages still ahead.
3. `aidlc engine orchestrate report --stage <stage> --unit <unit> --result skipped --reason "..."`: the stage the build is at,
   when it is left out. It comes last, because it moves the build on to the next stage.

Then run `aidlc engine orchestrate next`. The hook refuses it until the build matches the choice. They change this Unit's build
only, never the lead's plan. If the engine refuses a command for another reason, tell the developer what it said; only when they
say to go on without it, run `claim_choice.py forget --unit <unit>`.

**Carrying on.** Taking a Unit whose build is already here, or that this person already holds (another machine or session),
carries that build on. Nothing is asked: it keeps the rhythm and stages it was started with.

## 4. Claim with the choice (engines before 2.12.0)

Claim as the engine asks, with the flags the Unit's answer gives. The mod's `unit-claim:` line names them, and so does
`claim_choice.py status --unit <unit>` (`claimFlags`):

```
aidlc unit claim <unit> --team "<label>" --rhythm <unit-end|per-stage> --skip-stages <left-out stages>
```

`--skip-stages` lists exactly the stages the developer left out, comma-separated (any of `functional-design`,
`nfr-requirements`, `nfr-design`, `infrastructure-design`). Leave it out when every stage runs. The hook refuses a claim
whose rhythm or left-out stages differ from the answer.

The claim itself skips those stages for **this Unit only**. Run `aidlc engine orchestrate next`: the Unit starts at its
first stage that runs, and Unit Progress shows the skipped ones as `[S]`. The hook refuses
`aidlc engine state unit start` of a left-out stage.

**An engine without `--skip-stages`** (older than 2.11.2-preview.20261026.101; `claim_choice.py engine` says
`skipStages: false`): claim with `--rhythm` alone. Each left-out stage is then skipped when the engine's directive names
it for the Unit:

```
aidlc engine orchestrate report --stage <slug> --unit <unit> --result skipped --reason "the person asked to skip it at claim"
```

Then run `next`. `claim_choice.py skips --unit <unit>` prints these commands. The reason starts with the engine's
person-asked prefix, so the engine accepts the skip even when the Unit's files for that stage are already written (a
re-claim or `--reopen`). If the engine still refuses, tell the developer and run the stage.

## 5. Asking again

When the developer wants to change a Unit's answer before it is taken or claimed, run `claim_choice.py forget --unit <unit>`,
then open the dialog again (§ 2). Only when they ask.
