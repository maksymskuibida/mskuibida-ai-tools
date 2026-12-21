---
name: mac-cleanup
description: Find what fills a Mac's disk and reclaim it safely — the whole disk, not one folder. Walks the Data volume once, has six read-only investigators explain each area (builds, simulators, Docker and models, caches, projects, personal files, system), says how much it could not verify, and publishes one page in the developer's "Mac cleanup" artifact where they pick what to remove; picks are re-checked at the moment of removal. Its Apps and Library mode reviews installed apps with the data they keep in ~/Library, their last real use, and data left by apps that are gone. Includes the worktree gates (unpushed work, live sessions, recent activity). Use whenever the disk is full or filling ("where did my space go", "clean up my Mac", "what can I delete"), whenever someone asks which apps they don't use or which worktrees are safe to delete, and before any bulk `git worktree remove` or `rm -rf` over checkouts or caches. A question about one known folder ("how big is node_modules here") is a plain du, not this skill.
---

# Mac cleanup

A full disk is rarely one thing. On a developer's Mac it is usually a dozen: simulator runtimes, Docker's disk
image, Xcode's compilation cache, worktrees each with their own build output, a second copy of an app's VM,
swap, a prepared macOS update. The value of this skill is an account of **the whole disk**, from the
volume down, that says what every big thing is and whether removing it costs anything, and then removes only
what the owner picked, re-checked at the moment of removal.

Two ways this goes wrong, and the rule against each:

- **Removing something that was in use or irreplaceable.** Nothing is removed that the owner did not pick on the
  page, and everything picked is re-checked against the disk as it is at removal (exists, no running session
  inside, no open file, nothing written in the last 30 minutes). Worktrees go through their own three gates.
- **A confident account that is not true.** Every size comes from `du`; a size the walk contradicts (a mounted
  image's contents, a sparse file's apparent size) is left out, and what the walk could not read is reported as
  a number, never folded in silently.

## Workflow

Scripts live in `${CLAUDE_PLUGIN_ROOT}/skills/mac-cleanup/scripts/` (below: `$SC`). Use a scratch folder for
everything (below: `$OUT`); nothing is written into projects.

### 1. Walk the disk and start the investigators — at the same time

```bash
python3 "$SC/mac_scan.py" walk --out "$OUT"          # run_in_background: 3–5 minutes
```

It records the APFS container (`volumes.json`), every folder's size to depth 9 (`walk.tsv`), every folder
du could not read (`walk.err`) and every file over 1 MB written in the last 30 days (`recent.tsv`).

Start the Apps and Library collector alongside it (`mac_apps.py collect`, see [Apps and Library mode](#apps-and-library-mode)).
While they run, spawn the **six investigators** of [`references/investigators.md`](references/investigators.md)
in one message, each on Haiku, each brief its shared part plus its area. They write `$OUT/agents/<area>.json`.
Do not duplicate their work while they run.

### 2. Worktrees, with liveness

Collect liveness and scan worktrees exactly as [`references/worktrees.md`](references/worktrees.md) § 1 says
(session cwds and agent names into two files, then `scan_worktrees.py --json $OUT/worktrees.json`). Keep the
live-paths file: `build` marks items a session works in.

### 3. Build the page's rows

When the walk and all six investigators are done, write a short Markdown summary for the top of the page (where
the space went, what grew in the last 30 days, the biggest safe wins, two to five lines) to `$OUT/summary.md`. Write
"about 57 GB", never "~57 GB", and full paths or code spans for home paths: the page renders Markdown, where `~` strikes
text through. Then:

```bash
python3 "$SC/mac_scan.py" build --dir "$OUT" --out "$OUT/page" --worktree-plan "$OUT/worktrees.json" \
  --live-paths "$OUT/live-paths.txt" --summary-file "$OUT/summary.md"
```

It prints `{"id", "writes", "batches", "items", "suggestedBytes", "unverifiedBytes"}`. Read its stderr: each
`left out` line is an investigator's size the walk contradicts. Large folders no investigator explained become
rows of their own ("Not yet explained"), so nothing big goes missing.

### 4. Publish the page

`Artifact` → `action: "list"` → the artifact titled **Mac cleanup**. If there is none, publish
[`cleanup.html`](cleanup.html) from this folder once: `capabilities: {db: {}, user: {}}`, `icon: "chart"`,
description "Where the disk went, and what to remove: pick per item, Claude re-checks before removing."
Reuse its URL from then on; after a plugin update republish this file to the same URL (rows stay). Then send
the rows with one `ArtifactData` `batch`: the `writes` array of `writes.json` as it is (or each file named in
`batches`, in order).

Send the link `<artifact url>#<id>` in a message with, in plain words: the three biggest things, the safe total,
and **how much could not be verified** — `unverifiedBytes` (the Data volume's consumed bytes minus what the walk
measured) with the folders behind it. The owner grants access themselves (it is a security setting): System
Settings › Privacy & Security › Full Disk Access › turn on Claude (or the terminal running Claude Code), reopen
it, and scan again. Then ask them to pick on the page and say when they are done.

### 5. Remove what was picked

On "done": `ArtifactData` `get` of `scans/<id>`, save its `picks` to `$OUT/picks.json`, collect liveness again
(fresh files, as for worktrees), then:

```bash
python3 "$SC/mac_scan.py" remove --scan "$OUT/page/scan.json" --picks "$OUT/picks.json" \
  --live-paths "$OUT/live-paths-fresh.txt"                    # dry run
```

Show the owner what it would remove, what it held back and why, and confirm. Its **Marked Keep on the page**
section lists picks of items the page itself called Keep: an iOS runtime simulators still use, the Android
emulator every virtual device needs, an app itself. Ask about those separately, saying what each one breaks (and
what names it: test scripts, a list of device slots), and pass `--include-keep` only after the owner says yes to
them again. Then:

- **Plain folders and files** (`kind: path`): the same command with `--execute`. It re-checks each one first and
  counts only what is gone afterwards. A folder holding an app bundle can fail with "App Management": macOS lets
  Finder delete it, not a script; give it to the owner ("drag it to the Trash").
- **Worktrees**: `remove_worktrees.py --only <paths>` with fresh liveness, per `references/worktrees.md` § 3.
- **Tool commands** (`kind: command`: `xcrun simctl runtime delete`, `docker volume rm`, `npm cache clean`, …):
  one at a time, each shown before it runs. Right before each, run `mac_scan.py check --live-paths <fresh file>
  <folders it clears>` (`npm cache clean` clears `~/.npm/_cacache`, `uv cache clean` clears `~/.cache/uv`): it
  holds a folder a running process or session is using or that was written in the last 30 minutes, as a
  package-manager cache serving a running MCP server or build is. Skip a held one, or use the narrower command
  (`uv cache prune`). Run `check` again afterwards: the difference in its sizes is what the command freed. A
  command that needs an app closed ("quit Chrome first") waits until the owner says it is closed. The **Need
  sudo** section is the owner's to run.
- **Manual steps** (`kind: manual`: an app's setting, installing a prepared macOS update): list them for the owner.

What a command frees does not always show at once, so measure where the space really is:

- **Docker** frees space inside its VM disk: measure
  `~/Library/Containers/com.docker.docker/Data/vms/0/data/Docker.raw` with `du -sk` before and after, not
  `docker system df`.
- **`xcrun simctl runtime delete`** unregisters a downloaded runtime at once, and its dyld cache under
  `/Library/Developer/CoreSimulator/Caches/dyld` goes with it, but the disk image under
  `/System/Library/AssetsV2/com_apple_MobileAsset_iOSSimulatorRuntime/<hash>.asset` can stay until macOS purges
  it. Measure that folder; while it is still there, report it as pending, not freed.

### 6. Report what was freed

From what was removed and measured, never from what was planned. `df` before and after is not proof: other
sessions write to the disk meanwhile. Say what was held back and why, and repeat the unverified amount and the
access steps if they still apply.

## Apps and Library mode

Installed apps and `~/Library`, reviewed together: every app with the data it keeps, the Library's big folders with
the app each one belongs to, apps idle for three months, and data whose app is gone. Run it **with the whole-disk
scan** (start `collect` in step 1, next to the walk) or **on its own** when someone asks about apps ("what apps
don't I use", "which apps take the most space", "what did old apps leave behind"). It is the "Apps and Library" tab
of the same **Mac cleanup** page; the script is `$SC/mac_apps.py`.

1. **Collect** (read-only, a minute or two: one `du` over `~/Library`):

   ```bash
   python3 "$SC/mac_apps.py" collect --out "$OUT/apps"      # run_in_background
   ```

   It measures every app in `/Applications`, `/Applications/Utilities` and `~/Applications` (bundle size, bundle
   id, version, App Store receipt, owner uid, running now) and every folder of 50 MB or more under Application
   Support, Containers, Group Containers, Caches, Android, Developer, pnpm, Logs, Metadata and Mail. **Last active**
   is the newest change to the app's own files (its preferences plist, container, caches, Application Support,
   saved state, HTTP storage, WebKit, group containers), or "now" when it runs. Spotlight's
   `kMDItemLastUsedDate` counts only when it is not a re-index stamp: a re-index stamps many apps within minutes,
   and that date says nothing about use. If the printed `stampDays` misses a re-index the owner knows of, pass
   `--reindex-day YYYY-MM-DD`. Folders map to an app by bundle id (the most specific installed id wins: Chrome Canary's
   folders are not Chrome's), app name or product name. A vendor folder several apps write to (`Google`,
   `JetBrains`) is **shared**: shown with the vendor's apps, never removed with one of them. A folder named for a
   bundle id that Spotlight (`mdfind`) finds nowhere is **left behind**. Web apps (Chrome's, Safari's "Add to
   Dock") own no Library folder.
2. **Look, then build.** Read `apps.json`. For the biggest folders, and every folder with no owner, look inside
   and write a note (what it holds, who wrote it) to `$OUT/apps/notes.json`, and two to four lines on where the
   space is and what is idle to `$OUT/apps/summary.md` (both optional; `build` skips a file that is not there): `{"Application Support/minecraft":
   {"note": "Worlds and mods of the Java edition; the launcher is gone", "owner": "Minecraft"}}`. Then:

   ```bash
   python3 "$SC/mac_apps.py" build --apps "$OUT/apps/apps.json" --out "$OUT/apps/page" \
     --notes "$OUT/apps/notes.json" --summary-file "$OUT/apps/summary.md"
   ```

   Send its `writes.json` with one `ArtifactData` `batch`, as for a disk scan. The link is
   `<artifact url>#<id>` (the id starts with `apps-`).
3. **Picks are Remove only**: one checkbox per row, no Keep. Ticking an app takes the Library folders shown with
   it; a left-behind card takes all of its folders. The Android SDK and NDK, Docker's data and app, simulators and
   what macOS keeps carry no checkbox. On "done": `ArtifactData` `get` of `appscans/<id>`, save its `picks` to
   `$OUT/apps/picks.json`, collect liveness fresh, then the dry run:

   ```bash
   python3 "$SC/mac_apps.py" remove --apps "$OUT/apps/apps.json" --picks "$OUT/apps/picks.json" \
     --live-paths "$OUT/live-paths-fresh.txt"
   ```

   It resolves every pick to exact paths (an app: its bundle, its small companions — preferences plist,
   `Containers/<id>`, `Caches/<id>`, `Application Scripts/<id>`, saved state, HTTP storage, WebKit, logs, group
   containers — and the folders the page showed with it), counts a folder spelled two ways once (APFS is
   case-insensitive: `Application Support/Minecraft` is `/minecraft`), and re-checks each one (exists, not running,
   no session or open file inside, nothing written in the last 30 minutes).
4. **Ask two things before anything goes**, each on its own:
   - **User-created data inside a picked folder** (the dry run's list: game worlds, mods, screenshots, a design
     app's projects or `Local Store`): keep only those folders (`--keep-user-data`) or remove them too
     (`--remove-user-data`). Name each one with its size.
   - **Trash or delete permanently** (`--trash` / `--delete`). The Trash keeps what was moved until it is emptied,
     so nothing is freed on disk yet: say so.

   `--execute` refuses to start until both are answered, and `--remove-user-data` covers only the folders the
   last dry run listed: if the re-check finds one the owner was not shown, it refuses; run the dry run again and
   ask. An app whose bundle stays (running, system-owned, held, refused) keeps all of its data: everything else of
   that pick is held with "remove the app first, then run again". A symlink in the Library moves as the link; its
   target is never entered. System-owned bundles (owner uid 0, as App Store apps
   are) and any bundle macOS refuses to move are the owner's to drag to the Trash in Finder; list them.
5. **Report** per item what was moved or deleted, measured before and after, never from the plan.

## Never

- Never remove what the owner did not pick, never widen a pick to its parent folder, never run a cleanup command
  "while we are at it".
- Never run a command that would clear more than its row says. `build` rewrites the wrong ones it knows of (a
  sweep of `node_modules` under `~/.nvm` deletes npm itself); read every other one before running it.
- Never use sudo, change a security setting, delete a local snapshot or touch a system volume yourself; those are
  steps for the owner.
- Never stop, start or recreate containers to measure or clean them; shared test infrastructure lives there.
- Never write picks or notes into the page's rows: they are the owner's.
- Never widen an apps pick: an app takes only its bundle, its companions and the folders the page showed with it;
  a folder takes only itself. Never offer or remove the Android SDK or NDK, Docker's data, or a simulator folder
  from the apps mode.
- Never decide about user-created data (worlds, saves, mods, screenshots, projects) inside a picked folder: ask
  about it separately, by name and size, before anything is removed, and ask Trash or delete permanently.
- Never count something moved to the Trash as freed: it is freed when the Trash is emptied.
- Never remove an app's data while its bundle stays, and never remove a shared vendor folder with one app.
