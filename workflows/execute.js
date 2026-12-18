export const meta = {
  name: 'execute',
  description: 'Execute one approved friday directive on the goal model: parse it, implement each step on the goal branch, gate on Verify (skipped for external), independent review incl. Acceptance, land by the Land field',
  whenToUse: 'After the user approves a directive in docs/directives/. Pass the directive id, e.g. /friday:execute gm-03',
  phases: [
    { title: 'Prepare', detail: 'friday start --no-gate first (goal branch, order, merges Base) and its HEAD sha, then friday parse --json; a parse failure runs friday finish --blocked; no commit' },
    { title: 'Implement', detail: 'one implementer per step, in order, labelled step n/total' },
    { title: 'Verify', detail: 'run Verify; fix and rerun until it passes or stops making progress (skipped for external)' },
    { title: 'Review', detail: 'independent Opus verifier grades the steps and ## Acceptance over this directive\'s commits' },
    { title: 'Land', detail: 'finish, then by Land: goal push (PR, or just the push for a goal Land: push, after the last directive), pr, or none' },
  ],
}

// ---------------------------------------------------------------- input
function parseArgs(raw) {
  let id = ''
  let fromStepRaw
  const parseString = str => {
    const tokens = String(str || '').trim().split(/\s+/).filter(Boolean)
    for (let i = 0; i < tokens.length; i++) {
      const tok = tokens[i]
      if (tok === '--from-step') {
        if (i + 1 >= tokens.length) throw new Error('--from-step requires a positive integer')
        fromStepRaw = tokens[++i]
      } else if (tok.startsWith('--from-step=')) {
        fromStepRaw = tok.slice('--from-step='.length)
      } else if (tok.startsWith('-')) {
        throw new Error(`unknown option: ${tok}`)
      } else if (!id) {
        id = tok
      } else {
        throw new Error('usage: /friday:execute <directive id> [--from-step N], e.g. /friday:execute core-03')
      }
    }
  }
  if (raw && typeof raw === 'object') {
    const rawId = String(raw.id || '').trim()
    if (raw.from_step !== undefined && raw.from_step !== null && raw.from_step !== '') fromStepRaw = raw.from_step
    else if (raw.fromStep !== undefined && raw.fromStep !== null && raw.fromStep !== '') fromStepRaw = raw.fromStep
    else if (raw['from-step'] !== undefined && raw['from-step'] !== null && raw['from-step'] !== '') fromStepRaw = raw['from-step']
    if (fromStepRaw === undefined && /\s/.test(rawId)) parseString(rawId)
    else id = rawId
  } else {
    parseString(raw)
  }
  if (!/^[a-z0-9][a-z0-9_-]*-\d{2,}$/.test(id)) {
    throw new Error('usage: /friday:execute <directive id> [--from-step N], e.g. /friday:execute core-03')
  }
  let fromStep = null
  if (fromStepRaw !== undefined) {
    if (typeof fromStepRaw === 'boolean') throw new Error(`invalid --from-step value: ${fromStepRaw}`)
    const s = String(fromStepRaw).trim()
    if (!/^[1-9]\d*$/.test(s)) throw new Error(`invalid --from-step value: ${fromStepRaw} (expected an integer >= 1)`)
    fromStep = Number(s)
  }
  return { id, fromStep }
}
const { id, fromStep } = parseArgs(args)
const MAX_FIX_ROUNDS = 4        // verify -> fix cycles before giving up
const MAX_SAME_FAILURE = 2      // the same failure this many rounds in a row = no progress

// ---------------------------------------------------------------- schemas
const PARSE = {
  type: 'object',
  required: ['exit_code', 'stdout'],
  properties: {
    exit_code: { type: 'integer', description: 'exit code of friday parse' },
    stdout: { type: 'string', description: 'its stdout, verbatim' },
  },
}
const COMMITS = {
  type: 'object',
  required: ['exit_code', 'stdout'],
  properties: {
    exit_code: { type: 'integer', description: 'exit code of friday commits' },
    stdout: { type: 'string', description: 'its stdout, verbatim' },
  },
}
const START = {
  type: 'object',
  required: ['started', 'output', 'sha'],
  properties: {
    preapproval: { type: 'string', description: 'the start output line beginning "Allowed commands are NOT pre-approved", verbatim; empty when there is none' },
    started: { type: 'boolean', description: 'false if friday start refused' },
    output: { type: 'string', description: 'friday start output verbatim when it refused, else empty' },
    sha: { type: 'string', description: 'git rev-parse HEAD after start (the merge); empty when it refused' },
  },
}
const STEP = {
  type: 'object',
  required: ['status', 'summary', 'commit', 'question'],
  properties: {
    status: { type: 'string', enum: ['done', 'needs_user', 'failed'] },
    summary: { type: 'string', description: 'files changed and the check run, with its last lines' },
    commit: { type: 'string', description: 'commit hash, or empty' },
    question: { type: 'string', description: 'the decision the user must make, with your recommendation; empty if none' },
  },
}
const VERIFY = {
  type: 'object',
  required: ['ran', 'passed', 'exit_code', 'signature', 'tail'],
  properties: {
    ran: { type: 'boolean', description: 'false when the command was denied, timed out before finishing, or was never run' },
    not_run_reason: { type: 'string', description: 'why it did not run to completion; empty if ran' },
    passed: { type: 'boolean' },
    exit_code: { type: 'integer' },
    signature: { type: 'string', description: 'the first failing test or error line, verbatim; empty if passed' },
    tail: { type: 'string', description: 'last 60 lines of output' },
  },
}
const REVIEW = {
  type: 'object',
  required: ['gaps', 'acceptance', 'confidence'],
  properties: {
    acceptance: {
      type: 'array',
      description: 'one entry per ## Acceptance bullet; empty when the directive has none',
      items: {
        type: 'object',
        required: ['item', 'met', 'evidence'],
        properties: { item: { type: 'string' }, met: { type: 'boolean' }, evidence: { type: 'string' } },
      },
    },
    gaps: {
      type: 'array',
      items: {
        type: 'object',
        required: ['where', 'problem', 'evidence'],
        properties: { where: { type: 'string' }, problem: { type: 'string' }, evidence: { type: 'string' } },
      },
    },
    confidence: { type: 'string', description: 'why you are confident in the verdict' },
  },
}
const LAND = {
  type: 'object',
  required: ['exit_code', 'output'],
  properties: {
    exit_code: { type: 'integer', description: 'exit code of friday land' },
    output: { type: 'string', description: 'its output, verbatim' },
  },
}

// ---------------------------------------------------------------- helpers
const directive = `docs/directives/${id}.md`

// Appended to every prompt that runs a friday command. The repo's allow rules are `Bash(friday ...)`
// patterns, and a chained or prefixed command does not match them, so the classifier refuses it.
const ALONE = 'Run each friday command as its own single Bash call. The session\'s current directory is already the repo root, so no `cd` is needed. Do not use `cd`, `&&`, `;` or `|`, and do not add `echo $?` or any other echo: chained commands do not match the repo\'s `Bash(friday ...)` allow rules, and the Bash tool result already carries the exit code.'

// The directive's rules (repo, goal, directive; merged by `friday parse --json`), appended to the
// prompts of the agents that change or judge the work. Empty when there are none.
const rulesBlock = rules => {
  const list = (Array.isArray(rules) ? rules : []).map(x => String(x).trim()).filter(Boolean)
  return list.length ? `\n\nRules for this directive (from the plan; they apply to every step):\n${list.map(x => `- ${x}`).join('\n')}` : ''
}

const RULE_GAP = rules => (Array.isArray(rules) && rules.some(x => String(x).trim()) ? '\nA broken rule is a gap: report each one with the evidence.' : '')

// Verify/review state known so far, recorded by `friday finish --blocked`.
const state = { verify: '', review: '' }
const q = t => String(t).replace(/\s+/g, ' ').replace(/[`"$\\]/g, "'").trim()

async function block(reason) {
  log(`${id} blocked: ${reason}`)
  const args = [`--blocked "${q(reason)}"`]
  if (state.verify) args.push(`--verify "${q(state.verify)}"`)
  if (state.review) args.push(`--review "${q(state.review)}"`)
  const cmd = `friday finish ${id} ${args.join(' ')}`
  await agent(
    `Directive ${id} has to stop for the user. Run exactly \`${cmd}\` (the session's current directory is the repo root) and return its exit code and output verbatim. Write no Log text yourself and make no commit yourself (friday finish does). Do not push. ${ALONE}`,
    { agentType: 'friday:implementer', schema: LAND, label: 'record block', phase: 'Land' },
  )
  return `${id} is blocked and needs you: ${reason}`
}

// Every reported gap plus every unmet Acceptance item.
function allGaps(r) {
  const gaps = (r && Array.isArray(r.gaps) ? r.gaps : []).map(g => ({ ...g }))
  for (const a of (r && Array.isArray(r.acceptance) ? r.acceptance : [])) {
    if (!a.met) gaps.push({ where: 'Acceptance', problem: `not met: ${a.item}`, evidence: a.evidence })
  }
  return gaps
}

// Map step number -> commit SHAs from `friday commits <id> --json` entries whose subject
// contains `<id> step N` (word-bounded so `step 1` does not match `step 10`).
function committedStepShas(commits, directiveId) {
  const map = new Map()
  if (!directiveId || !Array.isArray(commits)) return map
  const esc = directiveId.replace(/[.*+?^${}()|[\]\\]/g, '\\$&')
  const pat = new RegExp(`(?<![A-Za-z0-9_-])${esc}\\s+[Ss][Tt][Ee][Pp]\\s+(\\d+)\\b`, 'g')
  for (const item of commits) {
    const subject = item && typeof item === 'object' ? String(item.subject || '') : String(item || '')
    const sha = item && typeof item === 'object' ? String(item.sha || '') : ''
    pat.lastIndex = 0
    let m
    while ((m = pat.exec(subject)) !== null) {
      const n = Number(m[1])
      if (n >= 1) {
        if (!map.has(n)) map.set(n, [])
        if (sha) map.get(n).push(sha)
      }
    }
  }
  return map
}

const verifyLineOf = () => `Verify passed: ${String(directiveVerify).replace(/`/g, "'")}`
let directiveVerify = ''

async function verifyLoop(d, label) {
  directiveVerify = d.verify
  let last = '', same = 0
  for (let round = 1; ; round++) {
    const v = await agent(
      `Run the Verify command of friday directive ${id} from the repo root, exactly as written, as one plain foreground Bash call with timeout 600000 ms. Do not use setsid, nohup, &, run_in_background or any detached job. If the call is denied, is not made, or hits the timeout before finishing, return ran=false with not_run_reason set to the denial or error text verbatim (for a timeout, say it needs a higher timeout or a narrower Verify); do not guess a result.\n\n${d.verify}\n\nOtherwise return ran=true, whether it passed, its exit code, the first failing test or error line verbatim, and the last 60 lines of output.${rulesBlock(d.rules)}`,
      { agentType: 'friday:runner', schema: VERIFY, label: `${label} verify ${round}`, phase: 'Verify' },
    )
    if (v && v.ran === false) {
      const r = v.not_run_reason || 'the Verify call returned no reason (check the hook output)'
      const hint = /time/i.test(r) ? ' (raise the timeout or narrow Verify)' : ''
      return { ok: false, why: `Verify not run: ${r}${hint}` }
    }
    if (v && v.passed) { state.verify = verifyLineOf(); return { ok: true, rounds: round } }
    const sig = v ? v.signature : 'the verify run returned nothing'
    same = sig === last ? same + 1 : 1
    last = sig
    if (round >= MAX_FIX_ROUNDS || same >= MAX_SAME_FAILURE) {
      return { ok: false, why: `Verify still fails after ${round} round(s): ${sig}` }
    }
    const fix = await agent(
      `Directive ${id} (${directive}): its Verify command fails.\n\nCommand: ${d.verify}\nFirst failure: ${sig}\nOutput tail:\n${v ? v.tail : '(none)'}\n\nFind and fix the root cause within the directive's scope. Do not weaken, skip or delete tests or checks. Run the failing part again to confirm, then commit (last line \`Directive: ${id}\`).${rulesBlock(d.rules)}`,
      { agentType: 'friday:implementer', schema: STEP, label: `${label === 'initial' ? '' : label + ' '}fix ${round}/${MAX_FIX_ROUNDS}`, phase: 'Verify' },
    )
    if (fix && fix.status === 'needs_user') return { ok: false, why: fix.question }
  }
}

// ---------------------------------------------------------------- prepare
phase('Prepare')
const st = await agent(
  `Start friday directive ${id}. The session's current directory is the repo root.\n1. Run \`friday start ${id} --no-gate\` (it switches to the right branch, merges Base into the goal branch and enforces goal order). If it refuses (non-zero exit), return started=false with its output verbatim and change nothing else.\n2. If the environment variable FRIDAY_DISPATCHED_FROM is set (check with \`printenv FRIDAY_DISPATCHED_FROM\`), append exactly one line \`$(date +%F): Dispatched from <that value> to $(hostname)\` to \`runs/${id}/notes.md\` (create the file and directory if missing; it is untracked). If it is not set, write nothing.\n3. Run \`git rev-parse HEAD\` (after the merge) and return its output as sha.\n4. If the output of \`friday start\` has a line beginning \`Allowed commands are NOT pre-approved\`, return that line verbatim as preapproval (else an empty string).\n${ALONE}\nCommit nothing.`,
  { agentType: 'friday:implementer', schema: START, label: `start ${id}`, phase: 'Prepare' },
)
if (!st) return `${id} not started: the start step returned nothing`
if (!st.started) return `${id} not started: ${st.output}`
const sha = String(st.sha || '').trim()
// Not blocking: the user sees the line before Implement and can publish the plan meanwhile.
if (String(st.preapproval || '').trim()) log(`${id}: ${String(st.preapproval).trim()}`)

// The sha is in the prompt so a resumed run reuses a cached parse only when HEAD is unchanged.
const parsed = await agent(
  `Run \`friday parse ${id} --json\` (the session's current directory is the repo root; the goal branch is at commit ${sha}). Return its exit code and its stdout verbatim (do not summarise or reformat). Change nothing. ${ALONE}`,
  { agentType: 'friday:runner', schema: PARSE, label: `parse ${id} @ ${sha.slice(0, 8)}`, phase: 'Prepare' },
)
if (!parsed) return await block('the parse step returned nothing')
let d
try {
  d = JSON.parse(parsed.stdout)
} catch (e) {
  return await block(`friday parse gave invalid JSON (exit ${parsed.exit_code})`)
}
if (parsed.exit_code !== 0 || !d || typeof d !== 'object') {
  const errs = d && Array.isArray(d.errors) && d.errors.length ? d.errors.join('; ') : `friday parse exited ${parsed.exit_code}`
  return await block(`parse failed: ${errs}`)
}
if (Array.isArray(d.errors) && d.errors.length) return await block(`parse failed: ${d.errors.join('; ')}`)
if (!(d.status === 'approved' || String(d.status).startsWith('running@'))) {
  return await block(`Status is "${d.status}", not approved`)
}
if (fromStep !== null && (fromStep < 1 || fromStep > d.steps.length)) {
  throw new Error(`--from-step ${fromStep} is out of range (directive ${id} has ${d.steps.length} step(s))`)
}
log(`${id}: ${d.steps.map(s => `${s.n}. ${s.text.slice(0, 60)}`).join(' | ')}`)

// ---------------------------------------------------------------- implement
phase('Implement')
let committedSteps = new Map()
if (fromStep === null) {
  const commitsRes = await agent(
    `Run \`friday commits ${id} --json\` (the session's current directory is the repo root; the goal branch is at commit ${sha}). Return its exit code and its stdout verbatim (do not summarise or reformat). Change nothing. ${ALONE}`,
    { agentType: 'friday:runner', schema: COMMITS, label: `commits ${id} @ ${sha.slice(0, 8)}`, phase: 'Implement' },
  )
  if (commitsRes && commitsRes.exit_code === 0) {
    try {
      const cdata = JSON.parse(commitsRes.stdout)
      committedSteps = committedStepShas(cdata && cdata.commits, id)
    } catch (e) {
      log(`${id}: could not parse friday commits --json output; running all steps`)
    }
  } else if (commitsRes && commitsRes.exit_code !== 3) {
    log(`${id}: friday commits --json exited ${commitsRes.exit_code}; running all steps`)
  }
}
for (const s of d.steps) {
  if (fromStep !== null) {
    if (s.n < fromStep) {
      log(`${id}: skipping step ${s.n}/${d.steps.length} (--from-step ${fromStep})`)
      continue
    }
  } else if (committedSteps.has(s.n)) {
    const shas = committedSteps.get(s.n)
    log(`${id}: skipping step ${s.n}/${d.steps.length} (already committed: ${shas.map(x => x.slice(0, 8)).join(', ') || 'commit'})`)
    continue
  }
  const opts = { agentType: 'friday:implementer', schema: STEP, label: `step ${s.n}/${d.steps.length}${s.heavy ? ' [heavy]' : ''}`, phase: 'Implement' }
  if (s.heavy) opts.model = 'opus'
  const r = await agent(
    `Implement step ${s.n} of friday directive ${id} (${directive}) on branch ${d.land === 'pr' ? `friday/${id}` : `friday/${d.goal}`}.\n\nStep ${s.n}: ${s.text}\n\nRead the whole directive first (goal, out of scope). Earlier steps are already committed. Prove the step with a focused check. Commit your work with subject \`${id} step ${s.n}: <summary>\` and last line \`Directive: ${id}\`. If the step only reproduces, measures or inspects (no tracked file changes), append your findings to \`runs/${id}/notes.md\` (plain lines or \`- \` bullets, never \`#\` headings) and you may record completion with \`git commit --allow-empty\` using the same subject and \`Directive: ${id}\` trailer.${rulesBlock(d.rules)}`,
    opts,
  )
  if (!r) return await block(`step ${s.n} agent did not return`)
  if (r.status === 'needs_user') return await block(`step ${s.n}: ${r.question}`)
  if (r.status === 'failed') return await block(`step ${s.n} failed: ${r.summary}`)
}

// ---------------------------------------------------------------- verify + review
phase('Verify')
const external = d.deliverable === 'external'
let v
if (external) {
  log(`${id}: Verify skipped: Deliverable is external (nothing in this repo to run)`)
  v = { ok: true, rounds: 0 }
  state.verify = 'n/a (external)'
} else {
  v = await verifyLoop(d, 'initial')
  if (!v.ok) return await block(v.why)
}
const accept = Array.isArray(d.acceptance) && d.acceptance.length
  ? `Acceptance bullets (grade each as met or not, with evidence, in the acceptance field):\n${d.acceptance.map(a => `- ${a}`).join('\n')}`
  : 'The directive has no Acceptance bullets; return an empty acceptance array.'
const verifyNote = external ? 'Verify was skipped (Deliverable external).' : 'Its Verify command already passes.'

phase('Review')
const reviewerCount = Number.isInteger(d.reviewer_count) && d.reviewer_count >= 1 ? d.reviewer_count : 1
const reviewerFocus = Array.isArray(d.reviewer_focus) ? d.reviewer_focus.map(x => String(x || '').trim()) : []
const verifierLabel = (i, round) => {
  const base = reviewerCount === 1 ? 'verifier' : `verifier ${i + 1}/${reviewerCount}`
  return round === 1 ? base : `${base} (2nd)`
}
const focusLine = i => (reviewerFocus[i] ? `\n\nFocus area for your review: ${reviewerFocus[i]}` : '')
const runReviewRound = async (basePrompt, round) => {
  const reviews = await Promise.all(
    Array.from({ length: reviewerCount }, (_, i) => agent(
      `${basePrompt}${focusLine(i)}`,
      { agentType: 'friday:verifier', schema: REVIEW, label: verifierLabel(i, round), phase: 'Review' },
    )),
  )
  const merged = []
  for (const r of reviews) {
    if (r) merged.push(...allGaps(r))
  }
  return merged
}

const firstPrompt = `Review friday directive ${id}: read ${directive}, then the change. Run \`friday commits ${id}\` (alone: ${ALONE}) and review each commit it lists with \`git show <sha>\` plus the current state of the files those commits touch. Any \`untracked\` line is a gap (a commit with no \`Directive: ${id}\` line that touches more than plan docs). A \`plan\` line is a plan edit made after the directive started; it is a gap if it changes this directive's goal, steps, Verify, Rules or Allowed commands. ${verifyNote} Deliverable: ${d.deliverable}. Report only gaps that affect correctness or the directive's stated requirements.\n\n${accept}${rulesBlock(d.rules)}${RULE_GAP(d.rules)}`
const firstGaps = await runReviewRound(firstPrompt, 1)
let reviewVerdict = 'no gaps'
if (firstGaps.length) {
  const list = firstGaps.map((g, i) => `${i + 1}. ${g.where}: ${g.problem} (evidence: ${g.evidence})`).join('\n')
  const fix = await agent(
    `An independent review of directive ${id} (${directive}) found these gaps:\n${list}\n\nFix each one that is real, within scope. If you disagree with one, leave it and explain why with evidence. Commit (last line \`Directive: ${id}\`).${rulesBlock(d.rules)}`,
    { agentType: 'friday:implementer', schema: STEP, label: 'fix review gaps', phase: 'Review' },
  )
  if (fix && fix.status === 'needs_user') return await block(fix.question)
  if (!external) {
    v = await verifyLoop(d, 'after review')
    if (!v.ok) return await block(v.why)
  }
  const secondPrompt = `Second review of friday directive ${id}. Earlier gaps:\n${list}\n\nRead ${directive}. Run \`friday commits ${id}\` (alone: ${ALONE}) and review each commit it lists with \`git show <sha>\` plus the current state of the files those commits touch. Any \`untracked\` line is a gap (a commit with no \`Directive: ${id}\` line that touches more than plan docs). A \`plan\` line is a plan edit made after the directive started; it is a gap if it changes this directive's goal, steps, Verify, Rules or Allowed commands. Report only gaps that still affect correctness or the stated requirements.\n\n${accept}${rulesBlock(d.rules)}${RULE_GAP(d.rules)}`
  const secondGaps = await runReviewRound(secondPrompt, 2)
  if (secondGaps.length) {
    return await block(`review gaps remain: ${secondGaps.map(g => `${g.where}: ${g.problem}`).join('; ')}`)
  }
  reviewVerdict = `gaps fixed in second review: ${list.replace(/\n/g, ' ')}`
}
state.review = reviewVerdict

// ---------------------------------------------------------------- land
phase('Land')
const landMode = d.land || 'goal'
const lastLinesOf = o => String(o || '').trim().split('\n').slice(-3).join(' | ')
const verifyLine = external ? 'Verify: n/a (external)' : `Verify passed: ${String(d.verify).replace(/`/g, "'")}`
const branch = landMode === 'pr' ? `friday/${id}` : `friday/${d.goal}`
const gdirs = Array.isArray(d.goal_directives) ? d.goal_directives : []
const isLast = landMode === 'goal' && d.position != null && d.position === gdirs.length
const nextId = landMode === 'goal' && d.position != null && d.position < gdirs.length ? gdirs[d.position].id : ''
const landCmd = landMode === 'pr' ? `friday land ${id} --base ${d.base}` : `friday land ${id}`

const finishCmd = `friday finish ${id} --verify "${q(state.verify || verifyLine)}" --review "${q(reviewVerdict)}"`
const finish = await agent(
  `Close out friday directive ${id} on branch ${branch} (the session's current directory is the repo root). Run exactly \`${finishCmd}\` and return its exit code and its output verbatim. Write no Log text yourself and make no commit yourself (friday finish does both). Do not push. ${ALONE}`,
  { agentType: 'friday:implementer', schema: LAND, label: 'finish', phase: 'Land' },
)
if (!finish || finish.exit_code !== 0) return await block(`could not finish: ${finish ? lastLinesOf(finish.output) : 'the agent returned nothing'}`)

const runLand = (cmd, label) => agent(
  `Run exactly \`${cmd}\` on branch ${branch} (the session's current directory is the repo root; it pushes and may open a PR, or for a goal Land: push only pushes and prints PUSHED and COMPARE lines; do not push or call gh yourself). If it needs a permission, ask for it; do not work around it. Return its exit code and its output verbatim. ${ALONE}`,
  { agentType: 'friday:implementer', schema: LAND, label, phase: 'Land' },
)
const lastLines = o => String(o || '').trim().split('\n').slice(-3).join(' | ')
const LAND_MEANING = {
  0: 'PR open',
  3: 'push failed',
  4: `branch pushed, but no PR: the base branch ${d.base} is not on origin`,
  5: 'branch pushed, but no PR: gh is missing or not signed in',
  6: 'not pushed: a directive Verify failed on the goal branch',
}
const AWAITING_END = 'if any directive of the goal is awaiting review, the goal is PR-pending'
const head = `${id} done: ${external ? 'Verify n/a (external)' : 'Verify passed'}, review clean.`

const awaiting = d.accept === 'user'
const reviewBullets = (Array.isArray(d.review) ? d.review : []).map(b => `- ${b}`).join('\n')
const awaitHead = `${id} awaiting review: ${external ? 'Verify n/a (external)' : 'Verify passed'}, review clean.`
const acceptLine = `Open and check:\n${reviewBullets}\nYou run: friday accept ${id}`

if (landMode === 'none') {
  if (awaiting) return `${awaitHead} Land none: committed only, nothing pushed. ${acceptLine}`
  return `${head} Land none: committed only, nothing pushed.`
}

const land = await runLand(landCmd, 'land')
if (!land) return `${head} The landing step returned nothing. Run \`${landCmd}\` yourself.`

if (landMode === 'pr') {
  const meaning = LAND_MEANING[land.exit_code] || `friday land exited ${land.exit_code}`
  if (awaiting) return `${awaitHead} ${meaning}. ${lastLines(land.output)}${land.exit_code ? ` To retry: ${landCmd}` : ''}\n${acceptLine}`
  return `${head} ${meaning}. ${lastLines(land.output)}${land.exit_code ? ` To retry: ${landCmd}` : ''}`
}

// Land goal
if (land.exit_code !== 0) {
  return `${head} ${LAND_MEANING[land.exit_code] || `friday land exited ${land.exit_code}`}. ${lastLines(land.output)} To retry: ${landCmd}`
}
if (awaiting) {
  // Awaiting review: the goal branch is pushed, `land --goal` is skipped, the user accepts, the run moves on.
  const goalLand = `friday land --goal ${d.goal}`
  return `${id} awaiting review: ${external ? 'Verify n/a (external)' : 'Verify passed'}, review clean. Pushed ${branch}; the goal is not landed. ${acceptLine}   then: ${goalLand}${isLast ? '' : `\nNext: /friday:execute ${nextId || '(none)'}`}${isLast ? `\nLast directive of goal ${d.goal}: ${AWAITING_END}` : ''}`
}
if (!isLast) {
  return `${head} Pushed ${branch}; next: /friday:execute ${nextId || '(none)'}`
}
const goalCmd = `friday land --goal ${d.goal}`
const gl = await runLand(goalCmd, 'land goal')
if (!gl) return `${head} Pushed ${branch}, but the goal landing step returned nothing. Run \`${goalCmd}\` yourself.`
// A goal with Land: push prints PUSHED (and COMPARE when the forge has a web URL) and opens nothing.
const pushedOnly = gl.exit_code === 0 && /^PUSHED: /m.test(String(gl.output || ''))
const compare = (String(gl.output || '').match(/^COMPARE: (\S+)/m) || [])[1]
if (pushedOnly) return `${head} Last directive of goal ${d.goal}: pushed ${branch}, no PR (Land: push). ${compare ? `Open the merge/pull request from: ${compare}` : 'No compare URL for this forge.'}`
const gm = LAND_MEANING[gl.exit_code] || `friday land --goal exited ${gl.exit_code}`
return `${head} Last directive of goal ${d.goal}: pushed ${branch}. ${gm}. ${lastLines(gl.output)}${gl.exit_code ? ` To retry: ${goalCmd}` : ''}`
