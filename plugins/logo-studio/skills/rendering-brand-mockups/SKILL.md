---
name: rendering-brand-mockups
description: Renders an approved logo into real-world mockup scenes (website hero, app launcher, browser tab, business card, social, email signature, sticker, signage, deck cover) and builds one presentation deck per finalist as a publishable page, from specs, so a logo version swap is a re-run. Use for logo mockups, real-use previews, finalist or partner decks, and share sheets.
---

# Rendering brand mockups

`SCRIPTS` means `${CLAUDE_PLUGIN_ROOT}/scripts`. If your brief gives a settings command, run its `amendments` first and follow them. Use only the logo files you were given, the frozen versions. Never redraw a logo.

## Scenes

1. **Write `exports/scenes/spec.json`.** The full shape is in the docstring of `SCRIPTS/scenes.py`.
   - **`logos`:** lockupLight, lockupDark, symbol, symbolDark, appIcon, favicon.
   - **`colors`:** ink, paper, brand, accent, from the frozen palette.
   - **`screenshots`:** the client's real product images. **Never invent product interfaces.** Without a screenshot the scene keeps a neutral block.
   - **`texts`:** name, url, headline, person, email and the rest, in the product's own language, from the client or the project files. A missing text is drawn as a blank bar; never fill one in yourself.
   - **`scenes`:** pick from the catalogue: website-hero, launcher, browser-tab, business-card, social-avatar, social-post, email-signature, sticker, signage, deck-cover.
2. **Run** `python3 SCRIPTS/scenes.py exports/scenes/spec.json --out exports/scenes/<version>`.
3. **Look at every PNG** (Read it) before handing back. Check for:
   - the right logo version
   - nothing cropped or overlapping
   - the favicon still readable in the tab
   - text in the right language
   - nothing invented

   Fix the spec and run again.
4. **Two finalists** get one output folder each, so they can be compared side by side.

## Decks (one per finalist)

1. **Write `boards/deck-<finalist>/spec.json`** (shape in the docstring of `SCRIPTS/deck.py`):
   - `title`, `lang` (the deciders' language), optionally `accent` and `accentDark`
   - `slides[]` with `title`, `text`, `images` and `layout` (hero, grid or split)

   A typical deck runs:
   - the logo big
   - the idea in two sentences
   - the symbol small
   - the colours
   - real uses (the scenes)
   - the one-colour and reversed versions
   - an optional comparison with the other finalist
2. **Run** `python3 SCRIPTS/deck.py boards/deck-<finalist>/spec.json --out boards/deck-<finalist>/deck.html`.
3. **Wording:** every slide text in the deciders' language goes past the `wording-reviewer` before publishing. When you are the renderer agent, list the texts for the caller to send. Do not review them yourself.
4. **Publish:** the main session publishes the page as its own artifact. Before every republish, the caller reads the artifact first.
5. **A later version swap** means editing the spec's image paths and running the script again. Never hand-edit the HTML.

## Share sheets

Run `python3 SCRIPTS/sheet.py logosheet --lockup <lockup.svg> --symbol <symbol.svg> --out exports/share/<name>-sheet.jpg --dark '<hex>'` for each finalist. Also render the 1024 px app icon (`render.py --sizes 1024`). The main session sends them to the chat.

## Hand back

The output paths, what you looked at and what you fixed, and the texts that need a wording review. Under 200 words.
