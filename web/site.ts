// Fills the public pages at build time: the shared top, menu and footer, and every number that has a source in the repo.
// Pages hold <!--name--> marks. A mark nothing fills stops the build.
import { readFileSync } from 'node:fs'
import type { Plugin } from 'vite'
import { describing, FIRST, MARK, stage } from './src/site/stage.ts'

const read = (f: string) => readFileSync(new URL('../' + f, import.meta.url), 'utf8')
export const NAME = /^NAME = "(.+)"/m.exec(read('packages/core/config.py'))![1]
const HOME = process.env.VERCEL_PROJECT_PRODUCTION_URL ? 'https://' + process.env.VERCEL_PROJECT_PRODUCTION_URL : ''

const PAGES = [
  { path: '/', name: 'Home' }, { path: '/how', name: 'How it works' }, { path: '/play', name: 'Play' },
  { path: '/cheat', name: 'Try to cheat' }, { path: '/results', name: 'Results' },
]
const SMALL = [{ path: '/limits', name: 'Limits' }, { path: '/privacy', name: 'Privacy' }, { path: '/app', name: 'I have an invite' }]

const here = (p: string, path: string) => p === path ? ' aria-current="page"' : ''
const links = (pages: typeof PAGES, at: string) => pages.map(p => `<a href="${p.path}"${here(p.path, at)}>${p.name}</a>`).join('')

const top = (at: string) => `<a class="skip" href="#main">Skip to the page</a>
<header class="top wrap">
  <a class="brand" href="/" aria-label="${NAME}, home">${MARK}<span>${NAME}</span></a>
  <nav aria-label="Main">${links(PAGES.slice(1), at)}</nav>
  <button type="button" class="burger" aria-label="Open the menu" aria-haspopup="dialog" aria-controls="menu" aria-expanded="false"><span class="lines" aria-hidden="true"></span></button>
</header>
<dialog id="menu" aria-label="Menu">
  <button type="button" class="burger close" aria-label="Close the menu"><span class="lines" aria-hidden="true"></span></button>
  <nav aria-label="All pages"><div class="big">${links(PAGES, at)}</div><div class="little">${links(SMALL, at)}</div></nav>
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

/** What each simulated attack earned next to an honest speaker, straight from evidence/attacks. */
type Attack = { attack: string; share_of_honest_pay: number; limit: number | null; pass_rate?: number }
const sim = JSON.parse(read('evidence/attacks/simulation.json')) as { clips_per_row: number; attacks: Attack[] }
const pct = (x: number) => (x * 100).toFixed(x > 0 && x < .1 ? 1 : 0).replace(/\.0$/, '') + '%'
const PICKS: [string, string, string][] = [       // the row in the results, its key, why it fails
  ['Secret code, 30% friends, others always guess', 'A secret code', 'Listeners are random. Your friends rarely land together.'],
  ['Hausa for the Eggon rate, no friends', 'The wrong language', 'Every listener says which language they heard.'],
  ['Old clip sent again, caught by hash or fingerprint', 'An old recording', 'Every round has new pictures.'],
  ['Saying "picture two"', 'Saying "picture two"', 'Everyone sees a different order.'],
  ['Mumbling to confuse AI', 'Mumbling', 'Only people judge, and they can\'t follow it.'],
  ['Listener clicking at random', 'Clicking at random', 'Some clips have known answers. Guessers stop counting.'],
]
const row = (name: string) => { const r = sim.attacks.find(a => a.attack === name); if (!r) throw new Error('No such attack: ' + name); return r }
const bar = (share: number, kind: string) => `<svg class="bar ${kind}" aria-hidden="true"><rect width="${Math.max(share * 100, .6)}%" height="100%" rx="4"/></svg>`
const meter = (name: string, cheat = 'You') => { const a = row(name).share_of_honest_pay; return `<div class="meter">
  <p><span>Honest speaker</span><b>100%</b></p>${bar(1, 'true')}<p><span>${cheat}</span><b>${pct(a)}</b></p>${bar(a, 'false')}</div>` }
const attacks = () => `<div class="cheats"><div class="cheat-keys" role="tablist" aria-label="Attacks">${PICKS.map(([, key], i) =>
  `<button type="button" role="tab" id="t${i}" aria-controls="c${i}" aria-selected="${i === 0}" class="key key-plain">${key}</button>`).join('')}</div>
<div class="display">${PICKS.map(([name, key, why], i) => `<section role="tabpanel" id="c${i}" aria-labelledby="t${i}"${i ? ' data-later' : ''}>
  <h2>${key}</h2>${meter(name)}<p>${why}</p></section>`).join('')}</div></div>`
const allAttacks = () => `<table class="stack"><thead><tr><th scope="col">Attack</th><th scope="col">Clip passes</th><th scope="col">Earns, next to honest</th><th scope="col">Our limit</th></tr></thead><tbody>${
  sim.attacks.map(a => `<tr><th scope="row">${a.attack}</th><td data-of="Clip passes">${a.pass_rate == null ? 'no clip' : pct(a.pass_rate)}</td><td data-of="Earns, next to honest">${pct(a.share_of_honest_pay)}</td><td data-of="Our limit">${a.limit === null ? 'none set' : a.limit >= .005 ? 'under ' + pct(a.limit) : 'nothing'}</td></tr>`).join('')}</tbody></table>`

/** Meta's own published figures, as copied and checked in FACTS.md. */
const META = [...read('FACTS.md').matchAll(/^\| (\w+) \| (afo|ego|mgi|ala|mda|hau) \| ([\d.]+) \| ([\d.]+)% \|$/gm)].map(m => ({ name: m[1], hours: +m[3], wrong: +m[4] })).sort((a, b) => b.wrong - a.wrong)
const languages = () => `<table class="gaps"><caption>Letters AI gets wrong</caption>
<thead><tr><th scope="col">Language</th><th scope="col">Wrong</th><th scope="col">Hours heard</th></tr></thead><tbody>${
  META.map(l => `<tr${l.name === 'Eggon' ? ' class="ours"' : ''}><th scope="row">${l.name}</th><td><span class="with-bar"><svg class="bar" aria-hidden="true"><rect width="${l.wrong * 2}%" height="100%" rx="4"/></svg><b>${l.wrong}%</b></span></td><td>${l.hours}</td></tr>`).join('')}</tbody></table>`

/** docs/LIMITS.md is the only copy of this list. */
const limits = () => [...read('docs/LIMITS.md').matchAll(/^- \*\*(.+?)\*\*\s*(.+)$/gm)].map(m => `<details><summary>${m[1].replace(/[.,]$/, '')}</summary><p>${m[2][0].toUpperCase() + m[2].slice(1)}</p></details>`).join('')

/** The language we start with beside the one AI knows well. */
const gap = () => `<div class="gap">${['Eggon', 'Hausa'].map(n => { const l = META.find(x => x.name === n)!; return `<p${n === 'Eggon' ? ' class="ours"' : ''}><span>${n}</span><b>${l.wrong}%</b></p>${bar(l.wrong / 40, n === 'Eggon' ? 'true' : 'false')}` }).join('')}</div>`

/** Five made-up listeners on a real practice round. */
const ORDERS = [[3, 0, 5, 1, 4, 2], [1, 4, 2, 0, 3, 5], [5, 2, 0, 4, 1, 3], [2, 3, 1, 5, 0, 4], [0, 5, 4, 3, 2, 1]], TARGET = 4, CHOSE = [4, 4, 1, 4, 4]
const listeners = () => `<ol class="ears">${ORDERS.map((o, n) => `<li>${o.map(i => `<img src="/pictures/3-${i}.svg" alt="" width="300" height="300" loading="lazy"${i === CHOSE[n] ? ` class="${i === TARGET ? 'right' : 'wrong'}"` : ''} />`).join('')}</li>`).join('')}</ol>`
const speaker = () => `<div class="shown">${[0, 1, 2, 3, 4, 5].map(i => `<img src="/pictures/3-${i}.svg" alt="" width="300" height="300"${i === TARGET ? ' class="glow"' : ''} />`).join('')}</div>`

const votes = () => `<div class="votes" aria-hidden="true">${CHOSE.map(c => `<i${c === TARGET ? ' class="yes"' : ''}></i>`).join('')}</div>`
const recorder = () => `<div class="recorder" data-game>${stage(describing(FIRST.round, FIRST.target, false))}<noscript>Turn on JavaScript to play.</noscript></div>`

const BLOCKS: Record<string, () => string> = { attacks, 'all-attacks': allAttacks, languages, limits, listeners, speaker, votes, gap, recorder,
  faking: () => meter(PICKS[0][0], 'Cheat'), 'half-pct': () => pct(row('Secret code, 50% of listeners are friends, others press can\'t tell').share_of_honest_pay) + ' of honest pay' }

export const site = (): Plugin => ({
  name: 'public-pages',
  // The page for the 20-clip test is served from here too. Its server keeps the voices and the links.
  generateBundle() { this.emitFile({ type: 'asset', fileName: 'test.html', source: read('benchmark/gate1.html') }) },
  transformIndexHtml: {
    order: 'pre',
    handler(html, ctx) {
      const at = '/' + ctx.path.replace(/^\/|\.html$/g, '').replace(/^index$/, '')
      return html.replace(/<!--head (.+?) \| (.+?)-->/, (_, t, a) => head(at, t, a)).replace('<!--top-->', () => top(at)).replace('<!--foot-->', () => foot(at))
        .replace(/<!--([\w-]+)-->/g, (_, k) => { if (!BLOCKS[k]) throw new Error(`${ctx.path}: nothing fills <!--${k}-->`); return BLOCKS[k]() })
    },
  },
})
