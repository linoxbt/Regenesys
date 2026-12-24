import { useState, type ReactNode } from 'react'
import { enter, forget, key, post, type State } from './api'
import { dropAll, sendWaiting } from './outbox'
import { signIn, turnOn, works } from './passkey'
import { Big, Mark, Problem, Small, smoothly, Title } from './ui'
import { t } from './words'

/** Runs one thing at a time and keeps what went wrong. */
function useTry() {
  const [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  const run = async (what: () => Promise<unknown>) => { setBusy(true); setProblem(''); try { await what() } catch (e) { setProblem((e as Error).message) } setBusy(false) }
  return { problem, busy, run }
}

/** The logo on one side and what to do on the other, so a computer's screen isn't left empty. */
const Door = ({ busy, children }: { busy: boolean; children: ReactNode }) => <div className="enter door">
  <Mark waiting={busy} className="h-20 lg:h-[clamp(14rem,48vh,30rem)]" /><div className="flex flex-col gap-4">{children}</div></div>

export const linkOf = () => `${location.origin}/app#${key}`
export function CopyLink() {
  const [said, setSaid] = useState('')
  const copy = () => navigator.clipboard ? navigator.clipboard.writeText(linkOf()).then(() => setSaid(t('Link copied')), () => setSaid(linkOf())) : setSaid(linkOf())
  return <><Small onClick={copy}>{t('Copy my private link')}</Small>
    <p role="status" className="break-all text-sm text-soft">{said ? <>{said}. {t('It opens your page on another phone. Don\'t share it.')}</> : null}</p></>
}

/** For someone who has been here before, on this phone or another. */
export function SignIn({ fresh }: { fresh: () => void }) {
  const { problem, busy, run } = useTry()
  return <Door busy={busy}>
    <Title>{t('Sign in')}</Title>
    <p>{t('Use your fingerprint, face or phone PIN.')}</p>
    <Problem>{problem}</Problem>
    <Big look="main" disabled={busy} onClick={() => run(async () => enter('', await signIn()))}>{t('Sign in')}</Big>
    <Small onClick={fresh}>{t('I\'m new here')}</Small>
  </Door>
}

/** Comes once, before someone's first picture. Without it, a lost phone or a cleared browser would lose their recordings. */
export function KeepAccount({ place, next }: { place?: string | null; next: () => void }) {
  const can = works(place), { problem, busy, run } = useTry(), [link, setLink] = useState(!can)
  return <Door busy={busy}>
    <Title>{t('Keep your account')}</Title>
    {link ? <>
      <p>{t('Save your private link. It opens your account on any phone, so don\'t share it.')}</p>
      <CopyLink />
      <Big look="main" onClick={next}>{t('Carry on')}</Big>
      {can && <Small onClick={() => smoothly(() => setLink(false))}>{t('Use your fingerprint, face or phone PIN.')}</Small>}
    </> : <>
      <p>{t('Come back any time with your fingerprint, face or phone PIN. We never see them, and we don\'t ask for your name or email.')}</p>
      <Problem>{problem}</Problem>
      <Big look="main" disabled={busy} onClick={() => run(async () => { await turnOn(); next() })}>{t('Turn on sign-in')}</Big>
      <Small disabled={busy} onClick={() => smoothly(() => setLink(true))}>{t('I can\'t do this here')}</Small>
    </>}
  </Door>
}

/** What this person sees about their account, on the menu's last pages. */
export function SignOut({ s }: { s: State }) {
  const { problem, busy, run } = useTry()
  if (!s.signed) return null
  // Anything still waiting on this phone goes first. It's kept under this key, so nobody could send it later
  return <><Problem>{problem}</Problem><Big disabled={busy} onClick={() => run(async () => { await sendWaiting(); await post('signout'); await dropAll(); forget(); enter('') })}>{t('Sign out')}</Big></>
}
