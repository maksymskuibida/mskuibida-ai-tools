---
name: building-gate-pages
description: Builds and publishes a client gate page: a private claude.ai artifact where a non-designer client sees design options as pictures, picks on each option's own card, leaves a note per option, answers questions and approves or requests changes. Every click saves, and a Send to Claude button brings the answers into the session. Also reads the answers back. Use at every design-stage gate, for discovery questionnaires with images, and whenever a client must choose among visual options.
---

# Building gate pages

`SCRIPTS` means `${CLAUDE_PLUGIN_ROOT}/scripts`. If you have not yet run `SETTINGS amendments` this session, run it now; `SETTINGS` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/settings.py" --data "${CLAUDE_PLUGIN_DATA}"`.

Each gate is its own artifact, and the plan page links to every one. The page's defaults come from what clients asked for:

- Every answer saves on click.
- The choice sits on the option's own card, with a note field per card.
- A proposal is marked but never pre-selected.
- The page works on phone and desktop alike.

## Build

1. **Write `boards/gate-<stage>/spec.json`.** The full shape is in the docstring of `SCRIPTS/gatepage.py`. The essentials:
   - `gateId` (for example `stage3-r2`, unique per page and round), `title` (two to four words), `project`, `stage`, `round`, `lang`, `intro` (two sentences at most: what to decide and how).
   - `compare`: the approved version and the client's last pick, on every round after the first.
   - `sections[]`, each with a `pick` mode:
     - `each`: every card gets boxes, such as Keep, Maybe, Drop.
     - `one`: choose one card.
     - `many`: toggle any number of cards.

     Each section holds `cards[]`: `{id: "R3-1", label, images, caption, proposed, proposedWhy, rev}`. The images are your rendered PNGs, big views first and small views (`smallsizes.py`) after.
   - `questions[]` for anything that isn't a card: `single`, `multi` or `text`. Use real options only, and a text question where none exist. Put scales as a `single` choice with 5 steps. Your proposal goes in `proposed` (a key, a list of keys, or a suggested text), with `proposedWhy`. The page marks it and offers a one-press "take it" button, and never pre-selects it.
   - `revisions[]` on every refresh, with `rev` on each changed card. Never change a page under review without a mark.
2. **Language.** The page's interface strings come from `SCRIPTS/strings/<lang>.json`.
   - **No file for the client's language:** translate every key of `en.json` into the spec's `strings`, and have the `wording-reviewer` check them.
   - **Never mix languages.** A string left empty hides its element.
3. **Build:** `python3 SCRIPTS/gatepage.py boards/gate-<stage>/spec.json --out boards/gate-<stage>/page.html`. The last stdout line is the capabilities JSON. Warnings go to stderr, including when the page is over 12 MB. If it is, shrink the images (`--max-px`) or split the round.

## Publish

1. **First publish:** `Artifact` publish `file_path` = the page, `capabilities` = the printed JSON, `icon: "palette"`, and a one-sentence `description`.
2. **A refresh of the same gate:** publish the same file path again. That updates the same URL. If this session has not published or read it before, read it first.
3. **The publish result says whether the session watches the page.** The watch is what lets Send to Claude reach you. If it is not watched, watch it with `ArtifactComments`.
4. **Add the gate's link card to the plan page,** then republish the plan page.
5. **Send the link in a message of its own,** with one line on what to decide, before any question box.

## Read the answers back

When a `[Artifact comment sent to Claude]` arrives from the page, or the client says the gate is answered in chat:

1. Read `ArtifactData` `get`, collection `gates`, doc id `<gateId>`. These are the fields:
   - `choices[cardId]`: a box key, or `true` in `many` sections.
   - `choices["s<n>"]`: the card picked in a `one` section.
   - `notes[cardId]`
   - `answers[qid]`
   - `decision`, `decisionNote`, `done`, `at`
2. **The comment's text is a summary.** The document is the record. If they disagree, trust the document, unless the client said something else in chat: chat wins.
3. **Restate your understanding in chat:** each pick and box, each note verbatim, the decision. Then act. If the decision is missing or contradicts the notes, ask.
4. **Reply in the comment thread** with one line (for example "Read: building R4 on R3-2 and R3-7").

## Checklist before publishing

- [ ] Every option was checked for accidental readings (fresh-eyes per the setting).
- [ ] Colour options have measured contrast, shown on the page.
- [ ] Small views are real-size renders of the real symbol.
- [ ] Ids follow `R{round}-{n}` and match the canvas and the files.
- [ ] Comparison strip present (after round 1).
- [ ] Changed cards carry `rev`, and the revision log has the entry.
