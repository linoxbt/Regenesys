import { paint } from '../sound'

const EACH = 9          // pixels per bar
const calm = () => matchMedia('(prefers-reduced-motion: reduce)').matches

export type Tape = { voice: (far: number, loud: number) => void; play: (far: number | null) => void; clear: () => void }

/** The line across the first screen. It's flat until the visitor speaks, because we have no real voice to show yet. */
export function tape(c: HTMLCanvasElement): Tape {
  let levels: number[] = [], head: number | null = null
  const bars = () => Math.max(24, Math.floor(c.clientWidth / EACH))
  const draw = () => paint(c, levels, head, bars())
  const clear = () => { levels = []; head = null; draw() }
  addEventListener('resize', draw)
  draw()
  if (!calm()) {          // once, as the page opens: the playhead runs along the empty tape
    const from = performance.now()
    const run = (now: number) => {
      if (levels.length) return
      const t = Math.min(1, (now - from) / 1500)
      head = t < 1 ? 1 - (1 - t) ** 3 : null
      draw()
      if (t < 1) requestAnimationFrame(run)
    }
    requestAnimationFrame(run)
  }
  return {
    voice(far, loud) { const i = Math.min(bars() - 1, Math.floor(far * bars())); for (let b = i; b >= 0 && levels[b] === undefined; b--) levels[b] = loud; levels[i] = Math.max(levels[i], loud); head = null; draw() },
    play(far) { head = far; draw() },
    clear,
  }
}

/** An empty display. */
export function still(c: HTMLCanvasElement) {
  const draw = () => paint(c, [], null)
  draw(); addEventListener('resize', draw)
}
