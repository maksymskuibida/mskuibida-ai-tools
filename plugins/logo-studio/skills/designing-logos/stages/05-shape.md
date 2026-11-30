# Stage 5 · Shape and detail

**Goal:** the chosen concept's final shape (proportions, curves, detail, optical fixes, the wordmark's letterforms and spacing), frozen before any colour work.

**Inputs:** the chosen concept or concepts, `brief.md`.

## Steps

1. **A shape loop of live rounds.** By default each round is a grid of 3 to 6 variants of one parameter (`options.variantGrid`), with the current version first and a new row per round (`sheet.py grid --rows-from-field round`). The client steers one variable at a time.
2. **Work in black, or in one flat colour**, so the shape is judged on its own.
3. **Every round shows:**
   - the variants at hero size
   - each variant at 16, 32 and 64 px
   - the approved concept and the last pick beside them

   Judge detail at the real small sizes. A detail that is lost at 32 px belongs to the hero version only, so say whether the small symbol needs its own simplified version.
4. **The wordmark:** letterforms, weight, the split between the name's parts, kerning and the lockup spacing. Show them in rounds the same way.
5. **Screenshots:** when the client sends a screenshot of a detail, zoom into that area, change what they pointed at, and say whether anything nearby needs the same change.
6. **Naming:** before building on a pick, repeat its id and name back.
7. **Archive** each round (`source/R{n}.svg`) so any earlier variant can be brought back.
8. **The freeze gate:** when the client is happy, build the gate page and write "freeze" into it. After this gate the shape stays as approved unless the client reopens it.

## Gate page

The frozen shape: the symbol, the lockups, the small views and the wordmark, with the earlier approved version beside it, and Approve or Request changes.

## Outputs

`source/shape-frozen.svg` (symbol, lockups, small symbol), and the decisions in the stage log.

## Exit criteria

The client approved the frozen shape.
