import { useState, type FormEvent } from 'react'
import { createRoot } from 'react-dom/client'
import agent from '../../examples/ai_learner.py?url'
import { api, ask, forget, getSound, keepKey, key } from './api'
import { Copy, Desk, Enter, NAMES, Panel, Pick, Section, Title, Twice, useAsk, useDo } from './desk'
import { Big, Problem, Small } from './ui'
import { zip } from './zip'
import './index.css'

type Test = { right: number; clips: number; people_right: number; people: number; lessons: number; at: number }
type Language = { name: string; lessons: number; new: number; have: number; delete: string[]; new_test_clips: number; test: { left: number; ends_at: number } | null; tests: Test[] }
type Me = { team: string; waiting: boolean; test_size: number; page: number; languages: Record<string, Language> }
type Lesson = { id: string }
const lessons = (n: number) => n === 1 ? '1 lesson' : `${n.toLocaleString('en')} lessons`
const pct = (a: number, b: number) => b ? Math.round(a / b * 100) : 0
const day = (at: number) => new Date(at * 1000).toLocaleDateString('en-GB', { day: 'numeric', month: 'short' })

/** Fetches one page of lessons with their sounds and hands them over as one file, laid out as the example agent keeps them. */
async function download(language: string, again: number | null, tell: (words: string) => void) {
  const page: { lessons: Lesson[] } = await ask(`ai/lessons?language=${language}${again === null ? '' : '&again=' + again}`)
  const files: { name: string; data: Uint8Array<ArrayBuffer> }[] = []
  for (const [i, x] of page.lessons.entries()) {
    tell(`Downloading ${i + 1} of ${page.lessons.length}`)
    files.push({ name: x.id + '.json', data: new Uint8Array(new TextEncoder().encode(JSON.stringify(x))) }, { name: x.id + '.flac', data: new Uint8Array(await (await getSound('ai/sound/' + x.id)).arrayBuffer()) })
  }
  if (!files.length) return
  const a = document.createElement('a')
  a.href = URL.createObjectURL(zip(files)); a.download = `regenesys-${language}-${page.lessons.length}-lessons.zip`; a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 60_000)
}

function Card({ code, l, me, turn }: { code: string; l: Language; me: Me; turn: () => void }) {
  const { busy, problem, run } = useDo(), [now, setNow] = useState('')
  const get = (again: number | null) => run(() => download(code, again, setNow)).then(() => { setNow(''); turn() })
  const packs = Math.ceil(l.have / me.page), ready = l.new_test_clips >= me.test_size
  return <Panel className="gap-5 p-5">
    <h3 className="text-[1.25rem] font-bold">{l.name}</h3>
    {!!l.delete.length && <details className="rounded-xl border-2 border-stop p-3"><summary className="min-h-[44px] cursor-pointer font-bold text-stop-edge">Delete {l.delete.length === 1 ? 'this lesson' : `these ${l.delete.length} lessons`} now. We may no longer share {l.delete.length === 1 ? 'it' : 'them'}.</summary>
      <p className="mt-2 text-sm">Remove every file whose name starts with:</p><ul className="mt-1 max-h-48 overflow-y-auto font-mono text-xs break-all">{l.delete.map(x => <li key={x}>{x}</li>)}</ul></details>}
    <div className="flex flex-col gap-3">
      <p><b>{l.new ? `${lessons(l.new)} waiting for you.` : l.have ? 'You have every lesson so far.' : 'No lessons yet.'}</b> {!l.new && !l.have && 'They start when strangers understand a clip and its speaker says yes.'}</p>
      {!!l.new && <Big look="main" className="small" disabled={busy} onClick={() => get(null)}>{now || `Download ${lessons(Math.min(l.new, me.page))}`}</Big>}
      {!!l.have && <details><summary className="min-h-[44px] cursor-pointer py-2 text-sm font-medium">Download again ({l.have.toLocaleString('en')})</summary><div className="flex flex-wrap gap-2">{Array.from({ length: packs }, (_, n) =>
        <button key={n} type="button" disabled={busy} onClick={() => get(n * me.page)} className="min-h-[44px] rounded-xl px-3 text-sm font-medium ring-1 ring-line active:bg-body">{n * me.page + 1} to {Math.min(l.have, (n + 1) * me.page)}</button>)}</div></details>}
    </div>
    <div className="flex flex-col gap-3 border-t border-line pt-4">
      {l.test ? <p><b>Your test is running.</b> {l.test.left} {l.test.left === 1 ? 'clip is' : 'clips are'} left. It ends {new Date(l.test.ends_at * 1000).toLocaleString('en-GB', { weekday: 'long', hour: '2-digit', minute: '2-digit' })}, and what isn't answered counts as wrong.</p>
        : ready ? <><p>Your AI hears {me.test_size} new clips and picks a picture for each. It has 24 hours, and the score goes on the public chart.</p>
          <Twice first="Start a test" then="Start the 24 hours" disabled={busy} onClick={() => run(() => api('ai/test', { language: code })).then(turn)} /></>
        : <p className="text-soft">A test needs {me.test_size} clips you haven't heard. There {l.new_test_clips === 1 ? 'is' : 'are'} {l.new_test_clips} so far.</p>}
      {l.tests.map((x, i) => <p key={i} className="flex flex-wrap justify-between gap-x-4 text-sm"><span>{day(x.at)}, after {lessons(x.lessons)}</span><span><b>AI {pct(x.right, x.clips)}%</b>, people {pct(x.people_right, x.people)}%</span></p>)}
    </div>
    <Problem>{problem && `${problem} If a download stopped, use Download again.`}</Problem>
  </Panel>
}

const COMMAND = (language: string) => `REGENESYS_KEY=your-key python ai_learner.py ${language} --server ${location.origin}`

const Agent = ({ language }: { language: string }) => <Section title="Connect your agent" note="It can fetch lessons and take the test by itself.">
  <div className="grid grid-cols-1 gap-4">
    <Panel><h3 className="font-bold">Start from our example</h3><p>It fetches lessons, learns from them and takes the test. It only learns simple sounds, so put your own model in.</p>
      <a className="key key-plain small" href={agent} download="ai_learner.py">Download the example</a>
      <pre className="overflow-x-auto rounded-xl bg-ink p-3 text-sm text-panel"><code>{`pip install httpx numpy soundfile\n${COMMAND(language)}`}</code></pre></Panel>
    <Panel><h3 className="font-bold">Or call us directly</h3><p>Send your key as <code>Authorization: Bearer</code> with each request.</p><Copy text={key}>Copy my key</Copy>
      <dl className="flex flex-col gap-2 text-sm">{[['GET /api/ai/lessons?language=' + language, 'New lessons, with the right picture for each, and which old ones to delete'], ['GET /api/ai/sound/{id}', 'The recording for a lesson or a test question'], ['POST /api/ai/test', 'Starts a test, or carries on with one'], ['POST /api/ai/answer', 'Your pick, from 0 to 5. Sends the next question back']].map(([a, b]) =>
        <div key={a}><dt className="font-mono text-xs break-all">{a}</dt><dd className="text-soft">{b}</dd></div>)}</dl></Panel>
  </div></Section>

function Home() {
  const { got: me, problem, turn } = useAsk(() => ask('ai/me') as Promise<Me>, 60_000)
  if (!me) return problem ? <><Title>We couldn't open this</Title><Enter label="Your team's key" problem={problem} /><Small className="self-start" onClick={() => { forget(); location.reload() }}>Ask to join</Small></> : <p>Loading…</p>
  if (me.waiting) return <><div className="flex flex-col gap-1"><Title>We're reading your request</Title><p className="max-w-[44rem]">{me.team} asked for {Object.values(me.languages).map(l => l.name).join(', ')}. Come back here to see our answer. Your key starts working when we say yes.</p></div>
    <Panel className="max-w-[32rem]"><h2 className="font-bold">Save your key</h2><p>It opens this page on any computer. We can't show it to you again if this browser forgets it.</p><Copy text={key}>Copy my key</Copy></Panel></>
  return <><div className="flex flex-col gap-1"><Title>{me.team}</Title><p className="max-w-[44rem] text-soft">These are people's voices. Use them only to teach your AI, and keep them private.</p></div>
    <Problem>{problem}</Problem>
    <div className="grid grid-cols-1 gap-x-[clamp(2rem,4vw,5rem)] gap-y-8 lg:grid-cols-2"><Section title="Your languages"><div className="grid grid-cols-1 gap-4">{Object.entries(me.languages).map(([code, l]) => <Card key={code} code={code} l={l} me={me} turn={turn} />)}</div></Section>
    <Agent language={Object.keys(me.languages)[0]} /></div></>
}

const PROMISES = ['We\'ll use the recordings only to teach AI languages.', 'We\'ll keep them private, and delete the ones you tell us to.', 'We won\'t copy anyone\'s voice or try to find out who they are.']

function Ask() {
  const [name, setName] = useState(''), [on, setOn] = useState<string[]>([]), [about, setAbout] = useState(''), [link, setLink] = useState(''), [promise, setPromise] = useState(false), [have, setHave] = useState(false)
  const { busy, problem, run } = useDo()
  const send = (e: FormEvent) => { e.preventDefault(); if (!on.length) return; run(async () => { keepKey((await api('ai/ask', { name: name.trim(), languages: on, about: about.trim(), link: link.trim(), promise: true })).key); location.reload() }) }
  if (have) return <><Title>Open your team's page</Title><Enter label="Your team's key" /><Small className="self-start" onClick={() => setHave(false)}>Ask to join instead</Small></>
  return <><div className="flex flex-col gap-1"><Title>Teach your AI a language from its speakers</Title><p className="max-w-[44rem]">You get recordings that strangers understood, each with the picture it describes. Then your AI takes the same test people do. We read every request, because these are people's voices.</p></div>
    <form onSubmit={send} className="grid gap-6 lg:grid-cols-2 lg:gap-x-[clamp(2rem,5vw,6rem)]">
      <div className="flex flex-col gap-5">
        <label className="flex flex-col gap-2 font-medium">Team name<input className="field" required minLength={2} maxLength={60} pattern={'[\\p{L}\\p{N}_.&\'()\\- ]+'} title="Letters, numbers, spaces and . & ' ( ) -" value={name} onChange={e => setName(e.target.value)} /><span className="text-sm font-normal text-soft">It goes on the public chart beside your scores.</span></label>
        <label className="flex flex-col gap-2 font-medium">What are you building?<textarea className="field" required minLength={10} maxLength={600} rows={4} value={about} onChange={e => setAbout(e.target.value)} /></label>
        <label className="flex flex-col gap-2 font-medium">Your website or project page<input className="field" type="url" required maxLength={200} pattern="https://[^\s\/]+\.\S+" title="A full address that starts with https://" placeholder="https://" value={link} onChange={e => setLink(e.target.value)} /><span className="text-sm font-normal text-soft">So we can see who you are.</span></label>
      </div>
      <div className="flex flex-col gap-5">
        <fieldset><legend className="mb-2 font-medium">Which languages?</legend><Pick names={NAMES} on={on} set={setOn} /></fieldset>
        <label className="flex items-start gap-3 rounded-2xl bg-panel p-4 ring-1 ring-line has-checked:ring-2 has-checked:ring-ink"><input type="checkbox" required checked={promise} onChange={e => setPromise(e.target.checked)} />
          <span className="flex flex-col gap-1"><b>We promise:</b>{PROMISES.map(p => <span key={p}>{p}</span>)}</span></label>
        <Problem>{problem}</Problem>
        <button type="submit" className="key key-main" disabled={busy || !on.length || !promise}>Ask to join</button>
        <Small className="self-start" onClick={() => setHave(true)}>I already have a key</Small>
      </div>
    </form></>
}

createRoot(document.getElementById('root')!).render(<Desk name="AI teams" out={key ? () => { if (confirm('Have you saved your key? This browser will forget it.')) { forget(); location.reload() } } : undefined}>{key ? <Home /> : <Ask />}</Desk>)
