import { useEffect, useRef, useState } from 'react'
import { getSound, post, type Task } from './api'
import { Big, Pictures, Play, Problem, Small, Title } from './ui'

export function Listen({ task, language, done, next }: { task: Task; language: string; done: number; next: () => void }) {
  const [src, setSrc] = useState(''), [heard, setHeard] = useState(false), [problem, setProblem] = useState('')
  const [pick, setPick] = useState<number | null | undefined>(undefined), [busy, setBusy] = useState(false)
  const from = useRef(Date.now()), [turn, setTurn] = useState(0)

  useEffect(() => {
    let url = ''
    getSound('sound/' + task.task_id).then(u => { setSrc(url = u); setProblem('') }, e => setProblem(e.message))
    return () => URL.revokeObjectURL(url)
  }, [turn])

  const choose = (i: number | null) => heard ? (setProblem(''), setPick(i)) : setProblem('Please play the recording first.')

  async function answer(language_ok: string) {
    setBusy(true); setProblem('')
    try {
      await post('answer', { task_id: task.task_id, pick, language_ok, answer_ms: Math.min(Date.now() - from.current, 86_400_000) })
      next()
    } catch (e) { setProblem((e as Error).message); setBusy(false) }
  }

  if (pick !== undefined) return <>
    <Title>Was that {language}?</Title>
    <Big disabled={busy} onClick={() => answer('yes')}>Yes</Big>
    <Big disabled={busy} onClick={() => answer('mixed')}>Mixed with another language</Big>
    <Big disabled={busy} onClick={() => answer('no')}>No</Big>
    <Problem>{problem}</Problem>
    <Small disabled={busy} onClick={() => { setPick(undefined); setProblem('') }}>Go back to the pictures</Small>
  </>
  return <>
    <Title>Which picture do they mean?</Title>
    {src ? <Play src={src} label="Play" onPlayed={() => setHeard(true)} /> : !problem && <p>Loading the recording…</p>}
    <Problem>{problem}</Problem>
    {!src && problem && <Big onClick={() => { setProblem(''); setTurn(turn + 1) }}>Try again</Big>}
    <Pictures svgs={task.pictures} onPick={choose} />
    <Big onClick={() => choose(null)}>I can't tell</Big>
    <p className="text-base text-neutral-700">"I can't tell" is a good answer when you're not sure. {done} finished.</p>
  </>
}
