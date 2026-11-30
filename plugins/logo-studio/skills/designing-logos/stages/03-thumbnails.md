# Stage 3 · Thumbnails

**Goal:** many quick, numbered ideas inside the picked directions, from which the client picks 3 to 5.

**Inputs:** `brief.md`, the picked directions, the client's notes from Stage 2.

## Steps

1. **Draw** `options.thumbnails` thumbnails (default 24) in black on white with the `drawing-logos` skill.
   - **Name** them `R{round}-{n} · short description`.
   - **Spread** them across the picked directions, with a few wild ones.
   - **One idea per thumbnail.** A thumbnail is an idea, not a finished mark.
2. **Show at two sizes.** Show each thumbnail big and at 32 px (`smallsizes.py`). An idea that dies at 32 px is weak as a symbol.
3. **Live rounds.** Show the sheet (`sheet.py grid`) in chat, or on the canvas when a connector is set. The client reacts ("more like 7", "combine 12 and 19", "try eyes") and you draw the next round. Keep the approved directions and the client's last picks beside every new round.
4. **Checks.** Run the fresh-eyes check per the setting and look for accidental readings before each round.
5. **Gate page.** When the client is happy, build the gate page: the final sheet, each thumbnail a card with a pick and a note, `pick: "many"`, and a hint to pick 3 to 5.

## Gate page

Thumbnail cards in their direction sections, the picks on the cards, earlier picks in a comparison strip, and the decision.

## Outputs

The sheets in `exports/`, the source of every round in `source/`, and the picks and the client's words in the stage log.

## Exit criteria

The client picked the thumbnails (or combinations) to develop into concepts. 3 to 5 is the usual number. If the client picks fewer, take their picks and fill the remaining concept slots with variations of them. Never ask them to pick more.
