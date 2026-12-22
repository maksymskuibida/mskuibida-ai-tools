import type { EngineInterface, Register } from 'claude-code'

// The claim dialog of a team Unit. The engine keeps AskUserQuestion for the model (a mod asks one question at a time,
// with $.ui.ask), so the agent opens it with a placeholder and `metadata.source` "unit-claim:<unit>"; this module puts
// in its two questions (Stages, Rhythm), draws its stage recommendation above them, resolves what the developer typed
// under Other, and records the answer with claim_choice.py. A refusal is drawn above the same questions, asked again.
// claim_guard.py refuses the claim until an answer is recorded.
//
// The drawing is an extra: a client may not show it (a cloud session). So the questions stand alone: the reasons are in
// the first option's description, a refusal is in the question it is about, and a model that cannot be reached leaves a
// dialog that is still answered by its options or by exact names. Where this module does not run at all, the agent's own
// questions (`claim_choice.py questions`) are answered and claim_guard.py records them.

const SOURCE = /^unit-claim:([A-Za-z0-9][A-Za-z0-9._-]*)$/
const DIALOG_LINE = /^Which (?:design stages run|approval rhythm) for `([^`]+)`\?/

// The per-Unit stages a claim can leave out come from the project's stage graph (`claim_choice.py stages`), its own
// stages among them; these four are used when the script cannot say.
type Stage = { slug: string; name: string; execution?: string }
const FALLBACK_STAGES: Stage[] = [
  { slug: 'functional-design', name: 'Functional Design' },
  { slug: 'nfr-requirements', name: 'NFR Requirements' },
  { slug: 'nfr-design', name: 'NFR Design' },
  { slug: 'infrastructure-design', name: 'Infrastructure Design' },
]
const COUNTS = ['no', 'one', 'two', 'three', 'four', 'five', 'six', 'seven', 'eight', 'nine', 'ten']
const SUGGESTED = 'Suggested stages' // claim_guard.py knows this module's dialog by it
const NO_STAGES = 'No design stages'
const allLabel = (stages: Stage[]) => (stages.length === 1 ? stages[0]!.name : `All ${COUNTS[stages.length] ?? stages.length} stages`)
const namesOf = (stages: Stage[]) => stages.map(s => s.name)
// What each rhythm the plugin knows means; one the engine adds later is offered with its name alone.
const RHYTHM_NOTES: Record<string, string> = {
  'unit-end': 'Design stages run without a stop; you look at the plan page, then the unit-end page',
  'per-stage': 'An approval after every stage',
}

type Advice = { stage: string; why: string }
type Recommendation = { run: Advice[]; skip: Advice[] } | { error: string }
type Resolved = { ok: string[] } | { refused: string; suggestion?: string }
type Refusal = { refused: string; suggestion?: string; about?: 'stages' | 'rhythm' }
type Claim = { recommendation: Recommendation; rhythms: string[]; stages: Stage[]; refusals: Refusal[] }

// Per Unit, while its dialog is open or asked again: the recommendation and the engine's rhythms are read once.
const claims = new Map<string, Claim>()

const stagesQuestion = (unit: string) => `Which design stages run for \`${unit}\`?`
const rhythmQuestion = (unit: string) => `Which approval rhythm for \`${unit}\`?`

async function run($: EngineInterface, argv: string[], cwd: string): Promise<{ code: number | null; out: string; err: string }> {
  const proc = $.process.spawn({ argv, cwd })
  let out = ''
  let err = ''
  for await (const { stream, text } of proc) {
    if (stream === 'stdout') out += text
    else err += text
  }
  const done = await proc.result

  return { code: done.code, out, err }
}

function jsonOf(text: string): unknown {
  try {
    return JSON.parse(/\{[\s\S]*\}/.exec(text)?.[0] ?? '')
  } catch {
    return undefined
  }
}

/** The rhythms the pinned engine accepts, read from its claim usage line by `claim_choice.py engine` (not by running
 *  `aidlc`, which fails while the project's pin is not registered); the plugin's two when it names none. */
async function rhythmsOf($: EngineInterface, cwd: string): Promise<string[]> {
  const script = `${$.plugin.root}/scripts/claim_choice.py`
  const eng = await run($, ['python3', script, 'engine'], cwd).catch(() => ({ code: 1, out: '', err: '' }))
  const found = ((jsonOf(eng.out) as { rhythms?: string[] } | undefined)?.rhythms ?? []).filter(Boolean)

  // unit-end first: the rhythm the plugin exists for.
  return (found.length >= 2 ? found : Object.keys(RHYTHM_NOTES)).sort((a, b) => Number(b === 'unit-end') - Number(a === 'unit-end'))
}

/** The stages a claim of the Unit can leave out, read by `claim_choice.py stages`: the project's stage graph, held to the
 *  lead's plan for a Unit that is taken (none, when the plan starts its Units at the code). */
async function stagesOf($: EngineInterface, cwd: string, unit: string): Promise<Stage[]> {
  const script = `${$.plugin.root}/scripts/claim_choice.py`
  const got = await run($, ['python3', script, 'stages', '--unit', unit], cwd).catch(() => ({ code: 1, out: '', err: '' }))
  let list: unknown
  try {
    list = JSON.parse(got.out)
  } catch {
    list = undefined
  }
  const stages = (Array.isArray(list) ? list : []).filter(
    (s): s is Stage => !!s && typeof s.slug === 'string' && typeof s.name === 'string',
  )

  return stages.length || (Array.isArray(list) && !list.length) ? stages : FALLBACK_STAGES
}

/** A model call that never throws: a session that cannot reach the model still gets its dialog. */
async function complete($: EngineInterface, request: Parameters<EngineInterface['model']['complete']>[0]) {
  return $.model.complete(request).catch(why => ({ isAnswered: false as const, reason: String(why), text: '' }))
}

const plain = (text: string) => text.toLowerCase().replace(/[^a-z0-9]+/g, ' ').trim()

/** What was typed, when it is exact names (or "none"): no model is needed to read it. */
function typedExactly(stages: string | undefined, rhythm: string | undefined, rhythms: string[], known: Stage[]) {
  const out: { stages?: Resolved; rhythm?: Resolved } = {}
  if (stages !== undefined) {
    const parts = stages.split(/[,;\n]/).map(plain).filter(Boolean)
    const found = parts.map(part => known.find(s => plain(s.name) === part || plain(s.slug) === part)?.name)
    if (/^(none|no( design)? stages?)$/.test(plain(stages))) out.stages = { ok: [] }
    else if (parts.length && found.every(Boolean) && new Set(found).size === found.length) out.stages = { ok: found as string[] }
  }
  const pace = rhythm === undefined ? undefined : rhythms.find(r => plain(r) === plain(rhythm))
  if (pace) out.rhythm = { ok: [pace] }

  return out
}

async function recommend(
  $: EngineInterface,
  model: string,
  unit: string,
  cwd: string,
  stages: Stage[],
): Promise<Recommendation> {
  if (!stages.length) return { run: [], skip: [] }
  const script = `${$.plugin.root}/scripts/claim_choice.py`
  const brief = await run($, ['python3', script, 'brief', '--unit', unit], cwd).catch(why => ({ code: 1, out: '', err: String(why) }))
  if (brief.code !== 0) return { error: `the Unit's brief could not be read (${brief.err.trim() || 'no output'})` }
  const reply = await complete($, {
    model,
    maxTokens: 1200,
    system:
      'You decide which AI-DLC design stages a Unit of work needs. Judge each stage only against its own condition and ' +
      'what the Unit delivers. A stage that needs another (NFR Design needs NFR Requirements) is skipped when that one is.',
    prompt: [
      `The Unit, its stories and the ${stages.length} per-Unit stages with their conditions, as JSON ` +
        '(execution ALWAYS: the stage runs for every Unit unless the developer leaves it out; skip it only when this Unit clearly does not need it):',
      brief.out,
      '',
      `Put every one of the ${stages.length} stages in exactly one list: run or skip. Give each a reason of one plain sentence, at`,
      'most 20 words, saying what in this Unit makes the condition true or false. Answer with JSON only:',
      '{"run": [{"stage": "Functional Design", "why": "..."}], "skip": [{"stage": "NFR Requirements", "why": "..."}]}',
    ].join('\n'),
  })
  if (!reply.isAnswered) return { error: `the recommendation could not be made (${reply.reason})` }
  const json = jsonOf(reply.text) as { run?: Advice[]; skip?: Advice[] } | undefined
  const listed = [...(json?.run ?? []), ...(json?.skip ?? [])].map(a => a.stage)
  if (!json || listed.length !== stages.length || namesOf(stages).some(name => !listed.includes(name))) {
    return { error: 'the recommendation did not name each stage once' }
  }

  return { run: json.run ?? [], skip: json.skip ?? [] }
}

function resolverPrompt(stages: string | undefined, rhythm: string | undefined, rhythms: string[], known: Stage[]): string {
  return [
    'Resolve what a developer typed into known options. They may misspell, abbreviate or use other words.',
    `Valid stages: ${namesOf(known).join(', ')}.`,
    `Valid rhythms: ${rhythms.join(', ')}.`,
    '',
    'Stages: split the input into the parts it names. Map a part to a stage only when it clearly means that stage.',
    'Refuse the whole input when a part maps to no stage ("Refused: invalid options: <those parts>") or when a stage is',
    'named more than once ("Refused: duplicated: <stage>:<count>" for each). "none" or "no stages" is an empty list.',
    'Rhythm: map the input to one rhythm only when it clearly means it; otherwise refuse and say why.',
    'With every refusal give a suggestion: what they probably meant, in valid option names.',
    '',
    'Answer with JSON only, keys only for the inputs given:',
    '{"stages": {"ok": ["Functional Design"]} or {"refused": "Refused: ...", "suggestion": "..."},',
    ' "rhythm": {"ok": ["unit-end"]} or {"refused": "Refused: ...", "suggestion": "..."}}',
    '',
    ...(stages !== undefined ? [`Stages input: ${JSON.stringify(stages)}`] : []),
    ...(rhythm !== undefined ? [`Rhythm input: ${JSON.stringify(rhythm)}`] : []),
  ].join('\n')
}

async function resolve(
  $: EngineInterface,
  model: string,
  stages: string | undefined,
  rhythm: string | undefined,
  rhythms: string[],
  known: Stage[],
): Promise<{ stages?: Resolved; rhythm?: Resolved }> {
  const exact = typedExactly(stages, rhythm, rhythms, known)
  if (exact.stages) stages = undefined
  if (exact.rhythm) rhythm = undefined
  if (stages === undefined && rhythm === undefined) return exact
  const failed: Resolved = {
    refused: 'Refused: the typed answer could not be resolved; please answer again.',
    suggestion: `Pick an option, or type the exact names: ${[...namesOf(known), ...rhythms].join(', ')}.`,
  }
  const reply = await complete($, { model, prompt: resolverPrompt(stages, rhythm, rhythms, known), maxTokens: 400 })
  const json = reply.isAnswered ? (jsonOf(reply.text) as { stages?: Resolved; rhythm?: Resolved } | undefined) : undefined
  const out: { stages?: Resolved; rhythm?: Resolved } = { ...exact }
  if (stages !== undefined) {
    const s = json?.stages ?? failed
    // The resolver is held to the project's stages.
    out.stages = 'ok' in s && s.ok.some(name => !namesOf(known).includes(name)) ? failed : s
  }
  if (rhythm !== undefined) {
    const r = json?.rhythm ?? failed
    // And to the engine's own rhythms.
    out.rhythm =
      'ok' in r && !rhythms.includes(r.ok[0] ?? '')
        ? { refused: `Refused: "${rhythm}" is not a rhythm of the pinned engine (${rhythms.join(', ')}).` }
        : r
  }

  return out
}

/** The recommendation in one paragraph, for the option that takes it: a client that draws nothing above still shows it. */
function inShort(rec: { run: Advice[]; skip: Advice[] }): string {
  const list = (title: string, items: Advice[]) =>
    items.length ? [`${title}: ${items.map(a => `${a.stage} (${a.why.replace(/[.\s]+$/, '')})`).join('; ')}.`] : []

  return [...(rec.run.length ? list('Run', rec.run) : ['No design stage.']), ...list('Skip', rec.skip)].join(' ')
}

/** A question with the refusal of its last answer after it, so the refusal is read where nothing is drawn above. */
function withRefusal(question: string, claim: Claim, about: 'stages' | 'rhythm'): string {
  const refused = claim.refusals.filter(r => r.about === about)

  return [question, ...refused.map(r => r.refused + (r.suggestion ? ` Suggestion: ${r.suggestion}` : ''))].join(' ')
}

function questions(unit: string, claim: Claim) {
  const rec = claim.recommendation
  const all = { label: allLabel(claim.stages), description: namesOf(claim.stages).join(', ') }

  return [
    ...(claim.stages.length
      ? [
          {
            question: withRefusal(stagesQuestion(unit), claim, 'stages'),
            header: 'Stages',
            multiSelect: false,
            options:
              'run' in rec
                ? [{ label: SUGGESTED, description: inShort(rec) }, all]
                : [{ ...all, description: `${all.description}. No suggestion: ${rec.error}` }, { label: NO_STAGES, description: 'Start at the code plan' }],
          },
        ]
      : []),
    {
      question: withRefusal(rhythmQuestion(unit), claim, 'rhythm'),
      header: 'Rhythm',
      multiSelect: false,
      options: claim.rhythms.slice(0, 4).map(r => ({ label: r, description: RHYTHM_NOTES[r] ?? `The engine's ${r} rhythm` })),
    },
  ]
}

function reasoning(rec: Recommendation): string {
  if ('error' in rec) return `# Suggested design stages\n\nNo suggestion: ${rec.error}. Pick the stages yourself.`
  const block = (list: Advice[]) => (list.length ? list.map(a => `### ${a.stage}\n${a.why}`).join('\n') : 'None.')

  return ['# Suggested design stages', '## Recommended stages', block(rec.run), '## Skip these', block(rec.skip)].join('\n')
}

async function settle(
  $: EngineInterface,
  model: string,
  unit: string,
  claim: Claim,
  answers: Record<string, string>,
  cwd: string,
): Promise<string> {
  const rec = claim.recommendation
  const answerTo = (question: string) => Object.entries(answers).find(([q]) => q.startsWith(question))?.[1] ?? ''
  const pick = claim.stages.length ? answerTo(stagesQuestion(unit)) : NO_STAGES
  const pace = answerTo(rhythmQuestion(unit))
  const ALL = allLabel(claim.stages)
  const typedStages = pick === SUGGESTED || pick === ALL || pick === NO_STAGES ? undefined : pick
  const typedRhythm = claim.rhythms.includes(pace) ? undefined : pace
  const got =
    typedStages === undefined && typedRhythm === undefined ? {} : await resolve($, model, typedStages, typedRhythm, claim.rhythms, claim.stages)

  claim.refusals = [
    ...(got.stages && 'refused' in got.stages ? [{ ...got.stages, about: 'stages' as const }] : []),
    ...(got.rhythm && 'refused' in got.rhythm ? [{ ...got.rhythm, about: 'rhythm' as const }] : []),
  ]
  if (pick === SUGGESTED && 'error' in rec) {
    claim.refusals.unshift({ refused: 'Refused: there is no suggestion to take.', suggestion: `Pick "${ALL}" or type the stages.`, about: 'stages' })
  }
  if (claim.refusals.length) {
    return (
      `${claim.refusals.map(r => r.refused).join(' ')} Call AskUserQuestion again exactly as before (metadata ` +
      `{"source": "unit-claim:${unit}"}, the same questions); the mod shows the refusal with them. ` +
      'Say nothing else.'
    )
  }

  const names =
    pick === SUGGESTED ? ('run' in rec ? rec.run.map(a => a.stage) : [])
    : pick === ALL ? namesOf(claim.stages)
    : got.stages && 'ok' in got.stages ? got.stages.ok
    : []
  const rhythm = got.rhythm && 'ok' in got.rhythm ? (got.rhythm.ok[0] ?? pace) : pace
  const slugs = claim.stages.filter(s => names.includes(s.name)).map(s => s.slug)
  const script = `${$.plugin.root}/scripts/claim_choice.py`
  const recorded = await run(
    $,
    ['python3', script, 'record', '--unit', unit, '--stages', slugs.join(',') || 'none', '--rhythm', rhythm],
    cwd,
  ).catch(why => ({ code: 1, out: '', err: String(why) }))
  if (recorded.code !== 0) {
    return `The answer could not be recorded (${recorded.err.trim() || 'no output'}). Tell the developer in one line; do not claim.`
  }
  claims.delete(unit)
  const { choice, notes, claimFlags, next } = (jsonOf(recorded.out) ?? {}) as {
    choice?: { stages: string[] }
    notes?: string[]
    claimFlags?: string
    next?: string
  }
  const chosen = claim.stages.filter(s => choice?.stages.includes(s.slug)).map(s => s.name)

  return (
    `Recorded for ${unit}: ${chosen.join(', ') || 'no design stage'}; rhythm ${rhythm}. ` +
    (notes?.length ? `Tell the developer in one line: ${notes.join(' ')} ` : '') +
    // The script says how the choice reaches the Unit: flags on a claim, commands after a take.
    (next || `Claim with \`${claimFlags || `--rhythm ${rhythm}`}\` added to the engine's claim command.`)
  )
}

export const register: Register = (on, options) => {
  const recommendModel = String(options.recommendModel ?? '') || 'claude-sonnet-5-5'
  const resolveModel = String(options.resolveModel ?? '') || 'claude-haiku-5-5'

  on('tool.call', { tool: 'AskUserQuestion' }, async ($, e, next) => {
    const unit = SOURCE.exec(e.metadata?.source ?? '')?.[1]
    if (!unit) return next(e)
    let cwd: string
    let claim = claims.get(unit)
    try {
      cwd = await $.session.cwd()
      if (!claim) {
        const [stages, rhythms] = await Promise.all([stagesOf($, cwd, unit), rhythmsOf($, cwd)])
        const recommendation = await recommend($, recommendModel, unit, cwd, stages)
        claim = { recommendation, rhythms, stages, refusals: [] }
        claims.set(unit, claim)
      }
    } catch (why) {
      return { deny: `unit-claim could not open the claim dialog for ${unit} (${String(why)}). Tell the developer.` }
    }
    const ran = await next({ ...e, questions: questions(unit, claim) })
    if (ran.deny !== undefined) return ran
    const answers = (ran.result as { answers?: Record<string, string> } | undefined)?.answers ?? {}
    const line = await settle($, resolveModel, unit, claim, answers, cwd).catch(
      why => `The answer could not be settled (${String(why)}). Ask the claim dialog again.`,
    )

    return { ...ran, context: [...(ran.context ?? []), `unit-claim: ${line}`] }
  })

  on('ui.render', { component: 'AskUserQuestion' }, async ($, e, next) => {
    const engine = await next(e)
    const first = e.props.questions[0] as { question?: string } | undefined
    const claim = claims.get(DIALOG_LINE.exec(first?.question ?? '')?.[1] ?? '')
    if (!claim) return engine

    const els = $.ui.resolve(e)
    const { Box, Text } = els
    const rec = claim.recommendation
    if (e.surface === 'terminal' || !('Markdown' in els)) {
      const lines = claim.refusals.length
        ? claim.refusals.flatMap(r => [r.refused, ...(r.suggestion ? [`Suggestion: ${r.suggestion}`] : [])])
        : 'error' in rec
          ? [`No suggestion: ${rec.error}.`]
          : [`Run: ${rec.run.map(a => a.stage).join(', ') || 'none'}`, `Skip: ${rec.skip.map(a => a.stage).join(', ') || 'none'}`]

      return (
        <Box flexDirection="column">
          {lines.map(line => (
            <Text color={claim.refusals.length ? 'red' : undefined} dimColor={!claim.refusals.length}>
              {line}
            </Text>
          ))}
          {engine}
        </Box>
      )
    }
    const { Markdown } = els
    const text = claim.refusals.length
      ? claim.refusals.map(r => `**${r.refused}**${r.suggestion ? `\n\nSuggestion: ${r.suggestion}` : ''}`).join('\n\n')
      : reasoning(rec)

    return (
      <Box flexDirection="column">
        <Markdown text={text} />
        {engine}
      </Box>
    )
  })
}
