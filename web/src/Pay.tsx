import { useEffect, useState } from 'react'
import { getMine, post, type State } from './api'
import { Big, Problem, Small, Title } from './ui'
import { t } from './words'

/** Secret words or a private key, typed by mistake. They're stopped here, on the phone, and never sent. */
const secret = (x: string) => /\s/.test(x) || /^(0x)?[0-9a-f]{64,}$/i.test(x)

const Count = ({ n, children }: { n: number | string; children: string }) =>
  <div className="flex items-baseline gap-3 border-t border-line py-3 first:border-0"><dd className="min-w-12 text-[1.5rem] font-bold tabular-nums">{n}</dd><dt>{children}</dt></div>

/** What someone has earned, and where it goes. The amount only ever comes from the chain, so without one there is none. */
export function MyPay({ s, refresh, recordings }: { s: State; refresh: () => Promise<string>; recordings: () => void }) {
  const [counted, setCounted] = useState<number | null>(null)
  const [typed, setTyped] = useState(''), [problem, setProblem] = useState(''), [busy, setBusy] = useState(false)
  useEffect(() => { if (s.tells) getMine().then(x => setCounted(x.clips.filter(c => c.status === 'passed').length), () => undefined) }, [])
  async function save(address: string | null) {
    setProblem('')
    if (address && secret(address)) { setTyped(''); return setProblem(t('Those look like secret words. Don\'t type them here, and don\'t give them to anyone.')) }
    setBusy(true)
    try { await post('wallet', { address }); setTyped(''); setProblem(await refresh()) } catch (e) { setProblem((e as Error).message) }
    setBusy(false)
  }
  return <>
    <Title>{t('My pay')}</Title>
    <div className="halves"><div>
      {s.on_subnet ? <>
        <p className="display text-[1.125rem] font-bold">{s.earned == null ? t('We can\'t read your pay right now.') : t('Earned so far: {0} test tokens. They have no cash value.', s.earned.toFixed(2))}</p>
      </> : <>
        <p className="display text-[1.5rem] font-bold">{t('No pay yet')}</p>
        <p>{t('Nothing here has earned money so far. The first pay will be in test tokens, which have no cash value.')}</p>
      </>}
      <dl>
        {counted !== null && <Count n={counted}>{t('Your recordings that count')}</Count>}
        {s.listen && <Count n={s.listen.done}>{t('Recordings you listened to')}</Count>}
      </dl>
      {s.tells && s.roles.includes('speak') && <Small onClick={recordings}>{t('My recordings')}</Small>}
    </div>{!s.on_subnet && <div>
      <h2 className="text-[1.125rem] font-bold">{t('Where pay will go')}</h2>
      {s.wallet ? <>
        <p className="rounded-2xl bg-panel p-4 font-medium break-all ring-1 ring-line">{s.wallet}</p>
        <p className="text-sm text-soft">{t('We keep this address with your account until you remove it.')}</p>
        <Problem>{problem}</Problem>
        <Big disabled={busy} onClick={() => save(null)}>{t('Remove this address')}</Big>
      </> : <form className="flex flex-col gap-4" onSubmit={e => { e.preventDefault(); if (typed.trim()) save(typed.trim()) }}>
        <p>{t('Have a Bittensor wallet? You can save its public address for later. You don\'t need one to take part.')}</p>
        <label className="flex flex-col gap-2 font-medium">{t('Public address')}
          <input className="field" value={typed} onChange={e => setTyped(e.target.value)} placeholder="5…" autoComplete="off" autoCapitalize="none" autoCorrect="off" spellCheck={false} /></label>
        <p className="text-sm font-medium text-stop-edge">{t('Never type secret words or a private key, here or anywhere else. We\'ll never ask for them.')}</p>
        <Problem>{problem}</Problem>
        <button type="submit" className="key key-main" disabled={busy || !typed.trim()}>{t('Save')}</button>
      </form>}
    </div>}</div>
  </>
}
