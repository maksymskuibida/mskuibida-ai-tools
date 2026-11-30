# Stage 0 · Kick-off

**Goal:** a project folder, a working drawing setup, and the facts the later stages would otherwise find out too late, all approved by the client.

**Inputs:** the client's request. Product documents if they point at any (read only: never edit a client's repository).

## Steps

1. **Project folder.** Run `python3 SCRIPTS/project.py init <dir> --name "<name>"`, then read the product documents the client points at. Write what you learned into the README's brand-context section: the name and what it means, the product, the buyers and existing colour or type tokens.
2. **Drawing setup.** Run `SETTINGS get vectorAppConnector`, then follow the `drawing-logos` skill's setup for that connector. For a live app, check that the app answers. Never fall back to a headless copy silently, because the client watches the canvas.
3. **Plan page.** Build it with `python3 SCRIPTS/planpage.py plan.json --out boards/plan.html` and publish it. It is read-only and shows:
   - the stage table (optional Stage 9 marked as to be decided)
   - the gate rule in one line
   - a link card per stage, filled in as each gate page appears
   - a revision log

   Write it in the client's language.
4. **The kickoff gate page** (`building-gate-pages`, questions only). Use real options only, mark your proposal, and use a text field where no real options exist. Ask:
   - **Who decides besides the client?** Partners, a co-founder, a board, nobody. Ask which language or languages each reads.
   - **Real product screenshots** for the mockups: website, app, screens, print. If none exist yet, ask the client to say so, because mockups never invent product interfaces.
   - **Where the delivery goes:** a brand repository of its own, a folder in the product's repository, or files only. If it is a repository, ask for its name and whether it exists yet.
   - **Files the client wants to forward** to others, for example JPEG logo sheets, 1024 px icons or PDFs.
   - **Finalists:** one logo, or several finalists to show to others?
   - **Deadline or pace**, if one exists.

   The page ends with Approve the plan / Request changes. Add its link card to the plan page and republish.
5. **Apply the answers.** Write them into the README. Turn Stage 9 on or off on the plan page, and republish it.

## Gate

The kickoff gate page: the answers plus Approve or Request changes on the plan.

## Outputs

`README.md` (brand context, the kickoff answers, the plan link), `stage-log.md` (Stage 0 entry), the plan page URL in the README.

## Exit criteria

- The client approved the plan.
- Drawing works with the chosen connector, or with none.
- The delivery destination, the decision-makers and their languages, the screenshots (or a note that none exist yet) and the forwardable formats are recorded in the README.
