// A realistic, invented dig for the headless preview, and the REST answers built from it.
// Every name, path, subject, SHA and number here is made up: no real repository, person,
// e-mail, host or secret. The generator is seeded, so two renders draw the same page.

const KINDS = ['feat', 'fix', 'refactor', 'docs', 'ops', 'test', 'other']
const ZONE = '+00:00'
const PEOPLE = [
  ['Ada Rivera', 'human', 0.52],
  ['Sam Okafor', 'human', 0.26],
  ['Mina Chen', 'human', 0.12],
]
const AGENTS = [['Claude', 0.8], ['Codex', 0.2]]
const BOT = 'dependabot[bot]'
const ERAS = [
  { start: '2025-01-06', end: '2025-03-28', scope: 'core', lead: 'Ada Rivera', mix: [0.42, 0.22, 0.14, 0.1, 0.06, 0.04, 0.02], pace: 3.1, agent: 0 },
  { start: '2025-04-10', end: '2025-09-19', scope: 'render', lead: 'Sam Okafor', mix: [0.34, 0.27, 0.18, 0.08, 0.05, 0.06, 0.02], pace: 4.4, agent: 0.15 },
  { start: '2025-10-10', end: '2026-03-27', scope: 'dig', lead: 'Ada Rivera', mix: [0.3, 0.24, 0.16, 0.09, 0.09, 0.1, 0.02], pace: 5.2, agent: 0.42 },
]
const SUBJECTS = {
  feat: ['add a layer toggle to the strata', 'draw the era delta strip', 'read the history of a worktree', 'list the quiet gaps per era', 'pin the palette to the dig', 'show the bus factor per subsystem', 'export a dig as a shareable link', 'filter the page to one era', 'summarise what changed since the last dig', 'read co-author trailers'],
  fix: ['guard an empty history', 'keep the stone centred on narrow panes', 'stop the tooltip jumping at the edge', 'read a shallow clone without failing', 'cap the commit list on huge repos', 'merge two spellings of one author', 'keep the week bin at month boundaries', 'stop a sweep from coupling every file', 'honour the zone when cutting days', 'survive a dig that lost its database'],
  refactor: ['split the strata renderer', 'move the era window into the page', 'fold the identity map into the dig', 'replace the hand-rolled median', 'extract the colour presets', 'simplify the lease guard', 'read commits in one pass', 'drop the second git walk'],
  docs: ['explain the change-risk readings', 'describe the identity map format', 'document the palette presets', 'write the blast-radius guide', 'update the quick start', 'note the sweep threshold', 'add a data-model review'],
  ops: ['bump the formatter', 'pin the browser for the preview', 'run the plugin tests on Node 22', 'cache the DevArch download', 'rotate the fixture commits', 'add a size guard to CI', 'quiet the pre-commit hook in tests'],
  test: ['cover the coupling thresholds', 'test the 14-day rework window', 'pin the decay maths', 'check the popover closes on Escape', 'exercise a corrupt local storage', 'render the light theme headlessly', 'assert the icon loads through the JSON door'],
  other: ['update the fixture dig', 'tidy the sample data'],
}
const FILES = ['src/atlas/strata/render.py', 'src/atlas/strata/eras.py', 'src/atlas/dig/mine.py', 'src/atlas/dig/identities.py', 'src/atlas/risk/coupling.py', 'src/atlas/risk/rework.py', 'src/atlas/cli.py', 'src/atlas/lease.py', 'src/atlas/palette.py', 'desktop/plugin.js', 'dashboard/plugin_api.py', 'README.md', 'docs/DATA-MODEL.md', 'devarch-constraints.txt', 'uv.lock', 'package-lock.json', '.github/workflows/ci.yml', 'scripts/desktop-preview/render.mjs']

function rng(seed) {
  let a = seed >>> 0
  return () => { a = (a + 0x6d2b79f5) | 0; let t = Math.imul(a ^ (a >>> 15), 1 | a); t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t; return ((t ^ (t >>> 14)) >>> 0) / 4294967296 }
}
const day = s => new Date(`${s}T00:00:00Z`)
const iso = d => d.toISOString().slice(0, 10)
const addDays = (d, n) => new Date(d.getTime() + n * 864e5)
const pick = (r, list) => list[Math.floor(r() * list.length)]
const weighted = (r, mix) => { let x = r(), i = 0; while (i < mix.length - 1 && x > mix[i]) { x -= mix[i]; i++ } return i }
let shaN = 0
const sha = () => (shaN = (shaN * 1103515245 + 12345) >>> 0).toString(16).padStart(8, '0') + (shaN % 97).toString(16).padStart(2, '0')

function build() {
  const r = rng(20260401)
  const commits = []
  const days = []
  let n = 0
  for (let d = day(ERAS[0].start); d <= day(ERAS[2].end); d = addDays(d, 1)) {
    const era = ERAS.findIndex(e => iso(d) >= e.start && iso(d) <= e.end)
    const weekday = (d.getUTCDay() + 6) % 7
    let count = 0
    if (era >= 0) {
      const weekend = weekday >= 5
      const active = r() < (weekend ? 0.18 : 0.86)
      if (active) count = Math.max(1, Math.round(ERAS[era].pace * (weekend ? 0.4 : 1) * (0.5 + r())))
    }
    const slot = { d: iso(d), n: 0, k: KINDS.map(() => 0), ins: 0, del: 0 }
    for (let i = 0; i < count; i++) {
      n++
      const e = ERAS[era]
      let kind = KINDS[weighted(r, e.mix)]
      let who, ak = 'h', co = []
      if (kind === 'ops' && r() < 0.3) { who = BOT; ak = 'b' }
      else if (r() < e.agent * 0.3) { const a = AGENTS[r() < AGENTS[0][1] ? 0 : 1]; who = a[0]; ak = 'a' }
      else {
        who = r() < 0.7 ? e.lead : pick(r, PEOPLE.map(p => p[0]))
        if (r() < e.agent) co = [pick(r, AGENTS)[0]]
      }
      const hour = weekday >= 5 ? 11 + Math.floor(r() * 6) : r() < 0.55 ? 9 + Math.floor(r() * 4) : 14 + Math.floor(r() * 5)
      const lines = { feat: [48, 9], fix: [12, 14], refactor: [30, 38], docs: [26, 3], ops: [4, 4], test: [38, 2], other: [8, 8] }[kind]
      const ins = Math.round(lines[0] * (0.4 + r())), del = Math.round(lines[1] * (0.4 + r()))
      const scope = kind === 'docs' || kind === 'ops' ? null : e.scope
      commits.push({ sha: sha(), t: `${iso(d)}T${String(hour).padStart(2, '0')}:${String(Math.floor(r() * 60)).padStart(2, '0')}:00${ZONE}`, day: iso(d), kind,
        msg: `${kind}${scope ? `(${scope})` : ''}: ${pick(r, SUBJECTS[kind])[n]}`, author: who, ak, co, pr: r() < 0.25 ? 100 + n : null, rv: null, ins, del, files: 1 + Math.floor(r() * 6) })
      slot.n++
      slot.k[KINDS.indexOf(kind)]++
      slot.ins += ins
      slot.del += del
    }
    days.push(slot)
  }
  const inRange = (a, b) => commits.filter(c => c.day >= a && c.day <= b)
  const clusters = ERAS.map((e, i) => {
    const inside = inRange(e.start, e.end)
    const k = KINDS.map(kind => inside.filter(c => c.kind === kind).length)
    return { start: e.start, end: e.end, commits: inside.length, active_days: new Set(inside.map(c => c.day)).size, k, author: e.lead, scope: e.scope }
  })
  const rhythm = Array.from({ length: 7 }, () => Array(24).fill(0))
  commits.filter(c => c.ak !== 'b').forEach(c => { rhythm[(day(c.day).getUTCDay() + 6) % 7][Number(c.t.slice(11, 13))]++ })
  const humans = PEOPLE.map(([name, , share]) => { const mine = commits.filter(c => c.author === name); return { name, n: mine.length, co: commits.filter(c => c.author !== name && c.co.includes(name)).length, kind: 'human', spellings: name === 'Ada Rivera' ? 2 : 1, merges: Math.round(mine.length * 0.1) } })
  const agents = AGENTS.map(([name]) => { const mine = commits.filter(c => c.author === name); return { name, n: mine.length, co: commits.filter(c => c.author !== name && c.co.includes(name)).length, kind: 'agent', spellings: 1, merges: 0 } })
  const bots = [{ name: BOT, n: commits.filter(c => c.author === BOT).length, co: 0, kind: 'bot', spellings: 1, merges: 0 }]
  const totals = KINDS.map(kind => commits.filter(c => c.kind === kind).length)
  const paths = FILES.slice(0, 10).map((p, i) => ({ path: p, commits: Math.round(210 / (i + 1.4)), ins: Math.round(5200 / (i + 1.2)), del: Math.round(3100 / (i + 1.3)) }))
  const releases = [['v0.1.0', '2025-03-28'], ['v0.2.0', '2025-06-20'], ['v0.3.0', '2025-09-19'], ['v0.4.0', '2025-12-12'], ['v0.5.0', '2026-03-20']].map(([name, d]) => ({ name, d, sha: sha().slice(0, 10), on_history: true }))
  const era = i => (clusters[i].commits >= 10 ? i + 1 : 0)
  const dig = {
    project: 'atlas-cli', repo: 'atlas-cli', kinds: KINDS,
    manifest: { schema_version: 2, source: 'git', head_sha: '7c1e2a9f4b6d8e03a5c7b9d1f2e4a6c8b0d2f4a6', ref: 'main', history: 'head', mailmap: false,
      devarch_pin: '2de71cefc7779b0883cd81bc400dbf3f07185874', time_zone: 'UTC', warnings: [],
      thresholds: { quiet_gap_days: 3, signal_merge_days: 7, era_min_commits: 10, max_commits_listed: 4000 }, config_hash: '9f2c4b1e' },
    thresholds: { quiet_gap_days: 3, signal_merge_days: 7, era_min_commits: 10, max_commits_listed: 4000 },
    generated_at: '2026-04-01T09:12:00+00:00', has_line_stats: true, has_paths: true,
    commit_count: commits.filter(c => c.kind !== 'merge').length, merge_count: 0, total_commits: commits.length,
    first: ERAS[0].start, last: ERAS[2].end, span_days: days.length, active_days: days.filter(d => d.n).length,
    longest_streak: 23, longest_gap: 20, busiest_day: days.reduce((a, b) => (b.n > a.n ? b : a), days[0]),
    insertions: commits.reduce((s, c) => s + c.ins, 0), deletions: commits.reduce((s, c) => s + c.del, 0),
    kind_totals: totals, authors: [...humans, ...agents, ...bots].sort((a, b) => -(a.n + a.co) + (b.n + b.co)).slice(0, 6),
    author_count: 3, people: { human: 3, agent: 2, bot: 1 }, agent_assisted: commits.filter(c => c.co.length).length,
    bot_commits: bots[0].n, pr_count: commits.filter(c => c.pr).length, days,
    gaps: [{ start: '2025-03-29', end: '2025-04-09', days: 12 }, { start: '2025-09-20', end: '2025-10-09', days: 20 }],
    clusters,
    signals: [
      { d: '2025-03-29', peak: '2025-03-29', end: '2025-04-09', type: 'gap', n: 1, detail: '12 days with no commits after the core landed', strength: 'strong' },
      { d: '2025-04-14', peak: '2025-04-25', end: '2025-05-02', type: 'velocity', n: 3, detail: 'pace rose to 1.6× the era before', strength: 'moderate' },
      { d: '2025-04-10', peak: '2025-04-10', end: '2025-04-10', type: 'scope', n: 1, detail: 'most work moved from core to render', strength: 'strong' },
      { d: '2025-09-20', peak: '2025-09-20', end: '2025-10-09', type: 'gap', n: 1, detail: '20 days with no commits', strength: 'strong' },
      { d: '2025-10-13', peak: '2025-10-13', end: '2025-10-13', type: 'author', n: 1, detail: 'most commits now by Ada Rivera (was Sam Okafor)', strength: 'strong' },
      { d: '2025-11-04', peak: '2025-11-28', end: '2025-12-05', type: 'velocity', n: 5, detail: 'commits per week doubled as agents joined', strength: 'strong' },
    ],
    rhythm,
    sdlc: [
      { practice: 'CI/CD pipeline', status: 'PRESENT', severity: 'LOW', n: 71, of: 612, share: 0.116, target: 0.04, roi: 0, recommendation: '71 of 612 commits (12%); healthy is 4% or more. Run the quality gates on every push.', advice: 'Run the quality gates on every push.', examples: ['c41a2b0e', '9d0f7a31', '5b3e6c02'] },
      { practice: 'Tests', status: 'EMERGING', severity: 'MEDIUM', n: 58, of: 612, share: 0.095, target: 0.15, roi: 1.8, recommendation: '58 of 612 commits (9%); healthy is 15% or more. Land behaviour tests with the change, not after it.', advice: 'Land behaviour tests with the change, not after it.', examples: ['a1d3f9c7', '0e8b2d44', '7f5a1e90'] },
      { practice: 'Refactoring', status: 'PRESENT', severity: 'LOW', n: 96, of: 612, share: 0.157, target: 0.08, roi: 0, recommendation: '96 of 612 commits (16%); healthy is 8% or more. Reserve time to simplify, not only to add.', advice: 'Reserve time to simplify, not only to add.', examples: [] },
      { practice: 'Security review', status: 'ABSENT', severity: 'HIGH', n: 9, of: 612, share: 0.015, target: 0.025, roi: 2, recommendation: '9 of 612 commits (1%); healthy is 3% or more. Tie each security change to a check that would catch its return.', advice: 'Tie each security change to a check that would catch its return.', examples: ['d2c4b6a8'] },
      { practice: 'Documentation', status: 'PRESENT', severity: 'LOW', n: 67, of: 612, share: 0.109, target: 0.08, roi: 0, recommendation: '67 of 612 commits (11%); healthy is 8% or more. Keep the README and docs moving with the code.', advice: 'Keep the README and docs moving with the code.', examples: [] },
    ],
    load: [{ level: 'TRIVIAL', n: 84 }, { level: 'ROUTINE', n: 236 }, { level: 'MODERATE', n: 201 }, { level: 'HIGH', n: 76 }, { level: 'INTENSE', n: 15 }],
    paths, releases,
    commits_listed: commits.length, commits_truncated: false,
    commits: commits.slice().reverse().map(c => ({ ...c, msg: c.msg.slice(0, 200), co: c.co.slice(0, 4) })),
    story: [
      { id: 'origin', title: 'Where it began', era: 0, text: 'The core was laid down in twelve weeks of early-2025 work, mostly by one person.' },
      { id: 'shape', title: 'How it grew', era: 1, text: 'A six-month stretch rebuilt the renderer with a second lead and the first agent co-authors.' },
      { id: 'biggest-push', title: 'The biggest push', era: 2, text: 'November 2025 was the busiest month: commits per week doubled as agents joined.' },
      { id: 'turning-points', title: 'Turning points', era: 2, text: 'Two long silences cut the history into three eras; the lead changed hands in April 2025.' },
      { id: 'now', title: 'Now', era: 2, text: 'The latest era runs on a fifth of the fixes it used to carry, with tests in a tenth of commits.' },
    ],
    delta: {
      from_head: '3a9d7c2b1e8f0a4d5c6b7a9e8f0d1c2b3a4e5f60', to_head: '7c1e2a9f4b6d8e03a5c7b9d1f2e4a6c8b0d2f4a6',
      new_commits: [
        { hash: 'b1f2e3d4', kind: 'feat', scope: 'dig', subject: 'feat(dig): read co-author trailers' },
        { hash: 'c2a3b4c5', kind: 'fix', scope: 'strata', subject: 'fix(strata): keep the tooltip inside the pane' },
        { hash: 'd3b4c5d6', kind: 'feat', scope: 'risk', subject: 'feat(risk): score 14-day rework per file' },
        { hash: 'e4c5d6e7', kind: 'test', scope: null, subject: 'test: cover the coupling thresholds' },
        { hash: 'f5d6e7f8', kind: 'refactor', scope: 'palette', subject: 'refactor(palette): extract the presets' },
        { hash: 'a6e7f8a9', kind: 'docs', scope: null, subject: 'docs: describe the identity map format' },
        { hash: 'b7f8a9b0', kind: 'fix', scope: 'mine', subject: 'fix(mine): survive a shallow clone' },
        { hash: 'c8a9b0c1', kind: 'merge', scope: null, subject: "Merge branch 'feat/delta-strip'" },
        { hash: 'd9b0c1d2', kind: 'feat', scope: 'strata', subject: 'feat(strata): draw the era delta strip' },
        { hash: 'e0c1d2e3', kind: 'ops', scope: null, subject: 'ops: bump the formatter' },
        { hash: 'f1d2e3f4', kind: 'test', scope: null, subject: 'test: render the light theme headlessly' },
        { hash: 'a2e3f4a5', kind: 'fix', scope: 'dig', subject: 'fix(dig): cap the commit list on huge repos' },
        { hash: 'b3f4a5b6', kind: 'docs', scope: null, subject: 'docs: add the blast-radius guide' },
        { hash: 'c4a5b6c7', kind: 'refactor', scope: 'dig', subject: 'refactor(dig): read commits in one pass' },
        { hash: 'd5b6c7d8', kind: 'merge', scope: null, subject: "Merge branch 'fix/shallow-clone'" },
        { hash: 'e6c7d8e9', kind: 'feat', scope: 'strata', subject: 'feat(strata): filter the page to one era' },
      ],
      commit_counts: { code: 14, merge: 2 },
      by_kind_and_scope: [{ kind: 'docs', scope: null, count: 2 }, { kind: 'feat', scope: 'dig', count: 1 }, { kind: 'feat', scope: 'risk', count: 1 }, { kind: 'feat', scope: 'strata', count: 2 }, { kind: 'fix', scope: 'dig', count: 1 }, { kind: 'fix', scope: 'mine', count: 1 }, { kind: 'fix', scope: 'strata', count: 1 }, { kind: 'merge', scope: null, count: 2 }, { kind: 'ops', scope: null, count: 1 }, { kind: 'refactor', scope: 'dig', count: 1 }, { kind: 'refactor', scope: 'palette', count: 1 }, { kind: 'test', scope: null, count: 2 }],
      features: ['feat(dig): read co-author trailers', 'feat(risk): score 14-day rework per file', 'feat(strata): draw the era delta strip', 'feat(strata): filter the page to one era'],
      new_signals: [{ type: 'velocity', date: '2026-03-25', detail: 'pace rose to 1.4× the era before', strength: 'moderate' }],
      era_boundaries_changed: false, era_boundaries: { before: [[ERAS[0].start, ERAS[0].end], [ERAS[1].start, ERAS[1].end], [ERAS[2].start, ERAS[2].end]], after: [[ERAS[0].start, ERAS[0].end], [ERAS[1].start, ERAS[1].end], [ERAS[2].start, ERAS[2].end]] },
    },
    coupling: {
      metric: 'directional: a_to_b = co_changes / commits(a); coupling is the larger direction', min_co_changes: 3, min_coupling: 0.4, files: 48, pairs_total: 9,
      pairs: [
        { a: 'src/atlas/strata/render.py', b: 'tests/strata/test_render.py', co_changes: 34, commits_a: 41, commits_b: 36, a_to_b: 0.8293, b_to_a: 0.9444, coupling: 0.9444, stronger: 'b_to_a' },
        { a: 'src/atlas/strata/eras.py', b: 'src/atlas/strata/render.py', co_changes: 29, commits_a: 33, commits_b: 41, a_to_b: 0.8788, b_to_a: 0.7073, coupling: 0.8788, stronger: 'a_to_b' },
        { a: 'src/atlas/dig/identities.py', b: 'tests/dig/test_identities.py', co_changes: 22, commits_a: 27, commits_b: 24, a_to_b: 0.8148, b_to_a: 0.9167, coupling: 0.9167, stronger: 'b_to_a' },
        { a: 'src/atlas/dig/mine.py', b: 'src/atlas/dig/identities.py', co_changes: 18, commits_a: 44, commits_b: 27, a_to_b: 0.4091, b_to_a: 0.6667, coupling: 0.6667, stronger: 'b_to_a' },
        { a: 'src/atlas/risk/coupling.py', b: 'tests/risk/test_coupling.py', co_changes: 15, commits_a: 19, commits_b: 17, a_to_b: 0.7895, b_to_a: 0.8824, coupling: 0.8824, stronger: 'b_to_a' },
        { a: 'src/atlas/risk/rework.py', b: 'src/atlas/risk/coupling.py', co_changes: 12, commits_a: 21, commits_b: 19, a_to_b: 0.5714, b_to_a: 0.6316, coupling: 0.6316, stronger: 'b_to_a' },
        { a: 'desktop/plugin.js', b: 'tests/desktop/pane-events.test.cjs', co_changes: 11, commits_a: 31, commits_b: 14, a_to_b: 0.3548, b_to_a: 0.7857, coupling: 0.7857, stronger: 'b_to_a' },
        { a: 'src/atlas/palette.py', b: 'docs/PALETTES.md', co_changes: 8, commits_a: 9, commits_b: 11, a_to_b: 0.8889, b_to_a: 0.7273, coupling: 0.8889, stronger: 'a_to_b' },
        { a: 'src/atlas/cli.py', b: 'src/atlas/lease.py', co_changes: 7, commits_a: 26, commits_b: 9, a_to_b: 0.2692, b_to_a: 0.7778, coupling: 0.7778, stronger: 'b_to_a' },
      ],
    },
    rework_risk: {
      metric: 'risk_score = churn_norm * fix_density * rework_14d_rate', window_days: 14, sample_size: 96,
      axes: { lines_changed: [0, 1840], fix_density: [0.0, 1.0], rework_14d_rate: [0.0, 1.0] },
      files: [
        { path: 'src/atlas/strata/render.py', commits: 41, lines_changed: 1840, fix_commits: 19, fix_density: 0.4634, rework_14d_commits: 37, rework_14d_rate: 0.9024, churn_norm: 1.0, risk_score: 0.4183, role: 'source' },
        { path: 'src/atlas/dig/mine.py', commits: 44, lines_changed: 1310, fix_commits: 17, fix_density: 0.3864, rework_14d_commits: 39, rework_14d_rate: 0.8864, churn_norm: 0.712, risk_score: 0.2438, role: 'source' },
        { path: 'desktop/plugin.js', commits: 31, lines_changed: 1420, fix_commits: 7, fix_density: 0.2258, rework_14d_commits: 26, rework_14d_rate: 0.8387, churn_norm: 0.7717, risk_score: 0.1461, role: 'source' },
        { path: 'src/atlas/strata/eras.py', commits: 33, lines_changed: 980, fix_commits: 11, fix_density: 0.3333, rework_14d_commits: 29, rework_14d_rate: 0.8788, churn_norm: 0.5326, risk_score: 0.1559, role: 'source' },
        { path: 'src/atlas/lease.py', commits: 12, lines_changed: 310, fix_commits: 8, fix_density: 0.6667, rework_14d_commits: 10, rework_14d_rate: 0.8333, churn_norm: 0.1685, risk_score: 0.0936, role: 'source' },
        { path: 'src/atlas/dig/identities.py', commits: 27, lines_changed: 760, fix_commits: 8, fix_density: 0.2963, rework_14d_commits: 22, rework_14d_rate: 0.8148, churn_norm: 0.413, risk_score: 0.0997, role: 'source' },
        { path: 'src/atlas/risk/rework.py', commits: 21, lines_changed: 610, fix_commits: 5, fix_density: 0.2381, rework_14d_commits: 15, rework_14d_rate: 0.7143, churn_norm: 0.3315, risk_score: 0.0563, role: 'source' },
        { path: 'src/atlas/cli.py', commits: 26, lines_changed: 540, fix_commits: 6, fix_density: 0.2308, rework_14d_commits: 19, rework_14d_rate: 0.7308, churn_norm: 0.2935, risk_score: 0.0496, role: 'source' },
        { path: 'src/atlas/palette.py', commits: 9, lines_changed: 180, fix_commits: 7, fix_density: 0.7778, rework_14d_commits: 8, rework_14d_rate: 0.8889, churn_norm: 0.0978, risk_score: 0.0677, role: 'source' },
        { path: 'docs/DATA-MODEL.md', commits: 14, lines_changed: 390, fix_commits: 0, fix_density: 0.0, rework_14d_commits: 11, rework_14d_rate: 0.7857, churn_norm: 0.212, risk_score: 0.0, role: 'doc' },
      ],
    },
    contributor_quality: {
      metric: 'rework within 72h', window_hours: 72, identities: { people: 3, agents: 2, bots: 1 },
      people: { commits: 503, n: 501, rework_72h_commits: 142, rework_72h_rate: 0.2834, fix_72h_commits: 61, fix_72h_rate: 0.1218, median_change_size: 38.0, test_touch_commits: 49, test_touch_ratio: 0.0978, agent_assisted: 96, co_authored: null },
      agents: { commits: 50, n: 50, rework_72h_commits: 31, rework_72h_rate: 0.62, fix_72h_commits: 9, fix_72h_rate: 0.18, median_change_size: 184.0, test_touch_commits: 11, test_touch_ratio: 0.22, agent_assisted: null, co_authored: 96 },
      bots: { commits: 9, n: 0, rework_72h_commits: 0, rework_72h_rate: null, fix_72h_commits: 0, fix_72h_rate: null, median_change_size: null, test_touch_commits: 0, test_touch_ratio: null, agent_assisted: null, co_authored: null }, // lockfiles only: nothing to score
      named_agents: [
        { name: 'Claude', commits: 40, n: 40, rework_72h_commits: 25, rework_72h_rate: 0.625, fix_72h_commits: 7, fix_72h_rate: 0.175, median_change_size: 208.0, test_touch_commits: 9, test_touch_ratio: 0.225, agent_assisted: null, co_authored: 96 },
        { name: 'Codex', commits: 10, n: 10, rework_72h_commits: 6, rework_72h_rate: 0.6, fix_72h_commits: 2, fix_72h_rate: 0.2, median_change_size: 112.0, test_touch_commits: 2, test_touch_ratio: 0.2, agent_assisted: null, co_authored: 0 },
      ],
      generated_by: [{ name: 'Claude Code', commits: 40 }, { name: 'Codex CLI', commits: 10 }],
    },
    ownership_risk: {
      metric: '0.5 ** (age_days / 90)', half_life_days: 90.0, stale_after_days: 90, active_window_days: 365, subsystems: 7,
      repository: { subsystem: '(repository)', weight: 38.412, bus_factor: 2, top_owner: 'Ada Rivera', top_share: 0.4861, days_since_touch: 5, active_authors: 4, authors: 5, alerts: [], owners: [{ name: 'Ada Rivera', share: 0.4861 }, { name: 'Sam Okafor', share: 0.3012 }, { name: 'Claude', share: 0.1184 }] },
      alerts: { single_owner: 3, stale: 2 },
      rows: [
        { subsystem: 'src', weight: 21.77, bus_factor: 2, top_owner: 'Ada Rivera', top_share: 0.4712, days_since_touch: 5, active_authors: 4, authors: 5, alerts: [], owners: [{ name: 'Ada Rivera', share: 0.4712 }, { name: 'Sam Okafor', share: 0.3208 }, { name: 'Claude', share: 0.1103 }] },
        { subsystem: 'tests', weight: 8.206, bus_factor: 2, top_owner: 'Claude', top_share: 0.3891, days_since_touch: 5, active_authors: 3, authors: 4, alerts: [], owners: [{ name: 'Claude', share: 0.3891 }, { name: 'Ada Rivera', share: 0.3742 }, { name: 'Sam Okafor', share: 0.1523 }] },
        { subsystem: 'desktop', weight: 3.918, bus_factor: 1, top_owner: 'Sam Okafor', top_share: 0.8204, days_since_touch: 31, active_authors: 2, authors: 3, alerts: ['single-owner'], owners: [{ name: 'Sam Okafor', share: 0.8204 }, { name: 'Ada Rivera', share: 0.1196 }] },
        { subsystem: 'docs', weight: 2.246, bus_factor: 1, top_owner: 'Mina Chen', top_share: 0.9102, days_since_touch: 47, active_authors: 1, authors: 2, alerts: ['single-owner'], owners: [{ name: 'Mina Chen', share: 0.9102 }, { name: 'Ada Rivera', share: 0.0672 }] },
        { subsystem: 'scripts', weight: 1.104, bus_factor: 1, top_owner: 'Ada Rivera', top_share: 1.0, days_since_touch: 128, active_authors: 1, authors: 1, alerts: ['single-owner', 'stale'], owners: [{ name: 'Ada Rivera', share: 1.0 }] },
        { subsystem: 'config', weight: 0.612, bus_factor: 1, top_owner: 'Sam Okafor', top_share: 0.7712, days_since_touch: 203, active_authors: 1, authors: 2, alerts: ['single-owner', 'stale'], owners: [{ name: 'Sam Okafor', share: 0.7712 }, { name: 'Mina Chen', share: 0.2288 }] },
      ],
    },
    change_risk: { commits: { considered: 612, merges: 0, mega_commits_excluded: 4, max_commit_files: 50, noise_paths_excluded: 7 }, as_of: '2026-04-01T09:00:00+00:00', history: 'head', identity_basis: 'identity_map' },
  }
  return dig
}

export const dig = build()

// What the page's REST door answers. `old` is a dig made before the change-risk readings.
export function answer(path, { old = false } = {}) {
  if (path === '/projects') return Promise.resolve({ projects: [{ project: 'atlas-cli', has_dig: true, commit_count: dig.commit_count, state: 'done' }] })
  if (path === '/repos') return Promise.resolve({ roots: [], repos: [] })
  if (path.startsWith('/dig?')) {
    const d = old ? Object.fromEntries(Object.entries(dig).filter(([k]) => !['coupling', 'rework_risk', 'contributor_quality', 'ownership_risk', 'change_risk'].includes(k))) : dig
    return Promise.resolve(d)
  }
  if (path === '/status') return Promise.resolve({ state: 'done', step: 7, steps: 7, label: 'Done', completed: [], warnings: [] })
  return Promise.reject(new Error(`no answer for ${path}`))
}

// The backend's /icon.json: the real icon.png as a data URL. Here the browser reads the file the
// preview server allow-lists and encodes it the way dashboard/plugin_api.py does.
export async function icon() {
  const blob = await fetch('/icon.png').then(r => r.blob())
  const bytes = new Uint8Array(await blob.arrayBuffer())
  let text = ''
  for (let i = 0; i < bytes.length; i += 0x8000) text += String.fromCharCode(...bytes.subarray(i, i + 0x8000))
  return { src: `data:image/png;base64,${btoa(text)}`, media_type: 'image/png' }
}
