// Mounts the shipped page with a stand-in ctx, then measures it for render.mjs.
import { createRoot } from 'react-dom/client'
import plugin from '../../desktop/plugin.js'
import { answer, icon } from './sample.mjs'

const q = new URLSearchParams(location.search)
const state = q.get('state') || 'data'
// Every state starts from the default palette, whatever an earlier run in this profile saved.
localStorage.removeItem('ag4te.palette.v1')
document.documentElement.classList.add(q.get('theme') === 'dark' ? 'dark' : 'light')
// A page that fails says so in the same element, instead of reporting nothing.
const errors = []
const fail = text => { document.getElementById('metrics').textContent = JSON.stringify({ error: String(text) }) }
for (const type of ['error', 'unhandledrejection']) window.addEventListener(type, e => { errors.push(String(e.message || e.reason)); fail(e.message || e.reason) })
const consoleError = console.error.bind(console)
console.error = (...a) => { errors.push(a.map(String).join(' ')); consoleError(...a) }

const saved = {}
let page
const ctx = {
  onDispose() {}, setInterval() {},
  storage: { get: (k, d) => saved[k] ?? d, set: (k, v) => { saved[k] = v } },
  registerMany: entries => { page = entries.find(e => e.id === 'page') },
  register: () => () => {},
  rest: path => (path === '/icon.json' ? icon() : answer(path, { old: state === 'old' })),
}
plugin.register(ctx)
createRoot(document.getElementById('host')).render(page.render())

const $ = s => document.querySelector(s)
const $$ = s => [...document.querySelectorAll(s)]
const box = el => (el ? el.getBoundingClientRect() : null)
const inside = r => !!r && r.left >= -0.5 && r.top >= -0.5 && r.right <= innerWidth + 0.5 && r.bottom <= innerHeight + 0.5
const round = r => (r ? [r.left, r.top, r.width, r.height].map(v => Math.round(v)) : null)
const tick = (ms = 80) => new Promise(r => setTimeout(r, ms))
const click = el => el.dispatchEvent(new MouseEvent('click', { bubbles: true, cancelable: true }))
const press = key => document.dispatchEvent(new KeyboardEvent('keydown', { key, bubbles: true, cancelable: true }))
const setColor = (input, value) => {
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, 'value').set.call(input, value)
  input.dispatchEvent(new Event('input', { bubbles: true }))
  input.dispatchEvent(new Event('change', { bubbles: true }))
}
const flat = el => (el ? el.innerText.replace(/\s+/g, ' ').trim() : null)
// The slice colours as the page has painted them: the legend swatch, the strata gradient and the stone.
const legend = j => { const el = $(`[data-ag-view="strata"] .ag-legend button:nth-child(${j + 1}) i`); return el ? getComputedStyle(el).backgroundColor : null }
const stop = kind => $(`[data-ag-view="strata"] linearGradient[id$="-g-${kind}"] stop`)?.getAttribute('stop-color') ?? null
const stoneColors = () => [...new Set($$('[data-ag-view="overview"] .ag-stone .band').map(p => p.getAttribute('fill')))]
const commitBadges = kind => [...new Set($$('[data-ag-view="commits"] .ag-kind i').filter(i => !i.classList.contains('mg')).map(i => i.style.background))]
// Text that does not fit its box, outside the places that cut on purpose (paths, table cells).
const clipped = scope => $$(`${scope} :is(h2,h3,h4,.ag-sub,.ag-dcell b,.ag-dcell span,.ag-badge,.ag-n,.ag-st,figcaption,.ag-preset b,.ag-preset small,.ag-suggest button,.ag-filter,button):not(.ag-preset)`).filter(el => el.scrollWidth > el.clientWidth + 1).map(el => flat(el)?.slice(0, 40))
const pop = () => $('[data-ag-popover="colors"]')

async function measure() {
  // No requestAnimationFrame here: a page that is only dumped produces no display frames.
  await Promise.race([document.fonts.ready, new Promise(r => setTimeout(r, 2500))])
  await tick(1000) // REST answers, ResizeObserver, the icon
  const ag = $('.ag')
  const m = { state, theme: document.documentElement.className, viewport: [innerWidth, innerHeight] }
  m.overflowX = ag.scrollWidth > ag.clientWidth + 1
  m.docOverflowX = document.documentElement.scrollWidth > innerWidth + 1
  const mark = $('.ag-mark')
  m.markNatural = mark ? [mark.naturalWidth, mark.naturalHeight] : null
  m.markSrc = mark ? String(mark.getAttribute('src') || '').slice(0, 22) : null
  m.markBox = mark ? [Math.round(box(mark).width), Math.round(box(mark).height)] : null
  m.markRadius = mark ? getComputedStyle(mark).borderRadius : null
  m.ink = document.body.innerText.trim().length
  m.colorsControl = !!$('button[aria-label="Slice colors"][aria-haspopup="dialog"]')
  m.digWhatsNew = $$('button').some(b => b.textContent.trim() === 'Dig what’s new')
  m.deltaPanel = document.body.innerText.includes('What changed since the last dig')
  m.glyphLeft = !!$('.ag svg linearGradient[id^="ag-iris"]')
  m.clipped = clipped('.ag')
  m.fills = { legendFeat: legend(0), legendFix: legend(1), stopFeat: stop('feat'), stopFix: stop('fix'), stone: stoneColors(), badges: commitBadges() }
  const colorsBtn = () => $('button[aria-label="Slice colors"]')

  if (state === 'data') {
    const headBefore = box($('.ag-head')).height
    click(colorsBtn()); await tick(150)
    m.pop = { open: !!pop(), rect: round(box(pop())), inside: inside(box(pop())), scroll: pop() ? pop().scrollHeight - pop().scrollTop - pop().clientHeight : null,
      expanded: colorsBtn().getAttribute('aria-expanded'), haspopup: colorsBtn().getAttribute('aria-haspopup'), role: pop()?.getAttribute('role'), label: pop()?.getAttribute('aria-label') }
    m.presets = $$('[data-ag-preset]').map(b => [b.dataset.agPreset, b.getAttribute('aria-pressed')])
    m.sliceInputs = $$('input[data-ag-slice]').map(i => [i.dataset.agSlice, i.getAttribute('aria-label'), i.value])
    const reset = () => $$('button').find(b => b.textContent === 'Reset to preset')
    m.resetDisabledAtStart = reset()?.disabled
    m.popClipped = clipped('[data-ag-popover="colors"]')
    click($('[data-ag-preset="ochre"]')); await tick(150)
    m.afterPreset = { legendFeat: legend(0), stopFeat: stop('feat'), stone: stoneColors(), pressed: $$('[data-ag-preset]').map(b => b.getAttribute('aria-pressed')), fix: legend(1) }
    setColor($('input[data-ag-slice="fix"]'), '#ff7700'); await tick(150)
    m.afterOverride = { legendFix: legend(1), stopFix: stop('fix'), resetDisabled: reset()?.disabled, foot: flat($('[data-ag-popover="colors"] .ag-pop-foot')) }
    click(reset()); await tick(150)
    m.afterReset = { legendFix: legend(1), stopFix: stop('fix'), resetDisabled: reset()?.disabled }
    press('Escape'); await tick(150)
    m.closed = !pop() && colorsBtn().getAttribute('aria-expanded') === 'false'
    m.headerSame = Math.abs(box($('.ag-head')).height - headBefore) < 1
    m.overflowAfterClose = ag.scrollWidth > ag.clientWidth + 1
    // an outside press closes it as well
    click(colorsBtn()); await tick(150)
    document.body.dispatchEvent(new PointerEvent('pointerdown', { bubbles: true }))
    await tick(150)
    m.closedByOutside = !pop()
  }
  if (state === 'colors') {
    click(colorsBtn()); await tick(200)
    m.pop = { open: !!pop(), rect: round(box(pop())), inside: inside(box(pop())), scroll: pop() ? pop().scrollHeight - pop().clientHeight : null, expanded: colorsBtn().getAttribute('aria-expanded') }
    m.popClipped = clipped('[data-ag-popover="colors"]')
  }
  if (state === 'filter') {
    const bands = $$('[data-ag-view="strata"] [data-ag-era]')
    m.eras = bands.length
    const band = bands[Math.min(1, bands.length - 1)]
    click(band); await tick(250) // the middle era, as a pointer on the rail would
    m.pill = flat($('[data-ag-filter]'))
    m.clearButton = !!$('[data-ag-filter] button[aria-label="Clear filter"]')
    m.deltaHead = flat($('[data-ag-delta] .hd'))
    m.deltaCells = $$('[data-ag-delta] .ag-dcell').map(flat)
    m.veils = $$('[data-ag-veil]').map(v => v.dataset.agVeil)
    m.pressed = band.getAttribute('aria-pressed')
    m.commitsNote = /in the filtered era/.test(flat($('[data-ag-view="commits"]')))
    m.deltaOverflow = $('[data-ag-delta]').scrollWidth > $('[data-ag-delta]').clientWidth + 1
    m.clipped = clipped('.ag')
    press('Escape'); await tick(250)
    m.clearedOnEscape = !$('[data-ag-filter]') && !$$('[data-ag-veil]').length
    m.pressedAfter = band.getAttribute('aria-pressed')
    click(band); await tick(250) // leave the window on for the screenshot
    m.pillAgain = flat($('[data-ag-filter]'))
  }
  if (state === 'risk') {
    const section = $('[data-ag-view="risk"]')
    section.scrollIntoView({ block: 'start' })
    await tick(250)
    m.scrolled = Math.round(ag.scrollTop) > 0
    m.riskCards = ['coupling', 'rework-risk', 'contributor-quality', 'ownership-risk'].map(v => !!$(`[data-ag-view="${v}"]`))
    m.redig = $$('[data-ag-redig]').map(e => e.dataset.agRedig)
    m.pairs = $$('[data-ag-view="coupling"] .ag-pairs li').length
    m.suggest = $$('[data-ag-view="coupling"] .ag-suggest button').length
    click($$('[data-ag-view="coupling"] .ag-suggest button')[0]); await tick(150) // inspect one file's blast radius
    m.blast = { heading: flat($('[data-ag-view="coupling"] .ag-anchor h4')), rows: $$('[data-ag-view="coupling"] .ag-anchor .row').length }
    m.points = $$('[data-ag-point]').length
    m.quadTexts = $$('[data-ag-view="rework-risk"] .ag-quad text').map(t => { const r = box(t); return [t.textContent, getComputedStyle(t).fontSize, Math.round(r.left), Math.round(r.top), Math.round(r.width)] })
    const svg = $('[data-ag-view="rework-risk"] .ag-quad'); m.quadSvg = svg ? [Math.round(box(svg).width), Math.round(box(svg).height), svg.getAttribute('viewBox')] : null
    m.riskRows = $$('[data-ag-risk]').length
    m.excluded = flat($('[data-ag-view="rework-risk"] .ag-muted'))
    m.buckets = $$('[data-ag-bucket]').map(b => b.dataset.agBucket)
    m.samples = $$('[data-ag-view="contributor-quality"] .ag-n').map(flat)
    m.dashes = $$('[data-ag-view="contributor-quality"] td').filter(td => td.textContent === '—').length
    m.subsystems = $$('[data-ag-subsystem]').length
    m.alerts = $$('[data-ag-alert]').map(a => a.dataset.agAlert)
    m.bus = $$('[data-ag-view="ownership-risk"] .ag-badge').map(flat)
    m.riskOverflow = section.scrollWidth > section.clientWidth + 1
    m.clipped = clipped('.ag')
  }
  if (state === 'old') { m.redig = $$('[data-ag-redig]').map(e => e.dataset.agRedig); m.riskCards = ['coupling', 'rework-risk', 'contributor-quality', 'ownership-risk'].map(v => !!$(`[data-ag-view="${v}"]`)) }
  m.errors = errors
  document.getElementById('metrics').textContent = JSON.stringify(m)
}

measure().catch(e => fail(e))
