# approval-gates

At every AI-DLC approval gate, the stage's documents become one readable page in a private
artifact, **AI-DLC approval gates**, published once per developer from the template in this plugin.
The agent writes the documents as rows, sends the page's link in a message before the gate question, and the developer
reads them there: the summary, the review brief, then every document of the stage in a view made for
its kind. A note per document goes back to the agent, which quotes it when the developer chooses
Request Changes. The decision itself is given in chat; the engine's gate question is unchanged and the
page holds no decision.

```
skills/approval-gates/SKILL.md            the procedure the agent follows at every gate
skills/approval-gates/approval-gate.html  the per-stage template — the data contract is in its header
skills/approval-gates/unit-gate.html      the unit-end template: a Unit's plan page and unit-end page
skills/approval-gates/test-plan.html      the test-plan template (artifact "AI-DLC test plans")
skills/approval-gates/maps.html           the project-maps template (artifact "AI-DLC maps")
scripts/diagrams.py                       derives a record's diagrams for the gate row (called by gate_bundle.py)
dev/preview.py                            writes every page and scenario with synthetic data, to look at without an account
scripts/map_bundle.py                     builds a map's row from the intent's records (draft, finalize, check)
skills/test-plan/SKILL.md                 /approval-gates:test-plan
scripts/test_plan.py                      validates, publishes and finishes a test plan
skills/release/SKILL.md                   /approval-gates:release
scripts/gate_bundle.py                    builds the rows for one per-stage gate from the intent's files
scripts/unit_bundle.py                    drafts and finalizes a Unit's gate bundle (unit-end rhythm)
scripts/validate_bundle.py                checks a gate bundle against its contract
contract/                                 the gate-bundle contract: README.md and gate-bundle.schema.json
hooks/gate_guard.py                       the guard (hooks/hooks.json registers it)
```

## An intent with no Units

When the intent has no Units (no units-generation: Construction runs once for the whole intent), the Code Generation **plan approval** gets the same
plan page as a unit-end Unit, published in "AI-DLC unit approvals" and titled "Approve plan". Its completion gate stays a per-stage page in "AI-DLC
approval gates". The page is built with `unit_bundle.py draft --page plan --unit intent`; `intent` stands for the whole intent.

## The Units map at the plan approval (1.40.0)

At the Units Generation plan approval (Approve Plan) the agent draws a **proposed** Units map from the plan (`units-proposal.json`, `map_bundle.py draft --proposal`) and links it before the question, so you see the decomposition before approving it. The page marks it "Proposed — plan not approved yet". After the Units are generated, the stage gate's map is the next revision of the same row and shows what moved since the plan. `maps.html` changed: republish it once.

## Custom per-Unit stages (1.39.0)

Engine plugins can add stages to a project's stage graph (`.claude/tools/data/stage-graph.json`). A stage with `for_each: "unit-of-work"` is part of every Unit; the last applicable
one is where the Unit ends (Code Generation when the graph says nothing else). Under the unit-end rhythm the plan approval stays at Code Generation's plan, the unit-end gate is the gate of the last
stage, the unit-end page lists the custom stages' documents as `built` rows, and a Unit counts as landed on its last stage. A run-once custom stage is a per-stage gate under its graph name. `unit-gate.html` is unchanged.

## A Unit with the unit-end rhythm

A team Unit with the `unit-end` rhythm (the `unit-claim` plugin asks for the rhythm before the Unit is taken or claimed) runs its
design stages with their reviewer rounds and no approval between them. You stop twice:

- **The plan page**, at the Code Generation plan approval. This is your one look at every design stage. It shows:
  - where the design narrows something already approved;
  - every assumption the agent made;
  - reviewer findings that were waived or left open, each with what in the plan settles it;
  - changes to what people see, stored data, API or MCP shape, security and dependencies;
  - the code plan, in build order;
  - the tests, grouped;
  - your answers, one group per questions file.
- **The unit-end page**, at the Unit's one gate. It shows:
  - what changed after the plan was approved, or "the design stays as approved";
  - what isn't verified yet;
  - what was built, in plain words, with a small map of how the pieces connect;
  - the approved design.

The plugin finds the Unit and its rhythm with `scripts/unit_rhythm.py`. For a Unit that was **taken** (AI-DLC 2.12.0) they are in
the build's own `aidlc-state.md`: `Unit Build`, with Construction Iteration `unit-major` and Construction Checkpoints `enabled`
meaning unit-end. For a **claimed** one they are in the claim's stamp. A taken Unit's end gate is the engine's Construction
checkpoint (`aidlc engine bolt checkpoint --kind unit`): its `ask` opens the gate, and the question and the recorded answer wait
for the page.

Each page is one **gate bundle**: a JSON file whose contract is [`contract/README.md`](contract/README.md) and
[`contract/gate-bundle.schema.json`](contract/gate-bundle.schema.json). `unit_bundle.py draft` fills every row it can
take from the records. The agent then labels each row by what it costs if wrong: critical, high, medium or low, or
core, main or minor for built pieces. It also picks "look first", rewrites titles in plain words, and writes the
sections the records can't give. `unit_bundle.py finalize` marks what changed since the last presentation and
validates the bundle.

The page lives in a second private artifact, **AI-DLC unit approvals** (`unit-gate.html`, with the `db` and `user`
capabilities):

- The page opens in Summary: one line per row, a row opens on demand (Full opens every row with its note field). Pressing a
  row's read dot marks it read and folds it; marking it unread opens it again. Mark all read folds every row. A suggestion's
  Do it / Leave it sit on the row's own line.
- One sticky bar, one row (the same bar as the per-stage page): the filters (All, Needs you, Unread, Changed) and the readiness
  counter, then Rounds (the timeline, and the round to compare with), Sections (jump to a block) and View (Summary | Full,
  Changes | Clean, Look first, High and critical, Expand all, Collapse all, Mark all read), each a menu.
- Rounds v2, v3 and so on each have their own colour, down to the sub-step. A row carries its round's tag ("v3 changed") in both
  views, removed rows are listed where they were, struck, and Changed (compared with the first round by default) shows all of it.
- Read marks are yours. On a new revision, only the changed rows turn unread.
- Every reviewer finding, requirement and NFR row says where it is handled (a plan step, a document section, a code or
  test file, a later Unit: a green chip that opens it) or why it is not (the reason in a line under the row, with your
  words quoted when it is your reason). `finalize` refuses a bundle with a row that does neither (1.21.0).
- Notes on rows, and Do it / Leave it on suggestion rows, reach the agent with your chat answer. The decision itself
  is given in chat.

Per-stage pages open on Claude's evaluation of the stage (below); the Build and Test stage adds its own views.

### Build and Test

At the `build-and-test` gate `gate_bundle.py` also reads the stage's tables into `buildTest` on the gate row
(`contract/build-test.schema.json`), and the page shows, above the usual documents:

- a **results strip**: commands passed out of run, line coverage per repository as a bar against its floor, and the
  Met / Not Met / Unverified / N/A counts (press a count to filter the matrix);
- **Needs you, a readiness counter, Your answer and Records** (1.31.0), on the per-stage page and the Unit pages:
  - **Needs you** is a filter in the sticky bar (with a count), not a block: it shows only what waits on the person, each thing
    in its own block, as the same DOM node and read key it has under All. One function (`needs()` on the stage page, `needs()`
    in `unit-gate.html`) defines it: a target with no pick, a finding not sorted, a suggestion with no Do / Leave, a
    not-verified point with no Test now / Later (decisions: they leave when picked, never when read), and an item nothing
    handles, a criterion that fails or is not judged, a failed command, a target the sources disagree on (no decision to make:
    reading one does not settle it; it leaves when you press "Seen, will answer in chat" on it). A row picked while the filter
    shows stays, greyed, until the bar is pressed again; pressing the pick again undoes it.
  - **Readiness counter** in the bar: "4 decisions left · 2 to look at · 12 unread" (a part at zero is hidden, all zero says
    "Ready to answer" and goes to Your answer; "to look at" are the not-handled, not-met and failing things not yet acknowledged). Each part jumps to the next such row; keys `n` (next decision) and `u` (next unread), silent
    inside fields. The change stepper's keys are now `j` / `k` (they were `n` / `p`).
  - **Your answer**, the last block: target picks, finding sort, suggestion and test picks, notes, each linking back; it says
    the decision itself is given in chat. Read-only, stores nothing.
  - **Records**, one closed block at the bottom with a row per file (kind, why it is there, round tag, read dot): files the
    evaluation does not cover first (unread until read), then the target-matrix source, the instruction files, the covered
    files. It replaces the document list, Reference and As written; read keys are unchanged. On the Unit pages it holds the
    answers and the approved design. A page with nothing else to read opens Records.
  - **One row pattern**: the read dot ends the first line of a target row like every other row; criteria rows got the same
    chevron the others open with; one `nsettled` look. Nothing restyled otherwise.
- **one list of targets** (1.30.0): every target once, however many files list it (the worst verdict wins; a target whose
  files disagree carries a "sources disagree" tag with both verdicts). The open ones, Not Met first and then Unverified,
  sit at the top with their decision in the row: Accept as known, Follow-up or Fix now, with an optional note; Met and
  N/A fold under a count. Filter chips by verdict and by Unit, a search by ID or text, evidence codes whose legend shows
  on hover, and "n of m chosen" on the header. The picks are saved in the row (`targetPicks`) and the agent reads them
  with your chat answer: Fix now becomes a Request Changes naming those targets, Follow-up is recorded as follow-up
  work, Accept as a known limit. A file whose targets table became the list is folded, with a line saying where its
  table is, and an item of "What the stage says" that is one of the targets links to its row instead of repeating it;
- the build, integration, performance and security instruction files are rows of the closed **Records** block (see 1.31.0).

If the tables are not found, the stage looks like any other.

## What you see

On both pages every id (US1.1, AC1.1.2, FR1.4, NFR3, BR1.2, Q4, U31, C2, E7, ADR-009, R-01 and every other kind the
project's documents define) is a link with a tooltip, on hover and on keyboard focus, saying what it is and where it is
written: live when the page shows its definition (a click opens what holds it, lands there and flashes it), dotted when
it is defined elsewhere in the project (a click says so), dashed when no document defines it. The pages find ids the one
shared way (`shared/aidlc-ids`, the `project-ids` plugin): the writer syncs the project's id map and stores what each id
the page shows is, nearest the stage's documents, so a Q1 or R-01 is this stage's and a BR1.1 this Unit's.

A page per gate, newest first in a list grouped by intent. A gate looks and works like the unit approvals page:

- A header card with the stage, the intent and phase, and its facts: the round (and why), the documents, the open
  findings and your notes.
- A sticky bar, one row (two to three short ones on a phone): the filters (All, Needs you, Unread, Changed, each with its count)
  and the readiness counter, then Rounds (the timeline and the round to compare with), View (Changes | Clean, Expand all,
  Collapse all, Mark all read, With notes) and, on a narrow screen, Outline. On wide screens an outline of every document's
  sections sits beside the blocks; on a phone it opens from the bar. Every control has a tooltip.
- Read marks are yours: a block is marked read with its dot. On a new round only the blocks whose text changed turn
  unread.
- From the second presentation of a stage on, the page compares itself with the previous one: changed and new
  documents, and the changed sections inside them, carry the round's colour, and the Changed filter shows only those.
- Then the blocks: the agent's summary, the review (verdict, open-finding count, a findings table whose rows open to
  the finding, where and required action), then every document, each with its sections collapsible and an Add a
  note button for a note to Claude. A note says whether it is saving, saved or not saved; a failed save is sent again
  when you type, or with Retry in the bar. Everything starts open; pressing a block's read dot marks
  it read and folds it (unread opens it again), and a block already read starts folded. A document longer than a
  database row is split at its headings and joined back on the page.

Each document kind has its own view, with a Text switch back to the document as written:

- **entities.md**: an entity diagram from the `entities:` block's relations, then a section per entity
  with its attributes (type, required, unique, default, limits, allowed values), constraints and
  relations.
- **rules.md**: the `rules:` block as a table per group (BR1, BR2, …), filterable by category and
  searchable; a row opens to the rule's logic, trigger, violation and source.
- **components.md**, **logical-components.md**: a dependency graph (calls solid, events dashed) and a
  card per component with what it does, what it depends on, who uses it and its entities.
- **unit-of-work-dependency.md**: the `units:` block as build layers, first the Units with no
  dependencies. **unit-of-work.md**: a section per Unit with its facts. **unit-of-work-story-map.md**:
  the map grouped by Unit.
- **stories.md**: cards by epic with priority, traces and every acceptance criterion split into
  Given, When and Then. **requirements.md** and the NFR files: a table per group, searchable.
- **decisions.md**: a card per ADR with its status, the Decision open and Context, Consequences and
  Alternatives folded. **bolt-plan.md**: a strip of Bolts with their points, then each Bolt.
- **contract-summary.md**: a section per contract; an OpenAPI block becomes an operations table, a type
  sheet a table per type. **traceability.json**: coverage by status.

- **Ideation and Inception documents**: **requirements.md** reads the table, the `- **FR1.1**` bullet
  and the titled `- **NFR1 Title:**` bullet (sub-bullets and source tags kept) as one table per group;
  **feasibility-assessment.md** shows the verdict as a banner and each area's rating as a chip;
  **raid-log.md**, **constraint-register.md**, **stakeholder-map.md** and the risk register of
  **risk-and-sequencing-rationale.md** are grids with the id linked, likelihood, impact and severity as
  chips, and a tally strip over the sections; **team-practices.md** and **team-allocation.md** fold each
  labelled practice under its label; **discovered-rules.md** marks ALWAYS and NEVER lines;
  **user-stories-assessment.md** shows the decision as a banner; **wireframes.md**, **mockups.md** and
  the other screen documents frame every ASCII screen with its heading as caption and add an "All
  screens" section that shows them side by side. **intent-statement.md**, **scope-document.md**,
  **intent-backlog.md**, **evidence.md**, **user-flow.md** (Mermaid flows drawn),
  **interaction-spec.md**, **design-system-mapping.md** and **accessibility-checklist.md** get a facts
  row from their bold-label lines, tables as grids (a filter bar over 8 rows), numbered lists as
  steppers and every H2 as a collapsible section. Source tags such as `[Q3]` or `[assumption]` are
  quiet tags, and a `Q` id links to its question.

Every id that names something in the gate (FR1.2, BR3.5, US1.1, AC1.1.2, ADR-003, U3, C4, R-02, Step 2), every
entity, component or type name, and every file name of a document in the gate is a link: hover or focus it for the
text, press it to jump there and see it highlighted. An id of a known kind (FR, NFR, BR, US, AC, ADR, U, Q, Step,
Bolt, RAID, R-) whose target is not in the gate is still shown as a link: its tooltip says what kind of thing it is,
and pressing it says it is not in this page. Badges explain themselves the same way: severity, likelihood and impact,
priority, verdicts, statuses, source tags such as `[Q3]` or `[assumption]`, and the change marks. A document whose
shape is not recognised is Markdown with every H2 a collapsible section.

## Claude's evaluation (1.24.0)

A per-stage page no longer opens on the stage's documents split into lines. It opens on the agent's **judgment of the
stage against its rules**:

- `gate_bundle.py draft` gathers what the stage is judged against (`scripts/criteria.py`): the engine's definition of the
  stage (its Constraints and what each file it writes must hold), the reviewer's checklist (its Core Review Questions and
  the stage's "What to Check"), the project's settled rules (every NEVER / ALWAYS bullet of the memory files that apply)
  and what earlier stages settled (one per document the stage consumes). It writes them to `criteria.json`, an empty
  `judgment.json` and a `todo` list, and no batch.
- The agent judges in `judgment.json`: a verdict per criterion (holds, fails, not relevant), what approving decides, what
  to look at first and why, what is solid, the risks, gaps and conflicts with earlier stages or rules (each point with the
  criteria, items or files it rests on), one sentence and an importance label per item, and which files the items cover.
- `gate_bundle.py finalize` refuses the row, one line per problem, until all of it is there (no ellipsis, no source that
  names nothing, every failed criterion named in a point); the guard refuses a `gates/` row without it the same way.
- The page leads with **Claude's evaluation**, then **What the stage says**: each item as the agent's sentence with its
  label, grouped Look at first / Matters most / Main / Minor; opening one shows it whole, as written (a rule's logic, a
  story's criteria). Items an earlier stage settled, items unchanged since the last round and the traceability fold away
  with a count. Every file of the stage sits in the one closed **Records** block at the bottom (1.31.0).
- After Request Changes, the next draft carries the summary and label of every item whose text did not change.
- **What changed in round N.** A revision round's page opens on what you asked for at Request Changes, what Claude did
  for each piece of it with a jump to the place on the page, and every changed, new and removed section, element and
  item with its word counts. In the documents, the evaluation, the summary and the items, words added are highlighted
  and words removed struck through; unchanged sections fold; a removed section, rule or item stays as a struck ghost.
  Changes / Clean (remembered in your browser), previous and next change (`p` / `n`) and a Changed filter sit in the
  bar; any earlier round of the stage can be the comparison. The Unit approvals page does the same against its earlier
  versions.
- **Every separate thing has its own read dot (1.30.0)** and hides under Unread when read: digest items, criteria, the
  evaluation's text, findings, targets, the summary, the review brief, the revision block, each document and each
  element or section in it; on the Unit pages each row, each plan step and each section's own dot. A container's dot is
  derived (read when every part is; pressing it marks or unmarks them all), the same thing has one read key wherever it
  is drawn, and the "Read n/m" count counts the things themselves. A mark is tied to what the thing says: when a round
  changes it, it is unread again (and so is everything above it); a thing a round did not change keeps its mark, whatever
  its number, place or presentation (`unchanged`, look first, a line number in a source). Findings, targets and the
  review brief show what a round did to them like everything else: tagged and word-marked in Changes, in the round's
  colour in Clean, a removed one listed.
- **The unit-end page tells each V point once (1.30.0):** the bundle still holds `unverified`, `verified` and `failed`
  sections; the page shows one Verification section whose points carry their state, with state chips to filter by.
- **Clean is the default view (1.29.0).** It has no strikethroughs and no ghosts: the page as it is now, with the words
  and blocks each round wrote tinted in that round's own colour (the same round colours as the "revised" notes, light and
  dark). Each round's changes are the difference between it and the round before, folded forward onto the latest text, so
  where a later round changed the same words or block again only the latest round's colour shows. A legend chip per round
  (v2, v3, ...) names the colours; a click on a chip shows that round alone. The Changes view (word diff against a round you
  pick) stays one click away, and a choice you made is kept. A page with one round is unchanged.

Rows written before 1.24.0 still open on At a glance:

## At a glance (1.23.0)

Every per-stage page opens on **At a glance**, the stage item by item, before the documents as written (those follow,
folded):

- **Tiles**: how many items you have read (each requirement, rule, decision, story and finding card has its own read
  dot), how many finding cards you sorted, how many traced items are not handled, how many are settled from earlier.
- **What the stage holds**: one bar per kind (requirements, NFRs, rules, decisions, stories), split into covered and
  linked, accepted with a reason, new in this stage, and settled earlier; hover a segment for its count.
- **Traceability**: when the stage has a traceability.json, a matrix of what is traced (rows) against what covers it
  (columns), a dot for covered and a cross for not.
- **Read dots** sit at the right end of every row and card, in the same column as the block summaries' dots.
- **One lane per kind**: one line per item (its id, its title in plain words, a chip saying where it is handled or that
  it was accepted, and the reason under the line when it is one); pressing the title opens what it says, what it relates
  to (the ids it names, so you see how decisions connect) and a jump to its document. Items an earlier stage settled are
  folded under a count: quoted here, approved before.

The read progress in the bar counts items, not sections, and the Unread filter hides the items you read. `gate_bundle.py`
builds it (`scripts/digest.py`) and refuses a stage whose traceability leaves something uncovered without a link or a
reason (`--handling`), the same rule as the unit pages.

## Review findings at the gate (1.22.0)

There is no separate Findings question (the `review-findings` plugin is deprecated for AI-DLC). When the review brief
lists open findings, the agent fixes the ones it can fix for certain and asks the reviewer again; a READY review settles
them. Every finding left goes on the gate page as a card in a **Findings to sort** block, above the review:

- the title, what it means, the suggested action in bold (the reviewer's, or one sentence a cheap model wrote: a Haiku
  subagent, recorded with `scripts/findings.py suggest`), where it is, and its severity;
- **Fix** (goes back with Request Changes), **Accept** (carried as a known risk; not offered on a blocking finding) or
  **Reject** (not applicable; a reason is required), with a note; saved as you click, as `findingPicks` on the row;
- findings you sorted Accept or Reject in an earlier round of the same stage are listed once, not asked again.

You answer the gate in chat as before. The agent then reads your sort: Fix cards go into Request Changes by id with
their action, Reject cards go on the rejected report as `--reject-finding`, Accept cards are carried. A message that is
just one choice for every card ("fix all", "accept all") counts as your sort.

The hook refuses: a piped or redirected review brief; the gate while a brief was cut off; a gate row that leaves an open
finding off the page; the Approval question until such a page went out; every closing report until your sort was read;
Approve while a card is Fix or a blocking card is not Rejected; a rejected report whose `--reason` misses a Fix card or
that leaves a Reject card out of `--reject-finding`. The page's `findingPicks` are never written by the agent.

## What the agent does

After `aidlc engine orchestrate report --result awaiting-approval` (or `revised`), it runs
`gate_bundle.py`, writes the rows with one `ArtifactData` batch, sends you `<artifact url>#<gate id>` in a
text before the question, and then asks the Approval question. After Request Changes it reads `gates/<id>` and quotes your notes in
the `--reason` of the rejected report. It never writes your notes, and never updates a row.

## Visuals (1.33.0)

The pages draw a second view of data they already have. Every visual is inline SVG or HTML with the page's own tokens (light and
dark), no chart library, readable at phone width, with an `aria-label` and a visually hidden list of what it shows. None has a read
key of its own, and pressing a mark in it filters or jumps to the real row. The drawing code is one shared file
(`shared/gate-viz`), copied into the pages by `scripts/sync-shared.py`.

- **Diagram of a record** (per-stage pages). A record with structure gets a Text / Diagram switch on its block, remembered per viewer.
  `scripts/diagrams.py` derives it from the records the same way every time and `gate_bundle.py` stores it in the row (`diagrams`):
  a trace ribbon (requirement, rule, story, Unit, step, test), a layered diagram of the components or the Units' build order (with a
  link to the full map when the row has `maps`), a sequence or a state diagram from a table with from / to columns or from steps
  written `A -> B: text`, a numbered flow, and every ```mermaid block, drawn where it stands (a kind outside what is drawn is a list,
  never the source). A new box in a round is marked in the round's colour; a removed one is listed.
- **Target heat grid** (Build and Test, from 12 targets): Units across, groups down, each cell its worst verdict; a cell filters the list.
- **Verification funnel** (unit-end): the points the tests cover, verified by you, not verified, failed; a part sets the state chip.
- **Round timeline** (both kinds of page): v1 to vN with what each round changed, added and removed; it replaces the legend chips and
  keeps their behaviour (one round only; the same chip again shows all).
- **Plan steps in plan order** (plan page: one row per step, in the code plan's own order, each with its layer as a label; collapsed a step shows its number, title, label and read mark, and marking it read collapses it), **criteria at a glance** (one dot each, above the evaluation), and a file's
  **outline** (beside a long file on wide screens, a strip on narrow ones); tables scroll in their own frame with a sticky first column,
  prose keeps a measure of about 76 characters, and code never widens the page.

## Looking at the pages without an account

`dev/preview.py` (not a skill; standard library only) writes one self-contained HTML file per page and scenario, each the real template
with a small stand-in for `window.claude`, so a page runs from `file://` with no account. All data is synthetic (a made-up bakery),
built with the plugin's own scripts: every stage of every phase of the engine's stage list in round 1 and in round 3, Build and Test with
48 targets, gates with findings, unhandled items and nothing pending, both Unit pages in several versions, the test plan, the maps, and
every list view.

```bash
python3 plugins/approval-gates/dev/preview.py --out /tmp/gates-preview     # then open /tmp/gates-preview/index.html
python3 plugins/approval-gates/dev/preview.py --only user-stories,maps      # a few pages only
```

Add `?theme=dark` to a page's address for the dark theme. A write stays in memory; reload to start over.

## Project maps (1.32.0)

A fourth private artifact, **AI-DLC maps** (`maps.html`, `db` and `user` capabilities, icon `map`), holds one map per intent
and kind. Pick a block and the side panel says what it needs first and what waits for it, and whether each of those has landed; only
that block's edges are drawn, routed around the cards (point at a block to preview its edges). On the Unit map a block whose needs
have all landed and that has not landed itself is marked **Ready**, and a Ready now chip shows only those. The graph opens in Fit
(compact cards, every wave in view); Comfortable is the full card. The four maps, each there because a table does not show what it shows:

- **Components**: the design's components as a layered graph, in groups, with their responsibilities and the outside systems and entities they touch.
- **Units**: the Units as waves, with points, stories and what has landed (a tick). Readable at 50+ blocks: wave columns, group chips, search, keyboard arrows between blocks.
- **Stories**: each story with its Units, grouped, gaps first (a story no Unit builds); a Gaps only chip with the count; the stories-by-Units matrix as the other view when it shows something.
- **Entities**: each entity with its components (only when the components name entities), an entity nobody owns is a gap; the same list and matrix.

Each row carries a revision. From the second revision on, the page marks every block that is **new**, **changed** (what moved: the
sentence, the group, the points, what it needs, its wave, its status; a Unit that landed says so) or **removed** since the
previous one, in the same colours as a gate page's rounds, with a button for only the changes. At phone width the graph is a list
(per wave) with the same panel under the picked row; the matrix scrolls. Every id is a link with a tooltip.

`scripts/map_bundle.py` builds the rows from the records: Units from `unit-of-work.md`, dependencies and waves from
`unit-of-work-dependency.md`, stories from the story map, points from `unit-points.csv`, status from the `## Unit Progress`
table and the `UNIT_*` receipts (a `UNIT_MERGED`, or a code-generation `UNIT_COMPLETED`, receipt means landed even when the
table cell is empty), components from `components.md`. The agent writes only what the records cannot give: a plain sentence per
block and its group, in a small `judgment.json` that is kept from one revision to the next.

**The hook requires them**: the Approval question (and the write of the gate row) is refused at the stage that settles the
components (`domain-design`, `application-design`), at `units-generation` (again when it is redone), and at a Unit's end, until
the map was written from the records as they are now (the row holds a digest of them). A project with no components or no
Units is not held to a map. The gate pages link their maps in the header (`maps` on the row). SKILL.md § 8 is the procedure;
`contract/map.schema.json` the row.

## What the hook refuses

- The Approval question (header `Approval`, an option such as Approve, Approve Plan or Accept as-is, no
  pull request named) until a `gates` row for the stage was written after the gate opened. While a gate is open, any
  question offering one of those options counts, whatever its header. The plan approval is open from the moment the
  engine asks for it (the active directive is an `ask` with `ask_type: "plan-approval"`), not only after an
  `aidlc engine log decision --checkpoint plan-approval`. A Request Changes answer (`aidlc engine log answer …
  --details "Request Changes"`) reopens it for the revised plan.
- A gate is not opened by a report the engine refused (`"kind": "error"`).
- The same question until a message of the agent in the session's transcript carries the page's link
  `<artifact url>#<gate id>`: you get the link before the question, every time. Only visible text counts: thinking, tool calls and results, text after the question, "see the linked artifact" with no URL and a markdown link to another address do not. It holds after a session restart too (1.19.0): the guard finds the page again from any session's record and from the transcript, and its refusal gives three numbered steps with the exact link.
- A turn that ends on the link, with the gate question never asked (a `Stop` hook blocks the stop once per published page and asks for the question; send the link and the question in one response).
- The same question with the page's link in its text: the link goes in the text before the question, so the dialog stays readable.
- `aidlc engine orchestrate report … --result approved|rejected|accepted` before that row exists.
- A write to `gates/<id>` that carries `notes` (or a decision field: the page records none).
- The Approval question, and the write of the gate's row, at a gate that needs a project map (above) when the map is missing or was built from older records (1.32.0).

Every refusal (1.20.0) has one shape: a first line `Refused: <what>, because <why>`, then `Do this:` with numbered
steps the agent can follow word for word (exact commands, script paths and links where they are known), then `It worked
when: <how to tell>`, then how the developer releases the guard. A blocked stop has the same shape. The tests hold every
refusal they meet to it.

It does nothing outside an AI-DLC project (no `aidlc/spaces`), on input it cannot read, and in the
after-call and prompt hooks it never fails. The project is the working directory's (or its nearest parent's)
when that holds one, before `CLAUDE_PROJECT_DIR`: in a git worktree the latter is the main checkout, whose
per-clone pointers (`aidlc/active-space`, `active-intent`, `.aidlc-engine/`) are not the worktree's. Its state is `~/.claude/approval-gates/<session>.json`
(`APPROVAL_GATES_DIR` changes the folder). To clear it, type `/approval-gates:release`.

## Data contract, in brief (per-stage)

```
gates/<id>                  {title ("Unit <unit>: Approve <Stage name>", or "Approve <Stage name>" without a Unit), stage, stageName, phase?, intent, project?, unit?, round, why?, status,
                             createdAt, summary?, brief?, review?, nextStage?, options, ids?, documents: [index]}
gates/<id>/documents/<key>  {n, key, title, path, kind, text}
page writes                 gates/<id>.notes[<key>]
                            gates/<id>.targetPicks[<target id>]   (Build and Test: {pick, note?})
                            data/users/<viewer>/reads-<intent>--<stage>--<unit>   (the viewer's read marks)
```

`<id>` is `<intent>-<stage>[-<unit>]-<YYYYMMDDTHHMM>`, new for every presentation. The full contract is
the header of `approval-gate.html`.

## Install

```bash
claude plugin marketplace add maksymskuibida/mskuibida-ai-tools
claude plugin install approval-gates@mskuibida-tooling
```

## Pairs with

`question-forms` (the same artifact style, and the questions files that come before a gate). The
`aidlc` CLI is needed only for the review brief; without it `gate_bundle.py` leaves the brief out.

## Tests

```bash
python3 -m unittest discover -s plugins/approval-gates/tests
```

Python 3 standard library only. The tests use a fake project under `tests/fixtures/project` and a
stand-in for `aidlc` (`$APPROVAL_GATES_AIDLC`). The unit page's renderer runs under Node when `node` is installed,
and those tests are skipped without it. The maps page and the gate pages run under jsdom (`jsdom` on `NODE_PATH`, as CI installs it); those tests skip without it.

`test_unit_bundle.TestRealU4Records` builds, validates and renders both pages from Dayboard's real U4 records. It
reads them from that checkout's git branch into a temporary folder: `APPROVAL_GATES_U4_REPO`, default `~/dayboard`;
`APPROVAL_GATES_U4_REF`, default `origin/unit/u4-day-navigation`. The records are never copied into this repository,
so the class is skipped where that checkout is missing, such as in CI.

## Testing the not-verified points

On the unit-end page every row under "Not verified yet" has a **Test now / Later** pick. Before approving, you can test
those points through a guided test plan:

- Answer the unit-end gate **Test first** (the third option next to Approve and Request Changes), or type
  `/approval-gates:test-plan` at any time. Test first is neither an approval nor a rejection; the gate stays open.
- The agent writes a plan from the rows picked Test now (all of them if none is, and it says so): sections A, B, C …
  with steps A.1, A.2, B.1 …. A new section starts wherever the agent must do something first (seed data, start a server,
  deploy, reset state). Each section has the agent's step and your steps (what to do, what to expect), and each step
  names the not-verified rows it verifies. `scripts/test_plan.py` checks the plan before it is shown.
- The plan is a row in a third private artifact, **AI-DLC test plans** (`skills/approval-gates/test-plan.html`, published
  once per developer). You mark each step **Pass** or **Fail**, with an optional note on a Pass and a required note on a
  Fail. The agent does each section's agent step, then asks "Section A completed, go on", and reads your results.
- At the end `test-plan.md` (plan, each step's result, notes, date) is written to the Unit's code-generation stage
  folder. With no fails, the unit-end page is built again with the not-verified section split into *Verified by you*,
  *Still not verified* and *Failed, left as known*, and the gate is asked again. With fails, you choose which to fix
  (inline for one or two, a question form for more); fixes go back as Request Changes with the failures and your notes.

**Test at Build and Test (1.38.0).** The third pick on a not-verified row, **At Build and Test**, approves the Unit with that point deferred: no
lock, nothing tested in the Unit, and the point is recorded in `deferred-to-build-and-test.json` in the Unit's code-generation folder. At the Build and Test
gate the agent offers one plan of every Unit's deferred and still-not-verified points plus the stage's own manual checks; each point shows the Unit it
came from. For a release project it tests from a throwaway tag or build first and cuts the real release as the last section. When it is finished the
outcome is written to the Build and Test folder, and each Unit's passed points are marked verified in its own records.

**Copy buttons.** In every test plan a fenced block in a step has a Copy button and a header naming where to paste it (`Terminal`, `Claude Code`, `Ask Claude`); inline
code is click-to-copy.

Only the unit-end rhythm has a Unit test plan; per-stage gates are unchanged. The contract is in
[`contract/README.md`](contract/README.md#the-test-plan-unit-end-page-only).

## Registry of published pages (1.24.0)

Every gate page, unit plan or unit-end page and test plan this plugin's hook sees published is also written, by the hook, to the shared registry of AI-DLC artifact links (`scripts/aidlc_links.py`; see `shared/aidlc-links/`), so the project panel can list it under its stage.
