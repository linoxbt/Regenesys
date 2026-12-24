import { useEffect, useRef, useState } from 'react'

export const BARS = 48
type Audio_ = typeof AudioContext
let ctx: AudioContext | null = null, tap: AnalyserNode | null = null

/** Watches how loud the microphone is, for drawing only. Recording works the same without it. */
export function watch(mic: MediaStream) {
  try {
    ctx = new (window.AudioContext || (window as unknown as { webkitAudioContext: Audio_ }).webkitAudioContext)()
    tap = ctx.createAnalyser()
    tap.fftSize = 1024
    ctx.createMediaStreamSource(mic).connect(tap)
  } catch { tap = null }
}
export function unwatch() { ctx?.close().catch(() => undefined); ctx = tap = null }

const heard = new Uint8Array(1024)
export function level(): number {
  if (!tap) return 0
  tap.getByteTimeDomainData(heard)
  let sum = 0
  for (const v of heard) sum += ((v - 128) / 128) ** 2
  return Math.min(1, Math.sqrt(Math.sqrt(sum / heard.length) * 3))
}

/** The shape of a finished recording: how loud each part is, and how long it lasts. */
async function shape(sound: Blob): Promise<{ levels: number[]; secs: number }> {
  const Offline = window.OfflineAudioContext || (window as unknown as { webkitOfflineAudioContext: typeof OfflineAudioContext }).webkitOfflineAudioContext
  const bytes = await sound.arrayBuffer()
  const audio = await new Promise<AudioBuffer>((ok, no) => { new Offline(1, 1, 44100).decodeAudioData(bytes, ok, no)?.catch(no) })
  const all = audio.getChannelData(0), step = Math.floor(all.length / BARS)
  const levels = Array.from({ length: BARS }, (_, b) => {
    let sum = 0
    for (let i = b * step; i < (b + 1) * step; i += 4) sum += all[i] ** 2
    return Math.sqrt(sum / (step / 4))
  })
  const top = Math.max(...levels, 1e-4)
  return { levels: levels.map(l => Math.sqrt(l / top)), secs: audio.duration }
}

export function usePlayer(sound: Blob | null, onPlayed?: () => void) {
  const audio = useRef<HTMLAudioElement | null>(null)
  const [on, setOn] = useState(false), [played, setPlayed] = useState(false), [broken, setBroken] = useState(false)
  const [seen, setSeen] = useState<{ levels: number[]; secs: number }>({ levels: [], secs: 0 })
  useEffect(() => {
    if (!sound) return
    let here = true
    const url = URL.createObjectURL(sound), a = audio.current = new Audio(url)
    a.onplay = () => { setOn(true); setPlayed(true) }
    a.onpause = a.onended = () => setOn(false)
    shape(sound).then(s => here && setSeen(s), () => undefined)       // no drawing if this phone can't decode it
    return () => { here = false; a.onpause = null; a.pause(); URL.revokeObjectURL(url) }
  }, [sound])
  function toggle() {
    const a = audio.current
    if (!a) return
    if (on) { a.pause(); a.currentTime = 0 } else a.play().then(onPlayed, () => setBroken(true))
  }
  const at = () => on && seen.secs ? Math.min(1, audio.current!.currentTime / seen.secs) : null
  return { on, played, broken, toggle, levels: seen.levels, at }
}

/** Bars for a voice. `at` says how far along we are, from 0 to 1, and is asked on every frame while `moving`. */
export function Wave({ levels, at, moving, className = 'h-16' }: { levels: number[]; at: () => number | null; moving: boolean; className?: string }) {
  const canvas = useRef<HTMLCanvasElement>(null), now = useRef(at)
  now.current = at
  useEffect(() => {
    const c = canvas.current!, g = c.getContext('2d')!, dpr = Math.min(devicePixelRatio || 1, 2)
    let frame = 0
    function draw() {
      const head = now.current(), w = c.clientWidth, h = c.clientHeight
      if (c.width !== Math.round(w * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr) }
      g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h)
      const gap = w / BARS, bar = Math.max(2, gap * .6)
      g.lineCap = 'round'; g.lineWidth = bar
      for (let i = 0; i < BARS; i++) {
        const x = gap * (i + .5), tall = (levels[i] ?? 0) * (h - bar) / 2
        g.strokeStyle = !tall ? '#5d665a' : head === null || i / BARS <= head ? '#ffb21a' : '#8d7440'
        g.beginPath(); g.moveTo(x, h / 2 - tall); g.lineTo(x, h / 2 + tall + .01); g.stroke()
      }
      if (head !== null) { g.fillStyle = '#f6f8f3'; g.fillRect(Math.min(head * w, w - 2), 0, 2, h) }
      if (moving) frame = requestAnimationFrame(draw)
    }
    draw()
    addEventListener('resize', draw)
    return () => { cancelAnimationFrame(frame); removeEventListener('resize', draw) }
  }, [levels, moving])
  return <canvas ref={canvas} aria-hidden="true" className={`block w-full ${className}`} />
}
