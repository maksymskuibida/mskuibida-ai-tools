# Stage 7 · Real world

**Goal:** the frozen logo proven on real uses, large and small, before files are delivered.

**Inputs:** the frozen shape and colours, the product's real screenshots (kickoff), the brief's list of uses.

## Steps

1. **Mockups.** Spawn `logo-renderer` with the frozen files, the screenshots and the list of scenes. It runs `scenes.py`. Text inside the scenes is in the product's own language. Mockups never invent product interfaces: use the real screenshots, or leave a neutral block where none exist. Typical scenes:
   - **Large:** website hero, deck cover, social post and avatar, business card, email signature.
   - **Small:** app launcher icon, favicon at 16 and 32 px, the product's own screen, a sticker.
2. **Look at every image the renderer returns** before showing it. Broken layouts and wrong logo versions happened in the first run.
3. **Tests**, each a short note on the gate page:
   - **Squint:** blurred, the shape still reads.
   - **16 px:** the symbol is recognisable on white and on dark.
   - **One colour and reversed:** both still hold.
   - **Five-second recall:** describe what a newcomer remembers. A fresh-eyes check can stand in for this.
   - **Register look:** spawn `logo-researcher` for a quick similarity look in the trademark registers that matter for the client (TMview, DPMA, EUIPO, USPTO and so on). This is a look, not legal advice, and the page must say so.
4. **Live rounds** if the client wants a scene changed or a version compared, for example two finalists side by side.

## Gate page

Large and small scenes as cards, the tests with their results, the register look with its caveat, and Approve or Request changes.

## Outputs

The scene images in `exports/scenes/`, and the test and register notes in the stage log.

## Exit criteria

The client approved the logo in its real uses. Any change they asked for reopened Stage 5 or 6 and passed its freeze again.
