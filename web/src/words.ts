// Every sentence a person sees is written here in English and looked up in hausa.json.
// tests/test_hausa.py fails if one is missing, including the ones the server sends.
import hausa from './hausa.json'

export type Screen = 'en' | 'hau'
const HAUSA: Record<string, string> = hausa
let screen: Screen = 'en'

const saved = () => { try { return localStorage.getItem('screen') } catch { return null } }
export const preferred = (): Screen => (saved() ?? (navigator.language.startsWith('ha') ? 'hau' : 'en')) as Screen
export function show(s: Screen, remember = false) {
  screen = s
  document.documentElement.lang = s === 'hau' ? 'ha' : 'en'
  if (remember) try { localStorage.setItem('screen', s) } catch { /* private window: it just won't be remembered */ }
}

/** Marks a sentence that is translated later, when it's shown. */
export const m = (sentence: string) => sentence

const fill = (s: string, values: (string | number)[]) => s.replace(/\{(\d)\}/g, (_, i) => String(values[+i]))

export function t(sentence: string, ...values: (string | number)[]): string {
  if (screen === 'en') return fill(sentence, values)
  if (HAUSA[sentence]) return fill(HAUSA[sentence], values)
  // A finished sentence with numbers in it, such as "That was 3 seconds. Please speak for at least 5."
  const numbers = sentence.match(/\d+(\.\d+)?/g) ?? []
  let n = 0
  const pattern = sentence.replace(/\d+(\.\d+)?/g, () => `{${n++}}`)
  return HAUSA[pattern] ? fill(HAUSA[pattern], numbers) : fill(sentence, values)
}
