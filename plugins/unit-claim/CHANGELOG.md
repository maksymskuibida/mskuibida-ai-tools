# unit-claim changelog

## 0.6.0

Units that are taken: AI-DLC 2.12.0 (marketplace 1.77.0). Claims on older engines work as before.

- **Before a take.** `aidlc engine unit take <unit>` is refused until the claim dialog is answered. The brief comes from the lead's
  shared plan, and only the stages the plan gives its Units are offered. Carrying on a build that exists asks nothing.
- **After a take.** A take accepts no rhythm or stage flag, so the hook names the engine commands that bring the Unit's build to
  the answer, in the order the engine accepts, and refuses `orchestrate next` until the build matches. New
  `claim_choice.py apply --unit`. A `unit claim` that the engine answers as a take is handled the same way.
  The answer applied is the one the take was let through with, also when an older one was left open. `aidlc next` and
  `aidlc continue` count as the engine's next step too, and options before the command (`aidlc --quiet unit take`) are read.
- **A dialog without the mod.** The agent opens the dialog with the questions of the new `claim_choice.py questions --unit`; where
  the mod does not run, the hook records the answers. Where it runs but nothing is drawn, the reasons are in the "Suggested
  stages" option and a refusal is in its question. A model that cannot be reached no longer stops the dialog.
- **Help.** On 2.12.0, `unit claim <unit> --help` only prints its usage, so it is no longer checked there.

## 0.5.2

An answer given before an intent is active survives `aidlc engine intent switch` (marketplace 1.70.0).

- **Lookup.** The answer is kept per intent. Answered in a fresh worktree with no `active-intent`, it was saved under
  `no-intent`, and after the switch the lookup went to the intent's folder: `status` showed no choice, the guard refused
  the claim and the dialog was asked twice. When the intent's folder has no answer, the lookup now falls back to an *open*
  `no-intent` answer (no `claimedAt`) for the same Unit. The claim moves it into the intent's folder as it marks it used.
  A used answer never serves a second claim, and the fallback never picks one up.
- **Skill.** Before the dialog, make sure an intent is active; run the engine's intent switch if it is not.

## 0.5.1

The claim-time skip reason is accepted by the engine (marketplace 1.66.2).

- **Reason.** `SKIP_REASON` is now "the person asked to skip it at claim". The engine refuses to skip a stage whose files
  are already written unless the reason starts with "the person asked to skip it", so on a re-claim or `--reopen` the
  developer's skip was refused and the stage re-ran. The developer did choose the skip in the dialog, so the prefix is true.

## 0.5.0

The claim dialog knows a project's own per-Unit stages (marketplace 1.65.0).

- **Stages from the stage graph.** `claim_choice.py stages` reads `.claude/tools/data/stage-graph.json`: the stages with
  `for_each: "unit-of-work"` except code-generation, in the graph's order, with the graph's names. A plugin's own stage
  (a `demo-assessment` stage after Code Generation, say) is now in the dialog, the recommendation, the typed-answer
  resolver and the claim's `--skip-stages`.
- **Reasons.** A custom stage's reason is the first sentence of its `condition`, cut at a word when long. The four known
  design stages keep their wording.
- **ALWAYS stages.** The engine's `claim --skip-stages` accepts every per-Unit stage but code-generation, so a custom
  `execution: ALWAYS` stage is offered too; the recommender is told it runs for every Unit unless left out.
- **Fallback.** No graph, or one with no per-Unit stage: the four design stages, as before.
- The recorded answer keeps `offered` (the stages it was asked about). The mod's "All four stages" is "All N stages" for another count.
