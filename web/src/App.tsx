import { useEffect, useRef, useState } from 'react'
import { KeepAccount, SignOut } from './Account'
import { cameBack, enter, forget, getState, key, post, Refused, type Choices, type State } from './api'
import { Listen } from './Listen'
import { Menu } from './Menu'
import { Invite, MyLanguages, MyRecordings, SpeakOrListen, Start } from './Open'
import { dropAll, keepOnly, sendWaiting } from './outbox'
import { MyPay } from './Pay'
import { micOff, Speak } from './Speak'
import { Big, Mark, Problem, Quiet, smoothly, Spoken, Title } from './ui'
import { englishName, load, m, nameOf, ownName, preferred, ready, remember, show, t, tag, type Screen } from './words'

const CHECK_MS = 1500, SEND_MS = 15_000, SLOWEST_MS = 15_000        // the server counts someone as gone after two minutes

// Each screen has its own address, so Back works and a page can be reopened. The link key stays after the #.
const PLACES = ['', 'speak', 'listen', 'mine', 'languages', 'choices', 'pay', 'account', 'delete'] as const
export type Place = typeof PLACES[number]
const place = (): Place => PLACES.find(p => p === location.pathname.replace(/^\/app\/?/, '')) ?? ''
// The words people agree to are on this page, so it says which version they are. tests/test_languages.py compares.
const WORDING = { open: '2.3', subnet: '3.1' }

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
  const [lost, setLost] = useState(false), [moving, setMoving] = useState(false), [turn, setTurn] = useState(0)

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
    if (x.step === 'work') await keepOnly(x.speak?.task?.task_id)       // asked to agree again? Then their recording waits for them
    return ''
  }).catch(e => { if (e instanceof Refused) setLost(true); quiet.current++; setProblem(e.message); return e.message as string }).finally(() => setTurn(n => n + 1))
  const next = (late = false) => {
    setNotice(late ? m('That one came too late to count.') : ''); quiet.current = 0; setMoving(true); refresh()
  }
  useEffect(() => { if (key) refresh() }, [])
  useEffect(() => {       // a recording they sent with no signal goes from whichever screen is open
    if (!key) return
    const out = () => sendWaiting().then(told => {
      if (!told) return
      if (told !== 'sent') setNotice(told === 'late' ? m('That one came too late to count.') : m('We couldn\'t read that recording. Please record it again.'))
      refresh()
    })
    out()
    const n = setInterval(out, SEND_MS), hide = () => { if (document.hidden) micOff() }
    addEventListener('online', out); document.addEventListener('visibilitychange', hide)
    return () => { clearInterval(n); removeEventListener('online', out); document.removeEventListener('visibilitychange', hide) }
  }, [])

  const leaving = at === 'delete' && s?.step === 'work'
  const choosing = at === 'choices' && s?.step === 'work' && !!s.choices && s.roles.includes('speak')
  const mine = at === 'mine' && s?.step === 'work' && s.tells !== undefined && s.roles.includes('speak')
  const tongues = at === 'languages' && s?.step === 'work' && !!s.joined
  const pay = at === 'pay' && s?.step === 'work' && s.wallet !== undefined
  const account = at === 'account' && s?.step === 'work' && !!s.passkeys
  const [kept, setKept] = useState(() => { try { return localStorage.getItem('kept') === '1' } catch { return false } })
  const keepNow = s?.step === 'work' && !!s.joined && s.passkeys !== undefined && !s.signed && !kept      // before their first picture, once
  const carryOn = () => { try { localStorage.setItem('kept', '1') } catch { /* asked again next time */ } setKept(true); refresh() }
  const kind = s?.step !== 'work' ? null : s.roles.length === 1 ? s.roles[0] : at === 'speak' || at === 'listen' ? at : null
  const task = kind && s?.[kind]?.task
  useEffect(() => {       // nothing to do yet: look again soon, which also tells the server we're here
    if (s?.step !== 'work' || (task && !moving) || leaving || mine || tongues || pay || account || keepNow) return
    let t = 0
    const again = () => { clearTimeout(t); if (!document.hidden) t = window.setTimeout(refresh, Math.min(SLOWEST_MS, CHECK_MS * 1.15 ** quiet.current)) }
    const back = () => { quiet.current = 0; again() }
    again()
    document.addEventListener('visibilitychange', back)
    return () => { clearTimeout(t); document.removeEventListener('visibilitychange', back) }
  }, [turn, task, moving, leaving, mine, tongues, pay, account, keepNow])
  useEffect(() => { if (kind !== 'speak' || leaving || choosing || pay || account || keepNow) micOff() }, [kind, leaving, choosing, pay, account, keepNow])

  function page() {
    if (!key) return <Start />
    if (!s) return problem ? <><Title>{t('We couldn\'t open this')}</Title><Problem>{problem}</Problem>
      {lost ? <Big onClick={startOver}>{t('Start again')}</Big> : <Big onClick={refresh}>{t('Try again')}</Big>}</> : <Quiet><p>{t('Loading…')}</p></Quiet>
    if (s.step === 'left') return <><Title>{t('Deleted')}</Title><p>{t('We removed what you gave us. Thank you for your time.')}</p>{s.joined && <Big onClick={startOver}>{t('Start again')}</Big>}</>
    if (leaving) return <Leave s={s} recorded={!!s.on_subnet} back={() => go('')} gone={() => { history.replaceState(null, '', '/app' + location.hash); setAt(''); refresh() }} />
    if (keepNow) return <KeepAccount place={s.passkeys} next={carryOn} />
    if (account) return s.signed ? <><Title>{t('Sign out')}</Title><p>{t('You can sign in again any time with your fingerprint, face or phone PIN.')}</p><SignOut s={s} /></>
      : <KeepAccount place={s.passkeys} next={() => { go(''); refresh() }} />
    if (mine) return <MyRecordings s={s} speak={() => go('speak')} />
    if (pay) return <MyPay s={s} refresh={refresh} recordings={() => go('mine')} />
    if (tongues) return <MyLanguages s={s} back={() => { go(''); refresh() }} />
    if (choosing) return <MyChoices teaches={!!s.teaches} now={s.choices!} back={() => { go(''); refresh() }} />
    if (s.step === 'consent') return <Consent s={s} screen={shown} next={refresh} />
    if (!kind) return <>
      <Title>{t('What would you like to do?')}</Title>
      <SpeakOrListen go={go} />
    </>
    if (moving || (!task && quiet.current < 2 && !problem)) return <Quiet><Title>{t('Getting the next one…')}</Title><Problem>{problem}</Problem></Quiet>
    if (!task && kind === 'speak' && s.joined && s.speak!.done > 0) return <>
      <Title>{t('That\'s plenty for now')}</Title>
      <p role="status">{t('You can record more later.')}</p>
      <Problem>{problem}</Problem>
      <Big look="main" onClick={() => go('mine')}>{t('My recordings')}</Big><Invite language={s.languages[0]} />
    </>
    if (!task && kind === 'listen' && s.joined) return <>
      <Title>{t('Nothing to hear yet')}</Title>
      <p role="status">{t('Keep this page open. The next one will appear by itself.')}</p>
      <Problem>{problem}</Problem>
      <Big look="main" onClick={() => go('speak')}>{t('Speak')}</Big><Invite language={s.languages[0]} />
    </>
    if (!task) return <Quiet>
      <Title>{t('Nothing for you right now')}</Title>
      <p role="status">{t('Keep this page open. The next one will appear by itself.')}</p>
      <Problem>{problem}</Problem>
    </Quiet>
    const props = { language: nameOf(task.language, s.language_names[task.language]), done: s[kind]!.done, next }
    return <>
      {s[kind]!.done === 0 && <Spoken name={kind} languages={s.languages} names={s.language_names} have={s.spoken} />}
      {kind === 'speak' ? <Speak key={task.task_id} task={s.speak!.task!} {...props} /> : <Listen key={task.task_id} task={task} {...props} reported={s.tells ? hidden => { next(); setNotice(hidden ? m('Thank you. Nobody else will hear it until we\'ve checked it.') : m('Thank you. We\'ll listen to it.')) } : undefined} />}
    </>
  }

  const startOver = () => { forget(); enter('') }

  return <div className="shell mx-auto flex min-h-dvh max-w-xl flex-col gap-4 px-4 pt-3 md:max-w-2xl lg:max-w-[134rem] lg:px-[clamp(1.15rem,4vw,5rem)] lg:pt-4">
    <header className="flex min-h-[44px] flex-wrap items-center gap-x-2 lg:min-h-14">
      <span className="mr-auto flex items-center gap-2.5 font-dial text-base tracking-[-.045em]"><Mark className="h-8" /><span className={s && s.screens.length > 1 ? 'max-[359px]:sr-only' : ''}>{s?.name ?? 'Regenesys'}</span></span>
      {s && s.screens.length > 1 && <select aria-label={t('Language')} value={shown} className="min-h-12 max-w-26 rounded-2xl bg-panel px-2 text-base ring-1 ring-line"
        onChange={async e => { const to = e.target.value as Screen; await load(to); if (ready(to)) { remember(to); setScreen(to); setNotice('') } else setNotice(m('No connection. Check your data, then try again.')) }}>
        {s.screens.map(x => <option key={x} value={x} lang={tag(x)}>{ownName(x)}</option>)}</select>}
      <Menu name={s?.name ?? 'Regenesys'} at={at} go={go} s={s?.step === 'work' ? s : null} />
      {s?.draft_screens.includes(shown) && <span className="w-full text-sm text-stop">{`Draft ${englishName(shown)}. Not checked by a ${englishName(shown)} speaker yet.`}</span>}
    </header>
    <main className="flex flex-col gap-4 pb-6">
      {notice && <p role="status" className="enter rounded-xl bg-panel p-3 font-medium ring-1 ring-line">{t(notice)}</p>}
      {page()}
      {s?.step === 'work' && s.earned != null && !leaving && !pay && !!(s.speak?.done || s.listen?.done) && <p className="text-sm text-soft">{t('Earned so far: {0} test tokens. They have no cash value.', s.earned.toFixed(2))}</p>}
    </main>
  </div>
}

function Consent({ s, screen, next }: { s: State; screen: Screen; next: () => Promise<string> }) {
  const speaks = s.roles.includes('speak'), listens = s.roles.includes('listen')
  const [adult, setAdult] = useState(false), [testing, setTesting] = useState(false)
  const [demo, setDemo] = useState(false), [research, setResearch] = useState(false), [learn, setLearn] = useState(false)
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function agree() {
    setBusy(true)
    try { await post('agree', { adult, testing, public_demo: demo, research, ...(s.teaches && { learn }), screen, ...(s.version && { version: s.on_subnet ? WORDING.subnet : WORDING.open }) }); setProblem(await next()) }
    catch (e) { setProblem((e as Error).message) }
    setBusy(false)
  }
  return <>
    <Title>{t('Before you start')}</Title>
    <div className="halves"><div>
    <Spoken name="consent" languages={s.languages} names={s.language_names} have={s.spoken} />
    <ul className="flex list-disc flex-col gap-3 pl-5 marker:text-voice-edge">
      {speaks && <li>{s.on_subnet ? t('We record your voice. Others taking part will hear it.') : t('We record your voice. Anyone using the app may hear it.')}</li>}
      {listens && <li>{t('We save the pictures you choose.')}</li>}
      {speaks && <li>{t('We keep recordings on a private server we rent.')}</li>}
      {speaks && <li>{t('AI may process them: Google\'s paid service, and Meta\'s software on a computer we rent. Google may keep a copy for a short time for safety checks. It says it doesn\'t use paid recordings to improve its products.')}</li>}
      <li>{t('We don\'t put your name next to what you give us.')}</li>
      <li>{t('Stop any time. "Delete everything I gave" is in the menu.')} {speaks && t('It removes every copy of your voice that we hold.')} {!s.on_subnet && t('Anonymous results and file fingerprints we\'ve published stay.')}</li>
      {s.on_subnet && <li>{t('Your results and pay go on a public record under a code, not your name. Anyone can see they belong to one person. That record, with fingerprints of recordings, stays even if you delete everything.')}</li>}
      {s.on_subnet && <li>{t('Pay on this test network is in test tokens. They have no cash value.')}</li>}
      <li>{s.pay_note || (s.joined ? t('This is an early test, and there\'s no pay yet.') : t('Before you start, agree any pay with the person who invited you.'))}</li>
    </ul></div><div>
    <Tick on={adult} set={setAdult}>{t('I am 18 or older.')}</Tick>
    <Tick on={testing} set={setTesting}>{t('I agree to take part.')}</Tick>
    {speaks && <>
      <YesNo name="demo" ask={t('May we play your recordings on our website and in our video?')} yes={demo} set={setDemo} />
      <YesNo name="research" ask={t('May we share your recordings with language researchers?')} yes={research} set={setResearch} />
      {s.teaches && <TeachAI yes={learn} set={setLearn} />}
    </>}
    <Problem>{problem}</Problem>
    <Big look="main" disabled={busy} onClick={agree}>{t('Start')}</Big></div></div>
  </>
}

const Tick = ({ on, set, children }: { on: boolean; set: (v: boolean) => void; children: string }) =>
  <label className="flex min-h-16 items-center gap-3 rounded-2xl bg-panel p-4 font-medium ring-1 ring-line has-checked:ring-2 has-checked:ring-ink">
    <input type="checkbox" checked={on} onChange={e => set(e.target.checked)} />{children}</label>

const YesNo = ({ name, ask, more, yes, set }: { name: string; ask: string; more?: string; yes: boolean; set: (v: boolean) => void }) =>
  <fieldset className="rounded-2xl bg-panel px-4 py-3 ring-1 ring-line"><legend className="float-left mb-2 w-full font-medium">{ask}</legend>
    <div className="clear-both flex gap-8">{[false, true].map(v => <label key={String(v)} className="flex min-h-[44px] items-center gap-2">
      <input type="radio" name={name} checked={yes === v} onChange={() => set(v)} />{v ? t('Yes') : t('No')}</label>)}</div>
    {more && <p className="mt-1 text-sm text-soft">{more}</p>}
  </fieldset>

const TeachAI = (p: { yes: boolean; set: (v: boolean) => void }) =>
  <YesNo name="learn" ask={t('May AI teams we approve use your recordings to teach AI your language?')} more={t('If you delete your recordings, we stop sharing them. AI keeps what it has already learned.')} {...p} />

/** The choices about sharing, which can be changed at any time. The last answer is the one that counts. */
function MyChoices({ teaches, now, back }: { teaches: boolean; now: Choices; back: () => void }) {
  const [demo, setDemo] = useState(now.public_demo), [research, setResearch] = useState(now.research), [learn, setLearn] = useState(!!now.learn)
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function save() {
    setBusy(true)
    try { await post('choices', { public_demo: demo, research, ...(teaches && { learn }) }); back() }
    catch (e) { setProblem((e as Error).message); setBusy(false) }
  }
  return <>
    <Title>{t('My choices')}</Title>
    <div className="flex flex-col gap-4 lg:grid lg:grid-cols-2">
    <YesNo name="demo" ask={t('May we play your recordings on our website and in our video?')} yes={demo} set={setDemo} />
    <YesNo name="research" ask={t('May we share your recordings with language researchers?')} yes={research} set={setResearch} />
    {teaches && <TeachAI yes={learn} set={setLearn} />}
    </div>
    <Problem>{problem}</Problem>
    <Big look="main" disabled={busy} onClick={save}>{t('Save')}</Big>
  </>
}

function Leave({ s, recorded, back, gone }: { s: State; recorded: boolean; back: () => void; gone: () => void }) {
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function go() {
    setBusy(true)
    try { await post('leave'); await dropAll(); if (cameBack || s.joined) forget(); gone() }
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
