import { game } from './game'
import { chart } from './school'
import { still, tape } from './tape'

// Someone who opens an old personal link, with its key after the #, belongs in the app.
if (location.pathname === '/' && /^#[\w-]{20,}$/.test(location.hash)) location.replace('/app' + location.hash)
document.documentElement.classList.add('js')

const menu = document.querySelector<HTMLDialogElement>('#menu')!, opener = document.querySelector<HTMLButtonElement>('.top .burger')!
opener.onclick = () => { menu.showModal ? menu.showModal() : menu.setAttribute('open', ''); opener.setAttribute('aria-expanded', 'true') }
const close = () => menu.close ? menu.close() : (menu.removeAttribute('open'), opener.setAttribute('aria-expanded', 'false'))
menu.querySelector<HTMLButtonElement>('.close')!.onclick = close
menu.onclick = e => { if (e.target === menu) close() }            // a tap beside the menu
menu.onclose = () => opener.setAttribute('aria-expanded', 'false')

const tongue = document.querySelector<HTMLDetailsElement>('.tongue')!
addEventListener('click', e => { if (!tongue.contains(e.target as Node)) tongue.open = false })
tongue.onkeydown = e => { if (e.key === 'Escape' && tongue.open) { tongue.open = false; tongue.querySelector('summary')!.focus() } }

const tabs = [...document.querySelectorAll<HTMLButtonElement>('[role=tab]')]
function choose(n: number, focus = false) {
  tabs.forEach((t, i) => {
    t.setAttribute('aria-selected', String(i === n)); t.tabIndex = i === n ? 0 : -1
    document.getElementById(t.getAttribute('aria-controls')!)!.toggleAttribute('data-later', i !== n)
  })
  if (focus) tabs[n].focus()
}
tabs.forEach((t, i) => {
  t.onclick = () => choose(i)
  t.onkeydown = e => {
    const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: tabs.length - 1 }[e.key]
    if (to !== undefined) { e.preventDefault(); choose((to + tabs.length) % tabs.length, true) }
  }
})
if (tabs.length) choose(0)

// A run: pick a clip to read what happened to it
const board = [...document.querySelectorAll<HTMLButtonElement>('.board [role=radio]')], picked = document.querySelector('.picked')
function show(n: number, focus = false) {
  board.forEach((b, i) => { b.setAttribute('aria-checked', String(i === n)); b.tabIndex = i === n ? 0 : -1 })
  const [name, why, more] = picked!.children, { dataset } = board[n]
  name.textContent = dataset.name!; why.textContent = dataset.why!; more.textContent = dataset.more!
  if (focus) board[n].focus()
}
board.forEach((b, i) => {
  b.onclick = () => show(i)
  b.onkeydown = e => {
    const to = { ArrowRight: i + 1, ArrowDown: i + 1, ArrowLeft: i - 1, ArrowUp: i - 1, Home: 0, End: board.length - 1 }[e.key]
    if (to !== undefined) { e.preventDefault(); show((to + board.length) % board.length, true) }
  }
})

const wide = document.querySelector<HTMLCanvasElement>('.tape')
const recorder = document.querySelector<HTMLElement>('[data-game]')
if (recorder) game(recorder, wide ? tape(wide) : undefined)
document.querySelectorAll<HTMLCanvasElement>('[data-idle]').forEach(still)
const school = document.querySelector<HTMLElement>('[data-school]')
if (school) chart(school)

// Someone signed in on this phone goes to their dashboard. The key itself is only looked for, never read into the page
try { if (localStorage.getItem('me')) for (const a of document.querySelectorAll<HTMLAnchorElement>('.sign-in')) { a.textContent = a.dataset.in!; a.href = '/app/dashboard' } } catch { /* private window */ }
