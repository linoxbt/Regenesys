// A practice round for two people on one phone. The recording is a Blob in this page's memory: nothing here talks to a server.
import { BARS, level, paint, unwatch, watch } from '../sound'
import type { Tape } from './tape'

const ROUNDS = 8, MIN_S = 2, MAX_S = 20, TAP_MS = 400
const TYPES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']
const PLAY = '<svg viewBox="0 0 24 24" aria-hidden="true" class="size-6 fill-current"><path d="M7 4.5v15a1 1 0 0 0 1.5.9l12-7.5a1 1 0 0 0 0-1.8l-12-7.5A1 1 0 0 0 7 4.5z"/></svg>'
const STOP = '<svg viewBox="0 0 24 24" aria-hidden="true" class="size-6 fill-current"><rect x="5" y="5" width="14" height="14" rx="2.5"/></svg>'
const DOT = '<svg viewBox="0 0 24 24" aria-hidden="true" class="size-6 fill-current"><circle cx="12" cy="12" r="8"/></svg>'

const any = (n: number) => crypto.getRandomValues(new Uint32Array(1))[0] % n
function mixed(): number[] {
  const a = [0, 1, 2, 3, 4, 5]
  for (let i = 5; i > 0; i--) { const j = any(i + 1); [a[i], a[j]] = [a[j], a[i]] }
  return a
}

export function game(root: HTMLElement, tape?: Tape) {
  let round = any(ROUNDS), target = any(6), order = mixed(), right = 0, played = 0
  let mic: MediaStream | null = null, sound: Blob | null = null, levels: number[] = [], secs = 0
  const src = (i: number) => `/pictures/${round}-${i}.svg`
  const micOff = () => { mic?.getTracks().forEach(t => t.stop()); mic = null; unwatch() }
  addEventListener('pagehide', micOff)

  /** Every string here is ours, so it's safe as HTML. */
  function show(html: string, first = false) {
    root.innerHTML = `<div class="stage enter">${html}</div>`
    const h = root.querySelector('h2')!
    h.tabIndex = -1
    if (!first) {
      h.focus({ preventScroll: true })
      if (root.getBoundingClientRect().top < 0) root.scrollIntoView({ block: 'start' })
    }
  }
  const $ = <T extends Element = HTMLButtonElement>(s: string) => root.querySelector<T>(s)!
  const say = (problem: string) => { const p = $<HTMLElement>('.oops'); p.textContent = problem; p.hidden = !problem }

  function describe(first = false, micOn = false) {
    sound = null; levels = []; tape?.clear()
    show(`<h2>${micOn ? 'Describe the glowing picture' : 'Can you say which one glows?'}</h2>
      <p class="soft">Describe it in any language, so that someone who can't see your screen could find it.</p>
      <div class="shown">${[0, 1, 2, 3, 4, 5].map(i => `<img src="${src(i)}" width="300" height="300" alt="Picture ${i + 1}${i === target ? ', the one to describe' : ''}"${i === target ? ' class="glow"' : ''}>`).join('')}</div>
      <div class="keys"><p class="oops" role="alert" hidden></p>
        <div class="display"><canvas class="block h-12 w-full" aria-hidden="true"></canvas></div>
        <button type="button" class="key key-main rec touch-none select-none">${DOT}<span>${micOn ? 'Hold and speak' : 'Turn on the microphone'}</span></button>
        <button type="button" class="quiet aloud">No microphone? Just say it out loud</button></div>`, first)
    const canvas = $<HTMLCanvasElement>('canvas'), key = $('.rec')
    paint(canvas, [], null)
    $('.aloud').onclick = () => { micOff(); pass() }
    if (!micOn) { key.onclick = turnOn; return }

    let rec: MediaRecorder | null = null, pressed = 0
    const live = () => rec?.state === 'recording', stop = () => { if (live()) rec!.stop() }
    function begin() {
      if (!mic?.active) { describe(false); return }
      const type = TYPES.find(t => MediaRecorder.isTypeSupported(t)), parts: Blob[] = [], from = Date.now()
      const r = rec = new MediaRecorder(mic, type ? { mimeType: type } : {})
      levels = []; tape?.clear(); say('')
      r.ondataavailable = e => { if (e.data.size) parts.push(e.data) }
      r.onstop = () => {
        secs = (Date.now() - from) / 1000
        if (!key.isConnected) return
        root.style.removeProperty('--level'); key.classList.remove('key-down', 'key-live'); key.setAttribute('aria-pressed', 'false')
        if (secs < MIN_S) { key.innerHTML = DOT + '<span>Hold and speak</span>'; say('That was too short. Hold the button while you speak.'); return }
        sound = new Blob(parts, { type: r.mimeType }); micOff(); pass()
      }
      r.start()
      key.classList.add('key-down', 'key-live'); key.setAttribute('aria-pressed', 'true'); key.innerHTML = STOP + '<span></span>'
      const frame = () => {
        if (!live() || !key.isConnected) return
        const s = (Date.now() - from) / 1000, far = Math.min(1, s / MAX_S), loud = level(), i = Math.min(BARS - 1, Math.floor(far * BARS))
        levels[i] = Math.max(levels[i] ?? .04, loud); paint(canvas, levels, far); tape?.voice(far, Math.max(.04, loud))
        root.style.setProperty('--level', loud.toFixed(2))
        key.querySelector('span')!.textContent = `${Math.floor(s)} seconds. Let go to finish`
        s >= MAX_S ? stop() : requestAnimationFrame(frame)
      }
      frame()
    }
    key.setAttribute('aria-pressed', 'false')
    key.onpointerdown = e => { e.preventDefault(); try { key.setPointerCapture(e.pointerId) } catch { /* the finger has already gone */ } if (live()) { stop(); pressed = 0 } else { pressed = Date.now(); begin() } }
    key.onpointerup = key.onpointercancel = () => { if (pressed && Date.now() - pressed > TAP_MS) stop() }
    key.oncontextmenu = e => e.preventDefault()
    key.onkeydown = e => { if (!e.repeat && (e.key === ' ' || e.key === 'Enter')) { e.preventDefault(); live() ? stop() : begin() } }
  }

  async function turnOn() {
    if (!navigator.mediaDevices || !window.MediaRecorder) return say('This browser can\'t record. Say it out loud instead, or try Chrome or Safari.')
    try { mic = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } }); watch(mic); describe(false, true) }
    catch { say('We couldn\'t use the microphone. Allow it in your browser, or just say it out loud.') }
  }

  function pass() {
    show(`<h2>Now pass it on</h2><p class="soft">Give the screen to someone who understands you and hasn't seen the pictures. Don't help them.</p>
      <div class="keys"><button type="button" class="key key-main">I'm the listener</button></div>`)
    $('.key').onclick = listen
  }

  function listen() {
    order = mixed()
    show(`<h2>Which picture ${sound ? 'do they mean' : 'did they describe'}?</h2>
      <div class="choose">${order.map((i, n) => `<button type="button" data-i="${i}"><img src="${src(i)}" width="300" height="300" alt="Picture ${n + 1}"></button>`).join('')}</div>
      <div class="keys"><p class="oops" role="alert" hidden></p>${sound ? `<div class="display"><canvas class="block h-12 w-full" aria-hidden="true"></canvas></div>
        <div class="two-keys"><button type="button" class="key key-main hear">${PLAY}<span>Play</span></button><button type="button" class="key key-plain unsure">I can't tell</button></div>`
        : '<button type="button" class="key key-plain unsure">I can\'t tell</button>'}</div>`)
    let heard = !sound, audio: HTMLAudioElement | null = null, url = ''
    const pick = (i: number | null) => {
      if (!heard) return say('Please play the recording first.')
      audio?.pause(); if (url) URL.revokeObjectURL(url)
      result(i)
    }
    root.querySelectorAll<HTMLButtonElement>('[data-i]').forEach(b => { b.onclick = () => pick(+b.dataset.i!) })
    $('.unsure').onclick = () => pick(null)
    if (!sound) return
    const canvas = $<HTMLCanvasElement>('canvas'), key = $('.hear'), a = audio = new Audio(url = URL.createObjectURL(sound))
    paint(canvas, levels, null); tape?.play(null)
    const far = () => Math.min(1, a.currentTime / MAX_S)
    const frame = () => { if (a.paused || !canvas.isConnected) return; paint(canvas, levels, far()); tape?.play(far()); requestAnimationFrame(frame) }
    a.onplay = () => { heard = true; say(''); key.innerHTML = STOP + '<span>Stop</span>'; key.classList.replace('key-main', 'key-plain'); frame() }
    a.onpause = a.onended = () => { if (canvas.isConnected) { key.innerHTML = PLAY + '<span>Play again</span>'; paint(canvas, levels, null) } tape?.play(null) }
    key.onclick = () => { if (a.paused) a.play().catch(() => say('This browser couldn\'t play the sound.')); else { a.pause(); a.currentTime = 0 } }
  }

  function result(i: number | null) {
    played++
    const ok = i === target
    if (ok) right++
    const pic = (n: number, label: string) => `<figure><img class="w-full rounded-2xl" src="${src(n)}" width="300" height="300" alt=""><figcaption>${label}</figcaption></figure>`
    show(`<h2>${ok ? 'That\'s the one' : i === null ? 'They meant this one' : 'Not that one'}</h2>
      <p class="soft">${ok ? 'The words carried the meaning. In a real round, four of five strangers have to manage it.'
        : i === null ? '"I can\'t tell" is an honest answer. It costs a listener nothing, and a wrong guess does.'
        : 'In a real round one miss is fine. With two, the clip doesn\'t count.'}</p>
      <div class="both">${ok || i === null ? pic(target, 'Described') : pic(target, 'Described') + pic(i, 'Picked')}</div>
      <div class="keys"><p><b>${right} of ${played} right.</b> Someone guessing gets about 1 in 6.</p><button type="button" class="key key-main">Swap and go again</button></div>`)
    round = (round + 1 + any(ROUNDS - 1)) % ROUNDS; target = any(6)
    $('.key').onclick = () => describe()
  }

  describe(true)
}
