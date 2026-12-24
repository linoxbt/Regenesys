import { useEffect, useRef, useState } from 'react'
import { Offline, pause, post, sendClip, type SpeakTask } from './api'
import { drop, keep, kept } from './outbox'
import { Big, Pictures, Play, Problem, Small, Title } from './ui'
import { m, t } from './words'

const TYPES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']
const SPARE_S = 0.3    // encoders drop a little at the ends, and the server measures what's left
const TAP_MS = 400      // shorter than this is a tap, which records until the next tap
let mic: MediaStream | null = null

export function micOff() {
  mic?.getTracks().forEach(t => t.stop())
  mic = null
}

async function micOn() {
  if (mic?.active) return
  if (!navigator.mediaDevices || !window.MediaRecorder) throw new Error(m('This browser can\'t record. Please open your link in Chrome or Safari.'))
  try { mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } }) }
  catch (e) {
    throw new Error((e as Error).name === 'NotAllowedError'
      ? m('The microphone is blocked. Allow it for this page in your browser settings, then press the button again.')
      : m('We couldn\'t open the microphone. Close other apps that use it and try again.'))
  }
}

type Step = { is: 'loading' | 'mic' | 'ready' | 'recording' } | { is: 'review'; sound: ArrayBuffer; url: string } | { is: 'sending'; offline: boolean }

export function Speak({ task, language, done, next }: { task: SpeakTask; language: string; done: number; next: () => void }) {
  const [step, setStep] = useState<Step>({ is: 'loading' })
  const [problem, setProblem] = useState(''), [secs, setSecs] = useState(0)
  const rec = useRef<MediaRecorder | null>(null), pressed = useRef(0), alive = useRef(true)

  useEffect(() => {
    alive.current = true
    kept(task.task_id).then(s => s ? send(s) : setStep({ is: mic?.active ? 'ready' : 'mic' }))
    return () => { alive.current = false; if (rec.current?.state === 'recording') rec.current.stop() }
  }, [])

  function begin() {
    if (!mic?.active) { setStep({ is: 'mic' }); return }
    const type = TYPES.find(t => MediaRecorder.isTypeSupported(t)), parts: Blob[] = [], from = Date.now()
    const r = new MediaRecorder(mic, { ...(type && { mimeType: type }), audioBitsPerSecond: 48000 })
    const clock = setInterval(() => {
      const s = (Date.now() - from) / 1000
      setSecs(s)
      if (s >= task.max_s && r.state === 'recording') r.stop()
    }, 100)
    r.ondataavailable = e => { if (e.data.size) parts.push(e.data) }
    r.onstop = async () => {
      clearInterval(clock)
      if (!alive.current) return
      if (Date.now() - from < (task.min_s + SPARE_S) * 1000) {
        setProblem(m('That was too short. Keep going for at least {0} seconds.').replace('{0}', String(task.min_s)))
        setStep({ is: 'ready' })
        return
      }
      const blob = new Blob(parts, { type: r.mimeType })
      setStep({ is: 'review', sound: await blob.arrayBuffer(), url: URL.createObjectURL(blob) })
    }
    r.start(500)
    rec.current = r
    setSecs(0); setProblem(''); setStep({ is: 'recording' })
  }
  const stop = () => { if (rec.current?.state === 'recording') rec.current.stop() }

  function down() {
    if (step.is === 'recording') { stop(); pressed.current = 0 } else { pressed.current = Date.now(); begin() }
  }
  function up() { if (pressed.current && Date.now() - pressed.current > TAP_MS) stop() }

  async function send(sound: ArrayBuffer) {
    setProblem(''); setStep({ is: 'sending', offline: false })
    await keep(task.task_id, sound)
    for (let wait = 1500; alive.current; wait = Math.min(wait * 1.6, 15000)) {
      try { await sendClip(task.task_id, sound); await drop(task.task_id); next(); return }
      catch (e) {
        if (!(e instanceof Offline)) {
          await drop(task.task_id)
          setProblem((e as Error).message); setStep({ is: mic?.active ? 'ready' : 'mic' })
          return
        }
        setStep({ is: 'sending', offline: true })
        await Promise.race([pause(wait), new Promise(r => addEventListener('online', r, { once: true }))])
      }
    }
  }

  async function again(reason: string, url: string) {
    URL.revokeObjectURL(url); setStep({ is: 'ready' })
    post('redo', { task_id: task.task_id, reason }).catch(() => undefined)
  }

  if (step.is === 'loading') return <p>{t('Loading…')}</p>
  if (step.is === 'mic') return <>
    <Title>{t('Turn on the microphone')}</Title>
    <p>{t('Your browser will ask. Choose "Allow".')}</p>
    <Problem>{problem}</Problem>
    <Big look="main" onClick={() => micOn().then(() => { setProblem(''); setStep({ is: 'ready' }) }, e => setProblem(e.message))}>{t('Turn on')}</Big>
  </>
  if (step.is === 'sending') return <>
    <Title>{step.offline ? t('Saved on this phone') : t('Sending…')}</Title>
    <p role="status">{step.offline ? t('There\'s no connection. It will send by itself when you\'re back online. You can close this page and open your link again later.') : t('This takes a few seconds.')}</p>
  </>
  if (step.is === 'review') return <>
    <Title>{t('Listen, then send it')}</Title>
    <Play src={step.url} label={t('Play my recording')} />
    <Big look="main" onClick={() => { URL.revokeObjectURL(step.url); send(step.sound) }}>{t('Send')}</Big>
    <p>{t('Something wrong with it?')}</p>
    <div className="grid grid-cols-3 gap-2 text-base">
      {([['noise', t('Noise')], ['interrupted', t('Interrupted')], ['mistake', t('Mistake')]]).map(([r, label]) => <button key={r} type="button" onClick={() => again(r, step.url)}
        className="min-h-14 rounded-xl border-2 border-neutral-500 ">{label}</button>)}
    </div>
  </>
  const live = step.is === 'recording'
  return <>
    <Title>{t('Describe the glowing picture in {0}', language)}</Title>
    <Pictures svgs={task.pictures} target={task.target} />
    <Problem>{problem}</Problem>
    <Big look={live ? 'main' : 'record'} className="min-h-24 touch-none select-none" aria-pressed={live}
      onPointerDown={e => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); down() }} onPointerUp={up} onPointerCancel={up}
      onContextMenu={e => e.preventDefault()}
      onKeyDown={e => { if (!e.repeat && (e.key === ' ' || e.key === 'Enter')) { e.preventDefault(); live ? stop() : begin() } }}>
      {!live ? t('Hold and speak') : '● ' + (secs < task.min_s + SPARE_S ? t('{0} seconds. Keep going', Math.floor(secs)) : t('{0} seconds. Let go to finish', Math.floor(secs)))}
    </Big>
    <p className="text-base text-neutral-700">{t('Speak for {0} to {1} seconds. Say enough that a stranger could find it. You can also tap once to start and once to stop.', task.min_s, task.max_s)}</p>
    {!live && <div className="flex justify-between text-base"><span className="py-3">{t('{0} sent', done)}</span>
      <Small onClick={() => post('skip', { task_id: task.task_id }).then(next, e => setProblem(e.message))}>{t('I don\'t have a word for this')}</Small></div>}
  </>
}
