import { useEffect, useRef, useState } from 'react'
import { getSound, post, type Task } from './api'
import { Big, picture, Pictures, Player, Problem, Small, smoothly, Title } from './ui'
import { m, t } from './words'

export function Listen({ task, language, done, next }: { task: Task; language: string; done: number; next: () => void }) {
  const [sound, setSound] = useState<Blob | null>(null), [heard, setHeard] = useState(false), [problem, setProblem] = useState('')
  const [pick, setPick] = useState<number | null | undefined>(undefined), [busy, setBusy] = useState(false)
  const from = useRef(Date.now()), [turn, setTurn] = useState(0)

  useEffect(() => {
    getSound('sound/' + task.task_id).then(x => { setSound(x); setProblem('') }, e => setProblem(e.message))
  }, [turn])

  const choose = (i: number | null) => heard ? smoothly(() => { setProblem(''); setPick(i) }) : setProblem(m('Please play the recording first.'))

  async function answer(language_ok: string) {
    setBusy(true); setProblem('')
    try {
      await post('answer', { task_id: task.task_id, pick, language_ok, answer_ms: Math.min(Date.now() - from.current, 86_400_000) })
      next()
    } catch (e) { setProblem((e as Error).message); setBusy(false) }
  }

  if (pick !== undefined) return <>
    {pick !== null && <img src={picture(task.pictures[pick])} alt={t('Picture {0}', pick + 1)} style={{ viewTransitionName: 'chosen' }} className="aspect-square w-2/5 rounded-2xl ring-1 ring-line" />}
    <Title>{t('Was that {0}?', language)}</Title>
    <Big disabled={busy} onClick={() => answer('yes')}>{t('Yes')}</Big>
    <Big disabled={busy} onClick={() => answer('mixed')}>{t('Mixed with another language')}</Big>
    <Big disabled={busy} onClick={() => answer('no')}>{t('No')}</Big>
    <Problem>{problem}</Problem>
    <Small disabled={busy} onClick={() => smoothly(() => { setPick(undefined); setProblem('') })}>{t('Go back to the pictures')}</Small>
  </>
  return <>
    <Title>{t('Which picture do they mean?')}</Title>
    <Pictures svgs={task.pictures} onPick={choose} />
    <div className="deck">
      <Problem>{problem}</Problem>
      {!sound && problem ? <Big onClick={() => { setProblem(''); setTurn(turn + 1) }}>{t('Try again')}</Big>
        : <Player sound={sound} label={sound ? t('Play') : t('Loading…')} onPlayed={() => { setHeard(true); setProblem('') }}
            beside={<Big onClick={() => choose(null)}>{t('I can\'t tell')}</Big>} />}
    </div>
    <p className="text-base text-soft">{t('"I can\'t tell" is a good answer when you\'re not sure. {0} finished.', done)}</p>
  </>
}
