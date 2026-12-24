/** The page's own language: a page in another one carries its words in a data block. Empty while the site is being built. */
const words: Record<string, string> = JSON.parse(globalThis.document?.getElementById('words')?.textContent ?? '{}')
export const t = (s: string, ...values: (string | number)[]) => (words[s] ?? s).replace(/\{(\d)\}/g, (_, i) => String(values[+i]))

// The recorder's markup, used by the build for the first paint and by game.ts for every round after it.
const icon = (d: string) => `<svg viewBox="0 0 24 24" aria-hidden="true" class="size-6 fill-current">${d}</svg>`
export const PLAY = icon('<path d="M7 4.5v15a1 1 0 0 0 1.5.9l12-7.5a1 1 0 0 0 0-1.8l-12-7.5A1 1 0 0 0 7 4.5z"/>')
export const STOP = icon('<rect x="5" y="5" width="14" height="14" rx="2.5"/>')
export const DOT = icon('<circle cx="12" cy="12" r="8"/>')
export const SCREEN = '<div class="display"><canvas class="block h-12 w-full" aria-hidden="true"></canvas><p class="oops" role="alert" hidden></p></div>'
export const MARK = `<svg viewBox="0 0 52 57" aria-hidden="true" class="mark"><path d="M5 52V26A21 21 0 1 1 30.01 46.61M34.82 37.5L46 52" fill="none" stroke="currentColor" stroke-width="10" stroke-linecap="round"/><circle cx="26" cy="26" r="7" fill="#ffb21a"/></svg>`
/** The first round is always this one, so the page can be painted before any script runs. */
export const FIRST = { round: 0, target: 4 }

export const stage = (html: string) => `<div class="stage">${html}</div>`
export const describing = (round: number, target: number, micOn: boolean) => `<h2>${t('Describe the glowing picture')}</h2>
  <div class="shown">${[0, 1, 2, 3, 4, 5].map(i => `<img src="/pictures/${round}-${i}.svg" width="300" height="300" alt="${i === target ? t('Picture {0}, the one to describe', i + 1) : t('Picture {0}', i + 1)}"${i === target ? ' class="glow"' : ''}>`).join('')}</div>
  <div class="keys">${SCREEN}
    <button type="button" class="key key-main rec touch-none select-none">${DOT}<span>${micOn ? t('Hold and speak') : t('Turn on the microphone')}</span></button>
    <button type="button" class="quiet aloud">${t('No microphone?')}</button></div>`
