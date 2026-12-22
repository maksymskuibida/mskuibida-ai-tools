# approval-gates changelog

## 1.42.0

Claude cloud sessions (marketplace 1.78.0). Templates changed: none; new script: `artifact_tools.py`, a copy of `shared/artifact-tools/`.

- **The cloud's artifact tools count.** A cloud session has `mcp__claude-artifacts__db_write` and its siblings instead of `ArtifactData`.
  The guard now reads both, in its events and in the transcript, so a page published in the cloud opens its gate and a refused write is
  refused there too. On a computer nothing changes.
- **The page's link in the cloud.** A cloud write names its page by a slug. The web address is taken from the results of
  `list_artifacts` and of a publish; while none was seen, any web address with the row's id counts as the link.
- **Two commands for the agent in the cloud**: `artifact_tools.py files` turns a `writes.json` into calls of `db_write_files`, and
  `artifact_tools.py page` makes a template the whole page `publish_files` needs.
- **The skill and the guard's notes** say which cloud tool stands for which desktop one.

## 1.41.0

Units that are taken: AI-DLC 2.12.0 (marketplace 1.77.0). Templates changed: none; new script: `unit_rhythm.py`.

- **The rhythm of a taken Unit.** A take leaves no claim stamp, so its plan approval and its end were treated as per-stage gates. The
  guard and the skill now read the Unit and its rhythm with `unit_rhythm.py`: the active build's own state first, then the claim
  stamp, at its new place (`aidlc/.aidlc-engine/units/claimed.json`) or the old one.
- **The unit-end gate of a taken Unit.** 2.12.0 asks for it with `aidlc engine bolt checkpoint --action ask --kind unit`, not with a
  stage report. The guard opens the gate there and holds the question, `--action approve` and `--action reject` until the unit-end page
  is published. An approval the engine gives itself in automatic mode needs no page.
- **The verification command question** (header Verification) is no gate.

## 1.40.0

The Units map is drawn at the Units Generation plan approval, before the plan is approved (marketplace 1.66.0). Templates changed: **`maps.html` changed** (a "Proposed — plan not approved yet" note, "proposed" in the tabs and the index, and "since the approved plan" on the next revision; republish it to the same URL once); `map.schema.json` gained `proposed`, `basis` and `previous.proposed`.

- **`units-proposal.json`** (`aidlc-units-proposal/1`, contract/README.md): the agent writes the plan's Units (id, label, name, kind, purpose, needs with why, stories, points).
  `map_bundle.py draft|finalize --kind units --proposal <file>` builds the map from it with the same judgment step (summary and group per Unit).
- **One row, two revisions.** The proposed map is revision 1 of `maps/<intent>-units` (`proposed: true`, `basis: "plan"`). The map built after generation is the next revision of the same row, so the Step 7 page shows what moved since the approved plan.
- **Guard.** The Units Generation Approve Plan question, and the write of its plan page, are refused until a proposed map was published from the proposal drafted last. The stage gate still needs the real map; a proposed map never satisfies it.
- SKILL.md § 8 has the new table row and steps; the plan page links the map in its header as before.

## 1.39.0

Custom per-Unit stages are part of a Unit (marketplace 1.65.0). Templates changed: none (`unit-gate.html` is untouched: the extra rows are `built` rows and the extra stages `header.stages` entries it already draws); new script: `stage_graph.py`.

- **The Unit's stages come from the stage graph.** `scripts/stage_graph.py` reads `.claude/tools/data/stage-graph.json`: the per-Unit stages are those with `for_each: "unit-of-work"`, in stage-number order; a custom
  stage the intent's `aidlc-state.md` does not list does not apply. A Unit's last stage is the last applicable one. No graph, or none marking a per-Unit stage, keeps today's constants (`code-generation`).
- **Gate rhythm.** `gate_guard.py` `unit_rhythm()` treats the Code Generation plan approval and the gate of the Unit's last stage as the Unit's two pages. The unit-end page, its published-link check, the
  registry entry and the link guard follow the last stage (`unit_gate_stage()`); the plan approval stays at Code Generation. A custom stage's folder under `construction/` is no longer mistaken for a Unit folder.
- **The unit-end bundle** lists the documents of the per-Unit stages after Code Generation as `built` rows (`B-n`, titled "<stage name>: <document title>", `where` the document, source key `built:<stage>:<file>`),
  adds the stages to `header.stages` and their documents to `provenance.records`. The plan page is unchanged.
- **Maps.** A Unit is landed when the Unit Progress cell of its last stage is `[x]` (or `merged`), or a `UNIT_COMPLETED` receipt of its last stage; the Unit map is required at the last stage's gate.
- **Run-once custom stages** are per-stage gates under their graph name (`gate_bundle.py`, SKILL.md § 1); tests cover it.
- `contract/README.md` describes the extra `built` rows. `aidlc_links.py` (a shared copy) is untouched: its unit-end registry entries keep `stage: code-generation`.

## 1.38.0

Build and Test gets one test plan of every Unit's deferred points, and every test plan gets copy buttons (marketplace 1.63.0). Templates changed: `test-plan.html` and `unit-gate.html`; script: `test_plan.py`.

- **A third pick at a unit-end gate: "At Build and Test".** Next to Test now and Later on each not-verified row. Approving the Unit with it set tests nothing and holds no
  "Test first" lock; the agent runs `test_plan.py defer`, which records the Unit's not-verified points in `deferred-to-build-and-test.json` in its code-generation
  folder (`buildtest` rows deferred, the others listed as still not verified; `--all` defers every point when the developer says so in chat). The pick is `picks.<anchor> = "buildtest"`;
  a Test first afterwards never tests a row picked At Build and Test.
- **One Build and Test plan.** At the Build and Test gate the skill always offers it. `test_plan.py collect` reads every Unit's deferral record; the agent adds the stage's own
  manual checks (`M-<n>`) from the build-and-test instruction documents. The plan is `kind: "build-and-test"`, `unit: "build-and-test"`, with no unit-end bundle: a `sources` list names each
  point's Unit and V id (`u1:V-3`), `now` and `verifies` hold source ids, and `validate --project-dir` refuses a plan that leaves out a deferred point. Plans of the old kind
  validate and render unchanged. Each point on the page shows the Unit it came from ("u1 · V-3").
- **Finish.** `finish` writes `test-plan.md` and `test-plan.json` into the Build and Test stage folder, and per Unit a `build-and-test-outcome.json` (that Unit's points, by V id) that
  `unit_bundle.py draft --tested` reads like a Unit test plan's outcome; the Unit's deferral record gets each point's state.
- **Copy buttons.** In every test plan, each fenced block in a step's `do` has a Copy button that copies exactly its text, with a "Copied" state and a live-region announcement; the word after the
  opening fence (Terminal, Claude Code, Ask Claude) is shown as a header naming where to paste it. Inline code is a button that copies it. Keyboard accessible; `navigator.clipboard` with a hidden-textarea
  fallback, and, if both are blocked, the text is selected for Ctrl/⌘+C.
- **Guidance.** Sections start where the agent must prepare something; a release project tests from a throwaway tag or build and cuts the real release as the last section, after the plan passed.

## 1.37.0

The unit approvals plan page shows the Code Generation plan's steps one by one, in the plan's own order (marketplace 1.62.0). Template changed: `unit-gate.html`; test changes only elsewhere.

- **Plan order.** Steps are listed in the order of the code-generation plan, numbered by position (`n`, as the bundle has always kept it); the page also sorts by `n`.
  The "Steps by layer" figure that grouped them is gone. The layer (setup, tests, data, logic, api, UI ...) is now a label chip on each step.
- **Collapsed step = number, title, label, read mark, expand control.** File and design-point counts, the revision note and tag, sub-steps, what the step
  implements and the note box moved into the expanded body. Steps start collapsed in every mode; the expand control and the title carry `aria-expanded`.
- **Read mark.** Marking a step read collapses it; unmarking it leaves it collapsed. Read state, counters and filters are unchanged. Older bundles render as before.

## 1.36.0

The Code Generation plan approval of an intent with no Units gets the unit approvals plan page (marketplace 1.61.0). Hook changed: `gate_guard.py`; script: `unit_bundle.py`; template: `unit-gate.html` (title and crumb only).

- **No Units, plan page.** In an intent whose `construction/` holds no Unit folder (Construction runs once, stage folders directly under `construction/`), the
  Code Generation plan approval is a `bundles/<id>` row built by `unit_bundle.py draft --page plan --unit intent` and published in "AI-DLC unit approvals",
  like a unit-end Unit's plan. The guard opens the gate with the Unit id `intent` (the engine's own `unit` stays empty), requires and accepts that bundle,
  and refuses a per-stage `gates/` row for the plan approval as the wrong page.
- **`unit_bundle.py` reads the no-Unit layout.** `--unit intent` with no `construction/intent/` folder reads the design stages and the code plan from
  `construction/<stage>/`. The page is titled "Approve plan" (no U-number); the id is `<intent>-intent-plan-v<n>-<stamp>`. `--page unit-end` is refused for it.
- **Unchanged:** the completion gate of a no-Unit intent stays a per-stage page, and every gate of an intent with Units keeps its flow and rhythm.

## 1.35.4

Each bolt of a Delivery Planning bolt plan is a review item (marketplace 1.57.3). Scripts changed: `digest.py`, `judgment.py`; template: `approval-gate.html`.

- **Bolts are items.** In the `bolt-plan` document, each `## B1 name (U1)` / `## Bolt 1: name` heading (H2, or H3 under milestone H2s) becomes an item `B1`
  of kind `bolt`: the title without the Unit parentheses, the Units it names (title or `**Units:**`), its done-when, confidence hypothesis and demo bullets
  as `fields`, its row of the `Sequence` table as `order`, and the requirements and stories it mentions. The draft asks for a summary, a label and a
  lookFirst per bolt in `judgment.json`, and finalize refuses a blank one, like every other kind. Before, such a plan gave `items: {}` and the page had no
  review points.
- **The review point sits in the bolt.** The bolt view draws each bolt's summary, label, look-first mark and what it relates to at the top of the bolt's own
  section; the items block lists the bolts too, so look-first bolts appear in its tiers. Read dots and B1/Bolt 1 references are unchanged.
- **A bolt plan is not folded away.** The draft no longer suggests `covered` for it (the bolt items hold most of its text): it stays shown in its bolt view.

## 1.35.3

Short bolt headings get the bolt view, and a document with no view of its own is read by section (marketplace 1.57.2). Templates changed: `approval-gate.html` only.

- **`## B1 name (U1)` is a bolt.** The bolt view took only `Bolt 1: …` headings, so a plan that numbered its bolts `B1`…`B11` fell back to plain markdown.
  It now accepts `B<n>` and `Bolt <n>`, with `:`, `—`, `–`, `-`, `.` or a space after the number (a heading such as "Background" is not a bolt), as H2
  or as H3 under milestone H2s. The Unit is read from the title (`(U1)`) or the body; a `Sequence` table (Bolt | Unit | Line | Starts when | Can run
  beside) adds each bolt's line and what it can run beside to the strip. B1 and Bolt 1 both resolve as references, and a reference lands on the bolt, not on
  the Sequence row that names it. A section of the plan that is not a bolt (Not a Bolt, Sources) has its own read dot.
- **A file with only H3 headings is read by section.** A plain document already had one read dot per H2 section (H1 when there are several); a file with
  no H2 had none. Its H3 headings are now its sections, each with a dot, read marks, the Unread filter and the round diff. A file with no headings stays one block.

## 1.35.2

Code plan steps are filed into layers by what they are (marketplace 1.57.1). Templates changed: `unit-gate.html` (two layer labels); `scripts/unit_bundle.py`.

- **Two new layers, `code` and `copy`.** A step whose title says implement / implementation / code (or "build the X", "add a Y") is `code`, not `other`;
  localisation and strings steps are `copy`. A project that names steps by feature no longer gets all its coding steps under "other".
- **The body decides when the title does not.** The files a step names are read: source files are `code`, test files `tests`, `.xcstrings` / `.strings` /
  `.po` / `locales/*.json` `copy`, `.md` and README `docs`. A specific title word (tests, setup, data, logic, api, UI, infra) still wins; the weak words
  (build, check, lint, documentation) yield to the files. Folder and runner steps are `setup`, not `checks`. `other` is the last resort.
- **A rebuilt round no longer shows every step as changed** because its layer was derived again: the round diff compares title, files, sub-steps and
  references, not the derived layer.

## 1.35.1

Fix round 2 of the pages (marketplace 1.57.0): the 16 minor findings of a second on-screen review. The look stays; the experience improves.
Templates changed: `approval-gate.html`, `unit-gate.html`, `maps.html`, the shared `gate-viz`; `scripts/judgment.py`; preview `dev/preview*.py`.

- **The bar says what is compared.** The Rounds control reads "Round 3 vs 2" ("r3 vs r2" on a phone), in the round's colour, on the per-stage
  page, the Unit pages and the maps page (a tag in the maps bar); the bar keeps its height. The first filter pill is "All", with no count.
- **View and actions.** The menu button says what it holds; its Actions row labels Expand all, Collapse all and Mark all read, and a Keys row
  lists n, u, j and k, ? and Esc; pressing ? opens it.
- **Nothing twice.** An opened item's "As written" leaves out the first line its header sentence already says; the same reference is one chip;
  a note is listed once in Your answer (with its pick, or under Notes when it has none).
- **Counts agree.** The Needs you chip counts what waits; a row settled just now stays in place marked Done and is not counted. The header's
  changed / new split is the rows' tags (a row new since the round compared with is tagged "new", whatever round last touched it).
- **One rule for picks.** Do it / Leave it mark the row read, as Test now / Later and the per-stage picks already did.
- **Disclosures and diagrams.** The traceability disclosure opens to the per-id trace, never to its own header again; a diagram wider than its
  frame has a fade, a visible scrollbar and a note; "How the pieces connect" wraps onto lines, labels are whole (cut at a word with an ellipsis
  and a title), and under three pieces it is not drawn.
- **Smaller.** The "What you asked for" card is sized by its text on a phone; a criterion's read dot is named "Mark read: <text>, <verdict>";
  the "Seen, will answer in chat" action sits at the foot of its tile; `judgment.py` names a decision whose summary is only its topic;
  the preview hands the pages whole sentences.

## 1.35.0

Fix round 1 of the pages' rework, for the per-stage page, the Unit pages and the test plan page (`approval-gate.html`,
`unit-gate.html`, `test-plan.html`, the shared `gate-viz`; `maps.html` is not touched). What a first on-screen review of 83 mock pages
found: the look stays, the experience changes. Every number below is the page's own, drawn once.

- **Round changes are always visible, in Clean too.** Every changed, new or removed thing carries a small round tag ("v3 changed",
  "v3 new", "v3 removed", "was Met" on a target whose verdict moved) in the round's colour; removed things are listed where they were,
  struck, in both views. The banner never says "Changes are hidden". The Changed filter shows exactly the changed, new and removed things
  and never drops a block that has changes (the code plan's steps included) or leaves an empty one. The Changed pill, the banner, the
  round timeline and the list of changes read one count; a Unit page compares with its first round by default (a row carries the round
  that last changed it), the Rounds menu picks a later one.
- **Nothing twice.** A record whose targets table became the matrix draws its other sections only (every such table is cut, once per
  Unit); a target named in another record's table links to its matrix row; the ledger names a target by id; an opened item lists no id its
  own text already shows, and says its title once; a criterion does not repeat its title; the criteria bars (the third copy of the same
  counts) are gone.
- **No empty shells.** An items block with no items is not drawn (its traceability line sits at the foot of the evaluation). Units Generation's
  Units are items (`digest.py`: `U<n>` headings, bullets and tables of `unit-of-work.md`, nowhere else); "stories", not "storys".
- **Text / View / Diagram, Changes / Clean never close anything**: every block and section stays as it was, the control stays under the
  pointer, and the record's own view is built, hidden, under a diagram so the read totals do not move.
- **One sticky bar** on the per-stage and the Unit pages: one row at 48 px on a wide screen, at most two to three short rows (98 px) on a
  phone. All / Needs you / Unread / Changed and the readiness counter; Rounds (the timeline and the round to compare with), Sections (Unit
  pages) or Outline (per-stage), and View (Summary | Full, Changes | Clean, Look first, High and critical, Expand all, Collapse all, Mark all
  read) open as menus. The jump chips and "Read x/y" are gone (the counter holds the unread count); every control has a tooltip.
- **Phone**: the Why first paragraph no longer inherits the document chip's `nowrap` (it pushed the page 178 px sideways); a row's sentence
  keeps its width and its tags wrap under it; outline labels wrap.
- **Unit pages open in Summary**; Do it / Leave it sit on the row's own line; "Your answer" lists a note the moment it is written; the
  tiles are numbers the page can show (Look first = what the filter shows, no Steps tile without a plan); a design row's id is no link to a
  verification row; the list marks the current page and mutes the replaced ones with their row counts.
- **Readiness is honest**: something tagged not handled, not met or failing is not settled by being read. It stays in Needs you ("N to
  look at") until the person presses "Seen, will answer in chat" on it; Ready to answer shows only then.
- **Each evaluation card is its own element** with its own read mark; "N to look at first" clears as each card is read.
- **One vocabulary** (round) and English dates (never the browser's locale inside English text).
- **The trace diagram** orders by id (US2.1 before US10.1) and sweeps to untangle; above 10 boxes a column or 36 links it is offered per
  requirement (pick one, see its chain).
- **Test plan page**: the others' width (1180 px), header with an "All plans" link and a status chip, a sticky progress strip with "Next
  step to do", a closing band, no scroll jump on load, visible focus on the Pass / Fail buttons.
- Smaller: a "sources disagree" tag has its own space under the verdict; a heat cell pressed twice clears and a filtered list says
  "Showing n of 48 · Clear filters"; under Unread the target strip leaves when nothing in it is unread; a Reject without a reason is
  "Reject, reason missing" in Your answer; read dots are named by what they mark; tooltips never show markdown table source; no anchor hash
  in a list of changes; Records opens (and says so) on a stage whose files are its content; the "Your answer" block no longer inherits an
  old inline-answer style.
- `dev/preview.py`: a scenario starts at round 1 (the audit is cleared between scenarios); summaries read like an agent's; a Unit
  page's tiles are computed; suggestion rows; the list view holds plan and unit-end pages; gate rows carry links to the maps; a gate of
  the Ideation phase with open decisions (84 pages).
- Tests: `test_fix1_pages.py` (one class per decision) and `drive_fix1.js`; the older drivers read the readiness counter and the blocks
  instead of the jump chips.

## 1.34.0

Fix round 1 for the maps page (`maps.html`): the look stays, the experience changes so a person can use the Unit map to decide what
to build next. Only the maps page, its tests and the maps scenarios of `dev/preview.py` changed.

- **The whole map fits at a glance.** The graph opens in Fit: compact cards (id and a state mark, no summary line), every wave or
  layer in view at 1440 and at 1100 without sideways scrolling. A long wave wraps into several columns; when the width asks for it
  the waves wrap into bands (the 13-layer component map is two bands). Each wave header carries a progress bar of what landed.
  Fit / Comfortable switches to today's full cards, which scroll. The side panel is a 44px rail until a block is picked and never
  more than a third of the width; the layout is made for that width either way, so picking a block never moves the cards.
- **What can I build next.** A Unit whose needs have all landed and that has not landed (nor is being built) is marked **Ready** on
  its card; a Ready now chip in the bar lights only those; the stats line says "n ready". The panel says in words (Ready to start /
  Not ready yet, waiting for ...) and marks each need and each block waiting for it as landed, being built or planned, with
  "1 of 2 landed".
- **Edges you can follow.** The picked block's edges are routed orthogonally in the gutters between columns and the gaps between
  rows, never over a card (same-wave edges go through the gutter), with arrowheads and lanes so they do not overlap. "Show every
  edge" is gone: 80 edges in 7 gutters cannot be made legible, so pointing at (or focusing) a block now previews its edges.
- **Stories and Entities.** They open as a grouped list (a story and its Units as chips, an entity and its components), gaps first,
  with a Gaps only chip carrying the count and a line saying when there are none. The matrix is the other view, offered only when
  it shows something (a gap, or rows and columns that each hold several dots); on a phone only the list is offered. The matrix has
  a legend, column headers that stay visible under the sticky bar, and Only changes since r<n> now leaves out the rows and columns
  that did not change, marks a link that is gone with a struck cross, and the round strip's counts agree with what is listed.
- **One sticky tools row, at most 64px at 1440 and 110px at 390.** Title and stats scroll away; the row holds the map kind switch,
  search, Groups (a menu from four groups up), Ready now, Gaps only, Only changes, Graph / List, Fit / Comfortable and Legend.
  Every control has a tooltip. At phone width the Graph/List and Fit switches are gone (only the list exists there).
- **One colour language with the gate pages.** Landed is a quiet filled tick; new and changed wear the colour of the round they
  came in (`--r2..--r5`) in the same `tag` shape as a gate page, and the word is "round". A Legend button is always one press away.
  The panel's change lines no longer share a class with the tag.
- Typing in the search lets go of the pick (the two no longer fight). One tab stop for the whole graph (arrows move it), no id link
  inside a card (it is in the panel), `/` and the arrows are written in the search box and the legend. Plurals are words (stories,
  entities). Preview data: Unit names and summaries are whole sentences, and some later Units rest only on landed work.

## 1.33.1

The Approval question is no longer refused on the first try at nearly every gate. The check never cared where the link sits; the
texts did. Now they say what the check does.

- Every refusal, hint and Stop reason asks for the page's link anywhere in the text written before the question (first, middle or
  last line; plain or as a markdown link), in the same response as the question. No "first line", no "nothing else on that line".
- The refusal shows its evidence: how many visible text blocks since the developer's last message, that none holds the link, and
  whether the words before the question were thinking, or the link was only in hook context, a tool result or after the question.
  It ends with "Nothing will make this pass later; write the link as text now."
- The note written after a `gates/`, `bundles/` or `plans/` row says the developer has NOT seen the link (hook notes, tool results
  and thinking are invisible to them) and gives a one-line example, `Page: <link>`.
- Not shipped: showing the link from the hook itself through `systemMessage`. The hooks documentation calls it a warning shown to
  the user but does not say that the desktop app or the CLI display it for PreToolUse, or for an allowed AskUserQuestion.

## 1.33.0

Batch 4 of the pages' rework: better presentation of the records, with visuals. Pages changed: `approval-gate.html`, `unit-gate.html`
(`maps.html`, `test-plan.html` and the rows' read keys are unchanged).

- Diagram view of a record (Text / Diagram switch, remembered per viewer): a trace ribbon, a layered diagram, sequence and state
  diagrams, a numbered flow, and every mermaid block drawn by the page itself (the mermaid library is gone). Derived in
  `scripts/diagrams.py`, stored in the gate row (`diagrams`).
- Target heat grid, verification funnel, round timeline (replaces the legend chips), plan steps as lanes, criteria dots.
- Long text: a file's outline, tables that scroll in their own frame with a sticky first column, prose at about 76 characters.
- `dev/preview.py`: every page and scenario with synthetic data, to look at without an account.
- Contract: gate rows may carry `diagrams`; the unit-end bundle may carry `verification {auto}`. `gate_bundle.py` finds
  stage folders of the initialization phase too.

## 1.32.0

Project maps (the AI-DLC maps artifact), required at the gates that settle components and Units.

## 1.31.0

Needs you as a filter, a readiness counter, Your answer, one Records block.

## 1.30.0

One list of targets, a read mark for every thing, round changes on every block.
