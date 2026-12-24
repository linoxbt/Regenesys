import { useEffect, useRef, useState } from 'react'
import { paint, shape } from './sound'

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
    const c = canvas.current!      // kept here, because the last frame can come after the screen has changed
    let frame = 0
    function draw() {
      paint(c, levels, now.current())
      if (moving) frame = requestAnimationFrame(draw)
    }
    draw()
    addEventListener('resize', draw)
    return () => { cancelAnimationFrame(frame); removeEventListener('resize', draw) }
  }, [levels, moving])
  return <canvas ref={canvas} aria-hidden="true" className={`block w-full ${className}`} />
}
