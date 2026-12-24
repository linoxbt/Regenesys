// A practice round for two people on one phone. The recording is a Blob in this page's memory: nothing here talks to a server.
import { BARS, level, paint, unwatch, watch } from '../sound'
import { describing, DOT, FIRST, MARK, PLAY, SCREEN, stage, STOP, t } from './stage'
import type { Tape } from './tape'

const ROUNDS = 8, MIN_S = 2, MAX_S = 20, TAP_MS = 400
const TYPES = ['audio/webm;codecs=opus', 'audio/mp4', 'audio/ogg;codecs=opus']

const any = (n: number) => crypto.getRandomValues(new Uint32Array(1))[0] % n
function mixed(): number[] {
  const a = [0, 1, 2, 3, 4, 5]
  for (let i = 5; i > 0; i--) { const j = any(i + 1); [a[i], a[j]] = [a[j], a[i]] }
  return a
}

export function game(root: HTMLElement, tape?: Tape) {
  let { round, target } = FIRST, order = mixed(), right = 0, played = 0
  let mic: MediaStream | null = null, sound: Blob | null = null, levels: number[] = [], secs = 0
  const src = (i: number) => `/pictures/${round}-${i}.svg`
  let asked = 0
  const micOff = () => { asked++; mic?.getTracks().forEach(t => t.stop()); mic = null; unwatch() }
  addEventListener('pagehide', micOff)
  document.addEventListener('visibilitychange', () => { if (document.hidden) micOff() })

  /** Every string here is ours, so it's safe as HTML. */
  function show(html: string) {
    root.innerHTML = stage(html)
    root.firstElementChild!.classList.add('enter')
    const h = root.querySelector('h2')!
    h.tabIndex = -1
    h.focus({ preventScroll: true })
    // Always show a new step from its top, at once: a slow scroll moves keys away from the finger
    const { top, bottom } = root.getBoundingClientRect()
    if (top < 0 || bottom > innerHeight) root.scrollIntoView({ block: 'start', behavior: 'instant' })
  }
  const $ = <T extends Element = HTMLButtonElement>(s: string) => root.querySelector<T>(s)!
  const say = (problem: string) => { const p = $<HTMLElement>('.oops'); p.textContent = problem; p.hidden = !problem }

  function describe(first = false, micOn = false) {
    sound = null; levels = []; tape?.clear()
    if (!first) show(describing(round, target, micOn))
    const canvas = $<HTMLCanvasElement>('canvas'), key = $('.rec')
    paint(canvas, [], null)
    $('.aloud').onclick = () => { micOff(); pass() }
    if (!micOn) { key.onclick = turnOn; return }

    let rec: MediaRecorder | null = null, pressed = 0, touched = 0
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
        if (secs < MIN_S) { key.innerHTML = DOT + `<span>${t('Hold and speak')}</span>`; say(t('Too short. Hold it while you speak.')); return }
        sound = new Blob(parts, { type: r.mimeType }); micOff(); pass()
      }
      r.start()
      key.classList.add('key-down', 'key-live'); key.setAttribute('aria-pressed', 'true'); key.innerHTML = STOP + '<span></span>'
      const frame = () => {
        if (!live() || !key.isConnected) return
        if (document.querySelector('dialog[open]')) return stop()      // nobody should be recorded behind a menu
        const s = (Date.now() - from) / 1000, far = Math.min(1, s / MAX_S), loud = level(), i = Math.min(BARS - 1, Math.floor(far * BARS))
        levels[i] = Math.max(levels[i] ?? .04, loud); paint(canvas, levels, far); tape?.voice(far, Math.max(.04, loud))
        root.style.setProperty('--level', loud.toFixed(2))
        key.querySelector('span')!.textContent = s < MIN_S ? t('{0} s. Keep going', Math.floor(s)) : t('{0} s. Let go to finish', Math.floor(s))
        s >= MAX_S ? stop() : requestAnimationFrame(frame)
      }
      frame()
    }
    key.setAttribute('aria-pressed', 'false')
    key.onpointerdown = e => { e.preventDefault(); try { key.setPointerCapture(e.pointerId) } catch { /* the finger has already gone */ } if (live()) { stop(); pressed = 0 } else { pressed = Date.now(); begin() } }
    key.onpointerup = key.onpointercancel = () => { touched = Date.now(); if (pressed && Date.now() - pressed > TAP_MS) stop() }
    key.oncontextmenu = e => e.preventDefault()
    key.onkeydown = e => { if (e.repeat) e.preventDefault() }
    key.onclick = () => { if (Date.now() - touched > 700) { pressed = 0; live() ? stop() : begin() } }      // a keyboard, screen reader or voice control
  }

  async function turnOn() {
    if (!navigator.mediaDevices || !window.MediaRecorder) return say(t('This browser can\'t record. Try Chrome or Safari.'))
    const mine = ++asked
    try {
      const got = await navigator.mediaDevices.getUserMedia({ audio: { channelCount: 1 } })
      if (mine !== asked) return got.getTracks().forEach(t => t.stop())      // they've moved on, so it stays off
      mic = got; watch(mic); describe(false, true)
    } catch { say(t('The microphone is blocked. Allow it in your browser.')) }
  }

  function pass() {
    show(`<h2>${t('Pass the phone')}</h2><p class="soft">${t('To someone who speaks your language.')}</p><div class="hand">${MARK}</div>
      <div class="keys"><button type="button" class="key key-main">${t('I\'m ready')}</button></div>`)
    $('.key').onclick = listen
  }

  function listen() {
    order = mixed()
    show(`<h2>${t('Which picture?')}</h2>
      <div class="choose">${order.map((i, n) => `<button type="button" data-i="${i}"><img src="${src(i)}" width="300" height="300" alt="${t('Picture {0}', n + 1)}"></button>`).join('')}</div>
      <div class="keys">${sound ? `${SCREEN}
        <div class="two-keys"><button type="button" class="key key-main hear">${PLAY}<span>${t('Play')}</span></button><button type="button" class="key key-plain unsure">${t('I can\'t tell')}</button></div>`
        : `<button type="button" class="key key-plain unsure">${t('I can\'t tell')}</button>`}</div>`)
    let heard = !sound, audio: HTMLAudioElement | null = null, url = ''
    const pick = (i: number | null) => {
      if (!heard) return say(t('Play the recording first.'))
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
    a.onplay = () => { heard = true; say(''); key.innerHTML = STOP + `<span>${t('Stop')}</span>`; key.classList.replace('key-main', 'key-plain'); frame() }
    a.onpause = a.onended = () => { if (canvas.isConnected) { key.innerHTML = PLAY + `<span>${t('Play again')}</span>`; paint(canvas, levels, null) } tape?.play(null) }
    key.onclick = () => { if (a.paused) a.play().catch(() => say(t('This browser couldn\'t play the sound.'))); else { a.pause(); a.currentTime = 0 } }
  }

  function result(i: number | null) {
    played++
    const ok = i === target
    if (ok) right++
    const pic = (n: number, label: string) => `<figure><img class="w-full rounded-2xl" src="${src(n)}" width="300" height="300" alt=""><figcaption>${label}</figcaption></figure>`
    show(`<h2>${ok ? t('That\'s the one') : i === null ? t('It was this one') : t('Not quite')}</h2>
      <div class="both">${ok || i === null ? pic(target, t('Described')) : pic(target, t('Described')) + pic(i, t('Picked'))}</div>
      <div class="keys"><p class="score">${t('{0} of {1}', right, played)}</p><button type="button" class="key key-main">${t('Next round')}</button></div>`)
    round = (round + 1 + any(ROUNDS - 1)) % ROUNDS; target = any(6)
    $('.key').onclick = () => describe()
  }

  describe(true)
}
