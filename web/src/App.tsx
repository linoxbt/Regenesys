import { useEffect, useRef, useState, type ReactNode } from 'react'
import { getState, key, post, type Choices, type State } from './api'
import { Listen } from './Listen'
import { Menu } from './Menu'
import { dropAll, keepOnly } from './outbox'
import { micOff, Speak } from './Speak'
import { Big, Mark, Problem, Quiet, smoothly, Spoken, Title } from './ui'
import { englishName, howPage, load, m, nameOf, ownName, preferred, ready, remember, show, t, tag, type Screen } from './words'

const CHECK_MS = 3000, SLOWEST_MS = 15_000        // the server counts someone as gone after two minutes

// Each screen has its own address, so Back works and a page can be reopened. The link key stays after the #.
type Place = '' | 'speak' | 'listen' | 'choices' | 'delete'
const place = (): Place => { const p = location.pathname.replace(/^\/app\/?/, ''); return p === 'speak' || p === 'listen' || p === 'choices' || p === 'delete' ? p : '' }

export function App() {
  const [s, setS] = useState<State | null>(null), [problem, setProblem] = useState('')
  const [at, setAt] = useState(place)
  const go = (to: Place) => { if (to !== place()) smoothly(() => { history.pushState(null, '', '/app' + (to && '/' + to) + location.hash); setAt(to) }) }
  useEffect(() => {
    const moved = () => setAt(place())
    addEventListener('popstate', moved)
    return () => removeEventListener('popstate', moved)
  }, [])

  const [notice, setNotice] = useState(''), quiet = useRef(0)       // checks in a row with nothing new
  const [moving, setMoving] = useState(false), [turn, setTurn] = useState(0)

  const [screen, setScreen] = useState<Screen>(preferred)
  const shown: Screen = s?.screens.includes(screen) && ready(screen) ? screen : 'en'
  show(shown)

  /** Asks the server where we are. Gives back what went wrong, if anything did. */
  const refresh = (): Promise<string> => getState(s?.mark).then(async x => {
    setProblem(''); setMoving(false)
    if (!x) { quiet.current++; return '' }
    quiet.current = 0
    if (x.screens.includes(screen)) await load(screen)
    setS(x); document.title = x.name
    await keepOnly(x.speak?.task?.task_id)
    return ''
  }).catch(e => { quiet.current++; setProblem(e.message); return e.message as string }).finally(() => setTurn(n => n + 1))
  const next = (late = false) => {
    setNotice(late ? m('That one came too late to count.') : ''); quiet.current = 0; setMoving(true); refresh()
  }
  useEffect(() => { if (key) refresh() }, [])

  const leaving = at === 'delete' && s?.step === 'work'
  const choosing = at === 'choices' && s?.step === 'work' && !!s.choices && s.roles.includes('speak')
  const kind = s?.step !== 'work' ? null : s.roles.length === 1 ? s.roles[0] : at === 'speak' || at === 'listen' ? at : null
  const task = kind && s?.[kind]?.task
  useEffect(() => {       // nothing to do yet: look again soon, which also tells the server we're here
    if (s?.step !== 'work' || (task && !moving) || leaving) return
    let t = 0
    const again = () => { clearTimeout(t); if (!document.hidden) t = window.setTimeout(refresh, Math.min(SLOWEST_MS, CHECK_MS * 1.15 ** quiet.current)) }
    const back = () => { quiet.current = 0; again() }
    again()
    document.addEventListener('visibilitychange', back)
    return () => { clearTimeout(t); document.removeEventListener('visibilitychange', back) }
  }, [turn, task, moving, leaving])
  useEffect(() => { if (kind !== 'speak' || leaving || choosing) micOff() }, [kind, leaving, choosing])

  function page() {
    if (!key) return <><Title>{t('Open your own link')}</Title><p>{t('Ask the person who invited you.')}</p><p><a className="inline-flex min-h-11 items-center underline underline-offset-4" href={howPage()}>{t('How it works')}</a></p></>
    if (!s) return problem ? <><Title>{t('We couldn\'t open this')}</Title><Problem>{problem}</Problem><Big onClick={refresh}>{t('Try again')}</Big></> : <Quiet><p>{t('Loading…')}</p></Quiet>
    if (s.step === 'left') return <><Title>{t('Deleted')}</Title><p>{t('We removed what you gave us. Thank you for your time.')}</p></>
    if (leaving) return <Leave recorded={!!s.on_subnet} back={() => go('')} gone={() => { history.replaceState(null, '', '/app' + location.hash); setAt(''); refresh() }} />
    if (choosing) return <MyChoices now={s.choices!} screen={shown} back={() => { go(''); refresh() }} />
    if (s.step === 'consent') return <Consent s={s} screen={shown} next={refresh} />
    if (!kind) return <>
      <Title>{t('What would you like to do?')}</Title>
      <Choice look="main" title={t('Speak')} about={t('Describe a picture')} onClick={() => go('speak')}>
        <circle cx="0" cy="60" r="26" /><g fill="none" stroke="currentColor" strokeWidth="13" strokeLinecap="round"><path d="M38 28A50 50 0 0 1 38 92M62 4A84 84 0 0 1 62 116" /></g></Choice>
      <Choice look="plain" title={t('Listen')} about={t('Find the picture')} onClick={() => go('listen')}>
        {[0, 1, 2, 3, 4, 5].map(i => <rect key={i} x={i % 2 * 48 + 8} y={(i >> 1) * 42 - 1} width="40" height="34" rx="8" className={i === 3 ? 'fill-voice' : 'fill-line'} />)}</Choice>
    </>
    if (moving) return <Quiet><Title>{t('Getting the next one…')}</Title><Problem>{problem}</Problem></Quiet>
    if (!task) return <Quiet>
      <Title>{t('Nothing for you right now')}</Title>
      <p role="status">{t('Keep this page open. The next one will appear by itself.')}</p>
      <Problem>{problem}</Problem>
    </Quiet>
    const props = { language: nameOf(task.language, s.language_names[task.language]), done: s[kind]!.done, next }
    return <>
      {s[kind]!.done === 0 && <Spoken name={kind} languages={s.languages} names={s.language_names} have={s.spoken} />}
      {kind === 'speak' ? <Speak key={task.task_id} task={s.speak!.task!} {...props} /> : <Listen key={task.task_id} task={task} {...props} />}
    </>
  }

  return <div className="mx-auto flex min-h-dvh max-w-xl flex-col gap-4 px-4 pt-3">
    <header className="flex min-h-11 flex-wrap items-center gap-x-2">
      <span className="mr-auto flex items-center gap-2.5 font-dial text-lg tracking-[-.045em]"><Mark className="h-8" /><span className={s && s.screens.length > 1 ? 'max-[359px]:sr-only' : ''}>{s?.name ?? 'Regenesys'}</span></span>
      {s && s.screens.length > 1 && <select aria-label={t('Language')} value={shown} className="min-h-12 max-w-26 rounded-2xl bg-panel px-2 text-base ring-1 ring-line"
        onChange={async e => { const to = e.target.value as Screen; await load(to); if (ready(to)) { remember(to); setScreen(to); setNotice('') } else setNotice(m('No connection. Check your data, then try again.')) }}>
        {s.screens.map(x => <option key={x} value={x} lang={tag(x)}>{ownName(x)}</option>)}</select>}
      {s && <Menu name={s.name} at={at} go={go} both={s.step === 'work' && s.roles.length > 1} work={s.step === 'work'} choices={!!s.choices && s.roles.includes('speak')} />}
      {s?.draft_screens.includes(shown) && <span className="w-full text-base text-stop">{`Draft ${englishName(shown)}. Not checked by a ${englishName(shown)} speaker yet.`}</span>}
    </header>
    <main className="flex flex-col gap-4 pb-6">
      {notice && <p role="status" className="enter rounded-xl bg-panel p-3 font-medium ring-1 ring-line">{t(notice)}</p>}
      {page()}
      {s?.step === 'work' && s.earned != null && !leaving && !!(s.speak?.done || s.listen?.done) && <p className="text-base text-soft">{t('Earned so far: {0} test tokens. They have no cash value.', s.earned.toFixed(2))}</p>}
    </main>
  </div>
}

/** A tall key with its own drawing. */
const Choice = ({ look, title, about, onClick, children }: { look: 'main' | 'plain'; title: string; about: string; onClick: () => void; children: ReactNode }) =>
  <Big look={look} onClick={onClick} className="h-44 items-end justify-between overflow-hidden p-5 text-left">
    <span><span className="block text-3xl">{title}</span><span className="text-lg font-medium">{about}</span></span>
    <svg viewBox="-28 -8 132 136" aria-hidden="true" className="h-28 shrink-0 self-center fill-current">{children}</svg>
  </Big>

function Consent({ s, screen, next }: { s: State; screen: Screen; next: () => Promise<string> }) {
  const speaks = s.roles.includes('speak'), listens = s.roles.includes('listen')
  const [adult, setAdult] = useState(false), [testing, setTesting] = useState(false)
  const [demo, setDemo] = useState(false), [research, setResearch] = useState(false)
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function agree() {
    setBusy(true)
    try { await post('agree', { adult, testing, public_demo: demo, research, screen }); setProblem(await next()) }
    catch (e) { setProblem((e as Error).message) }
    setBusy(false)
  }
  return <>
    <Title>{t('Before you start')}</Title>
    <Spoken name="consent" languages={s.languages} names={s.language_names} have={s.spoken} />
    <ul className="flex list-disc flex-col gap-3 pl-5 marker:text-voice-edge">
      {speaks && <li>{t('We record your voice. Others taking part will hear it.')}</li>}
      {listens && <li>{t('We save the pictures you choose.')}</li>}
      {speaks && <li>{t('We keep recordings on a private server we rent.')}</li>}
      {speaks && <li>{t('AI may process them: Google\'s paid service, and Meta\'s software on a computer we rent. Google may keep a copy for a short time for safety checks. It says it doesn\'t use paid recordings to improve its products.')}</li>}
      <li>{t('We don\'t put your name next to what you give us.')}</li>
      <li>{t('Stop any time. "Delete everything I gave" is in the menu.')} {speaks && t('It removes every copy of your voice that we hold.')} {!s.on_subnet && t('Anonymous results and file fingerprints we\'ve published stay.')}</li>
      {s.on_subnet && <li>{t('Your results and pay go on a public record under a code, not your name. Anyone can see they belong to one person. That record, with fingerprints of recordings, stays even if you delete everything.')}</li>}
      {s.on_subnet && <li>{t('Pay on this test network is in test tokens. They have no cash value.')}</li>}
      <li>{s.pay_note || t('Before you start, agree any pay with the person who invited you.')}</li>
    </ul>
    <Tick on={adult} set={setAdult}>{t('I am 18 or older.')}</Tick>
    <Tick on={testing} set={setTesting}>{t('I agree to take part.')}</Tick>
    {speaks && <>
      <YesNo name="demo" ask={t('May we play your recordings on our website and in our video?')} yes={demo} set={setDemo} />
      <YesNo name="research" ask={t('May we share your recordings with language researchers?')} yes={research} set={setResearch} />
    </>}
    <Problem>{problem}</Problem>
    <Big look="main" disabled={busy} onClick={agree}>{t('Start')}</Big>
  </>
}

const Tick = ({ on, set, children }: { on: boolean; set: (v: boolean) => void; children: string }) =>
  <label className="flex min-h-16 items-center gap-3 rounded-2xl bg-panel p-4 font-medium ring-1 ring-line has-checked:ring-2 has-checked:ring-ink">
    <input type="checkbox" checked={on} onChange={e => set(e.target.checked)} />{children}</label>

const YesNo = ({ name, ask, yes, set }: { name: string; ask: string; yes: boolean; set: (v: boolean) => void }) =>
  <fieldset className="rounded-2xl bg-panel px-4 py-3 ring-1 ring-line"><legend className="float-left mb-2 w-full font-medium">{ask}</legend>
    <div className="clear-both flex gap-8">{[false, true].map(v => <label key={String(v)} className="flex min-h-11 items-center gap-2">
      <input type="radio" name={name} checked={yes === v} onChange={() => set(v)} />{v ? t('Yes') : t('No')}</label>)}</div>
  </fieldset>

/** The two choices about sharing, which can be changed at any time. The last answer is the one that counts. */
function MyChoices({ now, screen, back }: { now: Choices; screen: Screen; back: () => void }) {
  const [demo, setDemo] = useState(now.public_demo), [research, setResearch] = useState(now.research)
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function save() {
    setBusy(true)
    try { await post('agree', { adult: true, testing: true, public_demo: demo, research, screen }); back() }
    catch (e) { setProblem((e as Error).message); setBusy(false) }
  }
  return <>
    <Title>{t('My choices')}</Title>
    <YesNo name="demo" ask={t('May we play your recordings on our website and in our video?')} yes={demo} set={setDemo} />
    <YesNo name="research" ask={t('May we share your recordings with language researchers?')} yes={research} set={setResearch} />
    <Problem>{problem}</Problem>
    <Big look="main" disabled={busy} onClick={save}>{t('Save')}</Big>
  </>
}

function Leave({ recorded, back, gone }: { recorded: boolean; back: () => void; gone: () => void }) {
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function go() {
    setBusy(true)
    try { await post('leave'); await dropAll(); gone() }
    catch (e) { setProblem((e as Error).message); setBusy(false) }
  }
  return <>
    <Title>{t('Delete everything you gave?')}</Title>
    <p>{t('This can\'t be undone, and your link will stop working.')}</p>
    {recorded && <p>{t('What\'s already on the public record stays.')}</p>}
    <Problem>{problem}</Problem>
    <Big look="danger" disabled={busy} onClick={go}>{t('Yes, delete it')}</Big>
    <Big disabled={busy} onClick={back}>{t('No, go back')}</Big>
  </>
}
