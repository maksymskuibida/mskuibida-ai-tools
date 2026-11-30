---
name: checking-colour-contrast
description: Measures WCAG contrast for a logo or brand palette on its real grounds before colour options reach anyone. It flags pairings below 4.5:1 for text or 3:1 for graphics and suggests the nearest passing shade. Use before showing colour options, when building a brand palette or tokens, or when someone asks whether a colour is readable on a background.
---

# Checking colour contrast

`SCRIPTS` means `${CLAUDE_PLUGIN_ROOT}/scripts`. Run this in the main session: it is one command with a short table, and needs no subagent.

1. **Write the palette** as `palette.json`: `{"Accent": "#C2410C", "Text": "#1F2937", …}`. Hex may carry alpha (`#rrggbbaa`), which is composited over each ground.
2. **List the real grounds:** white, the product's dark ground, and the main surfaces the logo or text sits on.
3. **Run** `python3 SCRIPTS/contrast.py table --palette palette.json --grounds '<g1>,<g2>' --md`. Add `--all-pairs` when colours sit on each other (accent on a coloured button). For a single check, run `contrast.py pair FG BG`.
4. **Read the table:**
   - **Text** needs 4.5:1 (3:1 for large text, 24 px and up, or bold 18.7 px and up).
   - **Graphics,** logo parts and icons included, need 3:1 against what touches them.
   - A light accent such as yellow or mustard almost never passes on white. Use it on dark, or edge it with a darker shade where it meets white.
5. **Fix before showing.** Run the table again with `--suggest`: it prints the nearest passing shade of the same hue for text (4.5) and for graphics (3.0) next to every failing pairing. Take the shade the pairing needs, and recheck. Show the client only passing pairings, with the ratios in the gate page's palette table.
