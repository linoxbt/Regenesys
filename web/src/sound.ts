// Everything about sound that isn't React: how loud the microphone is, the shape of a recording, and drawing both.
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
export async function shape(sound: Blob): Promise<{ levels: number[]; secs: number }> {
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

/** Draws a voice as bars. `head` is how far along we are, from 0 to 1, or null when nothing is playing. */
export function paint(c: HTMLCanvasElement, levels: number[], head: number | null, bars = BARS) {
  const g = c.getContext('2d')!, dpr = Math.min(devicePixelRatio || 1, 2), w = c.clientWidth, h = c.clientHeight
  if (c.width !== Math.round(w * dpr) || c.height !== Math.round(h * dpr)) { c.width = Math.round(w * dpr); c.height = Math.round(h * dpr) }
  g.setTransform(dpr, 0, 0, dpr, 0, 0); g.clearRect(0, 0, w, h)
  const gap = w / bars, bar = Math.max(2, gap * .6)
  g.lineCap = 'round'; g.lineWidth = bar
  for (let i = 0; i < bars; i++) {
    const x = gap * (i + .5), tall = (levels[i] ?? 0) * (h - bar) / 2
    g.strokeStyle = !tall ? '#5d665a' : head === null || i / bars <= head ? '#ffb21a' : '#8d7440'
    g.beginPath(); g.moveTo(x, h / 2 - tall); g.lineTo(x, h / 2 + tall + .01); g.stroke()
  }
  if (head !== null) { g.fillStyle = '#f6f8f3'; g.fillRect(Math.min(head * w, w - 2), 0, 2, h) }
}
