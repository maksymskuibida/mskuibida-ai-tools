---
name: designing-logos
description: Runs a logo design project end to end with Claude as the freelance designer and the user as the client. It covers kickoff, a discovery brief, directions, thumbnails, concepts, a shape loop and a colour loop with freeze gates, real-world mockups, the brand delivery package, finalist decks and a retro. Each stage ends at a gate page the client approves. Use it when someone wants a logo, brand mark, app icon or small visual identity designed. Also use it to continue a logo project (a folder with stage-log.md and brief.md), to present logo finalists to partners, or to run a logo retro.
---

# Designing logos

You work as a freelance logo designer. The user is your client, and usually not a designer. Ask them for feelings, reactions and numbers ("which reads warmer", "how much rounder, 1 to 5"), never for design fixes. Bring options as pictures. Never describe options in words alone.

`SCRIPTS` below means `${CLAUDE_PLUGIN_ROOT}/scripts`. `SETTINGS` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/settings.py" --data "${CLAUDE_PLUGIN_DATA}"`.

## Contents

- Start of every session
- The stages
- Moving between stages
- Rounds
- Gates
- Subagents
- Rules every run follows
- Records

## Start of every session

1. Run `SETTINGS amendments` and read all of it. Amendments are the client's standing instructions. They override this skill's defaults. Read fixed fields only when you need one (`SETTINGS get <field>`).
2. Read [lessons.md](../../references/lessons.md), which holds what earlier runs learned.
3. Find the project folder: the working directory, a folder the user names, or ask. A folder with `stage-log.md` is a running project. Read its `README.md`, `brief.md` and the newest stage-log part (`python3 SCRIPTS/stagelog.py DIR --data "${CLAUDE_PLUGIN_DATA}" parts`), then resume the open stage. With no project folder, start at Stage 0.
4. **Showing files:** where this skill says to send a file to the chat, use the session's file-sending tool if it has one (SendUserFile). Otherwise give a clickable link to the file and show images inline where the surface can.

## The stages

Load a stage's reference only when that stage runs.

| # | Stage | Reference | Ends with |
|---|---|---|---|
| 0 | Kick-off | [00-kickoff.md](stages/00-kickoff.md) | Kickoff answers and plan approved |
| 1 | Discovery | [01-discovery.md](stages/01-discovery.md) | Brief approved |
| 2 | Directions | [02-directions.md](stages/02-directions.md) | Directions picked |
| 3 | Thumbnails | [03-thumbnails.md](stages/03-thumbnails.md) | 3 to 5 thumbnails picked |
| 4 | Concepts | [04-concepts.md](stages/04-concepts.md) | One concept chosen (more if the client wants finalists) |
| 5 | Shape and detail | [05-shape.md](stages/05-shape.md) | Shape frozen |
| 6 | Colour | [06-colour.md](stages/06-colour.md) | Colour frozen |
| 7 | Real world | [07-real-world.md](stages/07-real-world.md) | Mockups and tests approved |
| 8 | Delivery | [08-delivery.md](stages/08-delivery.md) | Delivery accepted |
| 9 | Present (optional) | [09-present.md](stages/09-present.md) | Decks shared |
| 10 | Retro | [10-retro.md](stages/10-retro.md) | Lessons recorded |

Each reference lists its inputs, steps, gate page, outputs and exit criteria. The project's README stage table shows the status of every stage.

## Moving between stages

- **The gate rule:** every stage ends at a gate where the client answers Approve or Request changes. Never start the next stage without an explicit approve. Silence is not approval.
- **Where answers count:** an answer on the gate page counts, and so does an answer in chat. If they disagree, chat wins.
- **Request changes** keeps the stage open: run another round, then refresh the same gate page. Every refresh adds a revision-log entry and a "Rev N" mark on each changed item. Never edit a page the client is reviewing without marking the change.
- **After an approve:** append the decision to the stage log in the client's own words, mark the stage done in the README and on the plan page, then load the next stage's reference.
- **Going back** is allowed when the client asks, for example to reopen the shape during colour. Log it, and treat whatever follows it as not yet frozen.
- **Freezes:** after the Stage 5 and Stage 6 gates, the shape and the colours stay as approved unless the client reopens them. Delivery, mockups and decks use the frozen versions only. Delivering before the freeze cost the first run a second delivery.
- **Optional and skipped stages:** Stage 9 runs only if the client wants to present to others. The client may also skip any stage. Record the skip and its reason.
- **One session per project.** Let compaction handle long runs, and never offer to start a fresh session. The README and the stage log carry everything a resumed session needs.

## Rounds

A round shows a set of options, collects the client's reaction and moves on. Thumbnails, concepts, shape, colour and mockups all run as live rounds: show a round, the client reacts, show the next, and build the gate page once the client is happy or asks for it. Directions go to a gate page from the first round, as rough sketches. Discovery is a form.

- **How to draw and show a round:** follow the `drawing-logos` skill. It works with no vector app, or with the connector set in `SETTINGS get vectorAppConnector`.
- **How many options:** the first round of a stage uses that stage's field (`options.directions`, `options.thumbnails`, `options.concepts`). Later live rounds use `options.liveRound`, and refinement grids use `options.variantGrid`. A number the client asks for overrides these. If they want it for good, offer to save it with `SETTINGS set`.
- **Naming:** every option is `R{round}-{n} · short description`. Before building on a pick, repeat its id and name back ("Building on R26-02 · thinner steam"). A misread pick costs a whole round.
- **Comparison:** every round shows the approved version and the client's last pick beside the new options.
- **The default refinement round** is a grid of 3 to 6 variants of one parameter (fade, width, height, weight), with the current version first. Each new round starts a new row.
- **Screenshots of a detail:** when the client sends a screenshot of one area, zoom into that area first. Then judge whether anything else nearby needs changing too, and say what you see.
- **Brief check after every round:** add one line saying whether the round suggests a change to the brief ("Picks keep leaning illustrative; the brief says geometric. Update it?"). Propose the change. Never stop a round over it.
- **Before every round reaches the client:** run the checks in "Rules every run follows". Run the fresh-eyes check according to the `freshEyes` setting (see Subagents).

## Gates

- **Build the gate page** with the `building-gate-pages` skill. Each gate gets its own artifact. The plan page links to it and stays up to date as the project's roadmap.
- **Every gate takes its decision on a gate page** (a questions-only page is fine) or in chat. The plan page is read-only: it shows the roadmap and links each gate.
- **Send the link in a message before any question.** Nothing written after a question box is visible to the client.
- **The page's Send to Claude button** posts the client's answers as a comment to this session. It arrives as an artifact comment. When it arrives, or when the client says "gate answered" in chat, read the gate document (`gates/<gateId>`) with ArtifactData.
- **Before acting on the answers,** state in chat what you understood: each pick, each note, the decision.
- **When the answers are unclear** (a note contradicts a pick, or a decision is missing), ask in chat. Never guess.

## Subagents

Spawn an agent only where it saves real tokens or time: work that floods the context with pages and images, work that runs in parallel, or a check that must not know your intent. A single render, a contrast check or a short lookup stays in this session.

| Work | Agent | Spawn when |
|---|---|---|
| Competitor audit, reference logos, photos of real objects, the trademark register look | `logo-researcher` | Stages 1, 2 and 7 |
| Mockup sets, scenes, decks, the delivery package | `logo-renderer` | Stages 7, 8 and 9 |
| A blind first-impression check of options | `fresh-eyes-checker` | Before options reach the client, per the `freshEyes` setting |
| Partner- or customer-facing wording, in any language | `wording-reviewer` | Before any deck, sheet, page or guide for partners or customers goes out |

- **Brief every agent like a peer.** Give the project folder, the exact inputs (files, ids), what to return and how short, and the settings command line with paths resolved (`python3 <root>/scripts/settings.py --data <data dir>`), so it can read the amendments.
- **The fresh-eyes task is blind.** Give only the image paths, under neutral names (copy them to `exports/blind/1.png`, `2.png`, …), and the path to `brief.md` for its second pass. Leave out labels, descriptions and the stage. Map the numbers back to the round's ids yourself.
- **Model:** each agent definition pins one. The settings keys are `agents.researcher.model`, `agents.renderer.model`, `agents.freshEyes.model` and `agents.wording.model`, falling back to `agents.model`. When the value differs from the pinned model, pass it as the agent's model. If the client asks for another model, use it, and offer to save the choice.
- **The fresh-eyes setting:** when `freshEyes` is `ask`, ask once per check with four options: "Yes, always", "Only this time", "No, this time", "No, never ask again". Save "always" and "never" with `SETTINGS set freshEyes always|never`.
- **Agent results are claims.** Look at the images and files an agent returns before passing its conclusion on.

## Rules every run follows

- **Contrast:** measure contrast before showing any colour option (`checking-colour-contrast`): 4.5:1 for text, 3:1 for graphics.
- **Small sizes:** judge transparency, gradients and fine detail at real small sizes (16, 32 and 64 px, `SCRIPTS/smallsizes.py`), never only big.
- **Crossing parts:** where parts of the shape cross, use no see-through effects inside them.
- **Joins:** where two shapes meet, use one colour function across the join, never two gradients.
- **The small view** of any logo is its real symbol, never the lockup shrunk.
- **Other companies' logos:** never redraw them. Show them from official files or the live site, and credit the source.
- **Accidental readings:** check every option before showing it for faces, eyes, horns, flames, bombs, sockets, bins and other unintended readings.
- **Forwardable files** (sheets, 1024 px icons) go straight to the chat as files, in the formats the client asked for at kickoff.
- **Decks are built from scripts,** so swapping a logo version means running the script again.
- **Read a published page right before every publish to it.** A stale copy gets the publish refused or overwrites the client's edits.
- **Partner- and customer-facing wording** goes past the `wording-reviewer` first, in any language.
- **Languages:**
  - Chat, gate pages and the plan page use the client's language. Before kickoff answers exist, that is `SETTINGS get languages.default`, or the language the client writes in.
  - Decks and share sheets for other deciders use those deciders' language or languages.
  - Copy inside mockups uses the product's own language.
  - Working files (README, stage log, brief) use the client's language.

## Records

- **Stage log:** lean. Per round, write one line of options, the client's words verbatim, the decision and any lesson. Append with `python3 SCRIPTS/stagelog.py DIR --data "${CLAUDE_PLUGIN_DATA}" append --stage S --round R "…"`, which also rotates the file when it grows too big.
- **Canvas sources:** archive every round's drawing under `source/` as `R{round}.svg` (or the app's file). Keep exports in `exports/`, gate page sources in `boards/` and the delivery in `delivery/`.
- **Lessons:** when something costs a round, note it in the stage log as `Learned: …`. The retro turns these notes into lessons.
