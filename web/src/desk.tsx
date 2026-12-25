// What the owner's page and the AI teams' page share. Both are in English only, for people who work with us.
import { useEffect, useState, type FormEvent, type ReactNode } from 'react'
import { getSound, keepKey } from './api'
import LANGUAGES from './languages.json'
import { Big, Mark, Player, Problem, Title } from './ui'

export const Desk = ({ name, out, children }: { name: string; out?: () => void; children: ReactNode }) =>
  <div className="shell mx-auto flex min-h-dvh max-w-xl flex-col gap-4 px-4 pt-3 md:max-w-3xl lg:max-w-[134rem] lg:px-[clamp(1.15rem,4vw,5rem)] lg:pt-4">
    <header className="flex min-h-14 items-center gap-3">
      <a href="/" aria-label="Regenesys, home" className="flex min-h-[44px] items-center gap-2.5 font-dial text-base tracking-[-.045em]"><Mark className="h-8" />Regenesys</a>
      <span className="border-l-2 border-line pl-3 font-medium text-soft">{name}</span>
      {out && <button type="button" onClick={out} className="ml-auto min-h-[44px] px-2 font-medium underline underline-offset-4">Sign out</button>}
    </header>
    <main className="flex flex-col gap-6 pb-10 lg:gap-9">{children}</main>
  </div>

/** Asks again now and then, and keeps what went wrong. `turn` it to look at once. */
export function useAsk<T>(ask: () => Promise<T>, every = 30_000) {
  const [got, setGot] = useState<T | null>(null), [problem, setProblem] = useState(''), [n, setN] = useState(0)
  useEffect(() => {
    let on = true
    const look = () => ask().then(x => { if (on) { setGot(x); setProblem('') } }, e => { if (on) setProblem((e as Error).message) })
    look()
    const clock = setInterval(() => { if (!document.hidden) look() }, every)
    return () => { on = false; clearInterval(clock) }
  }, [n])
  return { got, problem, turn: () => setN(x => x + 1) }
}

/** One press at a time, and what went wrong with it. */
export function useDo() {
  const [busy, setBusy] = useState(false), [problem, setProblem] = useState('')
  const run = async (what: () => Promise<unknown>) => { setBusy(true); setProblem(''); try { await what(); setBusy(false); return true } catch (e) { setProblem((e as Error).message); setBusy(false); return false } }
  return { busy, problem, run }
}

/** Something that can't be undone asks once more, in the same place. */
export function Twice({ first, then, disabled, onClick }: { first: string; then: string; disabled?: boolean; onClick: () => void }) {
  const [sure, setSure] = useState(false)
  useEffect(() => { if (!sure) return; const n = setTimeout(() => setSure(false), 6000); return () => clearTimeout(n) }, [sure])
  return <Big look={sure ? 'danger' : 'plain'} disabled={disabled} className="small" onClick={() => { if (sure) onClick(); setSure(!sure) }}>{sure ? then : first}</Big>
}

export const Section = ({ title, note, children }: { title: string; note?: ReactNode; children: ReactNode }) =>
  <section className="flex flex-col gap-4"><div className="flex flex-col gap-1"><h2 className="text-[1.25rem] font-bold tracking-tight">{title}</h2>{note && <p className="max-w-[44rem] text-soft">{note}</p>}</div>{children}</section>
export const Panel = ({ children, className = '' }: { children: ReactNode; className?: string }) => <div className={`on-panel flex min-w-0 flex-col gap-3 rounded-2xl bg-panel p-4 ring-1 ring-line ${className}`}>{children}</div>
export const GRID = 'grid gap-4 md:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4'

/** Languages to tick. */
export const Pick = ({ names, on, set }: { names: Record<string, string>; on: string[]; set: (x: string[]) => void }) =>
  <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 lg:grid-cols-4">{Object.entries(names).map(([code, name]) =>
    <label key={code} className="flex min-h-12 items-center gap-3 rounded-xl bg-panel px-3 font-medium ring-1 ring-line has-checked:ring-2 has-checked:ring-ink">
      <input type="checkbox" checked={on.includes(code)} onChange={e => set(e.target.checked ? [...on, code] : on.filter(x => x !== code))} />{name}</label>)}</div>
export const NAMES: Record<string, string> = { ego: 'Eggon', ...Object.fromEntries(Object.entries(LANGUAGES).map(([k, v]) => [k, v.english])) }

export function Copy({ text, children }: { text: string; children: string }) {
  const [said, setSaid] = useState('')
  const copy = () => navigator.clipboard ? navigator.clipboard.writeText(text).then(() => setSaid('Copied'), () => setSaid(text)) : setSaid(text)
  return <><Big className="small" onClick={copy}>{children}</Big><p role="status" className="text-sm break-all text-soft">{said}</p></>
}

/** A recording that's fetched when somebody asks to hear it. */
export function Hear({ path }: { path: string }) {
  const [open, setOpen] = useState(false), [sound, setSound] = useState<Blob | null>(null), [problem, setProblem] = useState('')
  const get = () => { setOpen(true); setProblem(''); getSound(path).then(setSound, e => { setProblem((e as Error).message); setOpen(false) }) }
  return <><Problem>{problem}</Problem>{open ? <div className="flex flex-col gap-3"><Player sound={sound} label={sound ? 'Play' : 'Loading…'} /></div> : <Big className="small" onClick={get}>Hear it</Big>}</>
}

/** Where a key is typed. It's kept in this browser and sent only in a header, so it never shows in an address. */
export function Enter({ label, problem, children }: { label: string; problem?: string; children?: ReactNode }) {
  const [typed, setTyped] = useState('')
  const go = (e: FormEvent) => { e.preventDefault(); if (typed.trim()) { keepKey(typed.trim()); location.reload() } }
  return <form onSubmit={go} className="flex max-w-[32rem] flex-col gap-4">
    <label className="flex flex-col gap-2 font-medium">{label}<input type="password" className="field" value={typed} onChange={e => setTyped(e.target.value)} autoComplete="current-password" /></label>
    <Problem>{problem}</Problem>
    <button type="submit" className="key key-main" disabled={!typed.trim()}>Open</button>
    {children}
  </form>
}
export { Title }
