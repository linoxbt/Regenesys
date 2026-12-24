import { useEffect, useState, type ReactNode } from 'react'
import { type Doors, enter, getDoors, getMine, getSound, join, type Mine, post, Refused, type State } from './api'
import { CopyLink, SignIn } from './Account'
import LANGUAGES from './languages.json'
import { works } from './passkey'
import { Big, picture, Player, Problem, Quiet, Small, smoothly, Title } from './ui'
import { howPage, nameOf, t } from './words'

const own = (code: string, english: string) => LANGUAGES[code as keyof typeof LANGUAGES]?.own ?? english
const tagOf = (code: string) => LANGUAGES[code as keyof typeof LANGUAGES]?.tag

/** A tall key with its own drawing. */
const Choice = ({ look, title, about, disabled, onClick, children }: { look: 'main' | 'plain'; title: string; about: string; disabled?: boolean; onClick: () => void; children: ReactNode }) =>
  <Big look={look} disabled={disabled} onClick={onClick} className="h-44 items-end justify-between overflow-hidden p-5 text-left lg:h-[clamp(13rem,34vh,20rem)] lg:rounded-[1.75rem] lg:p-7">
    <span><span className="block text-[1.375rem] lg:text-[1.65rem]">{title}</span><span className="text-base font-medium">{about}</span></span>
    <svg viewBox="-28 -8 132 136" aria-hidden="true" className="h-28 shrink-0 self-center fill-current lg:h-3/5">{children}</svg>
  </Big>

export const SpeakOrListen = ({ go, disabled }: { go: (to: 'speak' | 'listen') => void; disabled?: boolean }) => <div className="flex flex-col gap-4 lg:grid lg:grid-cols-2 lg:gap-6">
  <Choice look="main" title={t('Speak')} about={t('Describe a picture')} disabled={disabled} onClick={() => go('speak')}>
    <circle cx="0" cy="60" r="26" /><g fill="none" stroke="currentColor" strokeWidth="13" strokeLinecap="round"><path d="M38 28A50 50 0 0 1 38 92M62 4A84 84 0 0 1 62 116" /></g></Choice>
  <Choice look="plain" title={t('Listen')} about={t('Find the picture')} disabled={disabled} onClick={() => go('listen')}>
    {[0, 1, 2, 3, 4, 5].map(i => <rect key={i} x={i % 2 * 48 + 8} y={(i >> 1) * 42 - 1} width="40" height="34" rx="8" className={i === 3 ? 'fill-voice' : 'fill-line'} />)}</Choice>
</div>

/** The front door. Anyone can pick a language and start. Consent comes next, before anything is recorded. */
export function Start() {
  const [doors, setDoors] = useState<Doors | null>(null), [shut, setShut] = useState(false), [problem, setProblem] = useState('')
  const [picked, setPicked] = useState(new URLSearchParams(location.search).get('speak') ?? ''), [again, setAgain] = useState(new URLSearchParams(location.search).has('signin')), [busy, setBusy] = useState(false)
  const look = () => { setProblem(''); getDoors().then(d => { setDoors(d); setShut(!d.open); document.title = d.name }, e => e instanceof Refused ? setShut(true) : setProblem(e.message)) }
  useEffect(look, [])
  async function go(to: 'speak' | 'listen') {
    setBusy(true); setProblem('')
    try { enter('/' + to, (await join([picked])).key) } catch (e) { setProblem((e as Error).message); setBusy(false) }
  }
  const back = works(doors?.passkeys)
  if (back && again) return <SignIn fresh={() => smoothly(() => setAgain(false))} />
  const been = back && <Small onClick={() => smoothly(() => setAgain(true))}>{t('I already have an account')}</Small>
  if (shut) return <><Title>{t('Open your own link')}</Title><p>{t('Ask the person who invited you.')}</p><p><a className="inline-flex min-h-[44px] items-center underline underline-offset-4" href={howPage()}>{t('How it works')}</a></p>{been}</>
  if (!doors) return problem ? <><Title>{t('We couldn\'t open this')}</Title><Problem>{problem}</Problem><Big onClick={look}>{t('Try again')}</Big></> : <Quiet><p>{t('Loading…')}</p></Quiet>
  if (!doors.language_names[picked]) return <>
    <Title>{t('Which language do you speak?')}</Title>
    <div className="enter grid grid-cols-2 gap-3 lg:grid-cols-4 lg:gap-5">{Object.entries(doors.language_names).map(([code, english]) =>
      <Big key={code} onClick={() => smoothly(() => setPicked(code))} className="min-h-24 flex-col items-start justify-center gap-0 px-4 text-left lg:min-h-[clamp(7rem,17vh,10rem)] lg:justify-end lg:rounded-[1.4rem] lg:p-5">
        <span lang={tagOf(code)} className="text-[1.125rem] lg:text-[1.35rem]">{own(code, english)}</span>{own(code, english) !== nameOf(code, english) && <span className="text-sm font-medium text-soft">{nameOf(code, english)}</span>}</Big>)}</div>
    {been}
  </>
  return <>
    <Title key="what">{t('What would you like to do?')}</Title>
    <p className="text-soft"><span lang={tagOf(picked)} className="font-medium text-ink">{own(picked, doors.language_names[picked])}</span>. {t('This is an early test, and there\'s no pay yet.')}</p>
    <SpeakOrListen go={go} disabled={busy} />
    <Problem>{problem}</Problem>
    <Small onClick={() => smoothly(() => { setPicked(''); setProblem('') })}>{t('Choose another language')}</Small>
  </>
}

/** Which languages they get work in. */
export function MyLanguages({ s, back }: { s: State; back: () => void }) {
  const [on, setOn] = useState(s.languages), [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function save() {
    setBusy(true)
    try { await post('languages', { languages: on }); back() } catch (e) { setProblem((e as Error).message); setBusy(false) }
  }
  return <>
    <Title>{t('Languages you speak')}</Title>
    <div className="flex flex-col gap-2 lg:grid lg:grid-cols-4 lg:gap-4">{Object.entries(s.language_names).map(([code, english]) =>
      <label key={code} className="flex min-h-14 items-center gap-3 rounded-2xl bg-panel px-4 font-medium ring-1 ring-line has-checked:ring-2 has-checked:ring-ink">
        <input type="checkbox" checked={on.includes(code)} onChange={e => setOn(e.target.checked ? [...on, code] : on.filter(x => x !== code))} />{nameOf(code, english)}</label>)}</div>
    <Problem>{problem}</Problem>
    <Big look="main" disabled={busy || !on.length} onClick={save}>{t('Save')}</Big>
  </>
}

/** Sends the front door to someone else, already set to a language. Never this person's own link. */
export function Invite({ language }: { language: string }) {
  const [said, setSaid] = useState('')
  const url = `${location.origin}/app?speak=${language}`
  const share = () => navigator.share ? navigator.share({ url }).catch(() => undefined)
    : navigator.clipboard ? navigator.clipboard.writeText(url).then(() => setSaid(t('Link copied')), () => setSaid(url)) : setSaid(url)
  return <><Big onClick={share}>{t('Invite someone to listen')}</Big>{said && <p role="status" className="break-all text-sm">{said}</p>}</>
}

function outcome(c: Mine): string {
  const heard = c.heard ? t('Heard by {0}. {1} found your picture.', c.heard, c.found) : ''
  if (c.status === 'waiting') return heard || t('Waiting for listeners')
  if (c.status === 'passed' || c.status === 'gold') return `${t('It counts.')} ${heard}`
  if (c.status === 'failed') return `${t('It didn\'t count this time.')} ${heard}`
  return c.status === 'duplicate' ? t('It sounds like a recording we already have.') : t('We couldn\'t use this one.')
}

export function MyRecordings({ s, speak }: { s: State; speak: () => void }) {
  const [clips, setClips] = useState<Mine[] | null>(null), [problem, setProblem] = useState('')
  const [open, setOpen] = useState(''), [sound, setSound] = useState<Blob | null>(null)
  const look = () => getMine().then(x => { setClips(x.clips); setProblem('') }, e => setProblem(e.message))
  useEffect(() => { look(); const n = setInterval(() => { if (!document.hidden) look() }, 15_000); return () => clearInterval(n) }, [])
  const hear = (id: string) => { setOpen(id); setSound(null); getSound('mine/' + id).then(setSound, e => { setProblem(e.message); setOpen('') }) }
  return <>
    <Title>{t('My recordings')}</Title>
    <Problem>{problem}</Problem>
    {!clips && !problem && <p>{t('Loading…')}</p>}
    {clips?.length === 0 && <><p>{t('Nothing here yet.')}</p><Big look="main" onClick={speak}>{t('Speak')}</Big></>}
    <ul className="flex flex-col gap-3 lg:grid lg:grid-cols-2 lg:items-start lg:gap-4 2xl:grid-cols-3">{clips?.map(c => <li key={c.clip} className="enter rounded-2xl bg-panel p-3 ring-1 ring-line">
      <div className="flex items-center gap-3"><img src={picture(c.picture)} alt="" className="size-20 shrink-0 rounded-xl" />
        <div className="min-w-0 grow"><p className="font-bold">{nameOf(c.language, s.language_names[c.language])}</p>{s.tells && <p className="text-sm">{outcome(c)}{c.taught && <> {t('AI is learning from this one.')}</>}</p>}</div>
        {open !== c.clip && <button type="button" onClick={() => hear(c.clip)} className="min-h-12 shrink-0 rounded-xl border-2 border-line px-3 text-sm font-medium active:bg-body">{t('Play')}</button>}</div>
      {open === c.clip && <div className="deck mt-3"><Player sound={sound} label={sound ? t('Play') : t('Loading…')} /></div>}
    </li>)}</ul>
    {!!clips?.length && <Invite language={clips[0].language} />}
    {!s.signed && <CopyLink />}
  </>
}
