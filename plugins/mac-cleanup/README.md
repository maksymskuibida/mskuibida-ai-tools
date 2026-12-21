# mac-cleanup

Where a Mac's disk went, and what can leave it — the whole disk, not one folder. Formerly `worktree-cleanup`,
whose worktree gates it keeps unchanged.

## The whole disk

`/mac-cleanup` (or "clean up my Mac", "where did my space go") runs one account of the disk, from the volume down:

1. **One walk** of the Data volume with `du` (`scripts/mac_scan.py walk`), plus the APFS container's volumes,
   every folder `du` could not read, and every file written in the last 30 days.
2. **Six read-only investigators**, one per area (Apple and mobile tooling; containers, VMs and models; caches
   and toolchains; code projects; personal files and apps; the system), started in parallel on Haiku. Each says
   what every big thing is, whether removing it loses anything, and the command that would reclaim it
   ([`references/investigators.md`](skills/mac-cleanup/references/investigators.md) is their contract).
3. **One page** (`scripts/mac_scan.py build`, rendered by [`cleanup.html`](skills/mac-cleanup/cleanup.html) in
   your private **Mac cleanup** artifact): the capacity bar, what grew lately, how much could not be verified and
   which folders need Full Disk Access, then every item grouped, with Remove / Keep per item and a note for Claude.
4. **Removal re-checked at the moment it happens** (`scripts/mac_scan.py remove`): only what you picked, each
   still there, no session working inside, no file open in it, nothing written to it in the last 30 minutes.
   A pick of something the page marked Keep waits for a second yes. Worktrees go through their own gates below;
   tool commands are shown, run one at a time with the same re-check on what they clear (`mac_scan.py check`),
   and measured before and after; anything needing sudo and the manual steps are left to you.

Every size comes from `du`. A size the walk contradicts (a mounted image's contents, a sparse file's apparent
size) is left out rather than shown; what the walk could not read is reported as a number (the Data volume's
consumed bytes minus what was measured), with the folders behind it.

## Apps and Library

"What apps don't I use?" (or the whole-disk run, alongside the walk) reviews installed apps and `~/Library`
together, on the **Apps and Library** tab of the same page (`scripts/mac_apps.py`):

1. **Every app** in `/Applications`, `/Applications/Utilities` and `~/Applications`: bundle size, bundle id,
   version, App Store receipt, whether it is system-owned (only Finder can remove it) and whether it runs now.
2. **Last active from the app's own files**: the newest change to its preferences, container, caches, Application
   Support, saved state, HTTP storage, WebKit and group containers, or "now" when it runs. Spotlight's
   `kMDItemLastUsedDate` counts only when it is not a re-index stamp: after a re-index most apps carry the same
   minute, whatever their real use. Apps with no use in three months are flagged.
3. **The Library mapped to its apps**: every folder of 50 MB or more in the areas apps write to, with its owner (by
   bundle id, the most specific installed one winning, or app name), its kind (cache, data, tool, system) and its
   last change; an app's footprint is its bundle plus its data. A vendor folder several apps write to (`Google`,
   `JetBrains`) is shared and never goes with one app. A folder named for a bundle id Spotlight finds nowhere is
   **left behind**.
4. **Remove-only picking**: one checkbox per row. An app takes its Library folders with it; a left-behind card takes
   all of its folders. The Android SDK and NDK, Docker's data, simulators and macOS's own folders have no checkbox.
5. **Removal** (`mac_apps.py remove`) resolves each pick to exact paths (bundle, small companions, the folders shown
   with it), counts a folder spelled two ways once (APFS is case-insensitive), re-checks each one, lists user-created
   data inside the picks (worlds, mods, screenshots, projects) and will not start until the owner has said whether
   to keep that data and whether to use the Trash or delete permanently. What goes to the Trash is reported as
   moved, not freed. An app whose bundle stays (running, system-owned) keeps all of its data.

## Worktrees

Agent-driven development leaves worktrees everywhere, each carrying its own
`node_modules`. Tens of gigabytes accumulate quickly. The hard part is not finding
them — it is telling apart the ones that are genuinely disposable from the ones
holding the only copy of some commits, or the one a session started using ten minutes
ago.

### Three gates

A worktree is only removable when all three agree, and each catches things the others
miss:

1. **Recoverability** — is HEAD reachable from a remote branch, is the tree clean, and
   what non-git content is in there? `git status` alone answers none of it: it misses
   detached HEADs (as do upstream/ahead counts), and it never lists **ignored** files.
   That last omission matters most. Removing a worktree never deletes commits — they
   live in the common `.git/objects` — so ignored files are the only class that
   removal destroys irreversibly. The scanner asks for them explicitly, subtracts
   recognisable build output (`node_modules/`, `dist/`, `build/`, `.venv/`, `target/`,
   `coverage/`, …) and holds back what remains, naming it in the report.
2. **Reported liveness** — is a session or agent working here? Session listings and
   agent listings each have a blind spot, so both are used.
3. **Observed recency** — when was the directory last touched? Depends on nothing
   being reported correctly, which is why it catches what the first two miss.

### The ordering matters more than the checks

Scanning and deleting are separate acts. A worktree idle at scan time can be someone's
working directory by the time you delete it. So `remove_worktrees.py` re-derives the
recoverability and liveness verdicts from current git state and newly supplied
liveness at the moment of removal, and holds back anything that changed — a tree gone
dirty, a session that claimed it, a HEAD that moved. (Recency is re-derived only when
a *third party* has written since the scan; otherwise the scan's reading is carried
forward and aged, because the scan's own `git status` bumps the index mtime and a
naive re-measure would hold back everything.)

Dry-run is the default, and "fresh liveness data" is enforced rather than assumed: the
remover refuses a liveness file that is the one the scan read, that predates the scan,
or that is more than `--liveness-max-age` minutes old, and refuses a plan older than
`--max-plan-age-hours` or produced on another machine. `--assume-no-live-sessions` is
the explicit override — a claim a human makes, which a file cannot make for them.

### Usage

Claude drives this through the bundled skill; the worktree scripts are also usable directly:

```bash
python3 scan_worktrees.py --roots ~/projects \
  --live-paths-file /tmp/live.txt --json /tmp/plan.json

python3 remove_worktrees.py /tmp/plan.json \
  --live-paths-file /tmp/live-fresh.txt --execute
```

Both are Python 3 stdlib only, no dependencies.

## Tests

```bash
bash tests/regression.sh
python3 -m unittest discover -s plugins/mac-cleanup/skills/mac-cleanup/tests -p 'test_*.py'
```

The unit tests cover `mac_scan.py` (the page's numbers add up, contradicted sizes stay out, removal re-checks) and
`mac_apps.py` (a Spotlight re-index stamp is ignored for last active, a burst across a window boundary is one burst,
a busy day of real use is not a stamp, `Minecraft` and `minecraft` are one folder, data of a removed app is left
behind while its installed namesake's is not, a browser web app named like a real app takes nothing of it, protected
folders are refused even when picked, system-owned and running apps are held, and removal waits for the Trash or
delete answer and the user-data answer).

126 assertions over a throwaway two-repo fixture covering every risk class:
classification, ignored data held back while build output is not, the refusal to act
without liveness data, the happy path, four race conditions injected between scan and
removal (each asserting *which* gate caught it, not merely that something did), stale
and foreign plans, dry-run warning that a plan would be refused at execute time (and
staying silent for an admissible one), `--execute`'s stderr for the missing-liveness
gate asserted byte-exact and single-line (not just a substring, which is exactly what
let that gate's refusal message silently grow a second line once), liveness files that
are stale, copied, dated
into the future (both the boundary the tolerance shrinks to and the ceiling it can
never grow past), or dated with an out-of-range `--liveness-max-age` (rejected by argparse, not silently
clamped), both branch-handling paths, both branches of the `rmtree` fallback, a prune
whose confirming `git worktree list` fails, the refusal of any `--allow-dirty` /
`--allow-untracked` override on both scripts, an older plan (carrying the retired
`allow_*` keys and a stale `review` verdict) degrading safely rather than being
trusted, a missing or malformed plan file failing cleanly instead of with a
traceback, and units a fixture cannot reach.

Each asserts on the fixture's final on-disk state or on the remover's own output,
rather than on what a summary claims. Two caveats stated plainly, because the previous
revision of this file claimed coverage the suite did not have:

- The `rmtree` fallback's **success** path is reached by injecting a `git worktree
  remove` failure with a shim on `PATH`. Nothing that stops git from clearing a
  directory leaves `shutil.rmtree` able to clear it either, so the condition cannot be
  staged from the filesystem. What the test covers is our fallback — the branch taken,
  the note reported, the directory and registration gone — not git's deletion. The
  **failure** path (`rmtree` raising) is tested against a top-level symlink, which
  `shutil.rmtree` refuses to follow by design. That was chosen over an unreadable
  directory because a permissions-based failure does not reproduce under a root CI
  runner, where every directory is readable regardless of its mode bits.
- The suite runs in CI on every push and PR (`.github/workflows/regression.yml`), but
  `main` has no branch protection, so a passing run is not currently required before a
  merge can happen — it reports, it does not gate.

## Install

```bash
/plugin marketplace add ~/mskuibida-ai-tools
/plugin install mac-cleanup@mskuibida-tooling
```

Upgrading from `worktree-cleanup`: `/plugin uninstall worktree-cleanup@mskuibida-tooling`, then install as above.
