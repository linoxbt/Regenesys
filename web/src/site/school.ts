// How AI is doing in each language, next to the people who heard the same clips. This only reads: it asks our server for numbers.
type Test = { team: string; lessons: number; right: number; clips: number; people_right: number; people: number; at: number }
type Language = { code: string; name: string; lessons: number; tests: Test[] }

function el(tag: string, words = '', ...inside: (Node | string)[]) {
  const e = document.createElement(tag)
  if (words) e.textContent = words
  e.append(...inside)
  return e
}
const pct = (right: number, of: number) => of ? Math.round(right / of * 100) : 0
const lessons = (n: number) => n === 1 ? '1 lesson' : `${n.toLocaleString('en')} lessons`

function row(name: string, right: number, of: number, people = false) {
  const track = el('div'), r = el('div', '', el('dt', name), el('dd', `${pct(right, of)}%`), track)
  track.className = 'track'; track.style.setProperty('--score', pct(right, of) + '%')
  if (people) r.className = 'people'
  return r
}

function card(l: Language) {
  const last = new Map<string, Test>()
  for (const t of l.tests) last.set(t.team, t)            // the newest of each team's tests. All of them are in the table
  const all = [...last.values()], sum = (k: 'people_right' | 'people') => all.reduce((n, t) => n + t[k], 0)
  const list = el('dl', '', row('People', sum('people_right'), sum('people'), true), ...all.sort((a, b) => b.right / b.clips - a.right / a.clips)
    .map(t => row(`${t.team}, after ${lessons(t.lessons)}`, t.right, t.clips)))
  return el('article', '', el('header', '', el('h3', l.name), el('span', lessons(l.lessons) + ' ready')), list)
}

function table(languages: Language[]) {
  const heads = ['Team', 'Language', 'Lessons', 'AI found', 'People found', 'Day']
  const rows = languages.flatMap(l => l.tests.map(t => ({ l, t }))).sort((a, b) => b.t.at - a.t.at).map(({ l, t }) =>
    [t.team, l.name, String(t.lessons), `${t.right} of ${t.clips}`, `${t.people_right} of ${t.people}`, new Date(t.at * 1000).toISOString().slice(0, 10)])
  const cells = (r: string[]) => el('tr', '', ...r.map((x, i) => { const c = el(i ? 'td' : 'th', x); if (i) c.dataset.of = heads[i]; else c.setAttribute('scope', 'row'); return c }))
  const t = el('table', '', el('thead', '', el('tr', '', ...heads.map(h => { const c = el('th', h); c.setAttribute('scope', 'col'); return c }))), el('tbody', '', ...rows.map(cells)))
  t.className = 'stack'
  return el('details', '', el('summary', 'Every test'), t)
}

export async function chart(box: HTMLElement) {
  const say = (words: string) => { const p = el('p', words); p.className = 'lead'; box.replaceChildren(p) }
  let languages: Language[]
  try {
    const r = await fetch('/api/ai')
    if (!r.ok) throw new Error(String(r.status))
    languages = (await r.json()).languages
  } catch { return say('We can\'t load the scores right now. Please try again in a few minutes.') }
  const tested = languages.filter(l => l.tests.length), waiting = languages.filter(l => !l.tests.length), out: HTMLElement[] = []
  if (tested.length) {
    const cards = el('div', '', ...tested.map(card)), folds = el('div', '', table(tested)), legend = el('p')
    cards.className = 'school'; folds.className = 'folds'; legend.className = 'legend'
    for (const [kind, words] of [['yes', 'People'], ['ai', 'AI'], ['guess', 'Guessing']]) { const i = el('i'); i.className = kind; legend.append(el('span', '', i, words)) }
    out.push(cards, legend, folds)
  } else {
    const p = el('p', languages.some(l => l.lessons) ? 'No AI has taken a test yet.' : 'No lessons yet. They start when strangers understand a clip and its speaker says yes.')
    p.className = 'lead'; out.push(p)
  }
  if (waiting.length) {
    const list = el('ul', '', ...waiting.map(l => el('li', '', el('b', l.name), ` ${l.lessons ? lessons(l.lessons) : 'no lessons yet'}`)))
    list.className = 'waiting'; out.push(list)
  }
  box.replaceChildren(...out)
}
