// Fills the public pages at build time: the shared top, menu and footer, and every number that has a source in the repo.
// Pages hold <!--name--> marks. A mark nothing fills stops the build.
import { createHash } from 'node:crypto'
import { readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { join } from 'node:path'
import type { Plugin } from 'vite'
import { type Code, LANGUAGES, tongue, translate, TRANSLATED } from './translate.ts'
import { describing, FIRST, MARK, stage } from './src/site/stage.ts'

const read = (f: string) => readFileSync(new URL('../' + f, import.meta.url), 'utf8')
export const NAME = /^NAME = "(.+)"/m.exec(read('packages/core/config.py'))![1]
const HOME = process.env.VERCEL_PROJECT_PRODUCTION_URL ? 'https://' + process.env.VERCEL_PROJECT_PRODUCTION_URL : ''

const PAGES = [
  { path: '/', name: 'Home' }, { path: '/how', name: 'How it works' }, { path: '/play', name: 'Practice' }, { path: '/ai', name: 'Teach AI' },
]
// The evidence. It's for people who want to check us, so it stays out of the way of people who came to speak.
const SMALL = [{ path: '/privacy', name: 'Privacy' }, { path: '/results', name: 'Results' }, { path: '/cheat', name: 'Try to cheat' }, { path: '/run', name: 'See a run' }, { path: '/limits', name: 'Limits' }]
const START = '<a class="key key-main start" href="/app">Start speaking</a>'
const SIGN_IN = '<a class="sign-in" href="/app?signin" data-in="Dashboard">Sign in</a>'

const here = (p: string, path: string) => p === path ? ' aria-current="page"' : ''
const links = (pages: typeof PAGES, at: string) => pages.map(p => `<a href="${p.path}"${here(p.path, at)}>${p.name}</a>`).join('')

const top = (at: string) => `<a class="skip" href="#main">Skip to the page</a>
<header class="top wrap">
  <a class="brand" href="/" aria-label="${NAME}, home">${MARK}<span>${NAME}</span></a>
  <nav aria-label="Main">${links(PAGES.slice(1), at)}</nav>
  ${tongue(at)}
  ${SIGN_IN}
  ${START}
  <button type="button" class="burger" aria-label="Open the menu" aria-haspopup="dialog" aria-controls="menu" aria-expanded="false"><span class="lines" aria-hidden="true"></span></button>
</header>
<dialog id="menu" aria-label="Menu">
  <button type="button" class="burger close" aria-label="Close the menu"><span class="lines" aria-hidden="true"></span></button>
  <nav aria-label="All pages"><div class="big">${links(PAGES, at)}</div>${START}${SIGN_IN}<div class="little">${links(SMALL, at)}</div></nav>
</dialog>`

const foot = (at: string) => `<footer class="foot"><div class="wrap">
  <a class="brand" href="/" aria-label="${NAME}, home">${MARK}<span>${NAME}</span></a>
  <nav aria-label="More">${links(SMALL, at)}</nav>
  <p>Prototype. Testnet rewards have no cash value.</p>
</div></footer>`

const head = (at: string, title: string, about: string) => {
  const t = at === '/' ? `${NAME}: ${title}` : `${title} | ${NAME}`
  return `<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<meta name="theme-color" content="#10130f" />
<title>${t}</title>
<meta name="description" content="${about}" />
<meta property="og:title" content="${t}" /><meta property="og:description" content="${about}" /><meta property="og:type" content="website" />
${HOME ? `<link rel="canonical" href="${HOME}${at === '/' ? '/' : at}" /><meta property="og:url" content="${HOME}${at}" /><meta property="og:image" content="${HOME}/share.png" /><meta name="twitter:card" content="summary_large_image" />` : ''}
<link rel="icon" href="/src/brand/icon.svg" type="image/svg+xml" />
<link rel="apple-touch-icon" href="/src/brand/icon-180.png" />
<link rel="preload" href="/src/fonts/unbounded.woff2" as="font" type="font/woff2" crossorigin />
<link rel="preload" href="/src/fonts/onest-latin.woff2" as="font" type="font/woff2" crossorigin />
<link rel="stylesheet" href="/src/site/site.css" />
<script type="module" src="/src/site/site.ts"></script>`
}

/** What each scripted cheat earned next to honest work, against the real code. Straight from evidence/attacks. */
type Attack = { attack: string; share_of_honest_pay: number; limit: number | null; within_limit: boolean | null; clips?: { passed: number; of: number } }
const sim = JSON.parse(read('evidence/attacks/system.json')) as { attacks: Attack[] }
const formula = JSON.parse(read('evidence/attacks/simulation.json')) as { attacks: Attack[] }
const pct = (x: number) => (x * 100).toFixed(x > 0 && x < .1 ? 1 : 0).replace(/\.0$/, '') + '%'
const PICKS: [string, string, string][] = [       // the row in the results, its key, why it fails or doesn't
  ['Secret code, 30% friends, everyone else always guesses', 'A secret code', 'Listeners are random. Your friends rarely land together.'],
  ['Speaking Hausa for the Eggon rate', 'The wrong language', 'Every listener says which language they heard.'],
  ['Sending an old clip again', 'An old recording', 'Copies are caught, and every round has new pictures.'],
  ['Saying "picture two"', 'Saying "picture two"', 'Everyone sees a different order.'],
  ['Mumbling to confuse AI', 'Mumbling', 'Only people judge, and they can\'t follow it.'],
  ['Listener clicking at random', 'Clicking at random', 'Some clips have known answers. Guessers stop counting.'],
  ['Listener with a long honest past, then clicks at random', 'Getting careless later', 'Only recent work counts, so old trust runs out. It takes a while.'],
  ['Secret code that strangers all take for the same picture, 30% friends', 'A lucky code word', 'Sometimes the code fits the right picture, and everyone agrees.'],
  ['A machine voice that says the right thing', 'A machine voice', 'If strangers understand it, it counts. We have no detector.'],
]
const row = (name: string) => { const r = sim.attacks.find(a => a.attack === name); if (!r) throw new Error('No such attack: ' + name); return r }
const LONGEST = Math.max(1, ...PICKS.map(([name]) => row(name).share_of_honest_pay)) * 1.05
const bar = (share: number, kind: string) => `<svg class="bar ${kind}" aria-hidden="true"><rect width="${Math.max(share * 100, .6)}%" height="100%" rx="4"/></svg>`
const meter = (name: string) => { const a = row(name).share_of_honest_pay; return `<div class="meter">
  <p><span>Honest work</span><b>100%</b></p>${bar(1 / Math.max(1, a), 'true')}<p><span>You</span><b>${pct(a)}</b></p>${bar(a / Math.max(1, a), 'false')}</div>` }
/** What to say about a trick that still pays. */
const verdict = (a: Attack) => a.within_limit === false ? `Over our ${pct(a.limit!)} limit` : a.limit === null && a.share_of_honest_pay > .5 ? 'Not solved' : ''
/** Every pick beside honest work, for the home page. The ones that beat us say so. */
const tricks = () => `<ul class="tricks"><li class="true"><span>Honest work</span><b>100%</b>${bar(1 / LONGEST, 'true')}</li>${PICKS.map(([name, key]) => { const a = row(name)
  return `<li><span>${key}${verdict(a) && `<em>${verdict(a)}</em>`}</span><b>${pct(a.share_of_honest_pay)}</b>${bar(a.share_of_honest_pay / LONGEST, 'false')}</li>` }).join('')}</ul>`
const attacks = () => `<div class="cheats"><div class="cheat-keys" role="tablist" aria-label="Attacks">${PICKS.map(([, key], i) =>
  `<button type="button" role="tab" id="t${i}" aria-controls="c${i}" aria-selected="${i === 0}" class="key key-plain">${key}</button>`).join('')}</div>
<div class="display">${PICKS.map(([name, key, why], i) => `<section role="tabpanel" id="c${i}" aria-labelledby="t${i}"${i ? ' data-later' : ''}>
  <h2>${key}</h2>${verdict(row(name)) && `<p class="works">${verdict(row(name))}</p>`}${meter(name)}<p>${why}</p></section>`).join('')}</div></div>`
const allAttacks = () => `<table class="stack"><thead><tr><th scope="col">Attack</th><th scope="col">Clips passed</th><th scope="col">Earns, next to honest</th><th scope="col">Our limit</th></tr></thead><tbody>${
  sim.attacks.map(a => `<tr><th scope="row">${a.attack}</th><td data-of="Clips passed">${a.clips ? `${a.clips.passed} of ${a.clips.of}` : 'listener'}</td><td data-of="Earns, next to honest">${pct(a.share_of_honest_pay)}</td><td data-of="Our limit">${a.limit === null ? 'none set' : a.limit >= .005 ? 'under ' + pct(a.limit) : 'nothing'}${a.within_limit === false ? '. <b>Over</b>' : ''}</td></tr>`).join('')}</tbody></table>`

/** Meta's own published figures, as copied and checked in FACTS.md. */
const META = [...read('FACTS.md').matchAll(/^\| (\w+) \| (afo|ego|mgi|ala|mda|hau) \| ([\d.]+) \| ([\d.]+)% \|$/gm)].map(m => ({ name: m[1], hours: +m[3], wrong: +m[4] })).sort((a, b) => b.wrong - a.wrong)
const languages = () => `<table class="gaps"><caption>Letters AI gets wrong</caption>
<thead><tr><th scope="col">Language</th><th scope="col">Wrong</th><th scope="col">Hours heard</th></tr></thead><tbody>${
  META.map(l => `<tr${l.name === 'Eggon' ? ' class="ours"' : ''}><th scope="row">${l.name}</th><td><span class="with-bar"><svg class="bar" aria-hidden="true"><rect width="${l.wrong * 2}%" height="100%" rx="4"/></svg><b>${l.wrong}%</b></span></td><td>${l.hours}</td></tr>`).join('')}</tbody></table>`

/** docs/LIMITS.md is the only copy of this list. */
const limits = () => [...read('docs/LIMITS.md').matchAll(/^- \*\*(.+?)\*\*\s*(.+)$/gm)].map(m => `<details><summary>${m[1].replace(/[.,]$/, '')}</summary><p>${m[2][0].toUpperCase() + m[2].slice(1)}</p></details>`).join('')

/** Made-up scores that show the rule: only the distance between people and AI pays. */
const rates = () => `<ul class="rates">${([[20, 'AI is far behind', 'Pays most'], [60, 'AI is getting closer', 'Pays less'], [95, 'AI has caught up', 'Pays nothing']] as const).map(([ai, now, pays]) =>
  `<li><span>${now}</span><b>${pays}</b><svg class="bar" aria-hidden="true"><rect class="all" width="100%" height="100%" rx="4"/><rect class="people" width="95%" height="100%" rx="4"/><rect class="ai" width="${ai}%" height="100%" rx="4"/></svg></li>`).join('')}</ul>
<p class="legend"><span><i class="ai"></i>What AI understands</span><span><i class="yes"></i>What only people understand</span></p>`

/** Five made-up listeners on a real practice round. */
const ORDERS = [[3, 0, 5, 1, 4, 2], [1, 4, 2, 0, 3, 5], [5, 2, 0, 4, 1, 3], [2, 3, 1, 5, 0, 4], [0, 5, 4, 3, 2, 1]], TARGET = 4, CHOSE = [4, 4, 1, 4, 4]
const listeners = () => `<ol class="ears">${ORDERS.map((o, n) => `<li>${o.map(i => `<img src="/pictures/3-${i}.svg" alt="" width="300" height="300" loading="lazy"${i === CHOSE[n] ? ` class="${i === TARGET ? 'right' : 'wrong'}"` : ''} />`).join('')}</li>`).join('')}</ol>`
const speaker = () => `<div class="shown">${[0, 1, 2, 3, 4, 5].map(i => `<img src="/pictures/3-${i}.svg" alt="" width="300" height="300"${i === TARGET ? ' class="glow"' : ''} />`).join('')}</div>`

const votes = () => `<div class="votes" aria-hidden="true">${CHOSE.map(c => `<i${c === TARGET ? ' class="yes"' : ''}></i>`).join('')}</div>`
const recorder = () => `<div class="recorder" data-game>${stage(describing(FIRST.round, FIRST.target, false))}<noscript>Turn on JavaScript to play.</noscript></div>`

/** One published run: every clip and its votes, what they earned, and what the chain paid. */
type Vote = { pick: number | null; language_ok: string }
type Clip = { id: string; language: string; outcome: string; target: number; panel: Vote[]; audit: Vote[] | null; duration_ms: number; sha256: string }
type Entry = { kind: string; epoch: number; simulated?: boolean; network: string; at: string; uids: Record<string, number>; hotkeys: Record<string, string>
  facts: { clips: Clip[]; burn: string; registered: string[] }; result: { clips: Record<string, string>; weights: Record<string, number>; speakers: Record<string, number>; listeners: Record<string, number> } }
const RUN = '20261224T164650Z-local-simulated-hard'
const files = readdirSync(new URL(`../evidence/runs/${RUN}/`, import.meta.url)).filter(f => f.endsWith('.json')).sort()
const entries = files.map(f => JSON.parse(read(`evidence/runs/${RUN}/${f}`)) as Entry), start = entries[0]
if (!start.simulated || start.network !== 'local') throw new Error('The page about the run says it was simulated on a private chain. Change its words first.')
const epochs = entries.filter(e => e.kind === 'epoch'), final = epochs[epochs.length - 1]
const LANGUAGE: Record<string, string> = { ego: 'Eggon', hau: 'Hausa' }
const counts = (c: Clip, v: Vote) => v.pick === c.target && v.language_ok === 'yes'
const clips = epochs.flatMap(e => e.facts.clips.map(c => {
  const passed = e.result.clips[c.id].startsWith('passed'), found = c.panel.filter(v => v.pick === c.target).length, right = c.panel.filter(v => counts(c, v)).length
  const why = c.outcome === 'duplicate' ? 'A copy of an older clip. Nobody had to listen.'
    : passed ? `${right} of ${c.panel.length} found it.${c.audit ? ` In a second group, ${c.audit.filter(v => counts(c, v)).length} of ${c.audit.length} did.` : ''}`
    : found > right && found >= 4 ? `${found} of ${c.panel.length} found it, but they didn't hear ${LANGUAGE[c.language]}.` : right ? `Only ${right} of ${c.panel.length} found it.` : 'Nobody found it.'
  return { c, passed, why, name: c.outcome === 'duplicate' ? 'Copy' : passed ? 'Passed' : 'Failed' }
}))
const passes = clips.filter(x => x.passed).length
const column = (x: typeof clips[0]) => x.c.panel.length ? x.c.panel.map(v => `<i${counts(x.c, v) ? ' class="yes"' : ''}></i>`).join('') : '<i class="none"></i>'
const legend = () => `<p class="legend"><span><i class="yes"></i>Yes vote</span><span><i></i>No vote</span><span><i class="none"></i>Copy, not played</span></p>`
const board = () => `<p class="state">${clips.length} clips, ${passes} passed</p>
<div class="picked" aria-live="polite"><h2>Clip 1. ${clips[0].name}</h2><p>${clips[0].why}</p><p class="source">Said to be ${LANGUAGE[clips[0].c.language]}, ${Math.round(clips[0].c.duration_ms / 1000)} seconds</p></div>
<div class="board" role="radiogroup" aria-label="Clips">${clips.map((x, n) => `<button type="button" role="radio" aria-checked="${n === 0}" tabindex="${n ? -1 : 0}" aria-label="Clip ${n + 1}, ${x.name.toLowerCase()}" data-name="Clip ${n + 1}. ${x.name}" data-why="${x.why}" data-more="Said to be ${LANGUAGE[x.c.language]}, ${Math.round(x.c.duration_ms / 1000)} seconds">${column(x)}</button>`).join('')}</div>${legend()}`
const allClips = () => `<table class="stack"><thead><tr><th scope="col">Clip</th><th scope="col">Said to be</th><th scope="col">Result</th><th scope="col">Fingerprint</th></tr></thead><tbody>${clips.map((x, n) =>
  `<tr><th scope="row">${n + 1}</th><td data-of="Said to be">${LANGUAGE[x.c.language]}</td><td data-of="Result">${x.name}. ${x.why}</td><td data-of="Fingerprint"><code>${x.c.sha256.slice(0, 10)}</code></td></tr>`).join('')}</tbody></table>`

/** The last pay round. A hotkey can only be a speaker or a listener in this run. */
const shares = final.result.weights, sum = (who: Record<string, number>) => Object.keys(who).reduce((n, w) => n + (shares[w] ?? 0), 0)
const split = () => { const parts: [string, number][] = [['Speakers', sum(final.result.speakers)], ['Listeners', sum(final.result.listeners)], ['Not earned, not paid', shares[final.facts.burn]]]
  if (Math.abs(parts.reduce((n, [, x]) => n + x, 0) - 1) > 1e-6) throw new Error('The pay split doesn\'t add up to 1')
  return `<div class="meter">${parts.map(([name, x], n) => `<p><span>${name}</span><b>${pct(x)}</b></p>${bar(x, n < 2 ? 'true' : 'false')}`).join('')}</div>` }
const accounts = () => { const sent = entries.find(e => e.kind === 'sent' && e.epoch === final.epoch)!, paid = entries.find(e => e.kind === 'paid' && e.epoch === final.epoch)!
  return `<table class="stack"><thead><tr><th scope="col">Account</th><th scope="col">Did</th><th scope="col">Votes say</th><th scope="col">Chain paid</th></tr></thead><tbody>${
  Object.entries(paid.uids).map(([uid, x]) => [sent.hotkeys[uid], x] as const).sort((a, b) => b[1] - a[1]).map(([who, x]) => `<tr><th scope="row"><code>${who.slice(0, 8)}</code></th><td data-of="Did">${
    who === final.facts.burn ? 'Not earned' : who in final.result.speakers ? 'Spoke' : 'Listened'}</td><td data-of="Votes say">${(shares[who] * 100).toFixed(2)}%</td><td data-of="Chain paid">${(x * 100).toFixed(2)}%</td></tr>`).join('')}</tbody></table>` }
const about = () => `<table class="stack"><tbody>${[['When', start.at.slice(0, 10)], ['Where', 'A private chain on our own machine. It no longer exists'], ['Accounts', `${final.facts.registered.length}, all made and held by us`],
  ['Voices', 'Tones made by software'], ['Language rates', 'Made up'], ['Broken on purpose', 'Two of three servers and the validator were killed mid-run'], ['Last fingerprint', `<code>${createHash('sha256').update(read(`evidence/runs/${RUN}/${files[files.length - 1]}`)).digest('hex').slice(0, 12)}</code>`]]
  .map(([k, v]) => `<tr><th scope="row">${k}</th><td>${v}</td></tr>`).join('')}</tbody></table>`

/** Lies told on a copy of a published run, and whether the check caught them. */
const lies = (JSON.parse(read('evidence/attacks/validator.json')) as { lies: { lie: string; caught: boolean }[] }).lies
const caught = () => `${lies.filter(l => l.caught).length} of ${lies.length}`
const lieList = () => `<ul class="lies">${[...lies].sort((a, b) => +a.caught - +b.caught).map(l => `<li><i${l.caught ? ' class="yes"' : ''} aria-hidden="true"></i><span>${l.lie}</span><b>${l.caught ? 'Caught' : 'Missed'}</b></li>`).join('')}</ul>`

/** One tap from the home page to speaking. */
const SPOKEN = [...read('packages/core/config.py').match(/^LANGUAGES = \{([\s\S]+?)\}/m)![1].matchAll(/"(\w+)": "(\w+)"/g)].map(m => [m[1], m[2]])
const pick = () => `<ul class="pick">${SPOKEN.map(([code, english]) => { const l = LANGUAGES[code]
  return `<li><a class="key key-plain" href="/app?speak=${code}"${l ? ` lang="${l.tag}" hreflang="${l.tag}"` : ''}>${l?.own ?? english}</a></li>` }).join('')}</ul>`

const BLOCKS: Record<string, () => string> = { pick, attacks, tricks, rates, 'all-attacks': allAttacks, languages, limits, listeners, speaker, votes, recorder, board, 'all-clips': allClips, split, accounts, about, caught, 'lie-count': () => String(lies.length), lies: lieList, 'how-many': () => String(sim.attacks.length),
  'half-pct': () => pct(row('Secret code, 50% of listeners are friends').share_of_honest_pay) + ' to ' + pct(formula.attacks.find(a => a.attack === 'Secret code, 50% of listeners are friends, others press can\'t tell')!.share_of_honest_pay) + ' of honest pay' }

export const site = (): Plugin => ({
  name: 'public-pages',
  // The page for the 20-clip test is served from here too. Its server keeps the voices and the links.
  generateBundle() {
    this.emitFile({ type: 'asset', fileName: 'test.html', source: read('benchmark/gate1.html') })
    // Drafts in other languages say noindex themselves. They join the map once a native speaker has checked them
    this.emitFile({ type: 'asset', fileName: 'robots.txt', source: `User-agent: *\nDisallow: /app\nDisallow: /test\nDisallow: /owner\nDisallow: /team\n${HOME && `Sitemap: ${HOME}/sitemap.xml\n`}` })
    if (HOME) this.emitFile({ type: 'asset', fileName: 'sitemap.xml', source: `<?xml version="1.0" encoding="UTF-8"?>
<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">${[...PAGES, ...SMALL].map(p => `<url><loc>${HOME}${p.path}</loc></url>`).join('')}</urlset>\n` })
  },
  // The finished English pages, once more in each language
  writeBundle({ dir }) {
    for (const code of Object.keys(LANGUAGES) as Code[]) for (const [page, at] of TRANSLATED)
      writeFileSync(join(dir!, LANGUAGES[code].tag + (page === 'index' ? '' : '-' + page) + '.html'), translate(readFileSync(join(dir!, page + '.html'), 'utf8'), code, at, NAME))
  },
  transformIndexHtml: {
    order: 'pre',
    handler(html, ctx) {
      const at = '/' + ctx.path.replace(/^\/|\.html$/g, '').replace(/^index$/, '')
      return html.replace(/<!--head (.+?) \| (.+?)-->/, (_, t, a) => head(at, t, a)).replace('<!--top-->', () => top(at)).replace('<!--foot-->', () => foot(at))
        .replace(/<!--([\w-]+)-->/g, (_, k) => { if (!BLOCKS[k]) throw new Error(`${ctx.path}: nothing fills <!--${k}-->`); return BLOCKS[k]() })
    },
  },
})
