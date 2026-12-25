import { useEffect, useRef, useState, type ReactNode } from 'react'
import { CopyLink, SignOut, useTry } from './Account'
import { post, type State } from './api'
import { turnOn, works } from './passkey'
import { Big, Problem, Title } from './ui'
import { nameOf, t } from './words'

/** Secret words or a private key, typed by mistake. They're stopped here, on the phone, and never sent. */
const secret = (x: string) => /\s/.test(x) || /^(0x)?[0-9a-f]{64,}$/i.test(x)

type Part = { s: State; refresh: () => Promise<string> }

/** Everything about someone's account on one page. `open` is the part to start at. */
export function MyAccount({ s, refresh, open, leave }: Part & { open?: 'pay'; leave: () => void }) {
  const speaks = s.roles.includes('speak')
  return <>
    <Title>{t('Account')}</Title>
    <div className="cards">
      {(s.passkeys || !s.signed) && <SigningIn s={s} refresh={refresh} />}
      {s.joined && <Languages s={s} refresh={refresh} />}
      {speaks && s.choices && <Choosing s={s} refresh={refresh} />}
      {!s.on_subnet && s.wallet !== undefined && <PayTo s={s} refresh={refresh} here={open === 'pay'} />}
      <Card title={t('Delete everything I gave')}>
        <p>{t('This can\'t be undone, and your link will stop working.')}</p>
        <Big className="small text-stop-edge" onClick={leave}>{t('Delete everything I gave')}</Big>
      </Card>
    </div>
  </>
}

function Card({ title, here, children }: { title: string; here?: boolean; children: ReactNode }) {
  const box = useRef<HTMLElement>(null)
  useEffect(() => { if (here) box.current?.scrollIntoView({ block: 'center' }) }, [])
  return <section ref={box} className="on-panel flex min-w-0 flex-col gap-3 rounded-2xl bg-panel p-4 ring-1 ring-line lg:p-5"><h2>{title}</h2>{children}</section>
}

/** Saves one part of the page and says so, because nothing else moves. */
function Save({ same, problem, busy, onClick }: { same: boolean; problem: string; busy: boolean; onClick: () => Promise<boolean> }) {
  const [saved, setSaved] = useState(false)
  useEffect(() => { if (!same) setSaved(false) }, [same])
  return <><Problem>{problem}</Problem>
    <Big look="main" className="small mt-auto" disabled={busy || same} onClick={async () => setSaved(await onClick())}>{t('Save')}</Big>
    <p role="status" className="text-sm font-medium empty:-mt-3">{saved && same ? t('Saved') : ''}</p></>
}

function SigningIn({ s, refresh }: Part) {
  const { problem, busy, run } = useTry()
  return <Card title={t('Sign in')}>
    {s.signed ? <><p>{t('You can sign in again any time with your fingerprint, face or phone PIN.')}</p><SignOut s={s} /></> : <>
      {works(s.passkeys) ? <><p>{t('Come back any time with your fingerprint, face or phone PIN. We never see them, and we don\'t ask for your name or email.')}</p>
        <Problem>{problem}</Problem>
        <Big look="main" className="small" disabled={busy} onClick={() => run(async () => { await turnOn(); await refresh() })}>{t('Turn on sign-in')}</Big></>
        : <p>{t('Save your private link. It opens your account on any phone, so don\'t share it.')}</p>}
      <CopyLink />
    </>}
  </Card>
}

/** Which languages they get work in. */
function Languages({ s, refresh }: Part) {
  const [on, setOn] = useState(s.languages), { problem, busy, run } = useTry()
  const same = [...on].sort().join() === [...s.languages].sort().join()
  return <Card title={t('Languages you speak')}>
    <div className="grid grid-cols-2 gap-2">{Object.entries(s.language_names).map(([code, english]) =>
      <label key={code} className="flex min-h-13 items-center gap-2.5 rounded-xl px-3 font-medium ring-1 ring-line has-checked:ring-2 has-checked:ring-ink">
        <input type="checkbox" checked={on.includes(code)} onChange={e => setOn(e.target.checked ? [...on, code] : on.filter(x => x !== code))} /><span className="min-w-0 break-words">{nameOf(code, english)}</span></label>)}</div>
    <Save same={same || !on.length} problem={problem} busy={busy} onClick={() => run(async () => { await post('languages', { languages: on }); await refresh() })} />
  </Card>
}

export const YesNo = ({ name, ask, more, yes, set }: { name: string; ask: string; more?: string; yes: boolean; set: (v: boolean) => void }) =>
  <fieldset className="rounded-2xl bg-panel px-4 py-3 ring-1 ring-line"><legend className="float-left mb-2 w-full font-medium">{ask}</legend>
    <div className="clear-both flex gap-8">{[false, true].map(v => <label key={String(v)} className="flex min-h-[44px] items-center gap-2">
      <input type="radio" name={name} checked={yes === v} onChange={() => set(v)} />{v ? t('Yes') : t('No')}</label>)}</div>
    {more && <p className="mt-1 text-sm text-soft">{more}</p>}
  </fieldset>

type Answers = { demo: boolean; research: boolean; learn: boolean }
/** The questions about sharing. They're asked before someone starts, and can be changed at any time after. */
export const Sharing = ({ teaches, now, set }: { teaches: boolean; now: Answers; set: (x: Answers) => void }) => <>
  <YesNo name="demo" ask={t('May we play your recordings on our website and in our video?')} yes={now.demo} set={demo => set({ ...now, demo })} />
  <YesNo name="research" ask={t('May we share your recordings with language researchers?')} yes={now.research} set={research => set({ ...now, research })} />
  {teaches && <YesNo name="learn" ask={t('May AI teams we approve use your recordings to teach AI your language?')} more={t('If you delete your recordings, we stop sharing them. AI keeps what it has already learned.')} yes={now.learn} set={learn => set({ ...now, learn })} />}
</>
export const answers = (now: Answers, teaches: boolean) => ({ public_demo: now.demo, research: now.research, ...(teaches && { learn: now.learn }) })

function Choosing({ s, refresh }: Part) {
  const c = s.choices!, was = { demo: c.public_demo, research: c.research, learn: !!c.learn }
  const [now, set] = useState(was), { problem, busy, run } = useTry()
  return <Card title={t('My choices')}>
    <Sharing teaches={!!s.teaches} now={now} set={set} />
    <Save same={JSON.stringify(now) === JSON.stringify(was)} problem={problem} busy={busy} onClick={() => run(async () => { await post('choices', answers(now, !!s.teaches)); await refresh() })} />
  </Card>
}

function PayTo({ s, refresh, here }: Part & { here: boolean }) {
  const [typed, setTyped] = useState(''), { problem, busy, run } = useTry()
  const save = (address: string | null) => run(async () => {
    if (address && secret(address)) { setTyped(''); throw new Error(t('Those look like secret words. Don\'t type them here, and don\'t give them to anyone.')) }
    await post('wallet', { address }); setTyped(''); await refresh()
  })
  return <Card title={t('Where pay will go')} here={here}>
    {s.wallet ? <>
      <p className="rounded-xl bg-body p-3 font-medium break-all">{s.wallet}</p>
      <p className="text-sm text-soft">{t('We keep this address with your account until you remove it.')}</p>
      <Problem>{problem}</Problem>
      <Big className="small" disabled={busy} onClick={() => save(null)}>{t('Remove this address')}</Big>
    </> : <form className="flex flex-col gap-3" onSubmit={e => { e.preventDefault(); if (typed.trim()) save(typed.trim()) }}>
      <p>{t('Have a Bittensor wallet? You can save its public address for later. You don\'t need one to take part.')}</p>
      <label className="flex flex-col gap-2 font-medium">{t('Public address')}
        <input className="field" value={typed} onChange={e => setTyped(e.target.value)} placeholder="5…" autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false} /></label>
      <p className="text-sm font-medium text-stop-edge">{t('Never type secret words or a private key, here or anywhere else. We\'ll never ask for them.')}</p>
      <Problem>{problem}</Problem>
      <button type="submit" className="key key-main small" disabled={busy || !typed.trim()}>{t('Save')}</button>
    </form>}
  </Card>
}
