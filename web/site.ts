// Fills the public pages at build time: the shared top, menu and footer, and every number that has a source in the repo.
// Pages hold <!--name--> marks. A mark nothing fills stops the build.
import { readFileSync } from 'node:fs'
import type { Plugin } from 'vite'

const read = (f: string) => readFileSync(new URL('../' + f, import.meta.url), 'utf8')
const NAME = /^NAME = "(.+)"/m.exec(read('packages/core/config.py'))![1]
const HOME = process.env.VERCEL_PROJECT_PRODUCTION_URL ? 'https://' + process.env.VERCEL_PROJECT_PRODUCTION_URL : ''

export const PAGES = [
  { path: '/', name: 'Home', about: 'What this is, on one page' },
  { path: '/how', name: 'How it works', about: 'One round, from the voice to the pay' },
  { path: '/play', name: 'Play a round', about: 'Try it with someone next to you' },
  { path: '/cheat', name: 'Try to cheat', about: 'Pick an attack and see what it earns' },
  { path: '/results', name: 'Results', about: 'What we have measured, and what we haven\'t' },
  { path: '/limits', name: 'What isn\'t solved', about: 'The weak spots, in plain words' },
  { path: '/privacy', name: 'Your voice and privacy', about: 'What we keep, and how to delete it' },
]

const MARK = `<svg viewBox="0 0 52 57" aria-hidden="true" class="mark"><path d="M5 52V26A21 21 0 1 1 30.01 46.61M34.82 37.5L46 52" fill="none" stroke="currentColor" stroke-width="10" stroke-linecap="round"/><circle cx="26" cy="26" r="7" fill="#ffb21a"/></svg>`
const here = (p: string, path: string) => p === path ? ' aria-current="page"' : ''
const link = (path: string, at: string) => { const p = PAGES.find(x => x.path === path)!; return `<a href="${path}"${here(path, at)}>${p.name}</a>` }

const top = (at: string) => `<a class="skip" href="#main">Skip to the page</a>
<header class="top wrap">
  <a class="brand" href="/" aria-label="${NAME}, home">${MARK}<span>${NAME}</span></a>
  <nav aria-label="Main">${['/how', '/play', '/results'].map(p => link(p, at)).join('')}</nav>
  <button type="button" class="burger" aria-haspopup="dialog" aria-controls="menu" aria-expanded="false"><span class="lines" aria-hidden="true"></span>Menu</button>
</header>
<dialog id="menu" aria-label="Menu">
  <div class="menu-top"><span class="brand">${MARK}<span>${NAME}</span></span><button type="button" class="burger close"><span class="lines" aria-hidden="true"></span>Close</button></div>
  <nav aria-label="All pages"><ul>${PAGES.map(p => `<li><a href="${p.path}"${here(p.path, at)}><b>${p.name}</b><span>${p.about}</span></a></li>`).join('')}</ul></nav>
  <p>Have an invite? Open the personal link you were sent. It takes you straight to the app.</p>
</dialog>`

const foot = (at: string) => `<footer class="foot"><div class="wrap">
  <a class="brand" href="/" aria-label="${NAME}, home">${MARK}<span>${NAME}</span></a>
  <nav aria-label="Pages">${PAGES.map(p => link(p.path, at)).join('')}<a href="/app">The app</a></nav>
  <div class="small"><p>A prototype for the 2026 Bittensor Global Hackathon. It isn't live, and rewards on Bittensor's test network have no cash value.</p>
  <p>It builds on <a href="https://arxiv.org/abs/2005.07064">speaker and listener picture games</a> from research, a <a href="https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12301755/">Ghanaian project</a> that collected speech by describing images, and <a href="https://github.com/DrApkFile/Ohun">Oh&ugrave;n</a>, a subnet for mixed English and Yoruba.</p>
  <p>Not connected with Regenesys Business School.</p></div>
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
<link rel="stylesheet" href="/src/site/site.css" />
<script type="module" src="/src/site/site.ts"></script>`
}

/** What each simulated attack earned next to an honest speaker, straight from evidence/attacks. */
type Attack = { attack: string; share_of_honest_pay: number; limit: number | null; pass_rate?: number }
const sim = JSON.parse(read('evidence/attacks/simulation.json')) as { clips_per_row: number; attacks: Attack[] }
const pct = (x: number) => (x * 100).toFixed(x > 0 && x < .1 ? 1 : 0).replace(/\.0$/, '') + '%'
const PICKS: [string, string, string, string][] = [       // the row in the results, its key, what the cheat does, why it fails
  ['Secret code, 30% friends, others always guess', 'A secret code',
    'You agree a code with friends: one cough means picture one. Three in ten of all listeners are in on it, and everyone else guesses.',
    'Listeners are drawn at random, so four friends rarely land in the same group of five. Some clips go to a second group too, and failing there cancels three clips.'],
  ['Hausa for the Eggon rate, no friends', 'The wrong language',
    'You speak Hausa and claim the Eggon rate.', 'Every listener also says which language they heard. Four of five have to agree it was Eggon.'],
  ['Old clip sent again, caught by hash or fingerprint', 'An old recording',
    'You send a clip that already passed.', 'Every round has new pictures, so an old clip describes the wrong thing. We also compare each new clip with the old ones.'],
  ['Saying "picture two"', 'Saying "picture two"',
    'You don\'t describe anything. You just say where the picture is.', 'Each listener sees the pictures in a different order. Your picture two is someone else\'s picture five.'],
  ['Mumbling to confuse AI', 'Mumbling',
    'You mumble, hoping AI fails and the pay goes up.', 'AI is never scored on your clip. Only people are, and they can\'t follow a mumble either.'],
  ['Listener clicking at random', 'Clicking at random',
    'You listen for pay, but press any picture without listening.', 'Some clips have answers we already know. Guess on those and your answers stop counting.'],
]
const row = (name: string) => { const r = sim.attacks.find(a => a.attack === name); if (!r) throw new Error('No such attack: ' + name); return r }
const bar = (share: number, kind: string) => `<svg class="bar ${kind}" aria-hidden="true"><rect width="${Math.max(share * 100, .6)}%" height="100%" rx="4"/></svg>`
const meter = (name: string) => { const a = row(name); return `<div class="meter">
  <p><span>An honest speaker</span><b>100%</b></p>${bar(1, 'true')}<p><span>This cheat</span><b>${pct(a.share_of_honest_pay)}</b></p>${bar(a.share_of_honest_pay, 'false')}</div>` }
const attacks = () => `<div class="cheats"><div class="cheat-keys" role="tablist" aria-label="Attacks">${PICKS.map(([, key], i) =>
  `<button type="button" role="tab" id="t${i}" aria-controls="c${i}" aria-selected="${i === 0}" class="key key-plain">${key}</button>`).join('')}</div>
<div class="display">${PICKS.map(([name, key, does, why], i) => `<section role="tabpanel" id="c${i}" aria-labelledby="t${i}"${i ? ' data-later' : ''}>
  <h2>${key}</h2><p>${does}</p>${meter(name)}<p>${why}</p></section>`).join('')}</div></div>`
const allAttacks = () => `<table class="stack"><thead><tr><th scope="col">Attack</th><th scope="col">Clip passes</th><th scope="col">Earns, next to honest</th><th scope="col">Our limit</th></tr></thead><tbody>${
  sim.attacks.map(a => `<tr><th scope="row">${a.attack}</th><td data-of="Clip passes">${a.pass_rate == null ? 'no clip' : pct(a.pass_rate)}</td><td data-of="Earns, next to honest">${pct(a.share_of_honest_pay)}</td><td data-of="Our limit">${a.limit === null ? 'none set' : a.limit >= .005 ? 'under ' + pct(a.limit) : 'nothing'}</td></tr>`).join('')}</tbody></table>`

/** Meta's own published figures, as copied and checked in FACTS.md. */
const META = [...read('FACTS.md').matchAll(/^\| (\w+) \| (afo|ego|mgi|ala|mda|hau) \| ([\d.]+) \| ([\d.]+)% \|$/gm)].map(m => ({ name: m[1], hours: +m[3], wrong: +m[4] })).sort((a, b) => b.wrong - a.wrong)
const languages = () => `<table class="gaps"><caption>Letters Meta's speech model gets wrong</caption>
<thead><tr><th scope="col">Language</th><th scope="col">Letters wrong</th><th scope="col">Hours it learned from</th></tr></thead><tbody>${
  META.map(l => `<tr${l.name === 'Eggon' ? ' class="ours"' : ''}><th scope="row">${l.name}</th><td><span class="with-bar"><svg class="bar" aria-hidden="true"><rect width="${l.wrong * 2}%" height="100%" rx="4"/></svg><b>${l.wrong}%</b></span></td><td>${l.hours}</td></tr>`).join('')}</tbody></table>`

/** docs/LIMITS.md is the only copy of this list. */
const limits = () => `<dl class="limits">${[...read('docs/LIMITS.md').matchAll(/^- \*\*(.+?)\*\*\s*(.+)$/gm)].map(m => `<div><dt>${m[1].replace(/[.,]$/, '')}</dt><dd>${m[2][0].toUpperCase() + m[2].slice(1)}</dd></div>`).join('')}</dl>`

/** Five made-up listeners on a real practice round. */
const ORDERS = [[3, 0, 5, 1, 4, 2], [1, 4, 2, 0, 3, 5], [5, 2, 0, 4, 1, 3], [2, 3, 1, 5, 0, 4], [0, 5, 4, 3, 2, 1]], TARGET = 4, CHOSE = [4, 4, 1, 4, 4]
const listeners = () => `<ol class="ears">${ORDERS.map((o, n) => `<li>${o.map(i => `<img src="/pictures/0-${i}.svg" alt="" width="300" height="300" loading="lazy"${i === CHOSE[n] ? ` class="${i === TARGET ? 'right' : 'wrong'}"` : ''} />`).join('')}<span>${CHOSE[n] === TARGET ? 'Right' : 'Wrong'}</span></li>`).join('')}</ol>`
const speaker = () => `<div class="shown">${[0, 1, 2, 3, 4, 5].map(i => `<img src="/pictures/0-${i}.svg" alt="" width="300" height="300"${i === TARGET ? ' class="glow"' : ''} />`).join('')}</div>`

const BLOCKS: Record<string, () => string> = { attacks, 'all-attacks': allAttacks, languages, limits, listeners, speaker, clips: () => sim.clips_per_row.toLocaleString('en'),
  honest: () => bar(1, 'true'), code: () => bar(row(PICKS[0][0]).share_of_honest_pay, 'false'), 'code-pct': () => pct(row(PICKS[0][0]).share_of_honest_pay),
  'half-pct': () => pct(row('Secret code, 50% of listeners are friends, others press can\'t tell').share_of_honest_pay) }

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
