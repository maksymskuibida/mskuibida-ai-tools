# Claude Design

Rounds are built as Claude Design canvases (visual designs on claude.ai) instead of sheets in chat.

## Setup

1. Find the Design type: `Artifact` `action: "quickstart"` with `intent: "design"`. Follow the instructions it returns, including any design system the client uses.
2. Create one Design artifact per stage (a round's canvas grows inside it) and put its link in the README and on the plan page.

## Drawing

- The SVG files you write stay the source. Place them on the canvas as images or as the type's vector elements, whichever its instructions allow, named `R{n}-{k} · description`.
- Each round gets its own frame or row, with the current version first.
- Small-size previews still come from `smallsizes.py`. Place the PNG beside the round.
- Read the artifact right before every publish to it, because the client may have moved things.
- Gate pages are still built with `building-gate-pages`. The canvas is for working rounds.
