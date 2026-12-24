import { useEffect, useRef, useState } from 'react'
import { getSound, post, Refused, type Task } from './api'
import { Big, picture, Pictures, Player, Problem, Small, smoothly, Title } from './ui'
import { m, t } from './words'

export function Listen({ task, language, done, next, reported }: { task: Task; language: string; done: number; next: (late?: boolean) => void; reported?: (hidden: boolean) => void }) {
  const [sound, setSound] = useState<Blob | null>(null), [heard, setHeard] = useState(false), [problem, setProblem] = useState('')
  const [pick, setPick] = useState<number | null | undefined>(undefined), [busy, setBusy] = useState(false)
  const [asking, setAsking] = useState(false), from = useRef(Date.now()), [turn, setTurn] = useState(0)

  useEffect(() => {
    getSound('sound/' + task.task_id).then(x => { setSound(x); setProblem('') }, failed)
  }, [turn])

  /** A round that closed while this page was open isn't theirs any more, so they get the next one. */
  const failed = (e: Error) => { if (e instanceof Refused) next(true); else { setProblem(e.message); setBusy(false) } }

  const choose = (i: number | null) => heard ? smoothly(() => { setProblem(''); setPick(i) }) : setProblem(m('Play the recording first.'))

  async function answer(language_ok: string) {
    setBusy(true); setProblem('')
    try {
      const { counted } = await post('answer', { task_id: task.task_id, pick, language_ok, answer_ms: Math.min(Date.now() - from.current, 86_400_000) })
      next(counted === false)
    } catch (e) { failed(e as Error) }
  }

  function report() {
    setBusy(true); setProblem('')
    post('report', { task_id: task.task_id }).then(r => reported?.(!!r.hidden), failed)
  }

  if (asking) return <>
    <Title key="report">{t('Report this recording?')}</Title>
    <p>{t('For example, it\'s abusive, or it gives away something private.')}</p>
    <Problem>{problem}</Problem>
    <Big look="danger" disabled={busy} onClick={report}>{t('Yes, report it')}</Big>
    <Big disabled={busy} onClick={() => { setAsking(false); setProblem('') }}>{t('No, go back')}</Big>
  </>
  if (pick !== undefined) return <div className={pick === null ? 'flex flex-col gap-4' : 'work work-speak title-beside'}>
    {pick !== null && <img src={picture(task.pictures[pick])} alt={t('Picture {0}', pick + 1)} style={{ viewTransitionName: 'chosen' }} className="fit-pick aspect-square rounded-2xl ring-1 ring-line" />}
    <div className="side-by">
    <Title>{t('Was that {0}?', language)}</Title>
    <Big disabled={busy} onClick={() => answer('yes')}>{t('Yes')}</Big>
    <Big disabled={busy} onClick={() => answer('mixed')}>{t('Mixed with another language')}</Big>
    <Big disabled={busy} onClick={() => answer('no')}>{t('No')}</Big>
    <Problem>{problem}</Problem>
    <Small disabled={busy} onClick={() => smoothly(() => { setPick(undefined); setProblem('') })}>{t('Go back to the pictures')}</Small>
    </div>
  </div>
  return <div className="work work-listen">
    <Title>{t('Which picture?')}</Title>
    <Pictures svgs={task.pictures} onPick={choose} />
    <div className="side-by"><div className="deck">
      {!sound && problem ? <><Problem>{problem}</Problem><Big onClick={() => { setProblem(''); setTurn(turn + 1) }}>{t('Try again')}</Big></>
        : <Player sound={sound} problem={problem} label={sound ? t('Play') : t('Loading…')} onPlayed={() => { setHeard(true); setProblem('') }}
            beside={<Big onClick={() => choose(null)}>{t('I can\'t tell')}</Big>} />}
    </div>
    <div className="flex items-center justify-between gap-4 text-sm text-soft"><span>{t('{0} finished', done)}</span>
      {reported && heard && <Small className="text-right" onClick={() => setAsking(true)}>{t('Report')}</Small>}</div>
    </div>
  </div>
}
