import { useEffect, useRef, useState } from 'react'
import { Offline, pause, post, sendClip, type SpeakTask } from './api'
import { drop, keep, kept } from './outbox'
import { BARS, level, unwatch, watch } from './sound'
import { Big, Icon, picture, Pictures, Player, Problem, Quiet, Small, smoothly, Title } from './ui'
import { Wave } from './wave'
import { m, t } from './words'

const TYPES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']
const SPARE_S = 0.3    // encoders drop a little at the ends, and the server measures what's left
const TAP_MS = 400      // shorter than this is a tap, which records until the next tap
let mic: MediaStream | null = null

export function micOff() {
  mic?.getTracks().forEach(t => t.stop())
  mic = null
  unwatch()
}

async function micOn() {
  if (mic?.active) return
  if (!navigator.mediaDevices || !window.MediaRecorder) throw new Error(m('This browser can\'t record. Please open your link in Chrome or Safari.'))
  try { mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } }); watch(mic) }
  catch (e) {
    throw new Error((e as Error).name === 'NotAllowedError'
      ? m('The microphone is blocked. Allow it for this page in your browser settings, then press the button again.')
      : m('We couldn\'t open the microphone. Close other apps that use it and try again.'))
  }
}

type Step = { is: 'loading' | 'mic' | 'ready' | 'recording' } | { is: 'review'; sound: Blob } | { is: 'sending'; offline: boolean }

export function Speak({ task, language, done, next }: { task: SpeakTask; language: string; done: number; next: () => void }) {
  const [step, setStep] = useState<Step>({ is: 'loading' })
  const [problem, setProblem] = useState(''), [secs, setSecs] = useState(0), [heard, setHeard] = useState(false)
  const rec = useRef<MediaRecorder | null>(null), pressed = useRef(0), alive = useRef(true)
  const levels = useRef<number[]>([]), began = useRef(0), box = useRef<HTMLDivElement>(null)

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
    r.onstop = () => {
      clearInterval(clock)
      if (!alive.current) return
      if (Date.now() - from < (task.min_s + SPARE_S) * 1000) {
        setProblem(m('That was too short. Keep going for at least {0} seconds.').replace('{0}', String(task.min_s)))
        setStep({ is: 'ready' })
        return
      }
      setHeard(false); smoothly(() => setStep({ is: 'review', sound: new Blob(parts, { type: r.mimeType }) }))
    }
    r.start(500)
    rec.current = r; levels.current = []; began.current = from
    setSecs(0); setProblem(''); setStep({ is: 'recording' })
  }
  /** Runs on every frame while recording: draws the voice so far and makes the key and the picture glow with it. */
  function voice() {
    const far = Math.min(1, (Date.now() - began.current) / 1000 / task.max_s), bar = Math.min(BARS - 1, Math.floor(far * BARS)), loud = level()
    levels.current[bar] = Math.max(levels.current[bar] ?? 0.04, loud)
    box.current?.style.setProperty('--level', loud.toFixed(2))
    return far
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

  function again(reason: string) {
    smoothly(() => setStep({ is: 'ready' }))
    post('redo', { task_id: task.task_id, reason }).catch(() => undefined)
  }

  if (step.is === 'loading') return <Quiet><p>{t('Loading…')}</p></Quiet>
  if (step.is === 'mic') return <>
    <Title>{t('Turn on the microphone')}</Title>
    <p>{t('Your browser will ask. Choose "Allow".')}</p>
    <Problem>{problem}</Problem>
    <Big look="main" onClick={() => micOn().then(() => { setProblem(''); setStep({ is: 'ready' }) }, e => setProblem(e.message))}>{t('Turn on')}</Big>
  </>
  if (step.is === 'sending') return <Quiet still={step.offline}>
    <Title>{step.offline ? t('Saved on this phone') : t('Sending…')}</Title>
    <p role="status">{step.offline ? t('There\'s no connection. It will send by itself when you\'re back online. You can close this page and open your link again later.') : t('This takes a few seconds.')}</p>
  </Quiet>
  if (step.is === 'review') return <>
    <Title>{t('Listen, then send it')}</Title>
    <img src={picture(task.pictures[task.target])} alt={t('Picture {0}, the one to describe', task.target + 1)} style={{ viewTransitionName: 'chosen' }} className="mx-auto aspect-square w-3/5 max-w-60 rounded-2xl" />
    <div className="deck">
      <Player sound={step.sound} label={t('Play my recording')} onPlayed={() => setHeard(true)} />
      <Big look={heard ? 'main' : 'plain'} onClick={() => step.sound.arrayBuffer().then(send)}>{t('Send')}</Big>
    </div>
    <p>{t('Something wrong with it?')}</p>
    <div className="grid grid-cols-3 gap-2">
      {([['noise', t('Noise')], ['interrupted', t('Interrupted')], ['mistake', t('Mistake')]]).map(([r, label]) =>
        <button key={r} type="button" onClick={() => again(r)} className="min-h-14 rounded-xl border-2 border-line px-1 text-base font-medium active:bg-panel">{label}</button>)}
    </div>
  </>
  const live = step.is === 'recording'
  return <div ref={box} className="flex flex-col gap-4">
    <Title>{t('Describe the glowing picture in {0}', language)}</Title>
    <Pictures svgs={task.pictures} target={task.target} />
    <div className="deck">
      <Dial problem={problem} min={task.min_s} max={task.max_s} levels={levels.current} voice={live ? voice : () => null} live={live} />
      <Big look="main" className={`min-h-20 touch-none select-none ${live ? 'key-down key-live' : ''}`} aria-pressed={live}
        onPointerDown={e => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); down() }} onPointerUp={up} onPointerCancel={up}
        onContextMenu={e => e.preventDefault()}
        onKeyDown={e => { if (!e.repeat && (e.key === ' ' || e.key === 'Enter')) { e.preventDefault(); live ? stop() : begin() } }}>
        <Icon is={live ? 'stop' : 'record'} />
        {!live ? t('Hold and speak') : secs < task.min_s + SPARE_S ? t('{0} seconds. Keep going', Math.floor(secs)) : t('{0} seconds. Let go to finish', Math.floor(secs))}
      </Big>
    </div>
    <p className="text-base text-soft">{t('Speak for {0} to {1} seconds. Say enough that a stranger could find it. You can also tap once to start and once to stop.', task.min_s, task.max_s)}</p>
    {!live && <div className="flex items-center justify-between gap-4 text-base"><span className="whitespace-nowrap font-medium">{t('{0} sent', done)}</span>
      <Small className="text-right" onClick={() => post('skip', { task_id: task.task_id }).then(next, e => setProblem(e.message))}>{t('I don\'t have a word for this')}</Small></div>}
  </div>
}

/** The voice fills the dial from left to right. Once it reaches the gold line it's long enough to send. */
function Dial({ problem, min, max, levels, voice, live }: { problem: string; min: number; max: number; levels: number[]; voice: () => number | null; live: boolean }) {
  // A problem shows on this screen, so the button below never moves from under a finger
  return <div className="display grid items-center">
    {problem && <p role="alert" className="enter z-1 col-start-1 row-start-1 font-medium">{t(problem)}</p>}
    <div aria-hidden="true" className={`col-start-1 row-start-1 ${problem ? 'invisible' : ''}`}>
    <Wave levels={levels} at={voice} moving={live} />
    <div className="relative mt-2 h-1 rounded-full bg-[#5d665a]"><div className="absolute inset-y-0 right-0 rounded-full bg-voice" style={{ left: `${min / max * 100}%` }} /></div>
    <div className="relative mt-1.5 h-4 font-dial text-xs"><span>0</span>
      <span className="absolute -translate-x-1/2" style={{ left: `${min / max * 100}%` }}>{min}</span><span className="absolute right-0">{max}</span></div>
    </div>
  </div>
}
