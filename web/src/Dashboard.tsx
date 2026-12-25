import { useEffect, useState } from 'react'
import { getMine, getSound, type Mine, type State } from './api'
import { Invite, SpeakOrListen } from './Open'
import { picture, Player, Problem, Small, smoothly, Title } from './ui'
import { nameOf, t } from './words'

const FIRST = 6        // recordings shown before someone asks for the rest

function outcome(c: Mine): string {
  const heard = c.heard ? t('Heard by {0}. {1} found your picture.', c.heard, c.found) : ''
  if (c.status === 'waiting') return heard || t('Waiting for listeners')
  if (c.status === 'passed' || c.status === 'gold') return `${t('It counts.')} ${heard}`
  if (c.status === 'failed') return `${t('It didn\'t count this time.')} ${heard}`
  return c.status === 'duplicate' ? t('It sounds like a recording we already have.') : t('We couldn\'t use this one.')
}

const Count = ({ n, children }: { n: number; children: string }) =>
  <div className="flex items-baseline gap-3 border-t border-line py-2.5 first:border-0"><dd className="min-w-10 text-[1.375rem] font-bold tabular-nums">{n}</dd><dt>{children}</dt></div>

/** Everything someone has done here and what they can do next. Settings are on the Account page. */
export function Dashboard({ s, work, address }: { s: State; work: (to: 'speak' | 'listen') => void; address: () => void }) {
  const speaks = s.roles.includes('speak') && s.tells !== undefined
  const [clips, setClips] = useState<Mine[] | null>(null), [problem, setProblem] = useState('')
  useEffect(() => {
    if (!speaks) return
    const look = () => getMine().then(x => { setClips(x.clips); setProblem('') }, e => setProblem(e.message))
    look()
    const n = setInterval(() => { if (!document.hidden) look() }, 15_000)
    return () => clearInterval(n)
  }, [])
  return <>
    <Title>{t('Dashboard')}</Title>
    <div className="dash">
      <SpeakOrListen low only={s.roles} go={work} waiting={(s.listen?.waiting ?? 0) + (s.listen?.list?.length ?? 0)} />
      <div className="flex flex-col gap-3">
        {/* The amount only ever comes from the chain, so without one there is none. */}
        <p className="display text-[1.125rem] font-bold">{!s.on_subnet ? t('No pay yet') : s.earned == null ? t('We can\'t read your pay right now.') : t('Earned so far: {0} test tokens. They have no cash value.', s.earned.toFixed(2))}</p>
        {!s.on_subnet && <p className="text-sm text-soft">{t('Nothing here has earned money so far. The first pay will be in test tokens, which have no cash value.')}</p>}
        <dl>
          {speaks && <Count n={clips?.filter(c => c.status === 'passed').length ?? 0}>{t('Your recordings that count')}</Count>}
          {s.listen && <Count n={s.listen.done}>{t('Recordings you listened to')}</Count>}
        </dl>
        {!s.on_subnet && s.wallet !== undefined && <Small onClick={address}>{t('Where pay will go')}</Small>}
      </div>
    </div>
    {speaks && <MyRecordings s={s} clips={clips} problem={problem} />}
    {s.joined && <Invite language={s.languages[0]} />}
  </>
}

function MyRecordings({ s, clips, problem }: { s: State; clips: Mine[] | null; problem: string }) {
  const [all, setAll] = useState(false), [open, setOpen] = useState(''), [sound, setSound] = useState<Blob | null>(null), [silent, setSilent] = useState('')
  const hear = (id: string) => { setOpen(id); setSound(null); setSilent(''); getSound('mine/' + id).then(setSound, e => { setSilent(e.message); setOpen('') }) }
  return <section className="flex flex-col gap-3">
    <h2>{t('My recordings')}</h2>
    <Problem>{silent || problem}</Problem>
    {!clips && !problem && <p>{t('Loading…')}</p>}
    {clips?.length === 0 && <p className="text-soft">{t('Nothing here yet.')}</p>}
    {s.tells && clips?.some(c => c.status === 'waiting' && !c.heard) && <p className="text-sm text-soft">{t('Another person who speaks your language has to listen before a recording can count.')}</p>}
    <ul className="flex flex-col gap-3 lg:grid lg:grid-cols-2 lg:items-start lg:gap-4 2xl:grid-cols-3">{(all ? clips : clips?.slice(0, FIRST))?.map(c => <li key={c.clip} className="enter rounded-2xl bg-panel p-3 ring-1 ring-line">
      <div className="flex items-center gap-3"><img src={picture(c.picture)} alt="" className="size-20 shrink-0 rounded-xl" />
        <div className="min-w-0 grow"><p className="font-bold">{nameOf(c.language, s.language_names[c.language])}</p>{s.tells && <p className="text-sm">{outcome(c)}{c.taught && <> {t('AI is learning from this one.')}</>}</p>}</div>
        {open !== c.clip && <button type="button" onClick={() => hear(c.clip)} className="min-h-12 shrink-0 rounded-xl border-2 border-line px-3 text-sm font-medium active:bg-body">{t('Play')}</button>}</div>
      {open === c.clip && <div className="deck mt-3"><Player sound={sound} label={sound ? t('Play') : t('Loading…')} /></div>}
    </li>)}</ul>
    {!all && !!clips && clips.length > FIRST && <Small onClick={() => smoothly(() => setAll(true))}>{t('Show all {0}', clips.length)}</Small>}
  </section>
}
