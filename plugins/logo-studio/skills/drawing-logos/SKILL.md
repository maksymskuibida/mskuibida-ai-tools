---
name: drawing-logos
description: Draws logo options, rounds and sheets as SVG and shows them to a client, with no vector app or live in a connected one (VectorCraft, Claude Design). Covers round naming, variant grids, small-size previews, archiving rounds and the setup of each connector. Use when drawing or refining logo or icon options, showing a round of marks to a client, or connecting a vector app for live design work.
---

# Drawing logos

`SCRIPTS` means `${CLAUDE_PLUGIN_ROOT}/scripts`. `SETTINGS` means `python3 "${CLAUDE_PLUGIN_ROOT}/scripts/settings.py" --data "${CLAUDE_PLUGIN_DATA}"`. First run `SETTINGS amendments` and follow what it says.

## Pick the connector

`SETTINGS get vectorAppConnector` says how rounds reach the client:

| Value | How | Setup |
|---|---|---|
| `none` (default) | SVG written by Python, rendered to PNG, sent to the chat | Nothing to set up |
| `vectorcraft` | The same SVG placed live on the VectorCraft canvas while the client watches | [vectorcraft.md](connectors/vectorcraft.md) |
| `claude-design` | Rounds built as Claude Design canvases | [claude-design.md](connectors/claude-design.md) |
| anything else | The client described an app in words | Follow the description. If it is unclear, ask once and offer to save a clearer one |

Every connector draws from the same source: SVG files you write. Your own copies of every round stay in the project folder whatever the connector, so a round can always be rebuilt or compared.

## Draw a round

1. **Write each option as SVG** from a small Python script in the project's `tools/`, one function per mark, with parameters for what the client steers (width, curve, fade). The next round then changes a number instead of redrawing the mark.
   - Give every lockup's SVG its own id prefix, because shared ids break gradients when SVGs are combined.
   - Keep `<defs>` inside any rotated `<g>`.
   - Scale proportionally.
2. **Name every option** `R{round}-{n} · short description`, in the file name, the label and the canvas artboard.
3. **Lay out the round:**
   - `python3 SCRIPTS/sheet.py grid --items items.json --out exports/R{n}/sheet.png` (items are `{id, label, svg, current?, round?}`).
   - The current version goes first with `"current": true`.
   - `--rows-from-field round` starts a new row per round in variant grids.
4. **Check small sizes:** `python3 SCRIPTS/smallsizes.py <svgs> --out exports/R{n}/small.png --grounds '<light>,<dark>' --size-label '{n} px'` (the label format is copy: write it in the client's language). The small view is the real symbol, never the lockup shrunk.
5. **Look at your own output** (Read the PNG) before the client sees it. Check for:
   - accidental readings
   - parts that touch or almost touch
   - detail lost at 32 px
   - see-through effects where parts cross
   - two gradients meeting at a join
6. **Show the round:**
   - **Connector `none`:** send the sheet and the small preview to the chat. Use the file-sending tool if the session has one (SendUserFile, display `render`); otherwise give clickable links to the files.
   - **Any other connector:** place the round live as its reference says.

   Write the round's ids and one line per option in the message.
7. **Archive the round:** copy the SVGs to `source/R{n}/`, plus the app's own file if a connector is set.

## Single images

- **Render at sizes:** `python3 SCRIPTS/render.py <svg> --sizes 16,32,64,512,1024 --out <dir> [--bg '#hex']`.
- **A forwardable logo sheet** (lockup on light and dark, symbol at real sizes): `python3 SCRIPTS/sheet.py logosheet --lockup L.svg --symbol S.svg --out sheet.jpg --dark '<hex>'`.

## Reading the client's picks

- **Repeat back before building:** repeat the id and the name ("R26-02 · thinner steam"). Ids get mistyped (R62-02 for R26-02), so check them against the round's list.
- **A screenshot of an area:** zoom into that area of your own render first (crop it at 4×). Change what the client pointed at, then say whether anything nearby needs the same change.
