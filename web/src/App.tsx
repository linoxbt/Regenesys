import { useEffect, useState } from 'react'
import { getState, key, post, type State } from './api'
import { Listen } from './Listen'
import { dropAll, keepOnly } from './outbox'
import { micOff, Speak } from './Speak'
import { Big, Problem, Small, Spoken, Title } from './ui'

const CHECK_MS = 3000

export function App() {
  const [s, setS] = useState<State | null>(null), [problem, setProblem] = useState('')
  const [doing, setDoing] = useState<'speak' | 'listen' | null>(null), [leaving, setLeaving] = useState(false)

  const [moving, setMoving] = useState(false), [turn, setTurn] = useState(0)

  const refresh = () => getState().then(x => {
    setS(x); setProblem(''); setMoving(false); document.title = x.name
    return keepOnly(x.speak?.task?.task_id)
  }, e => setProblem(e.message)).finally(() => setTurn(n => n + 1))
  const next = () => { setMoving(true); refresh() }
  useEffect(() => { if (key) refresh() }, [])

  const kind = s?.step !== 'work' ? null : s.roles.length === 1 ? s.roles[0] : doing
  const task = kind && s?.[kind]?.task
  useEffect(() => {       // nothing to do yet: look again soon, which also tells the server we're here
    if (s?.step !== 'work' || (task && !moving) || leaving) return
    const t = setTimeout(refresh, CHECK_MS)
    return () => clearTimeout(t)
  }, [turn, task, moving, leaving])
  useEffect(() => { if (kind !== 'speak' || leaving) micOff() }, [kind, leaving])

  function screen() {
    if (!key) return <><Title>Open your own link</Title><p>Each person gets a personal link. Ask the person who invited you.</p></>
    if (!s) return problem ? <><Title>We couldn't open this</Title><Problem>{problem}</Problem><Big onClick={refresh}>Try again</Big></> : <p>Loading…</p>
    if (s.step === 'left') return <><Title>Deleted</Title><p>We removed what you gave us. Thank you for your time.</p></>
    if (leaving) return <Leave back={() => setLeaving(false)} gone={() => { setLeaving(false); refresh() }} />
    if (s.step === 'consent') return <Consent s={s} next={refresh} />
    if (!kind) return <>
      <Title>What would you like to do?</Title>
      <Big look="main" onClick={() => setDoing('speak')}>Speak<br /><span className="text-base font-normal">Describe a picture</span></Big>
      <Big look="main" onClick={() => setDoing('listen')}>Listen<br /><span className="text-base font-normal">Find the picture</span></Big>
      <p className="text-base">You've sent {s.speak!.done} and answered {s.listen!.done}.</p>
    </>
    if (moving) return <><Title>Getting the next one…</Title><Problem>{problem}</Problem></>
    if (!task) return <>
      <Title>Nothing for you right now</Title>
      <p role="status">Keep this page open. The next one will appear by itself.</p>
      <p className="text-base">You've finished {s[kind]!.done}.</p>
      <Problem>{problem}</Problem>
    </>
    const props = { language: s.language_names[task.language], done: s[kind]!.done, next }
    return <>
      {s[kind]!.done === 0 && <Spoken name={kind} languages={s.languages} names={s.language_names} have={s.spoken} />}
      {kind === 'speak' ? <Speak key={task.task_id} task={s.speak!.task!} {...props} /> : <Listen key={task.task_id} task={task} {...props} />}
    </>
  }

  return <div className="mx-auto flex min-h-dvh max-w-xl flex-col gap-4 p-4">
    <main className="flex flex-col gap-4">{screen()}</main>
    {s?.step === 'work' && !leaving && <footer className="mt-auto flex flex-wrap justify-between gap-x-6 pt-6">
      {doing && s.roles.length > 1 ? <Small onClick={() => { setDoing(null); refresh() }}>Do something else</Small> : <span />}
      <Small onClick={() => setLeaving(true)}>Delete everything I gave</Small>
    </footer>}
  </div>
}

function Consent({ s, next }: { s: State; next: () => void }) {
  const speaks = s.roles.includes('speak'), listens = s.roles.includes('listen')
  const [adult, setAdult] = useState(false), [testing, setTesting] = useState(false)
  const [demo, setDemo] = useState(false), [research, setResearch] = useState(false)
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function agree() {
    setBusy(true)
    try { await post('agree', { adult, testing, public_demo: demo, research }); next() }
    catch (e) { setProblem((e as Error).message); setBusy(false) }
  }
  return <>
    <Title>Before you start</Title>
    <Spoken name="consent" languages={s.languages} names={s.language_names} have={s.spoken} />
    <ul className="flex list-disc flex-col gap-2 pl-6">
      {speaks && <li>You describe pictures aloud. We record your voice.</li>}
      {listens && <li>You {speaks && 'also '}hear short recordings and choose the picture that matches. We save your choices.</li>}
      {speaks && <li>Other people taking part will hear your recordings. We keep them on a private server we rent.</li>}
      {speaks && <li>AI may process your recordings: Google's paid AI service, and Meta's speech software on a computer we rent. Google may keep a copy for a short time for safety checks. It says it doesn't use paid recordings to improve its products.</li>}
      <li>We don't put your name next to what you give us.</li>
      <li>You can stop at any time and delete everything with one button. {speaks && 'We then remove every copy of your voice that we hold. '}Finished results stay as anonymous counts, and a file fingerprint we've already published can't be pulled back.</li>
      <li>{s.pay_note || 'Agree any pay with the person who invited you before you start.'}</li>
    </ul>
    <Tick on={adult} set={setAdult}>I am 18 or older.</Tick>
    <Tick on={testing} set={setTesting}>I agree to take part.</Tick>
    {speaks && <>
      <YesNo name="demo" ask="May we play your recordings on our website and in our video?" yes={demo} set={setDemo} />
      <YesNo name="research" ask="May we share your recordings with language researchers?" yes={research} set={setResearch} />
    </>}
    <Problem>{problem}</Problem>
    <Big look="main" disabled={busy} onClick={agree}>Start</Big>
  </>
}

const Tick = ({ on, set, children }: { on: boolean; set: (v: boolean) => void; children: string }) =>
  <label className="flex min-h-14 items-center gap-3 rounded-xl border-2 border-neutral-500 p-3">
    <input type="checkbox" className="size-7" checked={on} onChange={e => set(e.target.checked)} />{children}</label>

const YesNo = ({ name, ask, yes, set }: { name: string; ask: string; yes: boolean; set: (v: boolean) => void }) =>
  <fieldset className="rounded-xl border-2 border-neutral-500 p-3"><legend className="px-1">{ask}</legend>
    <div className="flex gap-8">{[false, true].map(v => <label key={String(v)} className="flex min-h-11 items-center gap-2">
      <input type="radio" name={name} className="size-7" checked={yes === v} onChange={() => set(v)} />{v ? 'Yes' : 'No'}</label>)}</div>
  </fieldset>

function Leave({ back, gone }: { back: () => void; gone: () => void }) {
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  async function go() {
    setBusy(true)
    try { await post('leave'); await dropAll(); gone() }
    catch (e) { setProblem((e as Error).message); setBusy(false) }
  }
  return <>
    <Title>Delete everything you gave?</Title>
    <p>This can't be undone, and your link will stop working.</p>
    <Problem>{problem}</Problem>
    <Big look="record" disabled={busy} onClick={go}>Yes, delete it</Big>
    <Big disabled={busy} onClick={back}>No, go back</Big>
  </>
}
