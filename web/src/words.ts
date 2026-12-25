// Every sentence a person sees is written here in English and looked up in words/<language>.json.
// tests/test_languages.py fails if one is missing, including the ones the server sends.
import LANGUAGES from './languages.json'

export type Screen = 'en' | keyof typeof LANGUAGES
type Words = Record<string, string>
const FILES = import.meta.glob<Words>('./words/*.json', { import: 'default' })
const words: Partial<Record<Screen, Words>> = { en: {} }
let screen: Screen = 'en'

/** Fetches a language's words, once. Without them its screens can't be shown, so nobody agrees to English marked as something else. */
export async function load(s: Screen): Promise<void> {
  if (!words[s]) try { words[s] = await FILES[`./words/${s}.json`]() } catch { /* no signal: the screens stay in English */ }
}
export const ready = (s: Screen) => !!words[s]

const saved = () => { try { return localStorage.getItem('screen') } catch { return null } }
const known = (s: string | null): s is Screen => s === 'en' || (!!s && s in LANGUAGES)
export function preferred(): Screen {
  const s = saved()
  if (known(s)) return s
  return (Object.keys(LANGUAGES) as (keyof typeof LANGUAGES)[]).find(k => navigator.language.split('-')[0] === LANGUAGES[k].tag) ?? 'en'
}
export function show(s: Screen) {
  screen = s
  document.documentElement.lang = tag(s)
}
export function remember(s: Screen) { try { localStorage.setItem('screen', s) } catch { /* private window: it just won't be remembered */ } }

export const tag = (s: Screen) => s === 'en' ? 'en' : LANGUAGES[s].tag
export const ownName = (s: Screen) => s === 'en' ? 'English' : LANGUAGES[s].own
export const englishName = (s: Screen) => s === 'en' ? 'English' : LANGUAGES[s].english
/** What a spoken language is called on these screens. The server's English name is the fallback. */
export const nameOf = (language: string, english: string) => screen === 'en' ? english : (LANGUAGES[screen].names as Words)[language] ?? english
/** The public page about how it works, in this language. */
/** The website's front page, in their language. */
export const homePage = () => screen === 'en' ? '/' : '/' + tag(screen)
export const howPage = () => (screen === 'en' ? '' : '/' + tag(screen)) + '/how'

/** Marks a sentence that is translated later, when it's shown. */
export const m = (sentence: string) => sentence

const fill = (s: string, values: (string | number)[]) => s.replace(/\{(\d)\}/g, (_, i) => String(values[+i]))

export function t(sentence: string, ...values: (string | number)[]): string {
  const said = words[screen] ?? {}
  if (said[sentence]) return fill(said[sentence], values)
  // A finished sentence with numbers in it, such as "That was 3 seconds. Please speak for at least 5."
  const numbers = sentence.match(/\d+(\.\d+)?/g) ?? []
  let n = 0
  const pattern = sentence.replace(/\d+(\.\d+)?/g, () => `{${n++}}`)
  return said[pattern] ? fill(said[pattern], numbers) : fill(sentence, values)
}
