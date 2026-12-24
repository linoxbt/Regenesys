import { useEffect, useRef, useState } from 'react'
import { Offline, pause, post, Refused, sendClip, type SpeakTask } from './api'
import { drop, inHand, keep, kept } from './outbox'
import { BARS, level, unwatch, watch } from './sound'
import { Big, Display, Icon, picture, Pictures, Player, Problem, Quiet, Small, smoothly, Title } from './ui'
import { Wave } from './wave'
import { m, t } from './words'

const TYPES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']
const SPARE_S = 0.3    // encoders drop a little at the ends, and the server measures what's left
const TAP_MS = 400      // shorter than this is a tap, which records until the next tap
let mic: MediaStream | null = null, asked = 0, allowed = false     // allowed once on this page, so it can open again without asking

export function micOff() {
  asked++                 // a permission given after they've left turns nothing on
  mic?.getTracks().forEach(t => t.stop())
  mic = null
  unwatch()
}

async function micOn() {
  if (mic?.active) return
  if (!navigator.mediaDevices || !window.MediaRecorder) throw new Error(m('This browser can\'t record. Please open your link in Chrome or Safari.'))
  const mine = ++asked
  let got: MediaStream
  try { got = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } }) }
  catch (e) {
    throw new Error((e as Error).name === 'NotAllowedError'
      ? m('The microphone is blocked. Allow it for this page in your browser settings, then press the button again.')
      : m('We couldn\'t open the microphone. Close other apps that use it and try again.'))
  }
  if (mine !== asked) return got.getTracks().forEach(t => t.stop())
  mic = got; allowed = true
  watch(mic)
}

const fresh = (): Step => ({ is: allowed ? 'ready' : 'mic' })
type Step = { is: 'loading' | 'mic' | 'ready' | 'recording' } | { is: 'review'; sound: Blob } | { is: 'sending'; problem: string; saved: boolean }

export function Speak({ task, language, done, next }: { task: SpeakTask; language: string; done: number; next: (late?: boolean) => void }) {
  const [step, setStep] = useState<Step>({ is: 'loading' })
  const [problem, setProblem] = useState(''), [secs, setSecs] = useState(0), [heard, setHeard] = useState(false)
  const rec = useRef<MediaRecorder | null>(null), pressed = useRef(0), alive = useRef(true)
  const [busy, setBusy] = useState(false), [listening, setListening] = useState(!!mic?.active), sending = useRef(false), touched = useRef(0)
  const levels = useRef<number[]>([]), began = useRef(0), box = useRef<HTMLDivElement>(null)

  useEffect(() => {
    alive.current = true
    kept(task.task_id).then(k => {
      if (!alive.current) return
      if (!k) setStep(fresh())
      else if (k.sent) send(new Blob([k.sound], { type: k.type }))
      else setStep({ is: 'review', sound: new Blob([k.sound], { type: k.type }) })
    })
    return () => { alive.current = false; if (rec.current?.state === 'recording') rec.current.stop() }
  }, [])

  /** The microphone is on only while this screen is ready to record. Not while they listen back, wait, or look at something else. */
  useEffect(() => {
    if (step.is === 'recording') return
    if (step.is !== 'ready') { micOff(); setListening(false); return }
    const open = () => { if (!document.hidden) micOn().then(() => { if (alive.current) setListening(!!mic?.active) }, e => { if (alive.current) { setProblem(e.message); setStep({ is: 'mic' }) } }) }
    const seen = () => document.hidden ? setListening(false) : open()
    open()
    document.addEventListener('visibilitychange', seen)
    return () => document.removeEventListener('visibilitychange', seen)
  }, [step.is])

  function begin() {
    if (!mic?.active) return
    const type = TYPES.find(t => MediaRecorder.isTypeSupported(t)), parts: Blob[] = [], from = Date.now()
    let r: MediaRecorder
    try { r = new MediaRecorder(mic, { ...(type && { mimeType: type }), audioBitsPerSecond: 48000 }); r.start(500) }
    catch { micOff(); setProblem(m('We couldn\'t open the microphone. Close other apps that use it and try again.')); setStep({ is: 'mic' }); return }
    const clock = setInterval(() => {
      const s = (Date.now() - from) / 1000
      setSecs(s)
      if ((s >= task.max_s || document.querySelector('dialog[open]')) && r.state === 'recording') r.stop()
    }, 100)
    r.ondataavailable = e => { if (e.data.size) parts.push(e.data) }
    r.onstop = () => {
      clearInterval(clock)
      const long = Date.now() - from >= (task.min_s + SPARE_S) * 1000, sound = new Blob(parts, { type: r.mimeType })
      if (long) keep(task.task_id, sound, false)      // so a closed page or the Back button doesn't lose it
      if (!alive.current) return
      if (!long) {
        setProblem(m('Too short. Speak for at least {0} seconds.').replace('{0}', String(task.min_s)))
        setStep({ is: 'ready' })
        return
      }
      setHeard(false); smoothly(() => setStep({ is: 'review', sound }))
    }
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
  function up() { touched.current = Date.now(); if (pressed.current && Date.now() - pressed.current > TAP_MS) stop() }
  /** A finger is handled above. This is the keyboard, or a screen reader or voice control pressing the button. */
  function press() { if (Date.now() - touched.current > 700) { pressed.current = 0; live ? stop() : begin() } }

  async function send(sound: Blob) {
    if (sending.current) return
    sending.current = true
    if (inHand.has(task.task_id)) {       // the app found it first, as it opened, and is sending it already
      setStep({ is: 'sending', problem: '', saved: true })
      while (inHand.has(task.task_id)) await new Promise(r => setTimeout(r, 150))
      if (!await kept(task.task_id)) {    // gone, or refused for good. The app says which, and brings the next picture if there is one
        setTimeout(() => { sending.current = false; if (alive.current) setStep(fresh()) }, 1500)
        return
      }
    }
    inHand.add(task.task_id)
    try { await trySending(sound) } finally { inHand.delete(task.task_id) }
  }
  async function trySending(sound: Blob) {
    setProblem(''); setStep({ is: 'sending', problem: '', saved: true })
    const saved = await keep(task.task_id, sound, true)
    for (let wait = 1500; alive.current; wait = Math.min(wait * 1.6, 15000)) {
      try {
        const { counted } = await sendClip(task.task_id, sound)
        await drop(task.task_id)
        next(counted === false)
        return
      } catch (e) {
        if (!(e instanceof Offline)) {
          sending.current = false
          setProblem((e as Error).message)
          // Only the server saying "record it again" throws a recording away. After any other no, it's still here to send.
          if (e instanceof Refused && e.recordAgain) { await drop(task.task_id); setStep(fresh()) }
          else setStep({ is: 'review', sound })
          return
        }
        setStep({ is: 'sending', problem: e.message, saved })
        await Promise.race([pause(wait), new Promise(r => addEventListener('online', r, { once: true }))])
      }
    }
  }

  function again(reason: string) {
    drop(task.task_id)
    setProblem('')
    smoothly(() => setStep(fresh()))
    post('redo', { task_id: task.task_id, reason }).catch(() => undefined)
  }
  function skip() {
    setBusy(true)
    post('skip', { task_id: task.task_id }).then(() => next(), e => { setBusy(false); setProblem(e.message) })
  }

  if (step.is === 'loading') return <Quiet><p>{t('Loading…')}</p></Quiet>
  if (step.is === 'mic') return <>
    <Title>{t('Turn on the microphone')}</Title>
    <p>{t('Choose "Allow" when your browser asks.')}</p>
    <Problem>{problem}</Problem>
    <Big look="main" onClick={() => micOn().then(() => { if (alive.current && mic?.active) { setProblem(''); setStep({ is: 'ready' }) } }, e => setProblem(e.message))}>{t('Turn on')}</Big>
  </>
  if (step.is === 'sending') return <Quiet still={!!step.problem}>
    <Title key={String(!!step.problem)}>{!step.problem ? t('Sending…') : step.saved ? t('Saved on this phone') : t('Not sent yet')}</Title>
    {step.problem && <p role="status">{step.saved ? t('It sends by itself when you\'re online with this page open.') : t('This browser can\'t save it. Keep this page open until it\'s sent.')}</p>}
    {step.problem && <p className="text-soft">{t(step.problem)}</p>}
  </Quiet>
  if (step.is === 'review') return <div className="work work-speak">
    <Title>{t('Listen, then send it')}</Title>
    <img src={picture(task.pictures[task.target])} alt={t('Picture {0}, the one to describe', task.target + 1)} style={{ viewTransitionName: 'chosen' }} className="fit-one mx-auto aspect-square rounded-2xl" />
    <div className="side-by"><div className="deck">
      <Player sound={step.sound} label={t('Play my recording')} onPlayed={() => setHeard(true)} />
      <Problem>{problem}</Problem>
      <Big look={heard ? 'main' : 'plain'} onClick={() => send(step.sound)}>{t('Send')}</Big>
    </div>
    <p id="again" className="font-medium">{t('Record again')}</p>
    <div role="group" aria-labelledby="again" className="grid grid-cols-3 gap-2">
      {([['noise', t('Noise')], ['interrupted', t('Interrupted')], ['mistake', t('Mistake')]]).map(([r, label]) =>
        <button key={r} type="button" onClick={() => again(r)} className="min-h-14 rounded-xl border-2 border-line px-1 text-sm font-medium active:bg-panel">{label}</button>)}
    </div></div>
  </div>
  const live = step.is === 'recording'
  return <div ref={box} className="work work-speak">
    <Title>{t('Describe the glowing picture in {0}', language)}</Title>
    <Pictures svgs={task.pictures} target={task.target} />
    <div className="side-by"><div className="deck">
      <Dial problem={problem} min={task.min_s} max={task.max_s} levels={levels.current} voice={live ? voice : () => null} live={live} />
      <Big look="main" className={`min-h-20 touch-none select-none ${live ? 'key-down key-live' : ''}`} aria-pressed={live} disabled={!live && !listening}
        onPointerDown={e => { e.preventDefault(); e.currentTarget.setPointerCapture(e.pointerId); down() }} onPointerUp={up} onPointerCancel={up}
        onContextMenu={e => e.preventDefault()}
        onKeyDown={e => { if (e.repeat) e.preventDefault() }} onClick={press}>
        <Icon is={live ? 'stop' : 'record'} />
        {!live ? listening ? t('Hold and speak') : t('Loading…') : secs < task.min_s + SPARE_S ? t('{0} s. Keep going', Math.floor(secs)) : t('{0} s. Let go to finish', Math.floor(secs))}
      </Big>
    </div>
    {!live && <div className="flex items-center justify-between gap-4 text-sm"><span className="whitespace-nowrap font-medium">{t('{0} sent', done)}</span>
      <Small className="text-right" disabled={busy} onClick={skip}>{t('No word for this')}</Small></div>}
    </div>
  </div>
}

/** The voice fills the dial from left to right. Once it reaches the gold line it's long enough to send. */
function Dial({ problem, min, max, levels, voice, live }: { problem: string; min: number; max: number; levels: number[]; voice: () => number | null; live: boolean }) {
  return <Display problem={problem}><div aria-hidden="true">
    <Wave levels={levels} at={voice} moving={live} className="h-14 lg:h-[clamp(5rem,24vh,16rem)]" />
    <div className="relative mt-2 h-1 rounded-full bg-[#5d665a]"><div className="absolute inset-y-0 right-0 rounded-full bg-voice" style={{ left: `${min / max * 100}%` }} /></div>
    <div className="relative mt-1.5 h-4 font-dial text-xs"><span>0</span>
      <span className="absolute -translate-x-1/2" style={{ left: `${min / max * 100}%` }}>{min}</span><span className="absolute right-0">{max}</span></div>
  </div></Display>
}
