# Gate bundle contract (`aidlc-gate-bundle/1`)

A gate bundle is the file the agent writes at a Unit gate when the Unit was taken or claimed with the `unit-end` rhythm.
There are two pages per Unit:

- **`plan`**: shown at the Code Generation plan approval. It is the person's one look at every design stage of the Unit.
- **`unit-end`**: shown at the Unit's single unit-end gate. It covers what was built.

A page renders the bundle. Today the renderer is `skills/approval-gates/unit-gate.html`, an Artifact page. A separate
app may render the same file later. The bundle therefore says **what** to show and how much each piece matters, never
**how** to draw it.

| File | What it is |
|---|---|
| [`gate-bundle.schema.json`](gate-bundle.schema.json) | The shape, as JSON Schema 2020-12. Every object is closed (`additionalProperties: false`). |
| [`../scripts/validate_bundle.py`](../scripts/validate_bundle.py) | The validator: the schema, then the rules below. `python3 validate_bundle.py <bundle.json> [--order]`. |
| [`../scripts/unit_bundle.py`](../scripts/unit_bundle.py) | The builder the agent runs: `draft` from the stage records, `finalize` to mark revisions and validate. |

The schema uses only `type`, `const`, `enum`, `pattern`, `minLength`, `maxLength`, `minimum`, `maximum`, `required`,
`properties`, `additionalProperties` (`false`, or a schema for a map's values), `propertyNames`, `items`, `minItems`,
`maxItems` and local `$ref`. The validator reads the
schema file itself, so the two cannot drift. Keep to that subset when the schema changes.

## The bundle

```
{schema: "aidlc-gate-bundle/1", page: "plan"|"unit-end", id, createdAt, header, sections[], plan?, answers[], design?, ids?, provenance?}
```

| Field | Meaning |
|---|---|
| `id` | `<intent>-<unit>-<page>-v<revision>-<YYYYMMDDTHHMM>`. Every presentation gets a new id. |
| `header` | Header facts. Required: `project`, `intent`, `unit`, `unitName`, `title` (what the page is: `Unit <unit>: Approve plan` / `Unit <unit>: Approve Unit-end`; `unit_bundle.py` writes it and the page derives the same from `unit` + `page`), `lede` (what the Unit does, in plain words), `status` (one line, such as "Plan approval · answer in chat"), `revision`, `revisions[] {n, note, at?}`, and up to six `facts[] {label, value, note?}`. Optional: `intentName`, `unitLabel` (U4), `stages[] {slug, name, ran, note?}`, `links {records?, plan?}`, `footer`. |
| `sections[]` | Each `{key, kind, title, short, hint?, refsLabel?, asApproved?, rows[], map?}`. `short` is the section chip's name in the bar. |
| `plan` | Plan page only: `{title?, hint?, path?, steps[]}`. |
| `answers[]` | The person's answers, one group per questions file: `{key, stage, title, file, questions[] {id: "Q3", anchor, text, answer, proposed?}}`. An answer differs from the proposal when its first letter is not the proposed one. |
| `design` | Unit-end page only: the approved plan page folded to `{bundle, url?, counts?, rows[] {id, title, label}}`. |
| `ids` | What each id the page shows is: `{"FR1.4": {kind, title, text?, doc?, line?}}`, the output of the shared `aidlc_ids.py refs` (its contract: `shared/aidlc-ids/README.md` in the repository) over every text of the bundle, with `--near` the Unit's stage folders, so a BR1.1 is this Unit's and never another's. `unit_bundle.py finalize` writes it after `aidlc_ids.py sync`; the agent never edits it. |
| `provenance` | Where the bundle was built from. Renderers ignore it. |

### Section kinds

| Page | `kind` | Holds |
|---|---|---|
| plan | `narrows` | Places where the design narrows something already approved (an inception record, an earlier Unit, an answer). |
| plan | `assumptions` | Every assumption made without asking. |
| plan | `findings` | Reviewer findings that were waived or left open. Each row says in `coveredBy` where it is handled, or why it is not (see `coveredBy` below). |
| plan | `visible` | Changes to what the person sees, stored data, API or MCP shape, security, dependencies. |
| plan | `tests` | The plan's tests, one row per group. |
| unit-end | `changes` | What changed after plan approval. `asApproved: true` with no rows says "the design stays as approved". |
| unit-end | `unverified` | (The page tells `unverified`, `verified` and `failed` as one Verification section, each point carrying its state; the sections below are unchanged.) What isn't verified yet. After a test plan: the points still not verified (picked Later, or failed and being fixed). |
| unit-end | `verified` | Only after a test plan: the points the person tested and passed ("Verified by you"). Each row keeps its V id. |
| unit-end | `failed` | Only after a test plan: the points that failed and the person left as known ("Failed, left as known"). |
| unit-end | `built` | What was built, in plain words, labelled core, main or minor. It may carry a `map` of how the pieces connect. The documents of the custom per-Unit stages the stage graph puts after Code Generation (`for_each: "unit-of-work"`, approved with the Unit) are rows here too: `title` "<stage name>: <document title>", `where` the document path, `source.key` `built:<stage slug>:<file>`; the stages also appear in `header.stages` and the documents in `provenance.records`. |
| both | `other` | Anything else the agent needs to show. |

### Rows

```
{id, title, label, lookFirst?, body, where?, whereIsPath?, refs[], coveredBy?, suggestion?, rev?, revKind?, revNote?, source?}
```

- **`id`** is shown as is (`FD R-06`, `A-2`). Its **anchor** is the id with every run of characters outside
  `[A-Za-z0-9._-]` replaced by one hyphen (`FD-R-06`).
- **`title`** is one line: no line break, and it doesn't end in a space or "…". The renderer cuts it off with "…".
- **`label`** says what the row costs if it is wrong:

  | Label | Meaning |
  |---|---|
  | `critical` | Wrong data, security, or hard to undo. |
  | `high` | Wrong behaviour the person would see. |
  | `medium` | Rework in this Unit. |
  | `low` | Cosmetic or internal. |
  | `core` / `main` / `minor` | `built` rows only: how much of the Unit rests on the piece. |

- **`lookFirst`**: the agent picks it. On the plan page it marks the critical and high rows that are an assumption the
  agent made or a finding left open.
- **`body`**: plain words.
- **`refs[]`**: `{label, tip, target}`. The `tip` is what the reference says, shown on hover and focus. The `target` is
  one of three forms:
  - `#<anchor>`: a row, a step (`step-<n>`), a question, a section key, or `plan`, `answers` or `design`;
  - an `http(s)` URL;
  - `path:<repo-relative path>[#<id>]`: a record outside the bundle. When `header.links.records` is set, the renderer
    links it there; otherwise it offers the path.
- **`coveredBy`**: `{text, settled, link?, acceptanceReason?}`: where a reviewer finding, a requirement or an NFR is
  handled, or why it is not. Nothing is left unhandled without saying so:
  - `link` `{kind, target, label?}` is where it is handled. `kind` is `step` (a code-plan step), `doc` (a document
    section), `code` (a source file), `test` (a test file) or `unit` (a later Unit). `target` is `#<anchor>`,
    `path:<repo-relative path>[#<id>]`, `unit:<Unit id>` or an http(s) URL. A linked row has `settled: true` and the page
    shows it as passing (a green chip that opens the target).
  - `acceptanceReason` `{text, by, quote?, message?}` is why it is not handled. `by: "developer"` quotes the developer
    (`quote`, their words) and names the message they are on record in (`message`: a chat answer with its date, a
    questions file and Q id, a page note). `by: "agent"` is the agent's own reason. The page shows the reason in a line
    under its row, folded or not.
  - A row with neither is refused by the validator. `unit_bundle.py draft` links what it can (a plan step that names the
    finding, the review that waived it) and lists the rest in its `todo`.
- **`suggestion`**: the row proposes something the person may take or leave.
- **`rev`**, **`revKind`**, **`revNote`**: the row changed (`changed`) or appeared (`new`) in revision `rev`, and the
  note says what changed.
- **`source`**: `{path, key, digest}`, the record the row was drawn from. A later draft uses it to keep an unchanged row
  as the agent left it. Renderers ignore it.

### Code-plan steps

```
{n, title, layer, files, subs[] {text, rev?}, implements[] (refs), rev?, revKind?, revNote?, source?}
```

Steps stay in the code plan document's own order: `n` is 1, 2, 3 … by position in the document (not grouped by layer, and not the document's own step numbers), and a renderer lists them by `n`; an older bundle already has this. `layer` is only a label chip on the step, never a grouping. `layer` is one of setup, tests, data, logic, api, UI, infra, code, copy, checks, docs
or other (code: a step that implements a feature by name; copy: localisation and strings; other: nothing matched). `files` is how many files the step touches. `implements` lists the design points the step implements, as
references. A sub-step's own `rev` marks the exact sub-step a revision changed.

## Rules the schema cannot say (checked by the validator)

1. A `plan` page has `plan` and no `design`. A `unit-end` page has `design` and no `plan`.
2. Each page uses only its own section kinds. Section keys are unique and never `plan`, `answers` or `design`.
3. `built` rows are labelled core, main or minor. Every other row is labelled critical, high, medium or low.
4. `lookFirst` goes on critical and high rows only.
5. Every anchor (rows, steps, questions, sections, answer groups) is unique, and every `#` target names one of them.
6. `header.revisions` lists 1 … `revision` in order. No mark is later than `revision`, and every marked row or step
   carries a `revNote`. When a sub-step is marked with the current revision, its step is marked too.
7. `asApproved` belongs only on a `changes` section, and only when that section has no rows. A `map` belongs only on a
   `built` section, and both ends of each of its edges are nodes.
8. The `id` names the page and the revision.
9. Every row of a `findings` section, and every row whose id is a requirement or NFR id (`FR`, `NFR`, `US`, `AC`, `BR`,
   `REQ`), carries a `coveredBy` with a `link` or an `acceptanceReason`; a `link` has a known `kind` and target form and
   `settled: true`; a developer's reason has `quote` and `message` (`scripts/handling.py`, shared with the per-stage
   pages).

## What a renderer does

These rules are part of the contract. Any page that renders a bundle follows them.

**Order.**
- Sections are sorted by importance: first the top label, then the number of look-first rows, then the number of rows
  at the top label. Rows inside a section are sorted the same way.
- The code plan ranks below any section that has a critical or high row, and above the rest. So it comes first when
  nothing else is critical or high. Its steps stay in build order.
- Tests always come after every other section.
- The person's answers are the very last section. On the unit-end page, the approved design comes after them, folded.

`validate_bundle.py --order` prints the order. The page's `GateView.order` and the Python `order()` implement the same
rule, and the tests hold them to each other.

**Folding.**
- Every section starts open, with its rows folded to a single line: id, title cut off with "…", and label.
- The answers start as one folded group per questions file.
- A section header always shows the count of each label its rows have, so a folded section still shows them.

**The sticky bar** holds:
- the Summary / Full switch (Full opens every row);
- the filters All, Look first, Unread, and High and critical (High and core on the unit-end page);
- Expand all and Collapse all;
- the read progress;
- one chip per section, in page order.

There is no side column. A jump to an anchor lands below the bar, and it opens whatever holds the target.

**References.** Every reference shows its tip on hover and focus, and it is a link.

**Ids.** Every id the page shows, in any text, is a link whose tooltip (on hover and on focus) says what `ids` says of
it: live when the page shows its definition (a row or an answer whose id it is, when no other row or answer has the same
id), so the link opens what holds it and lands there; dotted when it is defined elsewhere in the project; dashed when no
document defines it. A design id among a row's references (a `path:` target) is drawn the same way.

**Revisions.**
- Each revision from v2 on has its own colour, used on the rows, the steps and the exact sub-steps that changed.
- The header has one filter per revision that shows only that revision's changes.
- A row is marked read only with its own read control; opening a row doesn't mark it. A read mark records the
  revision that was read. On a new revision, only the rows marked with that revision turn unread.

**What the person writes.** Read marks are the viewer's own. Notes on a row, and the lean on a suggestion (Do it /
Leave it), are stored with the page's row for the agent to read when the person answers in chat. The decision itself
is always given in chat.

**Test now / Later.** Each row of an `unverified` section carries a Test now / Later pick, stored like the lean on a
suggestion: `picks.<row anchor>` is `"now"`, `"later"` or `"buildtest"` (At Build and Test; on these rows only). The agent's test plan covers the rows
picked Test now, or every row not picked At Build and Test when none is. Rows picked At Build and Test are recorded as deferred when the Unit is approved (see "The Build and Test plan") The pick is read by the agent through `ArtifactData`; the bundle itself
does not change.

## Changing the contract

- A field that renderers may ignore is a minor change: add it to the schema, the validator and this file.
- Anything that changes what an existing field means, or that makes an old bundle invalid, is a new `schema` value
  (`aidlc-gate-bundle/2`). Renderers refuse a value they don't know.

## The Build and Test field of a per-stage gate row

Not part of the bundle above: the per-stage `gates/<id>` row for the Build and Test stage may carry `buildTest`, the
stage's tables read into data (commands and their results, line coverage against its floor, the Target Verification
Matrix, the evidence-code legend). `gate_bundle.py` writes it; `approval-gate.html` shows a results strip, a
filterable target matrix (one row per target; the Not Met and Unverified rows carry the decision and a note) when it is
there, and the stage as any other when it is not. A target listed in several files or tables is one entry, the worst
verdict winning, with `disagree` naming the sources when they differ. Its shape is [`build-test.schema.json`](build-test.schema.json); check a row with
`python3 validate_bundle.py --build-test <gate.json>`. The developer's picks come back in the row's `targetPicks`
(`{<target id>: {pick: "accept"|"followup"|"fix", note?}}`), written by the page, never by the agent.

## The digest of a per-stage gate row

Not part of the bundle: the per-stage `gates/<id>` row carries `digest` (`scripts/digest.py`, written by
`gate_bundle.py`): `{items[] {key, kind: requirement|nfr|rule|decision|story, id, title, body?, doc, settled?,
coveredBy?, mentions[]}, trace[] {from, to, ok}, counts, settled}`. `coveredBy` has the shape and the rule of a bundle
row's (`scripts/handling.py`): every traced id the stage leaves uncovered links to where it is handled or carries an
`acceptanceReason`, or the row is not built. An item's `title` and `body` are whole, never clipped; `format: "yaml"`
marks a body that is the item's entry in a fenced YAML block (a rule's source of truth). With a judgment (above) the page
draws the items as "What the stage says"; a row without one is drawn as At a glance; read marks are per item
(`item:<key>`, `finding:<id>` in the viewer's reads document).

## Per-stage gate judgment

Not part of the bundle: the judgment of a per-stage `gates/<id>` row (1.24.0). `gate_bundle.py draft` writes
`criteria.json` (`[{key, origin: stage|review|rule|earlier, title, text, source: "path:<file>#L<n>"}]`, from
`scripts/criteria.py`) and `judgment.json` (`aidlc-stage-judgment/1`, [`stage-judgment.schema.json`](stage-judgment.schema.json)):

```
{schema, gate, stage, unit?, round,
 evaluation {verdict: ready|risks|not-ready, decides,
             lookFirst[] {text, why, sources[]}, solid[] {text, sources[]}, risks[] {text, severity, sources[]},
             gaps[] {text, sources[]}, conflicts[] {text, sources[]}},
 criteria   {<key>: {verdict: holds|fails|n/a, note?}},
 items      {<item id>: {summary, label: critical|high|medium|low, lookFirst?, relates[], unchanged?}},
 documents  {<document key>: covered|shown},
 revision?  {feedback, changes[] {asked, what, where: string | string[]}}}
```

`revision` (1.28.0) is required when the row's `why` is `revision`. On a revision round draft pre-fills
`revision.feedback` from the audit trail's last `GATE_REJECTED` of the stage (and Unit), and lists under
`revision._changed` every `##` / `###` section that differs from the last finalize of the stage (finalize keeps each
document's section hashes in the stage's judgment memory) and under `_changedItems` the items whose text changed.

Keys starting with `_` are notes for the agent and never reach the row. `gate_bundle.py finalize` merges it into the row
(`evaluation`; `criteria` with each verdict and note; each digest item's `summary`, `label`, `lookFirst`, `relates`,
`unchanged`; each `documents[]` entry's `covered`; `revision`, with a single `where` made a list) and holds the row to `scripts/judgment.py` `row_problems`, which the
guard applies to every `gates/` row it sees written:

- `verdict` is one of the three; `decides` is written; `lookFirst` (each with `why`) and `solid` have at least one point.
- Every point is whole (no ellipsis, at most 600 characters) and has at least one source: a criterion key, a digest item
  id, `doc:<document key>` or a finding id of the row's `findings`.
- Every criterion has a verdict; a `fails` has a note and is a source of a lookFirst, risks, gaps or conflicts point.
- Every digest item but those an earlier stage settled (`settled` with no `coveredBy`) has a `summary` (whole, at most 300
  characters) and a `label`; `lookFirst` only on critical and high.
- A revision round has `revision`: `feedback` written (at most 2000 characters), at least one change (at most 30), each
  with `asked`, `what` and at least one `where`: `doc:<document key>`, `doc:<key>#<heading or id>`, a digest item id, a
  criterion key, a finding id, `evaluation`, `summary` or `items`. Finalize, which has the texts, also checks that the
  heading or id after `#` is in that document; the guard checks the rest.

The page compares a row with the earlier rows of the same intent, stage and Unit it can read (`createdAt` before its
own), by default the newest; nothing about the comparison is stored. The diff is `shared/rev-diff/rev-diff.js`
(`scripts/sync-shared.py` copies it into both pages): the base round's documents are drawn off screen by the same views,
sections are matched by title, elements by id then title, items by id, and words by a Myers diff.

## The diagrams of a per-stage gate row (1.33.0)

The per-stage `gates/<id>` row may carry `diagrams` (`scripts/diagrams.py`, written by `gate_bundle.py`; nothing for the agent to
fill): `[{id, doc, kind, title, alt, ...}]`, a second view of a document's structure for the page to draw.

| kind | holds | derived from |
|---|---|---|
| `trace` | `cols[] {key, label}`, `nodes[] {id, col, label?, ok?}`, `edges[] [from, to]`, `more?` | traceability.json coverage, a table's Source / Implements / Refs / Covers column, a YAML entry's `implements` / `refs`, ids written next to a numbered step (at least 3 ids, 2 links, 2 columns) |
| `layers` | `layers[] {name, items[] {id, label, note?}}`, `edges[]`, `map: components\|units` | a `components:` block with groups (2 or more), or a `units:` block (build layers) |
| `sequence` | `actors[]`, `messages[] {from, to, text}` | a table with from / to columns, or numbered steps `A -> B: text` |
| `states` | `states[]`, `transitions[] {from, to, text}` | a from / to table whose columns say state, event or trigger |
| `steps` | `steps[] {n, text}` | a numbered list (4 or more) under a heading about a flow or process |
| `flow` | `dir`, `nodes[] {id, label, shape, group?}`, `edges[] {from, to, text?, style?}` | a ```mermaid flowchart |
| `list` | `heading`, `items[] {text, note?}` | any other ```mermaid diagram, shown as a list |

A diagram from a ```mermaid block carries `fence` (its number in the document) and `h` (the page's hash of the block's source), so the
page draws it where the block stands. `id` is stable between rounds: the page compares a diagram with the one of the round it is
compared with and marks what is new. A diagram has no read key. The unit-end bundle may carry `verification: {auto}`, the number of
points the code summary's Verified Here (or Verified By Tests, Tests Run, Automated) section lists: the verification funnel starts there.

## The test plan (unit-end page only)

Not part of the bundle: the developer can test the not-verified points before approving. The plan, its page and the
results have their own files and artifact (**AI-DLC test plans**, `skills/approval-gates/test-plan.html`):

| File | What it is |
|---|---|
| `scripts/test_plan.py` | `validate` a plan against the unit-end bundle, `publish` it as a `plans/<id>` row, `finish` it into `test-plan.md` and `test-plan.json` in the Unit's code-generation stage folder. |

A plan (`aidlc-test-plan/1`):

```
{schema, id, intent, unit, bundle (the unit-end bundle id), title, createdAt, now[] (the V ids covered),
 allByDefault (true when no row was picked Test now), sections[] {key: "A", title, agent, steps[] {id: "A.1", do, criteria[], verifies[]}}} (criteria: short checkable sentences, at least one, numbered A.1.1 … on the page; older plans carry `expect` instead and still render)
```

- Section keys are A, B, C … in order; step ids are `<key>.<n>` from 1. A new section starts wherever the agent must do
  something first (seed data, start a server, deploy, reset state); `agent` says what the agent will do.
- Each step names the V rows it verifies; every row in `now` is verified by at least one step, and no step names a row
  outside `now`.

The `plans/<id>` row holds `{plan, intent, unit, title, createdAt, status, agentDone[]}`; the agent sets `agentDone`
(the keys of sections whose agent step is done). The page writes `results.<step id>` = `{result: "pass"|"fail", note,
at}`; a fail without a note is never saved.

`test-plan.json` (the outcome, written by `finish`) is `{schema: "aidlc-test-outcome/1", plan, results, rows: {<V id>:
{state: "passed"|"failed"|"later", steps[], notes[], decision?: "fix"|"left"}}}`. `unit_bundle.py draft --tested
<test-plan.json>` rebuilds the unit-end page from it: passed rows move to a `verified` section, failed rows decided
`left` to a `failed` section, and every other row stays in `unverified` (retitled "Still not verified").

### The Build and Test plan (1.38.0)

At the Build and Test gate the agent offers one plan of every Unit's deferred points. It has the same schema, `aidlc-test-plan/1`, with:

```
kind: "build-and-test", unit: "build-and-test", no `bundle`,
sources[] {id: "<unit>:<point>", unit, point, title}   (point: V-<n> of a Unit, M-<n> of the stage's own manual checks)
now[] and each step's verifies[] hold source ids; id <intent>-build-and-test-test-v<n>-<YYYYMMDDTHHMM>
```

- A Unit's points come from its `deferred-to-build-and-test.json` (code-generation folder; `test_plan.py defer` writes it when the Unit is approved):
  `{schema: "aidlc-deferred-points/1", intent, unit, bundle, date, points[] {id: "V-3", title, body, choice: "buildtest"|"later", state?}}`.
  `test_plan.py collect` reads every Unit's record. The stage's own points (`build-and-test:M-<n>`) come from the manual or not-automated checks of the build-and-test documents.
- `validate --project-dir` refuses a plan that leaves a `buildtest` point out. The page shows a point as `<unit> · <point>`, with its title on hover.
- `finish` writes `test-plan.md` and `test-plan.json` (`kind: "build-and-test"`, rows keyed by source id) into `construction/build-and-test/`, and per Unit
  `build-and-test-outcome.json` in its code-generation folder (`{schema: "aidlc-test-outcome/1", rows: {<V id>: {state, steps, notes}}}`), which `unit_bundle.py draft --tested` reads. Older plans have no `kind` and are unchanged.
- Release projects: section A prepares and tests from a throwaway tag or build; the real release is cut in the last section, only after the earlier sections passed.

### What a step's `do` may hold (every test plan, 1.38.0)

Text, with optional paste material. A fenced block (three backticks) is shown with a **Copy** button that copies exactly its text; the word(s) after the opening fence are its label and name where to paste it:

| Label | Where it is pasted |
|---|---|
| `Terminal` | a shell |
| `Claude Code` | the Claude Code prompt (slash commands) |
| `Ask Claude` | a chat with Claude (a prompt) |

Any other label is shown as written; no label shows no header. Inline `code` is data to paste (a path, a value, a name) and is click-to-copy. Never put prose in a block or a command inline.

## The map row (maps.html, approval-gates 1.32.0)

Not part of the bundle: the project maps have their own file and artifact (**AI-DLC maps**, `skills/approval-gates/maps.html`,
`db` and `user` capabilities). A row is `maps/<intent>-<kind>`, written whole with `set` by `scripts/map_bundle.py finalize`;
its schema is [`map.schema.json`](map.schema.json) (`aidlc-map/1`).

| Field | What it is |
|---|---|
| `kind`, `view` | `components` and `units` are graphs (`view: "graph"`: `groups`, `blocks`, `waves`); `stories` (stories by Units) and `entities` (entities by components) are matrices (`view: "matrix"`: `rows`, `cols`, `cells`) |
| `revision` | 1 at the first publication, +1 whenever something a viewer sees changed; the same records and judgment give the same revision |
| `previous` | the revision before, as a snapshot (a graph's `blocks` with their summary, group, status, points, layer and needs; a matrix's rows, columns and cells), so the page marks what is new, changed and removed since, in the round colours, without a second query |
| `digest` | a hash of the records the row was built from (blocks, edges, points, stories and Unit status; not the judgment). The guard compares it with the records at the gate; a different digest is a stale map |
| `blocks[].needs`, `usedBy` | the edges, once each way: what it needs first (with the one-line `why` the records give) and what waits for it |
| `blocks[].status` | Units only: `landed` (the Unit Progress table's `merged` or last-stage cell is `[x]` — `code-generation`, or the Unit's last per-Unit stage in the project's stage graph (`scripts/stage_graph.py`) — or a `UNIT_MERGED` receipt, or a `UNIT_COMPLETED` receipt of that last stage not followed by a newer `UNIT_STARTED`), `building`, `planned` |
| `ids` | the tooltips of the ids the map shows (`aidlc_ids.py refs`), as on every page |

### The proposed Units map and `units-proposal.json` (1.40.0)

At the Units Generation plan approval no `unit-of-work.md` exists, so the Units map is drawn from a file the agent writes
(`aidlc-units-proposal/1`; in the scratchpad or the stage folder, passed with `map_bundle.py draft|finalize --kind units --proposal <file>`):

```json
{ "schema": "aidlc-units-proposal/1",
  "units": [ { "id": "u2-billing", "label": "U2", "name": "Billing", "kind": "feature", "purpose": "One line of what it is for.",
               "needs": [ { "id": "u1-accounts", "why": "bills belong to an account" } ],
               "stories": ["US3", "US4"], "points": 5 } ] }
```

`id` is a slug, `label` a U-id (optional), `needs` ids are slugs or labels (an unknown one is left out with a warning), `points`
optional. The row is the same `maps/<intent>-units`, with `proposed: true` and `basis: "plan"` (revision 1, every Unit planned).
The map built after Units Generation from the records is the next revision of that row: it omits both fields and its
`previous` carries `proposed: true` plus the snapshot of the proposal, so the page shows what moved since the approved plan.
The guard holds the plan approval to a proposed row whose `digest` matches the proposal drafted last, and the stage gate to a
row that is not proposed.

A gate row (`gates/<id>`) and a Unit bundle carry `maps: [{kind, url, title}]` (url = `<maps artifact url>#<row id>`), filled by
`gate_bundle.py draft` and `unit_bundle.py finalize` from the maps published for the intent; both pages show them in the header.
The guard's rule (which gates need which map) is SKILL.md § 8. The page writes nothing to the row.
