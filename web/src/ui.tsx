import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { flushSync } from 'react-dom'
import { getSound, remembered } from './api'
import { usePlayer, Wave } from './wave'
import { homePage, nameOf, t } from './words'

type ButtonProps = ButtonHTMLAttributes<HTMLButtonElement>
const LOOK = { main: 'key-main', plain: 'key-plain', danger: 'key-danger' }

export const Big = ({ look = 'plain', className = '', ...rest }: ButtonProps & { look?: keyof typeof LOOK }) =>
  <button type="button" {...rest} className={`key ${LOOK[look]} ${className}`} />

export const Small = ({ className = '', ...rest }: ButtonProps) =>
  <button type="button" {...rest} className={`min-h-[max(3rem,44px)] py-2 text-left text-sm text-soft underline decoration-line decoration-2 underline-offset-4 ${className}`} />

/** Slides from one screen to the next where the browser can, and just changes where it can't. */
export function smoothly(change: () => void) {
  const doc = document as Document & { startViewTransition?: (f: () => void) => { ready: Promise<void> } }
  if (!doc.startViewTransition || matchMedia('(prefers-reduced-motion: reduce)').matches) return change()
  doc.startViewTransition(() => flushSync(change)).ready.catch(() => undefined)
}

/** The logo. The dot is the voice, and the loop around it is the person listening. */
export const Mark = ({ className = '', waiting = false }: { className?: string; waiting?: boolean }) =>
  <svg viewBox="0 0 52 57" aria-hidden="true" className={className}>
    <path d="M5 52V26A21 21 0 1 1 30.01 46.61M34.82 37.5L46 52" fill="none" stroke="currentColor" strokeWidth="10" strokeLinecap="round" />
    <circle cx="26" cy="26" r="7" className={`fill-voice ${waiting ? 'wait' : ''}`} />
  </svg>

/** The logo and the name, which lead to the website's front page. An unsent recording stays on the phone meanwhile. */
export const Home = ({ name, className = '' }: { name: string; className?: string }) =>
  <a href={homePage()} target={remembered() ? undefined : '_blank'} className="mr-auto flex min-h-[44px] items-center gap-2.5 font-dial text-base tracking-[-.045em]"><Mark className="h-8" /><span className={className}>{name}</span></a>

const ICONS = {
  play: <path d="M7 4.5v15a1 1 0 0 0 1.5.9l12-7.5a1 1 0 0 0 0-1.8l-12-7.5A1 1 0 0 0 7 4.5z" />,
  stop: <rect x="5" y="5" width="14" height="14" rx="2.5" />,
  record: <circle cx="12" cy="12" r="8" />,
}
export const Icon = ({ is }: { is: keyof typeof ICONS }) =>
  <svg viewBox="0 0 24 24" aria-hidden="true" className="size-6 shrink-0 fill-current">{ICONS[is]}</svg>

/** Each screen's heading takes focus, so a screen reader says where you are. */
export function Title({ children }: { children: ReactNode }) {
  const h = useRef<HTMLHeadingElement>(null)
  useEffect(() => { h.current?.focus({ preventScroll: true }); scrollTo(0, 0) }, [])
  return <h1 ref={h} tabIndex={-1}>{children}</h1>
}

export const Problem = ({ children }: { children: ReactNode }) =>
  children ? <p role="alert" className="enter rounded-xl border-2 border-stop bg-panel p-3 font-medium text-stop-edge">{typeof children === 'string' ? t(children) : children}</p> : null

/** The recorder's dark display. A problem shows here, so the keys below never move from under a finger. */
export const Display = ({ problem, children }: { problem?: string; children: ReactNode }) =>
  <div className="display grid items-center">
    {problem && <p role="alert" className="enter z-1 col-start-1 row-start-1 font-medium">{t(problem)}</p>}
    <div className={`col-start-1 row-start-1 ${problem ? 'invisible' : ''}`}>{children}</div>
  </div>

/** Nothing to press: loading, waiting, sending. */
export const Quiet = ({ still, children }: { still?: boolean; children: ReactNode }) =>
  <div className="enter flex flex-col gap-4 pt-10"><Mark waiting={!still} className="mb-2 h-20 self-start" />{children}</div>

export const picture = (svg: string) => 'data:image/svg+xml,' + encodeURIComponent(svg)

/** Six pictures. For a speaker the one to describe is big and first, so where it sits says nothing. For a listener all six are equal. */
export function Pictures({ svgs, target, onPick }: { svgs: string[]; target?: number; onPick?: (i: number) => void }) {
  const [tapped, setTapped] = useState<number | null>(null)
  const image = (i: number) => <img src={picture(svgs[i])} className="block size-full" draggable={false}
    alt={i === target ? t('Picture {0}, the one to describe', i + 1) : t('Picture {0}', i + 1)} />
  if (!onPick) return <div className="enter fit-speak grid grid-cols-3 gap-3 lg:gap-4">
    {svgs.map((_, i) => <div key={i} className={i === target
      ? 'glow col-span-2 col-start-1 row-span-2 row-start-1 overflow-hidden rounded-2xl' : 'overflow-hidden rounded-xl'}
      style={{ viewTransitionName: i === target ? 'chosen' : 'none' }}>{image(i)}</div>)}
  </div>
  return <div className="enter fit-listen grid grid-cols-2 gap-3 lg:grid-cols-3 lg:gap-4">
    {svgs.map((_, i) => <button key={i} type="button" onClick={() => { flushSync(() => setTapped(i)); onPick(i) }}
      style={{ viewTransitionName: i === tapped ? 'chosen' : 'none' }}
      className="aspect-square overflow-hidden rounded-2xl ring-1 ring-line transition-transform duration-150 active:scale-95">{image(i)}</button>)}
  </div>
}

/** The recorder's display with the voice on it, and the key that plays it. `beside` is a second key next to it. */
export function Player({ sound, label, problem, onPlayed, beside }: { sound: Blob | null; label: string; problem?: string; onPlayed?: () => void; beside?: ReactNode }) {
  const p = usePlayer(sound, onPlayed)
  return <>
    <Display problem={p.broken ? t('This phone couldn\'t play the sound. Please try Chrome or Safari.') : problem}><Wave levels={p.levels} at={p.at} moving={p.on} className="h-12 lg:h-[clamp(4rem,14vh,8rem)]" /></Display>
    <div className="grid auto-cols-fr grid-flow-col gap-3">
      <Big look={p.played ? 'plain' : 'main'} disabled={!sound} onClick={p.toggle}>
        <Icon is={p.on ? 'stop' : 'play'} />{p.on ? t('Stop') : p.played ? t('Play again') : label}</Big>
      {beside}
    </div>
  </>
}

/** Instructions read aloud by a real speaker. Shows nothing until someone has recorded them. */
export function Spoken({ name, languages, names, have }:
  { name: string; languages: string[]; names: Record<string, string>; have: string[] }) {
  return <>{languages.filter(l => have.includes(`${name}_${l}`)).map(l => <SpokenOne key={l} path={`spoken/${name}/${l}`} label={t('Hear this in {0}', nameOf(l, names[l]))} />)}</>
}
function SpokenOne({ path, label }: { path: string; label: string }) {
  const [sound, setSound] = useState<Blob | null>(null)
  useEffect(() => { getSound(path).then(setSound).catch(() => undefined) }, [path])
  return sound ? <Player sound={sound} label={label} /> : null
}
