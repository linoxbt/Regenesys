import { m, type Screen } from './words'

// The link key sits after the # in the address, so it never reaches a server log.
export const key = location.hash.slice(1)

export type Task = { task_id: string; language: string; pictures: string[] }
export type SpeakTask = Task & { target: number; min_s: number; max_s: number }
export type Work<T> = { done: number; task: T | null }
export type State = {
  step: 'consent' | 'work' | 'left'
  name: string
  roles: ('speak' | 'listen')[]
  languages: string[]
  language_names: Record<string, string>
  pay_note: string
  on_subnet?: boolean             // these two are missing while the server is a version behind the site
  earned?: number | null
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
  constructor() { super(m('No connection. Check your data, then try again.')) }
}

async function once(path: string, init: RequestInit): Promise<Response> {
  let r: Response
  try {
    r = await fetch('/api/' + path, { ...init, headers: { ...init.headers, Authorization: `Bearer ${key}` } })
  } catch { throw new Offline() }
  if (r.status >= 500) throw new Offline()
  if (!r.ok) {
    const body = await r.json().catch(() => ({}))
    throw new Refused(typeof body.detail === 'string' ? body.detail : m('Something went wrong. Please try again.'), !!body.record_again)
  }
  return r
}

export const pause = (ms: number) => new Promise(r => setTimeout(r, ms))

async function call(path: string, init: RequestInit = {}, tries = 4): Promise<Response> {
  for (let i = 1; ; i++) {
    try { return await once(path, init) }
    catch (e) {
      if (!(e instanceof Offline) || i >= tries) throw e
      await pause(700 * 2 ** i)
    }
  }
}

export const getState = async (): Promise<State> => (await call('state')).json()
export const post = (path: string, body: object = {}) =>
  call(path, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body) })
export const sendClip = (task: string, sound: ArrayBuffer) =>
  call('clip/' + task, { method: 'POST', headers: { 'Content-Type': 'application/octet-stream' }, body: sound }, 1)
export const getSound = async (path: string) => (await call(path)).blob()
