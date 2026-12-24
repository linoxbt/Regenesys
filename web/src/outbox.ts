// A recording waits here from the moment it's made until the server has it, so a lost signal or a closed page loses nothing.
import { key } from './api'

const TABLE = 'recordings', WEEK_MS = 7 * 86_400_000
type Kept = { sound: ArrayBuffer; type: string; sent: boolean; at: number }     // `sent` means they pressed Send, so it can go by itself

/** Two people can share a phone, each with their own link. This keeps their recordings apart. It isn't a secret. */
const mine = (() => {
  let a = 0x811c9dc5, b = 0x9e3779b9
  for (const c of key) { a = Math.imul(a ^ c.charCodeAt(0), 0x01000193); b = Math.imul(b + c.charCodeAt(0), 0x85ebca6b) ^ (b >>> 13) }
  return (a >>> 0).toString(36) + (b >>> 0).toString(36) + ':'
})()

function open(): Promise<IDBDatabase> {
  return new Promise((done, fail) => {
    const r = indexedDB.open('outbox', 2)
    r.onupgradeneeded = () => {
      if (r.result.objectStoreNames.contains(TABLE)) r.result.deleteObjectStore(TABLE)
      r.result.createObjectStore(TABLE)
    }
    r.onsuccess = () => { r.result.onversionchange = () => r.result.close(); done(r.result) }
    r.onerror = () => fail(r.error)
    setTimeout(() => fail(new Error('Storage never answered')), 3000)      // some private windows do this
  })
}

async function run<T>(mode: IDBTransactionMode, ask: (s: IDBObjectStore) => IDBRequest<T>): Promise<T> {
  const db = await open()
  try {
    return await new Promise((done, fail) => {
      const t = db.transaction(TABLE, mode), r = ask(t.objectStore(TABLE))
      t.oncomplete = () => done(r.result)
      t.onerror = t.onabort = () => fail(t.error)
    })
  } finally { db.close() }
}

/** False if this browser won't store anything, as in some private windows. Sending still works then, with the page open. */
export async function keep(task: string, voice: Blob, sent: boolean): Promise<boolean> {
  const one: Kept = { sound: await voice.arrayBuffer(), type: voice.type, sent, at: Date.now() }      // Safari can't store a Blob in a private window
  return run('readwrite', s => s.put(one, mine + task)).then(() => true, () => false)
}
export const kept = (task: string) => run<Kept | undefined>('readonly', s => s.get(mine + task)).catch(() => undefined)
const remove = (k: string) => run('readwrite', s => s.delete(k)).catch(() => undefined)
export const drop = (task: string) => remove(mine + task)
/** Once a round is over, its recording has no reason to stay here. Someone else's stays for a week, then goes too. */
export async function keepOnly(task?: string) {
  try {
    for (const k of (await run('readonly', s => s.getAllKeys())).map(String)) {
      const over = k.startsWith(mine) ? k !== mine + task : ((await run<Kept | undefined>('readonly', s => s.get(k)))?.at ?? 0) < Date.now() - WEEK_MS
      if (over) await remove(k)
    }
  } catch { /* nothing is stored here */ }
}
export const dropAll = () => keepOnly()
