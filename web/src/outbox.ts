// A recording waits here until the server has it, so a dropped connection or a closed page loses nothing.
const TABLE = 'recordings'

function open(): Promise<IDBDatabase> {
  return new Promise((done, fail) => {
    const r = indexedDB.open('outbox', 1)
    r.onupgradeneeded = () => r.result.createObjectStore(TABLE)
    r.onsuccess = () => done(r.result)
    r.onerror = () => fail(r.error)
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

// Private windows can refuse storage. Sending still works then, it just won't survive closing the page.
export const keep = (task: string, sound: ArrayBuffer) => run('readwrite', s => s.put(sound, task)).catch(() => undefined)
export const kept = (task: string) => run<ArrayBuffer | undefined>('readonly', s => s.get(task)).catch(() => undefined)
export const drop = (task: string) => run('readwrite', s => s.delete(task)).catch(() => undefined)
export const dropAll = () => run('readwrite', s => s.clear()).catch(() => undefined)
/** Once a round is over, its recording has no reason to stay on the phone. */
export const keepOnly = (task?: string) => run('readonly', s => s.getAllKeys())
  .then(keys => Promise.all(keys.filter(k => k !== task).map(k => drop(String(k))))).catch(() => undefined)
