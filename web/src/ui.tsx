import { useEffect, useRef, useState, type ButtonHTMLAttributes, type ReactNode } from 'react'
import { getSound } from './api'
import { t } from './words'

const LOOK = {
  main: 'border-black bg-black text-white',
  plain: 'border-black bg-white text-black',
  record: 'border-red-700 bg-red-700 text-white',
}

export function Big({ look = 'plain', className = '', ...rest }: ButtonHTMLAttributes<HTMLButtonElement> & { look?: keyof typeof LOOK }) {
  return <button type="button" {...rest}
    className={`min-h-17 w-full rounded-2xl border-3 px-3 py-3 text-xl font-bold disabled:opacity-40 ${LOOK[look]} ${className}`} />
}

export const Small = (p: ButtonHTMLAttributes<HTMLButtonElement>) =>
  <button type="button" {...p} className="min-h-12 py-2 text-base text-neutral-700 underline" />

/** Each screen's heading takes focus, so a screen reader says where you are. */
export function Title({ children }: { children: ReactNode }) {
  const h = useRef<HTMLHeadingElement>(null)
  useEffect(() => { h.current?.focus({ preventScroll: true }); scrollTo(0, 0) }, [])
  return <h1 ref={h} tabIndex={-1}>{children}</h1>
}

export const Problem = ({ children }: { children: ReactNode }) =>
  children ? <p role="alert" className="border-l-6 border-red-700 bg-red-50 p-3">{typeof children === 'string' ? t(children) : children}</p> : null

export function Pictures({ svgs, target, chosen, onPick }:
  { svgs: string[]; target?: number; chosen?: number | null; onPick?: (i: number) => void }) {
  return <div className="grid grid-cols-2 gap-3">
    {svgs.map((svg, i) => {
      const on = i === target || i === chosen
      const image = <img src={'data:image/svg+xml,' + encodeURIComponent(svg)} className="block w-full"
        alt={i === target ? t('Picture {0}, the one to describe', i + 1) : t('Picture {0}', i + 1)} draggable={false} />
      const frame = `block overflow-hidden rounded-xl border-5 ${on ? 'border-amber-600 ring-6 ring-amber-300' : 'border-neutral-300'}`
      return onPick
        ? <button key={i} type="button" className={frame} aria-pressed={i === chosen} onClick={() => onPick(i)}>{image}</button>
        : <div key={i} className={`${frame} ${target !== undefined && !on ? 'opacity-50' : ''}`}>{image}</div>
    })}
  </div>
}

/** One big play button. */
export function Play({ src, label, onPlayed }: { src: string; label: string; onPlayed?: () => void }) {
  const sound = useRef<HTMLAudioElement>(null)
  const [on, setOn] = useState(false), [played, setPlayed] = useState(false), [broken, setBroken] = useState(false)
  return <>
    <audio ref={sound} src={src} preload="auto" onPlay={() => { setOn(true); setPlayed(true); onPlayed?.() }}
      onPause={() => setOn(false)} onEnded={() => setOn(false)} />
    <Big look={played ? 'plain' : 'main'} onClick={() => {
      const a = sound.current!
      if (on) { a.pause(); a.currentTime = 0 } else a.play().catch(() => setBroken(true))
    }}>{on ? '■ ' + t('Stop') : '▶ ' + (played ? t('Play again') : label)}</Big>
    <Problem>{broken && t('This phone couldn\'t play the sound. Please try Chrome or Safari.')}</Problem>
  </>
}

/** Instructions read aloud by a real speaker. Shows nothing until someone has recorded them. */
export function Spoken({ name, languages, names, have }:
  { name: string; languages: string[]; names: Record<string, string>; have: string[] }) {
  return <>{languages.filter(l => have.includes(`${name}_${l}`)).map(l => <SpokenOne key={l} path={`spoken/${name}/${l}`} label={t('Hear this in {0}', names[l])} />)}</>
}
function SpokenOne({ path, label }: { path: string; label: string }) {
  const [src, setSrc] = useState('')
  useEffect(() => {
    let url = ''
    getSound(path).then(u => setSrc(url = u)).catch(() => undefined)
    return () => URL.revokeObjectURL(url)
  }, [path])
  return src ? <Play src={src} label={label} /> : null
}
