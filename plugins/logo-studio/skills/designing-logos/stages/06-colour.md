# Stage 6 · Colour

**Goal:** the logo's colours and a small brand palette for the website and other surfaces, measured for contrast and frozen.

**Inputs:** the frozen shape, the colour wishes in `brief.md`, the product's existing tokens.

## Steps

1. **Measure before you show.** For every candidate palette, run `contrast.py table` (`checking-colour-contrast`) against the real grounds: white, the product's dark ground, and the main surface colours. Drop or fix every pairing that fails 4.5:1 for text or 3:1 for graphics before the client sees it. Never place a light accent (yellow, for example) straight on white.
2. **A colour loop of live rounds** on the frozen shape. Render the uses in this session with `python3 SCRIPTS/scenes.py` (`rendering-brand-mockups` shows the spec), with the candidate palette as `colors` and only the few scenes below, in one output folder per candidate. Show each palette on real uses, not on swatches alone:
   - a website hero
   - a button
   - the app icon
   - the favicon on a light and a dark tab
   - the product's own screen
3. **Gradients and transparency:** judge them at 16, 32 and 64 px. Where parts cross, use no see-through effects. Across a join, use one colour function, never two gradients.
4. **Name colours with care** in the client's language. The `wording-reviewer` checks the names for natural phrasing.
5. **The one-colour and reversed versions** are part of the round, not an afterthought.
6. **The freeze gate:** when the client is happy, build the gate page and write "freeze" into it.

## Gate page

- the logo in colour on light and dark
- the palette with roles (base, accent, text, surface) and the contrast table
- the uses shown in the rounds
- the one-colour and reversed versions
- the decision

## Outputs

`source/colour-frozen.svg`, `palette.json` (name, hex, role), the contrast table in the stage log.

## Exit criteria

The client approved the frozen colours. Every pairing in the palette that the delivery will use passes its contrast threshold.
