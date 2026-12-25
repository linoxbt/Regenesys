import { useEffect, useRef, useState } from 'react'
import type { State } from './api'
import type { Place } from './App'
import { Mark } from './ui'
import { howPage, t } from './words'

const LINES = 'before:absolute before:inset-x-0 before:h-[3px] before:rounded-full before:bg-current before:transition-transform after:absolute after:inset-x-0 after:h-[3px] after:rounded-full after:bg-current after:transition-transform'
const BUTTON = 'grid size-12 shrink-0 place-items-center rounded-2xl bg-panel ring-1 ring-line active:bg-line'
const ROW = 'flex min-h-14 w-full items-center border-t border-line text-left text-[1.125rem] font-bold tracking-tight aria-[current]:after:ml-auto aria-[current]:after:size-3.5 aria-[current]:after:rounded-full aria-[current]:after:bg-voice aria-[current]:after:ring-2 aria-[current]:after:ring-voice-edge'

/** Every page of the app in one place. The two public pages open beside the app, so a recording is never lost. */
export function Menu({ name, at, go, s }: { name: string; at: Place; go: (to: Place) => void; s: State | null }) {
  const [open, setOpen] = useState(false), box = useRef<HTMLDialogElement>(null)
  useEffect(() => {
    const d = box.current
    if (!d || d.open) return
    if ('showModal' in d) d.showModal(); else (d as HTMLElement).setAttribute('open', '')      // Safari before 15.4
  }, [open])
  const close = () => { box.current?.close?.(); setOpen(false) }
  const speaks = !!s?.roles.includes('speak'), has = s ?? undefined
  const all: [boolean, Place, string][] = [[true, '', t('Start page')], [s?.roles.length === 2, 'speak', t('Speak')], [s?.roles.length === 2, 'listen', t('Listen')],
    [speaks && has?.tells !== undefined, 'mine', t('My recordings')], [has?.wallet !== undefined, 'pay', t('My pay')], [!!s?.joined, 'languages', t('Languages you speak')], [speaks && !!has?.choices, 'choices', t('My choices')], [!!has?.passkeys, 'account', has?.signed ? t('Sign out') : t('Keep your account')]]
  return <>
    <button type="button" aria-label={t('Open the menu')} aria-haspopup="dialog" aria-expanded={open} className={BUTTON} onClick={() => setOpen(true)}>
      <span className={`relative h-[17px] w-6 ${LINES} before:top-0 after:bottom-0`}><span className="absolute inset-x-0 top-[7px] h-[3px] rounded-full bg-current" /></span></button>
    {open && <dialog ref={box} aria-label={name} onClose={close} onClick={e => { if (e.target === box.current) close() }}
      className="side m-0 ml-auto h-dvh max-h-none w-[min(24rem,100vw)] max-w-none flex-col overflow-y-auto bg-body px-4 pb-6 pt-3 text-ink open:flex">
      <div className="mb-4 flex items-center justify-between">
        <span className="flex items-center gap-2.5 font-dial text-base tracking-[-.045em]"><Mark className="h-8" />{name}</span>
        <button type="button" aria-label={t('Close the menu')} className={BUTTON} onClick={close}><span className={`relative h-[3px] w-6 ${LINES} before:rotate-45 after:-rotate-45`} /></button>
      </div>
      <nav>
        {s && all.filter(([on]) => on).map(([, to, label]) => <button key={to} type="button" className={ROW} aria-current={at === to ? 'page' : undefined} onClick={() => { close(); go(to) }}>{label}</button>)}
        {[[howPage(), t('How it works')], ['/privacy', t('Privacy')]].map(([to, label]) => <a key={to} className={ROW} href={to} target="_blank" rel="noopener">{label}</a>)}
        {s && <button type="button" className={ROW + ' text-stop'} aria-current={at === 'delete' ? 'page' : undefined} onClick={() => { close(); go('delete') }}>{t('Delete everything I gave')}</button>}
      </nav>
    </dialog>}
  </>
}
