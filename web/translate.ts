// Turns a finished English page into the same page in another language. A sentence with no translation stops the build.
import { readFileSync } from 'node:fs'

const read = (f: string) => readFileSync(new URL('src/' + f, import.meta.url), 'utf8')
type Words = Record<string, string>
export const LANGUAGES = JSON.parse(read('languages.json')) as Record<string, { tag: string; own: string; names: Words }>
export type Code = string
/** The pages people meet first. The evidence pages stay in English, where every number sits beside its source. */
export const TRANSLATED: [page: string, at: string][] = [['index', '/'], ['how', '/how'], ['play', '/play']]

const GLOBE = '<svg viewBox="0 0 24 24" aria-hidden="true"><path d="M12 3a9 9 0 1 0 0 18 9 9 0 0 0 0-18zM3.5 9h17M3.5 15h17M12 3c-5 5-5 13 0 18M12 3c5 5 5 13 0 18" fill="none" stroke="currentColor" stroke-width="1.8"/></svg>'
const inTag = (tag: string, at: string) => `/${tag}${at === '/' ? '' : at}`
export function tongue(at: string, now = 'en') {
  const same = TRANSLATED.some(([, x]) => x === at) ? at : '/'
  const link = (tag: string, own: string, href: string) => `<a href="${href}" lang="${tag}" hreflang="${tag}"${tag === now ? ' aria-current="page"' : ''}>${own}</a>`
  return `<details class="tongue"><summary aria-label="Language">${GLOBE}</summary><div>${link('en', 'English', at === '/404' ? '/' : at)}${
    Object.values(LANGUAGES).map(l => link(l.tag, l.own, inTag(l.tag, same))).join('')}</div></details>`
}

const GAME = new Set([...(read('site/stage.ts') + read('site/game.ts')).matchAll(/\bt\('((?:[^'\\]|\\.)*)'/g)].map(m => m[1].replace(/\\'/g, "'")))

export function translate(html: string, code: Code, at: string, name: string): string {
  const { tag, names } = LANGUAGES[code], app = JSON.parse(read(`words/${code}.json`)) as Words, site = JSON.parse(read(`site/words/${code}.json`)) as Words
  // "Play" is a round in the menu and a recording on the recorder, so pages look in the site's words first and the recorder in the app's
  const all: Words = { ...app, ...site, Eggon: names.ego, Hausa: names.hau, ...Object.fromEntries(['Eloyi', 'Migili', 'Alago', 'Mada'].map(n => [n, n])) }, game: Words = { ...site, ...app }
  function say(raw: string): string {
    const s = raw.replace(/&nbsp;/g, ' ').replace(/\s+/g, ' ').trim(), core = s.replace(name, '').replace(/^[:|,\s]+|[:|,\s]+$/g, '')
    if (!/[A-Za-z]{2}/.test(core)) return raw
    const numbers = core.match(/\d+/g) ?? []
    let n = 0
    const found = all[core] ?? all[core.replace(/\d+/g, () => `{${n++}}`)]?.replace(/\{(\d)\}/g, (_, i) => numbers[+i])
    if (!found) throw new Error(`${at} has no ${code} for: ${core}`)
    return raw.replace(/\S[\s\S]*\S/, () => s.replace(core, () => found))
  }
  const note = 'This page was translated by AI. No native speaker has checked it yet.', kept: string[] = []
  return html
    .replace(/<details class="tongue">[\s\S]*?<\/details>/, () => tongue(at, tag))
    .replace('</footer>', () => `<div class="wrap"><p>${note}</p></div></footer>`)
    .replace('<meta charset="utf-8" />', x => x + '<meta name="robots" content="noindex" />')      // a draft shouldn't turn up in searches
    .replace(/((?:canonical" href|og:url" content)="https:\/\/[^/"]+)(\/[^"]*)"/g, (_, a, to) => `${a}${inTag(tag, to)}"`)
    .replace(/<script[\s\S]*?<\/script>|<a [^>]*hreflang=[^>]*>[^<]*<\/a>/g, x => `<!--${kept.push(x) - 1}-->`)
    .replace(/>([^<>]+)</g, (_, s) => `>${say(s)}<`)
    .replace(/\b(aria-label|alt|data-in)="([^"]+)"/g, (_, a, s) => `${a}="${say(s)}"`)
    .replace(/(<meta (?:name="description"|property="og:(?:title|description)") content=")([^"]+)"/g, (_, a, s) => `${a}${say(s)}"`)
    .replace(/<a ([^>]*)href="(\/(?:how|play)?)"/g, (_, a, to) => `<a ${a}href="${inTag(tag, to)}"`)
    .replace('<html lang="en"', `<html lang="${tag}"`)
    .replace(/<!--(\d+)-->/g, (_, i) => kept[+i])
    .replace('</body>', () => html.includes('data-game') ? `<script type="application/json" id="words">${JSON.stringify(Object.fromEntries([...GAME].map(k => [k, game[k]])))}</script></body>` : '</body>')
}
