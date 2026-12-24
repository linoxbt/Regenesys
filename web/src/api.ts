import { m, type Screen } from './words'

// The link key sits after the # in the address, so it never reaches a server log.
export const key = location.hash.slice(1)

export type Task = { task_id: string; language: string; pictures: string[] }
export type SpeakTask = Task & { target: number; min_s: number; max_s: number }
export type Work<T> = { done: number; task: T | null }
export type Choices = { public_demo: boolean; research: boolean }
export type State = {
  step: 'consent' | 'work' | 'left'
  name: string
  roles: ('speak' | 'listen')[]
  languages: string[]
  language_names: Record<string, string>
  pay_note: string
  // These four are missing while the server is a version behind the site
  on_subnet?: boolean
  earned?: number | null
  choices?: Choices
  mark?: string
  spoken: string[]
  screens: Screen[]
  draft_screens: Screen[]
  speak?: Work<SpeakTask>
  listen?: Work<Task>
}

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
type Done = { ok: true; counted?: boolean }

/** `seen` is the mark on the last state we got. Null means nothing has changed, so the pictures aren't sent again. */
export const getState = async (seen = ''): Promise<State | null> => {
  const s = await call('state' + (seen && '?seen=' + seen), {}, SOON_MS, json)
  return s.same ? null : s
}
export const post = (path: string, body: object = {}): Promise<Done> =>
  call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) }, SOON_MS, json)
export const sendClip = (task: string, sound: Blob): Promise<Done> =>
  call('clip/' + task, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: sound }, CLIP_MS, json, 1)
export const getSound = (path: string) => call(path, {}, SOUND_MS, r => r.blob())
