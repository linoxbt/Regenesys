import { useEffect, useState, type ReactNode } from 'react'
import { type Doors, enter, getDoors, join, Refused, type State } from './api'
import { SignIn } from './Account'
import LANGUAGES from './languages.json'
import { works } from './passkey'
import { Big, Problem, Quiet, Small, smoothly, Title } from './ui'
import { howPage, nameOf, t } from './words'

const own = (code: string, english: string) => LANGUAGES[code as keyof typeof LANGUAGES]?.own ?? english
const tagOf = (code: string) => LANGUAGES[code as keyof typeof LANGUAGES]?.tag

/** A tall key with its own drawing. */
const Choice = ({ look, low, title, about, disabled, onClick, children }: { look: 'main' | 'plain'; low?: boolean; title: string; about: string; disabled?: boolean; onClick: () => void; children: ReactNode }) =>
  <Big look={look} disabled={disabled} onClick={onClick} className={`items-end justify-between overflow-hidden p-5 text-left lg:rounded-[1.75rem] ${low ? 'h-32 lg:h-48 lg:p-6' : 'h-44 lg:h-[clamp(13rem,34vh,20rem)] lg:p-7'}`}>
    <span><span className="block text-[1.375rem] lg:text-[1.65rem]">{title}</span><span className="text-base font-medium">{about}</span></span>
    <svg viewBox="-28 -8 132 136" aria-hidden="true" className={`${low ? 'h-20 lg:h-28' : 'h-28 lg:h-3/5'} shrink-0 self-center fill-current`}>{children}</svg>
  </Big>

/** `low` is for the dashboard, where other things need room. `only` leaves out what someone wasn't invited to do. */
export const SpeakOrListen = ({ go, disabled, low, only, waiting }: { waiting?: number; go: (to: 'speak' | 'listen') => void; disabled?: boolean; low?: boolean; only?: State['roles'] }) => <div className={`flex flex-col gap-4 lg:grid lg:auto-cols-fr lg:grid-flow-col ${low ? 'lg:gap-5' : 'lg:gap-6'}`}>
  {only?.includes('speak') !== false && <Choice look="main" low={low} title={t('Speak')} about={t('Describe a picture')} disabled={disabled} onClick={() => go('speak')}>
    <circle cx="0" cy="60" r="26" /><g fill="none" stroke="currentColor" strokeWidth="13" strokeLinecap="round"><path d="M38 28A50 50 0 0 1 38 92M62 4A84 84 0 0 1 62 116" /></g></Choice>}
  {only?.includes('listen') !== false && <Choice look="plain" low={low} title={t('Listen')} about={waiting ? t('{0} waiting', waiting) : t('Find the picture')} disabled={disabled} onClick={() => go('listen')}>
    {[0, 1, 2, 3, 4, 5].map(i => <rect key={i} x={i % 2 * 48 + 8} y={(i >> 1) * 42 - 1} width="40" height="34" rx="8" className={i === 3 ? 'fill-voice' : 'fill-line'} />)}</Choice>}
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

/** Sends the front door to someone else, already set to a language. Never this person's own link. */
export function Invite({ language }: { language: string }) {
  const [said, setSaid] = useState('')
  const url = `${location.origin}/app?speak=${language}`
  const share = () => navigator.share ? navigator.share({ url }).catch(() => undefined)
    : navigator.clipboard ? navigator.clipboard.writeText(url).then(() => setSaid(t('Link copied')), () => setSaid(url)) : setSaid(url)
  return <><Big onClick={share}>{t('Invite someone to listen')}</Big>{said && <p role="status" className="break-all text-sm">{said}</p>}</>
}
