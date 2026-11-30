# Stage 9 · Present (optional)

**Goal:** the client shows the finalists to the other people who decide (partners, a board, anyone), one deck per finalist, in those people's language.

**Runs when:** the client named other deciders at kickoff, or asks for decks now. There are as many finalists as the client asks for.

## Steps

1. **Decks from a script.** Spawn `logo-renderer` to build one deck per finalist with `deck.py`. The scenes come from Stage 7, or are rendered for each finalist. A typical deck covers:
   - the logo big
   - the idea in one or two sentences
   - the symbol small
   - the colours
   - real uses (website, app icon, social, card, the product's screen)
   - the one-colour and reversed versions
2. **Language.** Write the decks in the deciders' language or languages. The `wording-reviewer` checks every text for natural phrasing before publishing. Product copy inside the scenes stays in the product's language.
3. **Publish each deck** as its own artifact. Read it right before every republish.
4. **Share sheets:** one JPEG logo sheet per finalist (`sheet.py logosheet`) and the 1024 px icon, sent to the chat so the client can forward them.
5. **Changes after presenting** (a version swap, a wording fix) mean editing the deck spec and running the script again, never hand-editing the page.

## Gate page

None of its own. The decks are the output. Record the deciders' reaction in the stage log in the client's words. When it changes the choice, reopen Stage 5 or 6.

## Outputs

The deck artifacts (links in the README and on the plan page) and the share sheets in `exports/share/`.

## Exit criteria

The decks are published, and the client has the links and the sheets.
