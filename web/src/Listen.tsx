import { useEffect, useRef, useState } from 'react'
import { getSound, post, type Task } from './api'
import { Big, Pictures, Play, Problem, Small, Title } from './ui'
import { m, t } from './words'

export function Listen({ task, language, done, next }: { task: Task; language: string; done: number; next: () => void }) {
  const [src, setSrc] = useState(''), [heard, setHeard] = useState(false), [problem, setProblem] = useState('')
  const [pick, setPick] = useState<number | null | undefined>(undefined), [busy, setBusy] = useState(false)
  const from = useRef(Date.now()), [turn, setTurn] = useState(0)

  useEffect(() => {
    let url = ''
    getSound('sound/' + task.task_id).then(u => { setSrc(url = u); setProblem('') }, e => setProblem(e.message))
    return () => URL.revokeObjectURL(url)
  }, [turn])

  const choose = (i: number | null) => heard ? (setProblem(''), setPick(i)) : setProblem(m('Please play the recording first.'))

  async function answer(language_ok: string) {
    setBusy(true); setProblem('')
    try {
      await post('answer', { task_id: task.task_id, pick, language_ok, answer_ms: Math.min(Date.now() - from.current, 86_400_000) })
      next()
    } catch (e) { setProblem((e as Error).message); setBusy(false) }
  }

  if (pick !== undefined) return <>
    <Title>{t('Was that {0}?', language)}</Title>
    <Big disabled={busy} onClick={() => answer('yes')}>{t('Yes')}</Big>
    <Big disabled={busy} onClick={() => answer('mixed')}>{t('Mixed with another language')}</Big>
    <Big disabled={busy} onClick={() => answer('no')}>{t('No')}</Big>
    <Problem>{problem}</Problem>
    <Small disabled={busy} onClick={() => { setPick(undefined); setProblem('') }}>{t('Go back to the pictures')}</Small>
  </>
  return <>
    <Title>{t('Which picture do they mean?')}</Title>
    {src ? <Play src={src} label={t('Play')} onPlayed={() => setHeard(true)} /> : !problem && <p>{t('Loading the recording…')}</p>}
    <Problem>{problem}</Problem>
    {!src && problem && <Big onClick={() => { setProblem(''); setTurn(turn + 1) }}>{t('Try again')}</Big>}
    <Pictures svgs={task.pictures} onPick={choose} />
    <Big onClick={() => choose(null)}>{t('I can\'t tell')}</Big>
    <p className="text-base text-neutral-700">{t('"I can\'t tell" is a good answer when you\'re not sure. {0} finished.', done)}</p>
  </>
}
