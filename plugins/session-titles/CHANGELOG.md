# session-titles changelog

## 0.7.0

The checkout question asks about the intent, not about a Unit.

- Cause: with no Unit claimed, "Is this session a Unit's checkout?" is the wrong question; what needs settling is whether
  the session works on the AI-DLC intent at all, or is a worktree opened for something else (a plugin, CI, the workspace).
- Now it asks "Is this session working on the AI-DLC intent `<name>`, or on something else?" with the options
  **AI-DLC intent** (titled as before: the directive's unit, else Active Unit, else `Construction — <stage>`) and
  **Something else** (the title stays). The old label **Unit checkout** is still accepted, so a question asked before the
  update resolves. Stored answers are unchanged.

## 0.6.1

An intent without Units is never asked about its checkout.

- Cause: on Construction in a worktree branch with no Unit claim the plugin asked "Is this session a Unit's checkout, or
  something else?" even for express or bugfix intents, where Construction runs once for the whole intent.
- Now an intent has no Units when `aidlc-state.md` marks units-generation `SKIP` or lists it under "Stages to Skip", when
  the stage graph has no units-generation stage, or when there is no `unit-of-work.md` and no Unit Progress table and
  units-generation is not recorded as done. Its sessions are titled `<phase> — <stage>` in any checkout or branch, and a
  stale "asked" answer does not block that title. Intents with Units behave as before.

## 0.6.0

Custom stages get correct titles.

- Cause: the per-Unit stages and the run-once Construction stages were hardcoded upstream lists, so a custom per-Unit
  stage never got `<unit> — <stage>` and a custom run-once Construction stage was titled just `Construction`.
- Now both lists come from the project's stage graph (`.claude/tools/data/stage-graph.json`), in the graph's order:
  `for_each` `"unit-of-work"` is per-Unit, every other Construction stage is named in the title. The built-in lists
  remain the fallback when the graph is missing, unreadable or declares no `for_each`.

## 0.5.0

- The handle may be up to 15 characters (was 8) in every tier: the agent's feature name, validation, and the fallback (the
  words joined when that fits, else two words 7 + 8, more the initials). A Jira key stays allowed as it is.
- A handle changed later carries over: when a session is renamed so its title starts with a different valid `<handle>: `
  (at most 15 characters, or a Jira key; anything else is ignored), the plugin stores it as final in `intent-handles.json`
  for the intent, and every title of every session of the intent keeps it through later stage changes. A declined rename
  changes nothing. Editing `intent-handles.json` by hand works as before.

## 0.4.1

The intent handle names the ticket or the work, not the team.

- Cause: an intent folder `261117-uniform-persistent-id` whose description says "build RAIL-4389" got the handle `uniform`
  (the team's name) when the agent could not answer and the fallback cut the folder name to its first 8 characters.
- Now: 1. a Jira ticket key found in the project description, the Project line, the folder name or the branch (any spelling,
  always `RAIL-4389`, may exceed 8 characters; dates, versions, `u19`, `utf-8` and the like are not keys); 2. else the agent,
  told to name the feature, not a team or product; 3. else a compact form of the whole folder name (`upi`), not its first word.
- A fallback cached by 0.4.0 is made again at the next run (so `uniform` becomes `RAIL-4389`); a plain-string entry stays.

## 0.4.0

Every title starts with a short handle of its intent: `<handle>: <title>`, e.g. `rvdesk: u19-pr-actions — Code Generation`.

- The handle (at most 8 characters of `a-z0-9-`) is made once per intent by a Haiku agent at low effort from the intent's
  name and description, and cached in `<state folder>/intent-handles.json` by the intent's uuid, so every session of the
  intent shares it. Edit a value there to change a handle.
- An invalid reply or no answer gives a short form of the folder name (marked a fallback) and is retried after 10 minutes.
- The "changed" checks, the declined-rename memory and the mid-turn desktop rename all compare the prefixed title, so a
  session started earlier gets the prefix once and is not renamed in a loop. `AIDLC_SESSION_TITLES_HANDLE_CMD` overrides the command.

## 0.3.1

A session's title now follows the stage the checkout is on when it moves backward or sideways, not only forward.

- Cause: what the hook had already asked for, been declined, or blocked the turn for was remembered as one title and never
  forgotten, and a rename done mid-turn did not replace the title the harness was last given. A title the session came back to
  (`aidlc engine jump`, `jump reopen`, a redone stage, Request Changes, a Unit switch, a resumed session whose state changed)
  was taken for already handled, so the later stage's title stayed.
- Now: the title is derived from the stage the checkout is on now; when it differs from the previous one, the asked, declined and
  blocked memories are reset, and a rename the assistant makes also counts as the title in force for the next prompt.
- Unchanged: a title the person set by hand is still protected (a declined rename stays declined while the stage stays), the per-Unit
  and phase formats, the state folder and `CHECKOUT_SOURCE`.
