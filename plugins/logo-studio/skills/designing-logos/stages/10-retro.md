# Stage 10 · Retro

**Goal:** what this run learned goes back into the plugin, so the next run starts smarter.

**Inputs:** the stage log (every part), its `Learned:` lines, and the client's words about the process.

## Steps

1. **Collect.** Gather every `Learned:` line and every place where a stage took more than two rounds. For each, ask what caused the extra round.
2. **Ask the client** three short questions in chat or on a small form:
   - What should the next run do differently?
   - What was the most useful step?
   - What was tiring?
3. **Draft lessons.** Write each lesson as one line, stated as what to do and why. Keep only lessons that hold beyond this project; project-specific facts stay in the project folder. Check that a lesson is not already in [lessons.md](../../../references/lessons.md) or in a stage reference.
4. **Propose the change.** Show the draft lessons in chat, along with any edits to the stage references they imply. On the client's yes, open a pull request into the plugin's repository:
   - Find the repository from the marketplace that installed the plugin (`claude plugin marketplace list`), or ask.
   - Check write access: `gh repo view <repo> --json viewerPermission`.
   - **With write access:** branch, commit, push the branch and open a pull request. Never push to main.
   - **Without it:** fork, push to the fork and open a pull request from there.
   - Bump the plugin's version where the repository's rules ask for it.
5. **Client preferences, not lessons** (for example "always show 10 thumbnails"), go into the settings, through `SETTINGS set` or `SETTINGS amend`, with the client's yes.

## Gate

The client approves the lessons, and the PR link goes on the plan page.

## Outputs

The PR into the plugin repository, any settings amendments, and the retro entry in the stage log.

## Exit criteria

The lessons are proposed through a PR, or the client declined.
