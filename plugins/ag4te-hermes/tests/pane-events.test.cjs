const { test } = require('node:test')
const assert = require('node:assert/strict')
const fs = require('node:fs')
const vm = require('node:vm')

// Load the shipped ESM with a small hook runner; no React or bundler dependency.
const source = fs.readFileSync(`${__dirname}/../desktop/plugin.js`, 'utf8')
  .replace(/^import .*$/gm, '').replace('export default', 'const plugin =')
function mount(name, ctx, dom = {}) {
  const slots = [], effects = [], listeners = new Map(), pending = []
  let index = 0, tree
  const hook = (init) => { const i = index++; if (!(i in slots)) slots[i] = init(); return i }
  const effect = (fn, deps) => {
    const i = index++, prev = slots[i]
    if (!prev || deps.some((d, j) => d !== prev.deps[j])) {
      slots[i] = { deps, cleanup: prev && prev.cleanup }
      effects.push(() => { slots[i].cleanup?.(); slots[i].cleanup = fn() })
    }
  }
  dom.querySelector ||= () => null
  const sandbox = {
    sdk: { host: { onEvent: (event, fn) => { listeners.set(event, fn); return () => listeners.delete(event) } } },
    useState: init => { const i = hook(() => typeof init === 'function' ? init() : init); return [slots[i], v => { slots[i] = typeof v === 'function' ? v(slots[i]) : v }] },
    useRef: value => slots[hook(() => ({ current: value }))],
    useCallback: fn => fn,
    useMemo: fn => { index++; return fn() }, useEffect: effect, useLayoutEffect: effect,
    jsx: (type, props) => { if (props.ref && typeof type === 'string') props.ref.current = dom; return { type, props } },
    jsxs: (type, props) => sandbox.jsx(type, props),
    document: { hidden: false, ...(dom.addEventListener ? { addEventListener: dom.addEventListener, removeEventListener: dom.removeEventListener } : {}) },
    setTimeout: fn => pending.push(fn),
    setInterval: fn => { pending.push(fn); return pending.length }, clearInterval: () => {},
  }
  vm.createContext(sandbox)
  vm.runInContext(source + `\nuseMode = () => 'dark'; globalThis.component = ${name};`, sandbox)
  const render = () => { index = 0; tree = sandbox.component(ctx); while (effects.length) effects.shift()(); return tree }
  const flush = async () => { for (let i = 0; i < 8; i++) { await Promise.resolve(); render() } }
  render()
  return { render, flush, listeners, pending, get tree() { return tree },
    emit: (event, payload) => listeners.get(`plugin.ag4te.${event}`)?.({ payload }),
    unmount: () => slots.forEach(s => s?.cleanup?.()) }
}
const nodes = tree => !tree || typeof tree !== 'object' ? []
  : [tree, ...[tree.props?.children].flat().flatMap(nodes)]
const texts = tree => !tree || typeof tree !== 'object' ? [tree]
  : [tree, ...[tree.props?.children].flat().flatMap(texts)].filter(t => typeof t === 'string')
const deferred = () => { let resolve; const promise = new Promise(r => { resolve = r }); return { promise, resolve } }
const project = p => ({ project: p, has_dig: true, commit_count: 1 })
const storage = { get: () => 'old', set: () => {} }

test('Dig what’s new starts a delta dig for the selected repository', async () => {
  const calls = []
  const digger = mount('Digger', {
    ctx: { rest: (url, options) => { calls.push([url, options]); return Promise.resolve({ project: 'example' }) } },
    repos: [{ path: '/repos/example', name: 'example' }], onStarted: () => {}, onBusyElsewhere: () => {},
  })
  nodes(digger.tree).find(n => n.type === 'select').props.onChange({ target: { value: '/repos/example' } })
  digger.render()
  nodes(digger.tree).find(n => n.props?.children === 'Dig what’s new').props.onClick()
  await digger.flush()
  assert.equal(calls.length, 1)
  assert.equal(calls[0][0], '/dig')
  assert.equal(calls[0][1].body.repo, '/repos/example')
  assert.equal(calls[0][1].body.delta, true)
})

test('the delta panel lists new commits and signals and whether era boundaries moved', () => {
  const delta = {
    commit_counts: { code: 2, merge: 1 }, era_boundaries_changed: true,
    new_commits: [
      { hash: 'a', kind: 'feat', scope: 'cli', subject: 'feat(cli): add reports' },
      { hash: 'b', kind: 'merge', scope: null, subject: "Merge branch 'topic'" },
      { hash: 'c', kind: 'fix', scope: null, subject: 'fix: a bug' },
    ],
    new_signals: [{ date: '2026-10-03', type: 'gap', detail: '30-day gap' }],
  }
  const summaries = tree => nodes(tree).filter(n => n.type === 'summary').map(n => n.props.children)
  const panel = mount('DeltaPanel', { delta })
  const text = texts(panel.tree)
  assert(text.includes('What changed since the last dig'))
  assert(text.includes('2 code commits · 1 merges · 1 new signals'))
  assert(text.includes('Era boundaries changed.'))
  assert(text.includes('feat (cli): feat(cli): add reports'))
  assert(text.includes("merge: Merge branch 'topic'"))
  assert(text.includes('2026-10-03 gap: 30-day gap'))
  assert.deepEqual(summaries(panel.tree), ['New commits', 'New signals'])

  const quiet = mount('DeltaPanel', { delta: {
    ...delta, commit_counts: { code: 0, merge: 0 }, era_boundaries_changed: false, new_commits: [], new_signals: [],
  } })
  assert(texts(quiet.tree).includes('Era boundaries stayed the same.'))
  assert.deepEqual(summaries(quiet.tree), [])
  assert(texts(mount('DeltaPanel', { delta: { seeded: true } }).tree).includes('Baseline saved'))
})

test('the delta panel pages a long commit list behind Show more commits', () => {
  const commits = Array.from({ length: 200 }, (_, i) => ({ hash: `h${i}`, kind: 'fix', scope: null, subject: `fix: ${i}` }))
  const panel = mount('DeltaPanel', { delta: {
    commit_counts: { code: 200, merge: 0 }, era_boundaries_changed: false, new_commits: commits, new_signals: [],
  } })
  const rows = () => nodes(panel.tree).filter(n => n.type === 'li').length
  const first = rows()
  assert(first > 0 && first < 200)
  const more = nodes(panel.tree).find(n => n.type === 'button')
  assert.equal(more.props.children, 'Show more commits')
  more.props.onClick()
  panel.render()
  assert(rows() > first)
})

test('live dig selection wins over an in-flight project list', async () => {
  const oldList = deferred()
  let lists = 0
  const page = mount('Page', { ctx: { storage, rest: path => {
    if (path === '/projects') return ++lists === 1 ? oldList.promise : Promise.resolve({ projects: [project('new')] })
    return Promise.resolve(path === '/repos' ? { repos: [] } : { project: 'new', empty: true })
  } } })
  page.emit('dig.selected', { project: 'new' })
  await page.flush()
  oldList.resolve({ projects: [project('old')] })
  await page.flush()
  assert.equal(nodes(page.tree).find(n => n.props?.['aria-label'] === 'Dig to show').props.value, 'new')
  page.unmount()
  assert.equal(page.listeners.size, 0)
})

test('late dig and status responses cannot replace a live selection', async () => {
  const oldDig = deferred(), oldStatus = deferred()
  let lists = 0
  const page = mount('Page', { ctx: { storage, rest: path => {
    if (path === '/projects') return Promise.resolve({ projects: ++lists === 1
      ? [{ ...project('old'), state: 'running' }] : [project('new')] })
    if (path === '/dig?project=old') return oldDig.promise
    if (path === '/status?project=old') return oldStatus.promise
    return Promise.resolve(path === '/repos' ? { repos: [] } : { project: 'new', empty: true })
  } } })
  await page.flush()
  page.emit('dig.selected', { project: 'new' })
  // Resolve before React effects run: the event must invalidate these immediately.
  oldDig.resolve({ project: 'old', fault: 'stale dig' })
  oldStatus.resolve({ project: 'old', state: 'done' })
  await page.flush()
  assert.equal(nodes(page.tree).find(n => n.props?.['aria-label'] === 'Dig to show').props.value, 'new')
  assert(!JSON.stringify(page.tree).includes('stale dig'))
  page.unmount()
})

test('dig events refresh same-project snapshots and ignore malformed navigation', async () => {
  let reads = 0
  const page = mount('Page', { ctx: { storage, rest: path => {
    if (path === '/projects') return Promise.resolve({ projects: [project('old')] })
    if (path.startsWith('/dig?')) { reads++; return Promise.resolve({ project: 'old', empty: true }) }
    return Promise.resolve({ repos: [] })
  } } })
  await page.flush()
  const before = reads
  page.emit('view.set', { view: 'unknown' })
  page.emit('view.set', { view: 'story', item_id: 'x'.repeat(129) })
  page.emit('dig.selected', { project: '/home/private' })
  page.emit('dig.selected', { project: 'old\r' })
  page.emit('projects.updated', { count: -1 })
  page.emit('view.set', { view: 'story', item_id: 'origin\r' })
  page.emit('view.set', { view: 'story', text: 'private' })
  await page.flush()
  assert.equal(reads, before)
  page.emit('projects.updated', { count: 1 })
  await page.flush()
  assert(reads > before)
  const refreshed = reads
  page.emit('dig.updated', { project: 'old', state: 'done' })
  await page.flush()
  assert(reads > refreshed)
  page.unmount()
})

test('show focuses a section item after the current dig loads', async () => {
  let focused = 0, scrolled = 0
  const item = { dataset: { agItem: 'origin' }, setAttribute() {}, focus() { focused++ }, scrollIntoView() { scrolled++ } }
  const section = { querySelectorAll: () => [item] }
  const dom = { querySelector: selector => selector === '[data-ag-view="story"]' ? section : null }
  const page = mount('Page', { ctx: { storage, rest: path => Promise.resolve(path === '/projects'
    ? { projects: [project('old')] } : path === '/repos' ? { repos: [] } : { project: 'old', empty: true }) } }, dom)
  page.emit('view.set', { view: 'story', item_id: 'origin' })
  await page.flush()
  assert(focused > 0 && scrolled > 0)
  page.unmount()
})

test('terminal dig events fetch status details without broadcasting them', async () => {
  const page = mount('Page', { ctx: { storage, rest: path => Promise.resolve(path === '/projects'
    ? { projects: [project('old')] } : path === '/status?project=old'
      ? { state: 'done', warnings: ['Signals unavailable'] } : { project: 'old', empty: true }) } })
  await page.flush()
  page.emit('dig.updated', { project: 'old', state: 'done' })
  await page.flush()
  assert(JSON.stringify(page.tree).includes('Signals unavailable'))
  page.unmount()
})

test('commit focus reveals a row beyond the first page', async () => {
  let focused = 0
  const dom = { dataset: { agView: 'commits' }, setAttribute() {}, scrollIntoView() {}, focus() {},
    querySelectorAll: () => [{ dataset: { agItem: 'abc89' }, setAttribute() {}, scrollIntoView() {}, focus() { focused++ } }] }
  const commits = Array.from({ length: 90 }, (_, i) => ({ sha: `abc${i}`, t: `2026-01-01T00:${String(i % 60).padStart(2, '0')}:00Z`, msg: 'test', author: 'A', kind: 'test' }))
  const page = mount('Commits', { d: { project: 'demo', commits, clusters: [] }, pal: {}, eraNo: [], target: { view: 'commits', item_id: 'abc89', revision: 1 } }, dom)
  await page.flush()
  assert(nodes(page.tree).some(n => n.props?.['data-ag-item'] === 'abc89'))
  assert(focused > 0)
  const before = focused
  nodes(page.tree).find(n => n.props?.['aria-label'] === 'Search commits').props.onChange({ target: { value: 'test' } })
  await page.flush()
  assert.equal(focused, before, 'manual search must keep keyboard focus')
  page.unmount()
})

test('commit refetch preserves a filter entered after navigation', async () => {
  const data = {
    d: { project: 'demo', commits: [{ sha: 'abc122', t: '2026-01-01T00:00:00Z', msg: 'test', author: 'A', kind: 'test' }], clusters: [] },
    pal: {}, eraNo: [], target: { view: 'commits', item_id: 'abc123', revision: 1 },
  }
  const page = mount('Commits', data)
  await page.flush()
  const search = () => nodes(page.tree).find(n => n.props?.['aria-label'] === 'Search commits')
  search().props.onChange({ target: { value: 'pre-navigation filter' } })
  await page.flush()
  data.d = { ...data.d, commits: [...data.d.commits, { sha: 'abc123', t: '2026-01-02T00:00:00Z', msg: 'requested commit', author: 'A', kind: 'test' }] }
  await page.flush()
  assert(nodes(page.tree).some(n => n.props?.['data-ag-item'] === 'abc123'))
  assert.equal(search().props.value, '')
  search().props.onChange({ target: { value: 'manual filter' } })
  await page.flush()
  assert.equal(search().props.value, 'manual filter')

  data.d = { ...data.d, commits: data.d.commits.map(commit => ({ ...commit })) }
  await page.flush()
  assert.equal(search().props.value, 'manual filter')
  page.unmount()
})

test('release focus renders a target older than the ten newest releases', () => {
  const sandbox = {
    jsx: (type, props) => ({ type, props }),
    jsxs: (type, props) => ({ type, props }),
    Date, Intl, Math, Number, String, Array, Object,
  }
  vm.createContext(sandbox)
  vm.runInContext(source + '\nglobalThis.Releases = Releases;', sandbox)
  const releases = Array.from({ length: 11 }, (_, i) => ({
    name: `v${i}`,
    sha: `sha${i}`,
    d: `2026-01-${String(i + 1).padStart(2, '0')}`,
    on_history: true,
  }))
  const tree = sandbox.Releases({
    d: { releases, commits: [] },
    multiYear: false,
    target: { view: 'releases', item_id: 'sha0', revision: 1 },
  })

  assert(nodes(tree).some(n => n.props?.['data-ag-item'] === 'sha0'))
})

// ---------------------------------------------------------------- slice colors

// Loads one pure block (or the whole module) and hands back its top-level names.
function pure(names, extra = '') {
  const sandbox = { console }
  vm.createContext(sandbox)
  vm.runInContext(source + `\n${extra}\nglobalThis.__out = { ${names.join(', ')} }`, sandbox)
  return sandbox.__out
}
const palettes = () => pure(['PRESETS', 'KINDS', 'resolvePalette', 'loadPalette', 'savePalette', 'withOverride', 'withPreset', 'clearOverrides', 'hasOverrides', 'cleanPalette', 'PALETTE_KEY'])
// Objects born inside the vm realm carry another prototype, so deepEqual sees strangers: compare JSON.
const json = x => JSON.stringify(x)
const same = (a, b, note) => note === undefined ? assert.equal(json(a), json(b)) : assert.equal(json(a), json(b), note)
const S = ['geode', 'ochre', 'okabe', 'mineral', 'focus'].map((_, i, all) => all[i])
// Like texts(), but numbers (a bare count rendered as a child) are leaves too.
const leaves = tree => !tree || typeof tree !== 'object' ? [tree] : [tree, ...[tree.props?.children].flat().flatMap(leaves)].filter(t => typeof t === 'string' || typeof t === 'number')

test('geode is the default and keeps the palette the page shipped with, byte for byte', () => {
  const p = palettes()
  assert.equal(p.PRESETS[0].id, 'geode')
  same(p.resolvePalette('dark', p.loadPalette(null)), { feat: '#00a2ce', fix: '#d84497', refactor: '#8b61e3', docs: '#00ad71', ops: '#366bd3', test: '#7ca215', other: '#8a94a8' })
  same(p.resolvePalette('light', p.loadPalette(null)), { feat: '#008fb3', fix: '#c61d78', refactor: '#7544cd', docs: '#009962', ops: '#2256bb', test: '#6c8e03', other: '#8a94a8' })
  assert.equal(p.loadPalette(undefined).preset, 'geode')
})

test('the five presets each carry a dark and a light set for all seven slices', () => {
  const p = palettes()
  same(p.PRESETS.map(x => x.id), ['geode', 'ochre', 'okabe', 'mineral', 'focus'])
  for (const preset of p.PRESETS) for (const mode of ['dark', 'light']) {
    for (const k of p.KINDS) assert.match(preset[mode][k], /^#[0-9a-f]{6}$/, `${preset.id} ${mode} ${k}`)
    assert.equal(new Set(p.KINDS.map(k => preset[mode][k])).size, p.KINDS.length, `${preset.id} ${mode} repeats a colour`)
  }
  // switching resolves exactly the chosen preset, on both surfaces
  for (const preset of p.PRESETS) for (const mode of ['dark', 'light']) {
    same(p.resolvePalette(mode, { preset: preset.id, overrides: {} }), preset[mode])
    same(p.resolvePalette(mode, p.withPreset(p.loadPalette(null), preset.id)), preset[mode])
  }
  // no two presets paint a slice the same way on a surface: a switch is always visible
  for (const mode of ['dark', 'light']) for (let i = 0; i < p.PRESETS.length; i++) for (let j = i + 1; j < p.PRESETS.length; j++) {
    assert.notEqual(json(p.PRESETS[i][mode]), json(p.PRESETS[j][mode]))
  }
})

test('a slice override applies to its own surface only and Reset to preset clears it', () => {
  const p = palettes()
  let s = p.loadPalette(null)
  s = p.withOverride(s, 'dark', 'feat', '#FF7700')
  assert.equal(p.resolvePalette('dark', s).feat, '#ff7700')   // lower-cased, applied live
  assert.equal(p.resolvePalette('light', s).feat, p.PRESETS[0].light.feat) // the other surface untouched
  assert.equal(p.resolvePalette('dark', s).fix, p.PRESETS[0].dark.fix)
  assert.equal(p.hasOverrides(s), true)
  // an override survives a preset switch: it is the reader's own choice
  assert.equal(p.resolvePalette('dark', p.withPreset(s, 'ochre')).feat, '#ff7700')
  assert.equal(p.resolvePalette('dark', p.withPreset(s, 'ochre')).fix, p.PRESETS[1].dark.fix)
  const reset = p.clearOverrides(p.withPreset(s, 'ochre'))
  assert.equal(p.hasOverrides(reset), false)
  assert.equal(reset.preset, 'ochre')
  same(p.resolvePalette('dark', reset), p.PRESETS[1].dark)
  same(p.resolvePalette('light', reset), p.PRESETS[1].light)
})

test('an invalid hex, slice or surface never reaches the palette', () => {
  const p = palettes()
  const base = p.loadPalette(null)
  for (const bad of ['', '#12345', '#1234567', '#12345g', 'red', '#ffc', 123, null, undefined, '#00a2ce;fill:red', 'url(x)', '#00A2CE ']) {
    const s = p.withOverride(base, 'dark', 'feat', bad)
    assert.equal(p.hasOverrides(s), false, String(bad))
    same(p.resolvePalette('dark', s), p.PRESETS[0].dark)
  }
  same(p.resolvePalette('dark', p.withOverride(base, 'midnight', 'feat', '#ff7700')), p.PRESETS[0].dark)
  same(p.resolvePalette('dark', p.withOverride(base, 'dark', 'merge', '#ff7700')), p.PRESETS[0].dark)
})

test('corrupt or hostile local storage under ag4te.palette.v1 falls back to the preset', () => {
  const p = palettes()
  assert.equal(p.PALETTE_KEY, 'ag4te.palette.v1')
  const store = text => ({ getItem: () => text, setItem() {} })
  for (const text of ['{not json', 'null', '[]', '"geode"', '3', '', '{"preset":"nope"}', '{"preset":{"id":"geode"}}',
    '{"preset":"geode","overrides":[]}', '{"preset":"geode","overrides":{"dark":"x"}}',
    '{"preset":"geode","overrides":{"dark":{"feat":"#00a2ce;background:url(x)"}}}',
    '{"preset":"geode","overrides":{"dark":{"merge":"#ff7700"}}}',
    '{"preset":"geode","overrides":{"dark":{"feat":42}}}', 'NaN']) {
    const s = p.loadPalette(store(text))
    assert.equal(s.preset, 'geode', text)
    assert.equal(p.hasOverrides(s), false, text)
    same(p.resolvePalette('dark', s), p.PRESETS[0].dark, text)
  }
  // a valid hex for an unknown slice is dropped; a valid one for a known slice is kept
  const mixed = p.loadPalette(store('{"preset":"ochre","overrides":{"dark":{"feat":"#FF7700","nope":"#123456"},"light":{"fix":"#00ad71"}}}'))
  assert.equal(mixed.preset, 'ochre')
  same(mixed.overrides, { dark: { feat: '#ff7700' }, light: { fix: '#00ad71' } })
  // storage that throws on access is survived, and nothing is written to a store that throws
  same(p.loadPalette({ getItem() { throw new Error('SecurityError') } }), { preset: 'geode', overrides: { dark: {}, light: {} } })
  assert.doesNotThrow(() => p.savePalette({ setItem() { throw new Error('QuotaExceeded') } }, mixed))
  assert.doesNotThrow(() => p.savePalette(undefined, mixed))
  // what is saved reloads as the same settings
  let saved = ''
  p.savePalette({ setItem: (k, v) => { saved = v } }, mixed)
  same(p.loadPalette(store(saved)), mixed)
})

// ---- calibration: contrast on the Hermes card and separation under colour-vision deficiency ----
const rgb = hex => [1, 3, 5].map(i => parseInt(hex.slice(i, i + 2), 16) / 255)
const mix = (a, b, t) => a.map((v, i) => v * (1 - t) + b[i] * t)
const lum = c => { const [r, g, b] = c.map(v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4); return 0.2126 * r + 0.7152 * g + 0.0722 * b }
const contrast = (a, b) => { const [x, y] = [lum(a), lum(b)].sort((p, q) => q - p); return (x + 0.05) / (y + 0.05) }
// The Hermes Desktop card of each theme: 4% accent over 4% text colour over the background
// (the same tokens scripts/desktop-preview/index.html sets).
const CARD = {
  dark: mix(mix(rgb('#111214'), rgb('#e6e7eb'), 0.04), rgb('#5b93ff'), 0.04),
  light: mix(mix(rgb('#ffffff'), rgb('#17171a'), 0.04), rgb('#0053fd'), 0.04)
}
// Machado 2009, severity 1.0 (row-major on linear RGB)
const CVD = {
  protan: [[0.152286, 1.052583, -0.204868], [0.114503, 0.786281, 0.099216], [-0.003882, -0.048116, 1.051998]],
  deutan: [[0.367322, 0.860646, -0.227968], [0.280085, 0.672501, 0.047413], [-0.011820, 0.042940, 0.968881]],
  tritan: [[1.255528, -0.076749, -0.178779], [-0.078411, 0.930809, 0.147602], [0.004733, 0.691367, 0.303900]]
}
const toLin = v => v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4
const toSrgb = v => v <= 0.0031308 ? 12.92 * v : 1.055 * v ** (1 / 2.4) - 0.055
const simulate = (kind, c) => CVD[kind].map(row => toSrgb(Math.min(1, Math.max(0, row[0] * toLin(c[0]) + row[1] * toLin(c[1]) + row[2] * toLin(c[2])))))
const lab = c => {
  const [r, g, b] = c.map(toLin)
  const f = t => t > 0.008856 ? t ** (1 / 3) : 7.787 * t + 16 / 116
  const X = (0.4124564 * r + 0.3575761 * g + 0.1804375 * b) / 0.95047, Y = 0.2126729 * r + 0.7151522 * g + 0.072175 * b, Z = (0.0193339 * r + 0.119192 * g + 0.9503041 * b) / 1.08883
  return [116 * f(Y) - 16, 500 * (f(X) - f(Y)), 200 * (f(Y) - f(Z))]
}
const dE = (a, b) => Math.hypot(...a.map((v, i) => v - b[i]))
const ROUTINE = ['refactor', 'docs', 'ops', 'test', 'other']

test('every preset is legible on its surface: 3:1 for each slice, 2.6:1 for the neutral other', () => {
  const p = palettes()
  for (const preset of p.PRESETS) for (const mode of ['dark', 'light']) for (const k of p.KINDS) {
    const ratio = contrast(rgb(preset[mode][k]), CARD[mode])
    assert(ratio >= (k === 'other' ? 2.6 : 3), `${preset.id} ${mode} ${k} is ${ratio.toFixed(2)}:1`)
  }
})

test('every preset keeps its slices apart under normal vision and under protan, deutan and tritan simulation', () => {
  const p = palettes()
  const least = (mode, a, b) => Math.min(...[null, 'protan', 'deutan', 'tritan'].map(kind => dE(lab(kind ? simulate(kind, rgb(a)) : rgb(a)), lab(kind ? simulate(kind, rgb(b)) : rgb(b)))))
  for (const preset of p.PRESETS) for (const mode of ['dark', 'light']) {
    const pairs = []
    for (let i = 0; i < p.KINDS.length; i++) for (let j = i + 1; j < p.KINDS.length; j++) pairs.push([p.KINDS[i], p.KINDS[j], least(mode, preset[mode][p.KINDS[i]], preset[mode][p.KINDS[j]])])
    const floor = Math.min(...pairs.map(x => x[2]))
    if (preset.id === 'focus') {
      // Signal Focus is a quiet ladder of slates on purpose; its two accents carry the signal
      for (const accent of ['feat', 'fix']) for (const other of p.KINDS) if (accent !== other) assert(least(mode, preset[mode][accent], preset[mode][other]) >= 10, `${mode} ${accent}/${other}`)
      for (let i = 0; i < ROUTINE.length; i++) for (let j = i + 1; j < ROUTINE.length; j++) assert(least(mode, preset[mode][ROUTINE[i]], preset[mode][ROUTINE[j]]) >= 4, `${mode} ${ROUTINE[i]}/${ROUTINE[j]}`)
    } else assert(floor >= 5, `${preset.id} ${mode}: ${pairs.sort((x, y) => x[2] - y[2])[0].join(' ')} is ${floor.toFixed(2)}`)
  }
})

test('the Colors control offers the presets, per-slice pickers and a Reset that wakes once customized', () => {
  const palette = pure(['withOverride'], 'globalThis.withOverride = withOverride')
  const paletteInit = { preset: 'geode', overrides: { dark: {}, light: {} } }
  const calls = []
  const props = { mode: 'dark', palette: paletteInit, open: true, onToggle: () => calls.push('toggle'), onClose: () => calls.push('close'),
    onPreset: id => calls.push(['preset', id]), onOverride: (m, k, v) => calls.push(['override', m, k, v]), onReset: () => calls.push('reset') }
  const colors = mount('Colors', props)
  const button = nodes(colors.tree).find(n => n.props?.['aria-label'] === 'Slice colors')
  assert.equal(button.props['aria-expanded'], true)
  assert.equal(button.props['aria-haspopup'], 'dialog')
  assert.deepEqual(texts(button).filter(t => t === 'Colors'), ['Colors'])
  assert.equal(nodes(colors.tree).find(n => n.type === 'div' && n.props.role === 'dialog').props['aria-label'], 'Slice colors')
  const presets = nodes(colors.tree).filter(n => n.props?.['data-ag-preset'])
  same(presets.map(n => n.props['data-ag-preset']), ['geode', 'ochre', 'okabe', 'mineral', 'focus'])
  same(presets.map(n => n.props['aria-pressed']), [true, false, false, false, false])
  presets[2].props.onClick()
  assert.deepEqual(calls.pop(), ['preset', 'okabe'])
  const inputs = nodes(colors.tree).filter(n => n.type === 'input')
  same(inputs.map(n => n.props['aria-label']), ['Color for Features', 'Color for Fixes', 'Color for Refactors', 'Color for Docs', 'Color for Ops & chores', 'Color for Tests', 'Color for Other'])
  assert(inputs.every(n => n.props.type === 'color'))
  same(inputs.map(n => n.props['data-ag-slice']), ['feat', 'fix', 'refactor', 'docs', 'ops', 'test', 'other'])
  inputs[1].props.onChange({ target: { value: '#ff7700' } })
  assert.deepEqual(calls.pop(), ['override', 'dark', 'fix', '#ff7700'])
  const reset = () => nodes(colors.tree).find(n => n.type === 'button' && n.props.children === 'Reset to preset')
  assert.equal(reset().props.disabled, true) // nothing customized yet
  reset().props.onClick()
  assert.equal(calls.pop(), 'reset')
  const customized = mount('Colors', { ...props, palette: palette.withOverride(paletteInit, 'dark', 'fix', '#ff7700'), open: false })
  assert.equal(nodes(customized.tree).find(n => n.props?.['aria-label'] === 'Slice colors').props['aria-expanded'], false)
  assert.equal(nodes(customized.tree).some(n => n.props?.role === 'dialog'), false) // zero clutter when closed
  assert.equal(nodes(customized.tree).find(n => n.type === 'button' && n.props.children === 'Reset to preset'), undefined)
})

// ---------------------------------------------------------------- era window

// The hook runner renders Page alone: a card is reached through its element in Page's tree.
const card = (tree, has, lacks = []) => nodes(tree).find(n => n.props && has.every(k => k in n.props) && lacks.every(k => !(k in n.props)))
const STRATA = ['pal', 'win', 'sig', 'hl', 'multiYear'], TURNS = ['win', 'sig', 'multiYear'], COMMITS = ['pal', 'win', 'target', 'eraNo'], DELTA = ['era', 'eraNo', 'multiYear', 'd']
const WIDE = { getBoundingClientRect: () => ({ left: 0, top: 0, width: 960, height: 400 }) }
const pageRest = extra => path => Promise.resolve(path === '/projects' ? { projects: [project('demo')] }
  : path === '/repos' ? { repos: [] } : path === '/icon.json' ? { src: 'data:image/png;base64,AAAA' } : digDoc())

function digDoc() {
  const days = []
  const commits = []
  ;['2026-03-01', '2026-03-02', '2026-03-03', '2026-04-10', '2026-04-11', '2026-04-12', '2026-04-13'].forEach((d, i) => {
    const k = i % 2 ? [1, 1, 0, 0, 0, 0, 0] : [2, 0, 0, 0, 0, 0, 0] // two commits a day, split by kind
    days.push({ d, n: 2, k, ins: 10, del: 4 })
    commits.push({ sha: 'a' + i, t: `${d}T10:00:00+00:00`, day: d, kind: i % 2 ? 'fix' : 'feat', msg: 'work', author: 'Ada', ak: 'h', co: [], pr: null, ins: 10, del: 4, files: 2 })
  })
  // the quiet gap has its zero rows, as a real dig does
  const all = [...days]
  for (let i = 4; i < 41; i++) all.splice(i, 0, { d: `2026-03-${String(i).padStart(2, '0')}`, n: 0, k: [0, 0, 0, 0, 0, 0, 0], ins: 0, del: 0 })
  return { project: 'demo', repo: 'demo', generated_at: '2026-05-01T00:00:00Z', first: '2026-03-01', last: '2026-04-13', span_days: 44, active_days: 7, commit_count: 14,
    longest_streak: 3, longest_gap: 37, busiest_day: { d: '2026-03-01', n: 2 }, insertions: 70, deletions: 28, kind_totals: [11, 3, 0, 0, 0, 0, 0], merge_count: 0,
    days: all, commits, gaps: [{ start: '2026-03-04', end: '2026-04-09', days: 37 }],
    clusters: [{ start: '2026-03-01', end: '2026-03-03', commits: 12, active_days: 3, k: [10, 2, 0, 0, 0, 0, 0], author: 'Ada', scope: 'cli' },
      { start: '2026-04-10', end: '2026-04-13', commits: 14, active_days: 4, k: [10, 4, 0, 0, 0, 0, 0], author: 'Ada', scope: '' }],
    signals: [{ d: '2026-04-10', peak: '2026-04-10', end: '2026-04-10', type: 'gap', n: 1, detail: '37-day gap', strength: 'strong' }],
    rhythm: Array.from({ length: 7 }, () => Array(24).fill(1)), story: [], sdlc: [], load: null, paths: [], releases: [], authors: [], people: { human: 1, agent: 0, bot: 0 } }
}
const STRATA_DARK = { feat: '#00a2ce', fix: '#d84497', refactor: '#8b61e3', docs: '#00ad71', ops: '#366bd3', test: '#7ca215', other: '#8a94a8' }

test('an era day maps to its era, and a gap day to the era before it', () => {
  const { eraIndexAt, windowOf } = pure(['eraIndexAt', 'windowOf'])
  const d = digDoc()
  assert.equal(eraIndexAt(d, '2026-03-02'), 0)
  assert.equal(eraIndexAt(d, '2026-03-20'), 0)   // inside the gap
  assert.equal(eraIndexAt(d, '2026-04-12'), 1)
  assert.equal(eraIndexAt(d, '2026-02-01'), 0)   // before the first era
  same(windowOf(d, 1), { era: 1, from: '2026-04-10', to: '2026-04-13' })
  assert.equal(windowOf(d, null), null)
  assert.equal(windowOf(d, 9), null)
})

test('choosing an era in the strata filters the page: a pill, a delta strip and veiled stretches', async () => {
  const page = mount('Page', { ctx: { storage, rest: pageRest() } })
  await page.flush()
  const strata = () => card(page.tree, STRATA, ['target'])
  const aloneProps = { d: digDoc(), pal: STRATA_DARK, eraNo: [1, 2], hl: null, setHl() {}, multiYear: false, sig: null, setSig() {}, win: null, onPick() {} }
  const alone = mount('Strata', aloneProps, WIDE)
  assert.match(texts(alone.tree).join(' '), /Click an era band, a bar or a numbered turning point to filter the page/)
  assert.equal(nodes(alone.tree).some(n => n.props?.['data-ag-veil']), false) // no veil without a window
  assert.equal(strata().props.win, null)
  assert.equal(card(page.tree, DELTA, ['pal', 'sig', 'win']), undefined) // no comparison strip without a window
  strata().props.onPick(1)
  await page.flush()
  const pill = nodes(page.tree).find(n => n.props?.['data-ag-filter'] === '1')
  assert(pill && texts(pill).includes('Showing only ') && texts(pill).includes('Era 2') && texts(pill).includes('Apr 10 – Apr 13'))
  assert.equal(nodes(pill).find(n => n.props?.['aria-label'] === 'Clear filter').type, 'button')
  const win = { era: 1, from: '2026-04-10', to: '2026-04-13' }
  // every time-aware card is handed the same window, and the comparison strip the era
  same(strata().props.win, win)
  same(card(page.tree, COMMITS).props.win, win)
  same(card(page.tree, TURNS, ['pal']).props.win, win)
  same(card(page.tree, ['d', 'win'], ['pal', 'sig']).props.win, win) // rhythm and churn
  assert.equal(card(page.tree, DELTA, ['pal', 'sig', 'win']).props.era, 1)
  // the strata chart veils what lies outside the window: only the left side, as the window ends at the last day
  const veiled = mount('Strata', { ...aloneProps, win }, WIDE)
  same(nodes(veiled.tree).filter(n => n.props?.['data-ag-veil']).map(n => n.props['data-ag-veil']), ['left'])
  // choosing the era already shown clears the window, as does the pill
  strata().props.onPick(1)
  await page.flush()
  assert.equal(strata().props.win, null)
  assert.equal(nodes(page.tree).some(n => n.props?.['data-ag-filter'] != null), false)
  strata().props.onPick(0)
  await page.flush()
  nodes(page.tree).find(n => n.props?.['aria-label'] === 'Clear filter').props.onClick()
  await page.flush()
  assert.equal(strata().props.win, null)
  assert.equal(card(page.tree, DELTA, ['pal', 'sig', 'win']), undefined)
  page.unmount()
})
test('inside the window the KPI strip, the commits table and the rhythm heatmap read only that era', async () => {
  const page = mount('Page', { ctx: { storage, rest: pageRest() } })
  await page.flush()
  const kpis = () => leaves(nodes(page.tree).find(n => n.props?.className === 'ag-kpis')).filter(t => /^\d+$/.test(String(t))).slice(0, 3).map(String)
  const lead = () => texts(nodes(page.tree).find(n => n.props?.className === 'ag-lead ag-rise')).join(' ')
  same(kpis(), ['14', '7', '3']) // the whole dig: commits, active days, longest streak
  assert.match(lead(), /14 commits over 44 days/)
  // the first turning point sits in the second era; choosing it filters the page to that era
  card(page.tree, TURNS, ['pal']).props.onPick(1)
  await page.flush()
  const win = card(page.tree, STRATA, ['target']).props.win
  same(win, { era: 1, from: '2026-04-10', to: '2026-04-13' })
  same(kpis(), ['8', '4', '4']) // read inside the window
  assert.match(lead(), /8 commits over 4 days/)
  // the commits table keeps only the window's rows and says so; the heatmap is read again from them
  const table = mount('Commits', { ...card(page.tree, COMMITS).props }, WIDE)
  const shas = () => nodes(table.tree).filter(n => n.type === 'tr' && n.props?.['data-ag-item']).map(n => n.props['data-ag-item'])
  assert.equal(shas().length, 4)
  assert(texts(table.tree).join(' ').includes('in the filtered era (Apr 10, 2026 – Apr 13, 2026)'))
  const doc = card(page.tree, ['d', 'win'], ['pal', 'sig']).props.d
  const heat = mount('Rhythm', { d: doc, win }, WIDE)
  assert.match(texts(heat.tree).join(' '), /This era only, from its listed commits\./)
  // four days (Fri, Sat, Sun, Mon) at 10:00, two commits each, read from the window's commits
  const cells = tree => nodes(tree).filter(n => n.type === 'rect' && n.props.className === 'hit' && n.props.rx === 3)
  const filled = tree => cells(tree).filter(n => n.props.fill !== 'transparent')
  // a cell is x = L + hour * cw + 1.5, y = T + weekday * ch + 1.5; the first render falls back to a 640-wide box
  const cw = (640 - 34 - 52 - 2) / 24, ch = Math.min(26, Math.max(16, cw * 0.9))
  const spot = n => [Math.round((n.props.y - 5.5) / ch), Math.round((n.props.x - 35.5) / cw)]
  same(filled(heat.tree).map(spot), [[0, 10], [4, 10], [5, 10], [6, 10]]) // Mon Apr 13, then Fri Apr 10, Sat, Sun, all at 10:00
  const whole = mount('Rhythm', { d: doc, win: null }, WIDE) // unfiltered: the dig's own matrix, every cell filled
  assert.equal(filled(whole.tree).length, 7 * 24)
  // clearing the window restores the whole dig
  nodes(page.tree).find(n => n.props?.['aria-label'] === 'Clear filter').props.onClick()
  await page.flush()
  same(kpis(), ['14', '7', '3'])
  page.unmount()
})
test('the delta strip compares an era with the one before it, and the first era with the whole history', () => {
  const d = digDoc()
  const second = mount('EraDelta', { d, era: 1, eraNo: [1, 2], multiYear: false })
  const text = texts(second.tree).join(' ')
  assert.match(text, /Era 2\s+Apr 10 – Apr 13 vs Era 1/)
  const cells = nodes(second.tree).filter(n => n.props?.className === 'ag-dcell')
  same(cells.map(n => texts(n)[0]), ['Commits / week', 'Fixes', 'Features', 'Lines / commit'])
  // from the day rows: 8 commits in 4 days against 6 in 3; 2 of 8 fixes against 1 of 6; 6 of 8 features against 5 of 6; 7 lines a commit both times
  same(cells.map(n => nodes(n).find(x => x.type === 'b').props.children), ['14.0', '25%', '75%', '7'])
  same(cells.map(n => texts(nodes(n).find(x => x.type === 'span'))[0]), ['▲ 0%', '▲ 50%', '▼ 10%', '▲ 0%'])
  assert(cells.every(n => nodes(n).some(x => x.props?.['aria-label'] && /on the era before/.test(x.props['aria-label']))))
  const first = mount('EraDelta', { d, era: 0, eraNo: [1, 2], multiYear: false })
  assert.match(texts(first.tree).join(' '), /vs the whole history/)
  // 14 commits in 44 days is 2.2 a week against 14; 3 of 14 fixes against 1 of 6; 11 of 14 features against 5 of 6
  same(nodes(first.tree).filter(n => n.props?.className === 'ag-dcell').map(n => texts(nodes(n).find(x => x.type === 'span'))[0]), ['▲ 529%', '▼ 22%', '▲ 6%', '▲ 0%'])
  assert.equal(mount('EraDelta', { d, era: 5, eraNo: [], multiYear: false }).tree, null)
})
test('Escape closes the Colors popover first and clears the window only when it is shut', async () => {
  const listeners = new Map()
  const doc = { hidden: false, addEventListener: (type, fn) => listeners.set(type, fn), removeEventListener: type => listeners.delete(type) }
  const page = mount('Page', { ctx: { storage, rest: pageRest() } }, doc)
  await page.flush()
  const COLORS = ['palette', 'open', 'onPreset', 'onReset']
  const colors = () => card(page.tree, COLORS)
  assert.equal(colors().props.open, false)
  card(page.tree, STRATA, ['target']).props.onPick(0)
  await page.flush()
  assert(nodes(page.tree).some(n => n.props?.['data-ag-filter'] === '0'))
  colors().props.onToggle()
  await page.flush()
  assert.equal(colors().props.open, true)
  const open = mount('Colors', { ...colors().props })
  assert.equal(nodes(open.tree).find(n => n.type === 'button' && n.props['aria-label'] === 'Slice colors').props['aria-expanded'], true)
  assert.equal(nodes(open.tree).find(n => n.props?.role === 'dialog').props['aria-label'], 'Slice colors')
  listeners.get('keydown')({ key: 'Escape' })
  await page.flush()
  assert.equal(colors().props.open, false) // the popover shut
  assert(nodes(page.tree).some(n => n.props?.['data-ag-filter'] === '0')) // and the window stayed
  listeners.get('keydown')({ key: 'Escape' })
  await page.flush()
  assert.equal(nodes(page.tree).some(n => n.props?.['data-ag-filter'] != null), false)
  listeners.get('keydown')({ key: 'Escape' }) // nothing left to clear: no harm done
  await page.flush()
  assert.equal(colors().props.open, false)
  page.unmount()
  assert.equal(listeners.size, 0) // the page's own listener leaves with it
})
test('the brand mark is the real icon.png, fetched once through the JSON door, with an empty alt', async () => {
  let asks = 0
  const ctx = { rest: path => { if (path === '/icon.json') { asks++; return Promise.resolve({ src: 'data:image/png;base64,iVBORw0KGgo=' }) } return Promise.resolve({}) } }
  const mark = mount('Mark', { ctx })
  const img = () => nodes(mark.tree).find(n => n.type === 'img')
  assert.equal(img().props.src, undefined) // nothing broken while it loads
  assert.equal(img().props['data-ag-mark'], 'pending')
  assert.equal(img().props.style.visibility, 'hidden')
  await mark.flush()
  assert.equal(img().props.src, 'data:image/png;base64,iVBORw0KGgo=')
  assert.equal(img().props.alt, '')
  assert.equal(img().props.width, 28)
  assert.equal(img().props.height, 28)
  // one request serves every ask while it is in flight, and the answer is kept for the session
  const { iconFor } = pure(['iconFor'])
  const before = asks
  const both = await Promise.all([iconFor(ctx), iconFor(ctx), iconFor(ctx)])
  same(both, ['data:image/png;base64,iVBORw0KGgo=', 'data:image/png;base64,iVBORw0KGgo=', 'data:image/png;base64,iVBORw0KGgo='])
  assert.equal(asks - before, 1)
  assert.equal(await iconFor(ctx), 'data:image/png;base64,iVBORw0KGgo=')
  assert.equal(asks - before, 1)
  const failing = mount('Mark', { ctx: { rest: () => Promise.reject(new Error('503')) } })
  await failing.flush()
  const blank = nodes(failing.tree).find(n => n.type === 'img')
  assert.equal(blank.props.src, undefined)
  assert.equal(blank.props.style.visibility, 'hidden')
})
// ---------------------------------------------------------------- change risk cards

const RISK = {
  coupling: { metric: 'm', min_co_changes: 3, min_coupling: 0.4, files: 3, pairs_total: 2, pairs: [
    { a: 'src/app.py', b: 'tests/test_app.py', co_changes: 9, commits_a: 12, commits_b: 10, a_to_b: 0.75, b_to_a: 0.9, coupling: 0.9, stronger: 'b_to_a' },
    { a: 'src/app.py', b: 'docs/guide.md', co_changes: 5, commits_a: 12, commits_b: 6, a_to_b: 0.4167, b_to_a: 0.8333, coupling: 0.8333, stronger: 'b_to_a' }] },
  rework_risk: { metric: 'm', window_days: 14, sample_size: 42, axes: { lines_changed: [0, 400], fix_density: [0, 1], rework_14d_rate: [0, 1] }, files: [
    { path: 'src/app.py', commits: 12, lines_changed: 400, fix_commits: 6, fix_density: 0.5, rework_14d_commits: 9, rework_14d_rate: 0.75, churn_norm: 1, risk_score: 0.375, role: 'source' }] },
  contributor_quality: { metric: 'm', window_hours: 72,
    people: { commits: 30, n: 28, rework_72h_commits: 7, rework_72h_rate: 0.25, fix_72h_commits: 3, fix_72h_rate: 0.1071, median_change_size: 44, test_touch_commits: 10, test_touch_ratio: 0.3571, agent_assisted: 5, co_authored: null },
    agents: { commits: 4, n: 4, rework_72h_commits: 1, rework_72h_rate: 0.25, fix_72h_commits: 0, fix_72h_rate: 0, median_change_size: 120.5, test_touch_commits: 0, test_touch_ratio: 0, agent_assisted: null, co_authored: 5 },
    bots: { commits: 2, n: 0, rework_72h_commits: 0, rework_72h_rate: null, fix_72h_commits: 0, fix_72h_rate: null, median_change_size: null, test_touch_commits: 0, test_touch_ratio: null, agent_assisted: null, co_authored: null },
    named_agents: [{ name: 'Claude', commits: 4, n: 4, rework_72h_rate: 0.25, fix_72h_rate: 0, median_change_size: 120.5, test_touch_ratio: 0, co_authored: 5 }],
    generated_by: [{ name: 'Claude Code', commits: 4 }] },
  ownership_risk: { metric: 'm', half_life_days: 90, stale_after_days: 90, subsystems: 3,
    repository: { bus_factor: 2, top_owner: 'Ada', top_share: 0.55 },
    alerts: { single_owner: 1, stale: 1 },
    rows: [{ subsystem: 'src', weight: 9, bus_factor: 2, top_owner: 'Ada', top_share: 0.55, days_since_touch: 4, active_authors: 2, authors: 3, alerts: [], owners: [{ name: 'Ada', share: 0.55 }, { name: 'Lin', share: 0.3 }] },
      { subsystem: 'docs', weight: 3, bus_factor: 1, top_owner: 'Lin', top_share: 1, days_since_touch: 140, active_authors: 0, authors: 1, alerts: ['single-owner', 'stale'], owners: [{ name: 'Lin', share: 1 }] }] },
  change_risk: { commits: { noise_paths_excluded: 9, mega_commits_excluded: 3, merges: 12, max_commit_files: 50 } },
}

test('the coupling card lists pairs with counts and confidence, filters by path and reads a blast radius', () => {
  const card = mount('Coupling', { d: { coupling: RISK.coupling } })
  const pairs = () => nodes(card.tree).filter(n => n.type === 'li')
  assert.equal(pairs().length, 2)
  assert(texts(card.tree).includes('9×') && texts(card.tree).includes('90%'))
  assert(texts(card.tree).join(' ').includes('src/app.py ⇄ tests/test_app.py'))
  assert.equal(nodes(card.tree).some(n => n.props?.['data-ag-blast']), false) // no blast radius until a file is chosen
  // the path filter narrows the pairs; choosing a file replaces the typed filter with that file
  const filter = () => nodes(card.tree).find(n => n.props?.['aria-label'] === 'Filter coupled pairs by path')
  filter().props.onChange({ target: { value: 'docs' } })
  card.render()
  assert.equal(pairs().length, 1)
  nodes(card.tree).find(n => n.type === 'button' && n.props.children === 'src/app.py').props.onClick()
  card.render()
  assert.equal(pairs().length, 2)
  // the blast radius of the chosen file: strongest link first, each share measured from the anchor out
  const blast = nodes(card.tree).find(n => n.props?.['data-ag-blast'] === 'src/app.py')
  const rows = nodes(blast).filter(n => n.props?.className === 'row')
  same(rows.map(r => texts(nodes(r).find(x => x.props?.className === 'p'))[0]), ['tests/test_app.py', 'docs/guide.md'])
  same(rows.map(r => texts(nodes(r).find(x => x.props?.className === 'role'))[0]), ['test', 'doc'])
  same(rows.map(r => texts(nodes(r).find(x => x.props?.className === 'pct'))[0]), ['75%', '42%'])
  same(rows.map(r => nodes(r).find(x => x.props?.className === 'meter') && nodes(nodes(r).find(x => x.props?.className === 'meter')).find(x => x.type === 'i').props.style.width), ['75%', '41.7%']) // the anchor-out share, the same number as the % column
  assert.match(nodes(blast).find(n => n.type === 'h4').props.children, /Blast radius of src\/app\.py/)
  // choosing the same file again puts the blast radius away
  nodes(card.tree).find(n => n.type === 'button' && n.props.children === 'src/app.py').props.onClick()
  card.render()
  assert.equal(nodes(card.tree).some(n => n.props?.['data-ag-blast']), false)
})
test('the rework card plots and ranks with every input, and says what was left out', () => {
  const card = mount('Rework', { d: { rework_risk: RISK.rework_risk }, meta: RISK.change_risk.commits }, WIDE)
  const points = nodes(card.tree).filter(n => n.props?.['data-ag-point'])
  assert.equal(points.length, 1)
  assert.equal(points[0].props.cx, 480 - 10) // the busiest file sits at the right edge; the box is the 480 fallback until measured
  assert.equal(points[0].props.cy, 10 + (184 - 22 - 10) * 0.5) // 50% fixes is mid-height
  const row = nodes(card.tree).find(n => n.props?.['data-ag-risk'] === 'src/app.py')
  same(nodes(row).filter(n => n.type === 'td').map(n => texts(n)[0]), ['src/app.py', '12', '400', '50%', '75%', '0.375'])
  assert.match(texts(card.tree).join(' '), /the 1 riskiest of 42 files.+9 paths\); 3 sweeps of more than 50 files and 12 merges left out/)
  // the ranked table is compact, five rows at most; the plot holds every file the reading carries
  const nine = Array.from({ length: 9 }, (_, i) => ({ ...RISK.rework_risk.files[0], path: `src/f${i}.py` }))
  const many = mount('Rework', { d: { rework_risk: { ...RISK.rework_risk, files: nine } } }, WIDE)
  assert.equal(nodes(many.tree).filter(n => n.props?.['data-ag-risk']).length, 5)
  assert.equal(nodes(many.tree).filter(n => n.props?.['data-ag-point']).length, 9)
  assert.match(texts(many.tree).join(' '), /\(0 paths\); 0 sweeps of many files and 0 merges left out/) // no meta: zero, never undefined
})
test('the quality card compares people, agents and bots with their n, and shows — where n is 0', () => {
  const card = mount('Quality', { d: { contributor_quality: RISK.contributor_quality } })
  const bucket = key => nodes(card.tree).find(n => n.props?.['data-ag-bucket'] === key)
  const cells = key => nodes(bucket(key)).filter(n => n.type === 'td').map(n => texts(n).filter(t => !/^fix |^co-authored|^\d+ (agent-assisted|co-authored)/.test(t)).join(' ').trim())
  same(cells('people'), ['People', 'n=28', '30', '25%', '44', '36%'])
  same(cells('agents'), ['Agents', 'n=4', '4', '25%', '120.5', '0%'])
  same(cells('bots'), ['Bots', 'n=0', '2', '—', '—', '—'])
  same(cells('agent-Claude'), ['· Claude', 'n=4', '4', '25%', '120.5', '0%'])
  assert.match(texts(card.tree).join(' '), /Generated-By trailers:\s+Claude Code \(4\)/)
})

test('the ownership card draws decayed bars per subsystem and flags a single owner and a stale one', () => {
  const card = mount('Ownership', { d: { ownership_risk: RISK.ownership_risk } })
  const row = name => nodes(card.tree).find(n => n.props?.['data-ag-subsystem'] === name)
  same(nodes(row('src')).filter(n => n.props?.['data-ag-alert']).map(n => n.props['data-ag-alert']), [])
  same(nodes(row('docs')).filter(n => n.props?.['data-ag-alert']).map(n => n.props['data-ag-alert']), ['single-owner', 'stale'])
  assert(texts(row('docs')).join(' ').includes('1 owner') && texts(row('docs')).join(' ').includes('140d'))
  same(nodes(row('src')).filter(n => n.type === 'i').map(n => n.props.style.width), ['55%', '30%'])
  assert.match(texts(card.tree).join(' '), /Repository bus factor 2: Ada holds 55%/)
})

test('a dig without the readings asks for a re-dig instead of drawing', () => {
  const titles = { Coupling: 'Change coupling', Rework: 'Rework and bug breeding', Quality: 'Human vs. agent quality', Ownership: 'Knowledge decay and bus factor' }
  for (const [name, what] of [['Coupling', 'coupling readings'], ['Rework', 'rework readings'], ['Quality', 'contributor readings'], ['Ownership', 'ownership readings']]) {
    const card = mount(name, { d: {}, meta: undefined })
    assert(texts(card.tree).includes(titles[name]))
    assert.equal(nodes(card.tree).find(n => n.props && n.props.what === what).props.what, what) // the note, not a chart
    assert.equal(nodes(card.tree).some(n => n.type === 'svg' || n.type === 'table'), false)
  }
  assert(texts(mount('Redig', { what: 'coupling readings' }).tree).join(' ').includes('This dig has no coupling readings. Re-dig to compute it.'))
  const risk = mount('ChangeRisk', { d: { project: 'old' } })
  assert.equal(nodes(risk.tree).filter(n => n.props && 'd' in n.props && !n.props.className).length, 4)
  assert.equal(nodes(risk.tree).find(n => n.props?.['data-ag-view'] === 'risk').props['aria-label'], 'Change risk')
  // a malformed reading is treated as absent
  assert.equal(nodes(mount('Coupling', { d: { coupling: { pairs: 'nope' } } }).tree).some(n => n.props && n.props.what === 'coupling readings'), true)
  assert.equal(nodes(mount('Quality', { d: { contributor_quality: { agents: {} } } }).tree).some(n => n.props && n.props.what === 'contributor readings'), true)
})
test('the strata rail, the stone and the turning points each hand the page an era', () => {
  const d = digDoc()
  const calls = []
  const strata = mount('Strata', { d, pal: STRATA_DARK, eraNo: [1, 2], hl: null, setHl() {}, multiYear: false, sig: null, setSig() {}, win: null, onPick: i => calls.push(['strata', i]) }, WIDE)
  const band = nodes(strata.tree).find(n => n.props?.['data-ag-era'] === '0')
  assert.equal(band.props.role, 'button')
  assert.equal(band.props.tabIndex, 0)
  band.props.onClick()
  band.props.onKeyDown({ key: 'Enter', preventDefault() {} })
  band.props.onKeyDown({ key: ' ', preventDefault() {} })
  same(calls.splice(0), [['strata', 0], ['strata', 0], ['strata', 0]])
  const marker = nodes(strata.tree).find(n => n.props?.className === 'hit pick')
  marker.props.onClick()
  same(calls.splice(0), [['strata', 1]])
  const agate = mount('Agate', { d, pal: STRATA_DARK, eraNo: [1, 2], hl: null, setHl() {}, multiYear: false, onPick: i => calls.push(['agate', i]) })
  nodes(agate.tree).filter(n => n.props?.className?.startsWith('band')).slice(-1)[0].props.onClick()
  same(calls.splice(0), [['agate', 1]])
  const turning = mount('Turning', { d, sig: null, setSig() {}, multiYear: false, win: null, onPick: i => calls.push(['turning', i]) })
  const item = nodes(turning.tree).find(n => n.type === 'li')
  assert.equal(item.props.role, 'button')
  item.props.onClick()
  item.props.onKeyDown({ key: 'Enter', preventDefault() {} })
  same(calls.splice(0), [['turning', 1], ['turning', 1]])
})

test('the surface is read from any serialized CSS colour: rgb, rgba, color(srgb) or oklab', () => {
  const { luminanceOf, modeOfColor } = pure(['luminanceOf', 'modeOfColor'])
  assert.equal(modeOfColor('rgb(230, 231, 235)'), 'dark')
  assert.equal(modeOfColor('rgba(230, 231, 235, 0.94)'), 'dark')
  assert.equal(modeOfColor('color(srgb 0.902 0.906 0.922 / 0.94)'), 'dark')   // Chrome's color-mix form on a dark theme
  assert.equal(modeOfColor('color(srgb 0.0902 0.0902 0.102 / 0.94)'), 'light') // and on a light theme
  assert.equal(modeOfColor('rgb(23, 23, 26)'), 'light')
  assert.equal(modeOfColor('oklab(0.912 -0.01 -0.01)'), 'dark')
  assert.equal(modeOfColor('oklab(0.2 0 0)'), 'light')
  assert.equal(modeOfColor(''), null)
  assert.equal(modeOfColor('currentColor'), null)
  assert.equal(modeOfColor(undefined), null)
  // a monotone reading: the lighter the text, the higher the number
  assert(luminanceOf('rgb(200, 200, 200)') > luminanceOf('rgb(100, 100, 100)') && luminanceOf('color(srgb 0.9 0.9 0.9)') > luminanceOf('color(srgb 0.3 0.3 0.3)'))
})
