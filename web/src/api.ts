import { m, type Screen } from './words'

// The link key sits after the # in the address, so it never reaches a server log.
// Someone who started by themselves has theirs kept on this phone too, so they can come back without it.
// The owner's page and the AI teams' page have keys of their own, typed in and never taken from an address. The owner's goes when the tab does.
const at = location.pathname.split('/')[1], NAME = at === 'owner' || at === 'team' ? at : 'me'
const shelf = () => NAME === 'owner' ? sessionStorage : localStorage
const saved = () => { try { return shelf().getItem(NAME) ?? '' } catch { return '' } }
const inLink = NAME === 'me' ? location.hash.slice(1) : ''
export const key = inLink || saved()
export const cameBack = !inLink && !!key
/** False for someone whose key is only in their link. They'd lose their place if this tab went somewhere else. */
export const remembered = () => !key || saved() === key
export function keepKey(k: string) { try { shelf().setItem(NAME, k) } catch { /* private window: it has to be typed again */ } }
/** Only if it's this person's. Somebody else on the same phone may have theirs here, and it's their only way back. */
export function forget() { try { if (saved() === key) { shelf().removeItem(NAME); if (NAME === 'me') localStorage.removeItem('kept') } } catch { /* nothing was kept */ } }
/** Opens the app again from the top, as this person, or as nobody yet. */
export function enter(place: string, who = '') {
  try { if (who) localStorage.setItem('me', who) } catch { /* private window: the address still holds the key */ }
  history.replaceState(null, '', '/app' + place + (who && '#' + who)); location.reload()
}

export type Task = { task_id: string; language: string; pictures: string[] }
export type SpeakTask = Task & { target: number; min_s: number; max_s: number }
export type Work<T> = { done: number; task: T | null }
/** One on someone's list. The language and the length are all anyone sees before they pick it. */
export type Waiting = { task_id: string; language: string; seconds: number | null }
export type Choices = { public_demo: boolean; research: boolean; learn?: boolean }
export type State = {
  step: 'consent' | 'work' | 'left'
  name: string
  roles: ('speak' | 'listen')[]
  languages: string[]
  language_names: Record<string, string>
  pay_note: string
  // The rest of these are missing while the server is a version behind the site
  joined?: boolean
  tells?: boolean
  version?: string
  on_subnet?: boolean
  earned?: number | null
  passkeys?: string | null      // the address passkeys belong to
  signed?: boolean              // they have one
  teaches?: boolean             // AI can learn here, so speakers are asked
  choices?: Choices
  wallet?: string | null        // the public address they saved
  mark?: string
  spoken: string[]
  screens: Screen[]
  draft_screens: Screen[]
  speak?: Work<SpeakTask>
  listen?: Work<Task> & { list?: Waiting[]; chosen?: boolean; waiting?: number }     // no list: a server from before there was one
}

export type Doors = { open: boolean; name: string; language_names: Record<string, string>; passkeys?: string | null }
export type Mine = { clip: string; language: string; at: number | null; picture: string; status: string; heard: number; found: number; taught?: boolean }

/** The server understood us and said no. Its message is safe to show. */
export class Refused extends Error {
  constructor(message: string, readonly recordAgain = false) { super(message) }
}
/** Nothing got through. Trying again is safe, because the server treats a repeat as one. */
export class Offline extends Error {
  constructor(message = m('No connection. Check your data, then try again.')) { super(message) }
}

const SOON_MS = 20_000, CLIP_MS = 120_000, SOUND_MS = 60_000      // a clip is up to 120 KB, and some signals carry 2 KB a second

/** The whole answer, or an error. A connection that goes quiet counts as none. */
async function once<T>(path: string, init: RequestInit, ms: number, read: (r: Response) => Promise<T>): Promise<T> {
  const stop = new AbortController(), clock = setTimeout(() => stop.abort(), ms)
  try {
    const r = await fetch('/api/' + path, { ...init, signal: stop.signal, headers: { ...init.headers, Authorization: `Bearer ${key}` } })
    if (r.status >= 500) throw new Offline(m('Our server has a problem. Try again in a few minutes.'))
    // A page where data should be comes from something in between, such as a Wi-Fi sign-in. Our server never sends one.
    if ((r.headers.get('Content-Type') ?? '').includes('html')) throw new Offline()
    if (!r.ok) {
      const body = await r.json().catch(() => ({}))
      const said = typeof body.detail === 'string' ? body.detail : m('Something went wrong. Please try again.')
      throw r.status === 429 ? new Offline(said) : new Refused(said, !!body.record_again)
    }
    return await read(r)
  } catch (e) {
    throw e instanceof Refused || e instanceof Offline ? e : new Offline()
  } finally { clearTimeout(clock) }
}

export const pause = (ms: number) => new Promise(r => setTimeout(r, ms))

async function call<T>(path: string, init: RequestInit, ms: number, read: (r: Response) => Promise<T>, tries = 3): Promise<T> {
  for (let i = 1; ; i++) {
    try { return await once(path, init, ms, read) }
    catch (e) {
      if (!(e instanceof Offline) || i >= tries) throw e
      await pause(700 * 2 ** i)
    }
  }
}

const json = (r: Response) => r.json()
type Done = { ok: true; counted?: boolean; hidden?: boolean }

/** `seen` is the mark on the last state we got. Null means nothing has changed, so the pictures aren't sent again. */
export const getState = async (seen = ''): Promise<State | null> => {
  const s = await call('state' + (seen && '?seen=' + seen), {}, SOON_MS, json)
  return s.same ? null : s
}
export const getDoors = (): Promise<Doors> => call('open', {}, SOON_MS, json)
export const getMine = (): Promise<{ clips: Mine[] }> => call('mine', {}, SOON_MS, json)
export const join = (languages: string[]): Promise<{ key: string }> =>
  call('join', { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ languages }) }, SOON_MS, json, 1)
export const post = (path: string, body: object = {}): Promise<Done> =>
  call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, SOON_MS, json)
export const sendClip = (task: string, sound: Blob): Promise<Done> =>
  call('clip/' + task, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: sound }, CLIP_MS, json, 1)
/** For the two pages in English, whose replies have shapes of their own. */
export const ask = (path: string) => call(path, {}, SOON_MS, json)
/** For passkeys, whose questions and answers have a shape of their own. Tried once, because each question can be answered once. */
export const api = (path: string, body: object = {}) =>
  call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, SOON_MS, json, 1)
export const getSound = (path: string) => call(path, {}, SOUND_MS, r => r.blob())
