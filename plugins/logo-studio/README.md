# logo-studio

Claude works as a freelance logo designer and you are the client. A project runs through eleven stages. Each one ends at a gate page that you answer on your phone or desktop, and nothing moves to the next stage without your approve.

| # | Stage | You get |
|---|---|---|
| 0 | Kick-off | A plan page and the setup. You're asked who else decides and in which language, where the delivery goes, and for real product screenshots |
| 1 | Discovery | A short questionnaire and 20 real logos to rate big and small, then the creative brief |
| 2 | Directions | Competitor research and rough sketches in four directions, from the first round |
| 3 | Thumbnails | 24 numbered thumbnails inside the directions you picked |
| 4 | Concepts | Three concepts in black and white, always including one detailed or illustrative one |
| 5 | Shape and detail | Live rounds of one-parameter variant grids, ending in a shape freeze |
| 6 | Colour | Live rounds on real uses, with contrast measured first, ending in a colour freeze |
| 7 | Real world | Mockups from your real screens, small-size tests and a quick look in the trademark registers |
| 8 | Delivery | Exports, a favicon set, an Android adaptive icon, social images, tokens and a short brand guide, delivered as a PR or as files |
| 9 | Present (optional) | One deck per finalist for partners or anyone else, in their language |
| 10 | Retro | Lessons go back into this plugin through a PR |

## Install

```bash
claude plugin install logo-studio@mskuibida-tooling
```

Then start a project in a new folder: "Design a logo for …". The `designing-logos` skill takes it from there.

## How it is built

The plugin follows Anthropic's guidance for skills and agents: procedures live in skills, and agents are task workers, not roles.

- **`designing-logos`** is the conductor. It holds the stages, the gate rule, how to move between stages and when to spawn an agent. Each stage has a reference file under [`stages/`](skills/designing-logos/stages), loaded only when that stage runs. Each one lists its inputs, steps, gate page, outputs and exit criteria, so an engine can wrap them later.
- **Capability skills**, usable outside logos too:
  - `drawing-logos`: draws SVG with no app, or in VectorCraft or Claude Design.
  - `building-gate-pages`
  - `checking-colour-contrast`
  - `checking-first-impressions`
  - `researching-brand-landscapes`
  - `rendering-brand-mockups`
  - `packaging-brand-delivery`
  - `reviewing-wording`
  - `managing-studio-settings`
- **Four task agents,** pinned to Sonnet. Each one loads the skill that holds its procedure:
  - `logo-researcher`
  - `logo-renderer`
  - `fresh-eyes-checker`
  - `wording-reviewer`

  They are spawned only where they save real context or time.
- **Scripts** in [`scripts/`](scripts) do the repeatable work: render, sheets, small sizes, contrast, gate and plan pages, mockup scenes, decks, delivery, settings, stage-log rotation, project init and the VectorCraft bridge. They need Python 3, Pillow and `rsvg-convert` (`brew install librsvg`).
- **[`references/lessons.md`](references/lessons.md)** holds what earlier runs learned.

## Your settings

`settings.md` lives in the plugin's data folder, so it is yours across projects and survives updates. It has:

- **Fixed fields:** which vector app to use (`vectorAppConnector`: `none`, `vectorcraft`, `claude-design`), options per stage, agent models, the fresh-eyes preference and languages.
- **An Amendments section** with your standing instructions in your own words. Every skill reads it in full when it starts.

Say "use VectorCraft for logos" or "always show 10 thumbnails", or run the `managing-studio-settings` skill.

## Drawing in VectorCraft live

See [`connectors/vectorcraft.md`](skills/drawing-logos/connectors/vectorcraft.md). Start the app with `--control 7979` before the session, and pin the `vectorcraft` MCP server to `mcp --connect 127.0.0.1:7979`.

## Tests and evals

```bash
python3 -m unittest discover -s plugins/logo-studio/tests
```

```bash
claude plugin eval plugins/logo-studio --runs 1
```
