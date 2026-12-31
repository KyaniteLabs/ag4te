#!/usr/bin/env node
// Renders the Hermes Desktop page headlessly (isolated Chrome profile, no window) and measures
// its layout. Writes the docs screenshots and exits 1 when a check fails.
//
//   node plugins/ag4te-hermes/scripts/desktop-preview/render.mjs            # screenshots + checks
//   node plugins/ag4te-hermes/scripts/desktop-preview/render.mjs --no-shots # checks only
//
// CHROME=/path/to/chrome overrides the browser. Needs the network once for React from esm.sh.
// Serves GET for an allow-list of files only, on 127.0.0.1, and kills Chrome by PID on a timeout.
import { spawn } from 'node:child_process'
import { createHash } from 'node:crypto'
import { mkdir, mkdtemp, readFile, rm, writeFile } from 'node:fs/promises'
import { createServer, request as httpRequest } from 'node:http'
import { tmpdir } from 'node:os'
import { dirname, extname, join, resolve } from 'node:path'
import { fileURLToPath } from 'node:url'

const PLUGIN = resolve(dirname(fileURLToPath(import.meta.url)), '..', '..')
const CHROME = process.env.CHROME || '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome'
const VIEWPORT = [1440, 900]
// Headless Chrome keeps 87px of browser UI that is never drawn when a page is only dumped; a
// screenshot has no such strip. Add it back for measuring so both see the viewport the issue names.
const WINDOW = extra => [VIEWPORT[0], VIEWPORT[1] + (extra.some(a => a.startsWith('--screenshot')) ? 0 : 87)]
// [theme, state, screenshot file]: the shots are measured like every other state.
const SHOTS = [
  ['dark', 'filter', 'strata-dark.png'],
  ['dark', 'risk', 'rhythm-and-health.png'],
  ['light', 'filter', 'strata-light.png'],
  ['dark', 'colors', 'colors-popover.png'],
]
// Every state that is measured. A check is a function of the page's metrics (main.mjs).
const STATES = [{ theme: 'dark', state: 'data' }, { theme: 'light', state: 'data' }, ...SHOTS.map(([theme, state]) => ({ theme, state })),
  { theme: 'light', state: 'colors' }, { theme: 'light', state: 'risk' }, { theme: 'dark', state: 'old' }]
const GEODE = {
  dark: { feat: 'rgb(0, 162, 206)', fix: 'rgb(216, 68, 151)' },
  light: { feat: 'rgb(0, 143, 179)', fix: 'rgb(198, 29, 120)' },
}
const OCHRE = {
  dark: { feat: 'rgb(224, 131, 90)', fix: 'rgb(214, 69, 93)' },
  light: { feat: 'rgb(180, 71, 31)', fix: 'rgb(180, 31, 60)' },
}
const EVERY = m => [
  ['fills a 1440x900 pane', m.viewport[0] === VIEWPORT[0] && m.viewport[1] === VIEWPORT[1]],
  ['no horizontal overflow', m.overflowX === false && m.docOverflowX === false],
  ['the header shows the real icon.png, decoded (naturalWidth > 0) as a data URL', m.markNatural?.[0] > 0 && m.markNatural?.[1] > 0 && m.markSrc === 'data:image/png;base64,'],
  ['the mark is 28x28 with a 6px radius', m.markBox?.[0] === 28 && m.markBox?.[1] === 28 && m.markRadius === '6px'],
  ['the inline SVG glyph is gone', m.glyphLeft === false],
  ['no console errors', m.errors.length === 0],
  ['no clipped text', m.clipped.length === 0],
  ['not blank', m.ink > 200],
  ['the Colors control sits in the header', m.colorsControl === true],
  ['Dig what’s new is offered', m.digWhatsNew === true],
]
const CHECKS = {
  data: m => [...EVERY(m),
    ['the delta panel reports what changed since the last dig', m.deltaPanel === true],
    ['geode is the default: legend, strata gradient and commit badges all read it', m.fills.legendFeat === GEODE[m.theme].feat && m.fills.legendFix === GEODE[m.theme].fix && m.fills.stopFeat === (m.theme === 'dark' ? '#00a2ce' : '#008fb3') && m.fills.stopFix === (m.theme === 'dark' ? '#d84497' : '#c61d78') && m.fills.badges.length >= 4],
    ['the agate stone paints its bands from the palette', m.fills.stone.length >= 4 && m.fills.stone.includes(m.theme === 'dark' ? '#00a2ce' : '#008fb3')],
    ['the Colors popover opens from the header', m.pop?.open === true && m.pop.expanded === 'true' && m.pop.haspopup === 'dialog' && m.pop.role === 'dialog' && m.pop.label === 'Slice colors'],
    ['the popover fits the 1440x900 viewport without clipping or inner scroll', m.pop?.inside === true && m.pop.rect[2] <= 560 && m.pop.rect[3] <= 660 && m.pop.scroll <= 1 && m.popClipped.length === 0],
    ['five presets, the current one pressed', m.presets.length === 5 && m.presets[0][0] === 'geode' && JSON.stringify(m.presets.map(p => p[1])) === JSON.stringify(['true', 'false', 'false', 'false', 'false'])],
    ['seven per-slice pickers, each labelled and showing the live colour', m.sliceInputs.length === 7 && m.sliceInputs[0][1] === 'Color for Features' && m.sliceInputs[6][1] === 'Color for Other' && m.sliceInputs.every((s, j) => s[0] === ['feat', 'fix', 'refactor', 'docs', 'ops', 'test', 'other'][j]) && m.sliceInputs[0][2].toLowerCase() === (m.theme === 'dark' ? '#00a2ce' : '#008fb3')],
    ['Reset to preset sleeps until a slice is customized', m.resetDisabledAtStart === true],
    ['switching a preset repaints the legend, the strata gradient and the stone', m.afterPreset.legendFeat === OCHRE[m.theme].feat && m.afterPreset.stopFeat === (m.theme === 'dark' ? '#e0835a' : '#b4471f') && m.afterPreset.stone.includes(m.theme === 'dark' ? '#e0835a' : '#b4471f') && m.afterPreset.pressed[1] === 'true'],
    ['a per-slice colour changes the SVG fills live and wakes Reset', m.afterOverride.legendFix === 'rgb(255, 119, 0)' && m.afterOverride.stopFix === '#ff7700' && m.afterOverride.resetDisabled === false && /Customized Ochre Strata/.test(m.afterOverride.foot)],
    ['Reset to preset restores the preset colour', m.afterReset.legendFix === OCHRE[m.theme].fix && m.afterReset.stopFix === (m.theme === 'dark' ? '#d6455d' : '#b41f3c') && m.afterReset.resetDisabled === true],
    ['Escape closes the popover and leaves the layout as it was', m.closed === true && m.headerSame === true && m.overflowAfterClose === false],
    ['an outside press closes the popover too', m.closedByOutside === true]],
  filter: m => [...EVERY(m),
    ['the delta panel is on the page', m.deltaPanel === true],
    ['the eras rail is drawn', m.eras >= 3],
    ['choosing an era shows a Clear filter pill naming the era', /^Showing only Era 2 · /.test(m.pill) && m.clearButton === true],
    ['the delta strip compares the era with the one before it', /Era 2 .+ vs Era 1$/.test(m.deltaHead) && m.deltaCells.length === 4 && m.deltaCells.every(c => /[▲▼] \d+%/.test(c))],
    ['the strata veil the stretches outside the window on both sides', m.veils.length === 2 && m.veils[0] === 'left' && m.veils[1] === 'right'],
    ['the era band reads as pressed', m.pressed === 'true'],
    ['the commits table says it is filtered', m.commitsNote === true],
    ['the delta strip does not overflow', m.deltaOverflow === false],
    ['Escape clears the window and the pill', m.clearedOnEscape === true && m.pressedAfter === 'false'],
    ['the window can be chosen again for the screenshot', /^Showing only Era 2 · /.test(m.pillAgain)]],
  colors: m => [...EVERY(m), ['the popover opens unclipped at 1440x900', m.pop?.open === true && m.pop.inside === true && m.pop.scroll <= 1 && m.popClipped.length === 0 && m.pop.expanded === 'true']],
  risk: m => [...EVERY(m),
    ['the page scrolls to the change-risk section', m.scrolled === true],
    ['four cards: coupling, rework, quality, ownership', m.riskCards.every(Boolean)],
    ['no re-dig notes on a dig with the readings', m.redig.length === 0],
    ['the coupling card lists pairs and offers files to inspect', m.pairs >= 5 && m.suggest >= 5],
    ['inspecting a file reads its blast radius', /Blast radius of .*strata\/render\.py · \d+% is its strongest link/.test(m.blast.heading) && m.blast.rows >= 2],
    ['the rework map plots every file and ranks the riskiest five', m.points >= 6 && m.riskRows === 5],
    ['the quadrant is drawn 1:1, so its labels stay 10px', m.quadTexts.length === 4 && m.quadTexts.every(t => t[1] === '10px') && m.quadSvg[0] === Number(m.quadSvg[2].split(' ')[2]) && m.quadSvg[1] === 184],
    ['the rework card says what was left out', /7 paths\); 4 sweeps of more than 50 files/.test(m.excluded)],
    ['the quality audit compares people, agents, bots and named agents with n', ['people', 'agents', 'agent-Claude', 'agent-Codex', 'bots'].every(b => m.buckets.includes(b)) && m.samples.length === 5 && m.samples.every(s => /^n=\d+$/.test(s))],
    ['a zero sample shows — rather than a number', m.dashes >= 3],
    ['the bus-factor card draws every subsystem', m.subsystems === 6],
    ['single-owner and stale subsystems are badged', m.alerts.includes('single-owner') && m.alerts.includes('stale') && m.bus.some(b => b === 'bus 1')],
    ['the cards fit their grid without overflow', m.riskOverflow === false]],
  old: m => [...EVERY(m), ['four cards ask for a re-dig, each naming what is missing', m.redig.length === 4 && m.riskCards.every(Boolean) && new Set(m.redig).size === 4]],
}

const MIME = { '.html': 'text/html; charset=utf-8', '.mjs': 'text/javascript; charset=utf-8', '.js': 'text/javascript; charset=utf-8', '.png': 'image/png' }
const PREVIEW = '/scripts/desktop-preview'
// GET for these files and nothing else; no directory listing, no other method.
const ASSETS = new Set([`${PREVIEW}/index.html`, `${PREVIEW}/main.mjs`, `${PREVIEW}/sample.mjs`, `${PREVIEW}/sdk.mjs`, '/desktop/plugin.js', '/icon.png'])
function serve() {
  const server = createServer(async (req, res) => {
    const path = req.url?.split('?', 1)[0]
    if (req.method !== 'GET' || !ASSETS.has(path)) {
      res.writeHead(404).end()
      return
    }
    try {
      const body = await readFile(join(PLUGIN, path))
      res.writeHead(200, { 'content-type': MIME[extname(path)] }).end(body)
    } catch {
      res.writeHead(404).end()
    }
  })
  return new Promise(done => server.listen(0, '127.0.0.1', () => done(server)))
}

function chrome(url, profile, extra) {
  const args = ['--headless', `--user-data-dir=${profile}`, '--no-first-run', '--no-default-browser-check', '--disable-extensions',
    '--hide-scrollbars', `--window-size=${WINDOW(extra).join(',')}`, '--force-device-scale-factor=1', '--virtual-time-budget=20000', ...extra, url]
  return new Promise(done => {
    const child = spawn(CHROME, args, { stdio: ['ignore', 'pipe', 'pipe'] })
    let out = ''
    // A page that never settles must not wedge the run: kill this browser by PID and report nothing.
    const timer = setTimeout(() => { child.kill('SIGKILL'); done('') }, 75_000)
    child.stdout.on('data', d => { out += d })
    child.stderr.resume()
    child.on('close', () => { clearTimeout(timer); done(out) })
  })
}

// The page writes its measurements into <pre id="metrics">; --dump-dom hands them back.
const metricsOf = async (url, profile) => {
  const dom = await chrome(url, profile, ['--dump-dom'])
  const raw = dom.match(/<pre id="metrics" hidden="">(.*?)<\/pre>/s)?.[1]
  if (!raw) return null
  return JSON.parse(raw.replaceAll('&quot;', '"').replaceAll('&amp;', '&').replaceAll('&lt;', '<').replaceAll('&gt;', '>'))
}
const pngSize = buf => [buf.readUInt32BE(16), buf.readUInt32BE(20)]

const main = async () => {
  const arg = name => { const i = process.argv.indexOf(name); return i > 0 ? process.argv[i + 1] : undefined }
  const out = arg('--out') || resolve(PLUGIN, 'docs')
  const shots = !process.argv.includes('--no-shots')
  const shotsFor = (theme, state) => SHOTS.find(([t, s]) => t === theme && s === state)
  if (shots) await mkdir(out, { recursive: true })
  const server = await serve()
  const base = `http://127.0.0.1:${server.address().port}${PREVIEW}/index.html`
  const profile = await mkdtemp(join(tmpdir(), 'ag4te-desktop-preview-'))
  // The icon the page must decode: the shipped file, by the server's own allow-list.
  const iconBytes = await readFile(join(PLUGIN, 'icon.png'))
  const [iconW, iconH] = pngSize(iconBytes)
  let failed = 0
  try {
    // an unlisted path, a traversal and another method are refused before anything renders
    for (const [path, method] of [['/desktop/plugin.js', 'POST'], ['/AGENTS.md', 'GET'], ['/desktop/../AGENTS.md', 'GET'], ['/icon.png/', 'GET']]) {
      const code = await ask(server, path, method)
      if (code !== 404) { failed++; console.log(`✖ the preview server answered ${code} for ${method} ${path}`) }
    }
    if (await ask(server, '/icon.png') !== 200) { failed++; console.log('✖ the preview server did not serve the icon') }
    for (const { theme, state } of STATES) {
      const url = `${base}?theme=${theme}&state=${state}`
      const m = await metricsOf(url, profile)
      if (!m) { failed++; console.log(`✖ ${theme}/${state}: the page did not report measurements`); continue }
      if (m.error) { failed++; console.log(`✖ ${theme}/${state}: the page failed: ${m.error}`); continue }
      const results = CHECKS[state](m)
      const bad = results.filter(([, ok]) => !ok)
      failed += bad.length
      console.log(`${bad.length ? '✖' : '✓'} ${theme}/${state}  viewport: ${m.viewport.join('x')}  mark: ${m.markNatural?.join('x')} ${m.markSrc ? 'data URL' : 'missing'}  ink: ${m.ink}  errors: ${m.errors.length}`)
      if (m.pop) console.log(`    Popover: ${m.pop.open ? 'open' : 'closed'} at ${m.pop.rect.join(' ')}  inside the viewport: ${m.pop.inside}  inner scroll: ${m.pop.scroll}`)
      if (m.popClipped?.length) console.log(`    clipped in the popover: ${m.popClipped.join(' / ')}`)
      if (m.fills) console.log(`    Before: legend feat ${m.fills.legendFeat}, fix ${m.fills.legendFix}; gradient ${m.fills.stopFeat}; stone ${m.fills.stone.length} colours; badges ${m.fills.badges.length}`)
      if (m.afterPreset) console.log(`    Feats after the preset switch: legend ${m.afterPreset.legendFeat}, gradient ${m.afterPreset.stopFeat}; fix after the override ${m.afterOverride.legendFix}, after Reset ${m.afterReset.legendFix}`)
      if (m.pill) console.log(`    Window: "${m.pill}"  delta: ${m.deltaHead}  [${m.deltaCells.join(' | ')}]`)
      for (const [name] of bad) console.log(`    ✗ ${name}`)
      if (m.errors.length) console.log(`    console: ${m.errors.join(' / ').slice(0, 300)}`)
      if (m.clipped.length) console.log(`    clipped: ${m.clipped.join(' / ').slice(0, 300)}`)
      const shot = shotsFor(theme, state)
      if (shot && shots) {
        const file = join(out, shot[2])
        await chrome(url, profile, [`--screenshot=${file}`])
        const png = await readFile(file)
        const [w, hgt] = pngSize(png)
        // The page's own measurements say whether it rendered; the size only rules out an empty frame.
        const blank = png.length < 8_000 || !(m.ink > 200)
        if (png.subarray(1, 4).toString() !== 'PNG' || w !== VIEWPORT[0] || hgt !== VIEWPORT[1] || blank) {
          failed++
          console.log(`    ✗ ${shot[2]}: ${w}x${hgt}, ${png.length} bytes${blank ? ' (blank)' : ''}`)
        } else console.log(`    ✓ ${shot[2]}: ${w}x${hgt}, ${png.length.toLocaleString('en-US')} bytes`)
      }
    }
    if (!(iconW > 0 && iconH > 0)) { failed++; console.log('✖ the shipped icon.png has no readable dimensions') }
    else console.log(`  icon.png on disk: ${iconW}x${iconH}, ${iconBytes.length.toLocaleString('en-US')} bytes (sha256 ${sha256(iconBytes)})`)
  } finally {
    server.close()
    await rm(profile, { recursive: true, force: true })
  }
  console.log(failed ? `✖ ${failed} check(s) failed` : '✓ every check passed')
  process.exit(failed ? 1 : 0)
}

const ask = (server, path, method = 'GET') => new Promise(done => {
  const req = httpRequest({ host: '127.0.0.1', port: server.address().port, path, method }, res => { res.resume(); res.on('end', () => done(res.statusCode)) })
  req.end()
})
const sha256 = buf => createHash('sha256').update(buf).digest('hex').slice(0, 16)

main().catch(error => { console.error(error); process.exit(2) })
