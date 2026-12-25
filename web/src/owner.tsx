import { useState } from 'react'
import { createRoot } from 'react-dom/client'
import { api, ask, forget, key, Refused } from './api'
import { Copy, Desk, Enter, GRID, Hear, NAMES, Panel, Pick, Section, Title, Twice, useAsk, useDo } from './desk'
import { Big, picture, Problem } from './ui'
import './index.css'

type Language = { code: string; name: string; people: number; waiting: number; passed: number; failed: number; known: number; trusted: number; lessons: number; out_of_known: number; oldest_waiting_hours: number | null }
type Asking = { id: string; name: string; languages: string[]; about: string; link: string; at: number }
type Subnet = { network: string; netuid: number; block: number | null; validator: string; people: number; payer: string; payer_has: number | null; validator_joined: boolean; validator_ready: boolean
  places: number; places_ready: number; pay: { epoch: number; at: string; burned: number; clips: number } | null }
type All = {
  sum: { subnet?: Subnet | null; people: number; today: number; consent_recorded: string[]; languages: Language[] }
  reports: { clip: string; language: string; reports: number; hidden: number; picture: string }[]
  known: { known: { id: string; language: string; answers: number; right: number; picture: string }[]; more: number }
  ai: { asking: Asking[]; teams: { name: string; languages: string[]; stopped: boolean; lessons: number }[] }
}
const look = async (): Promise<All> => {
  const [sum, reports, known, ai] = await Promise.all([ask('owner/overview'), ask('owner/reports'), ask('owner/known'), ask('owner/teams').catch(e => { if (e instanceof Refused) return { asking: [], teams: [] }; throw e })])
  return { sum, reports: reports.reports, known, ai }
}
const speak = (codes: string[]) => codes.map(c => NAMES[c]).join(', ')
const people = (n: number) => n === 1 ? '1 person' : `${n.toLocaleString('en')} people`

function Team({ t, done }: { t: Asking; done: () => void }) {
  const { busy, problem, run } = useDo()
  const say = (yes: boolean) => run(() => api('owner/team/decide', { team: t.id, yes })).then(done)
  return <Panel>
    <div><h3 className="text-[1.125rem] font-bold">{t.name}</h3><p className="text-soft">AI team. Wants to learn {speak(t.languages)}</p></div>
    <p className="break-words whitespace-pre-line">{t.about}</p>
    <a className="min-h-[44px] py-2 font-medium break-all underline underline-offset-4" href={t.link} target="_blank" rel="noopener noreferrer nofollow">{t.link}</a>
    <Problem>{problem}</Problem>
    <div className="mt-auto grid grid-cols-2 gap-3"><Big look="main" className="small" disabled={busy} onClick={() => say(true)}>Let them in</Big><Twice first="Say no" then="Yes, say no" disabled={busy} onClick={() => say(false)} /></div>
  </Panel>
}

function Report({ r, done }: { r: All['reports'][0]; done: () => void }) {
  const { busy, problem, run } = useDo()
  const say = (keep: boolean) => run(() => api('owner/review', { clip: r.clip, keep })).then(done)
  return <Panel>
    <div className="flex items-center gap-3"><img src={picture(r.picture)} alt="The picture this should describe" className="size-20 rounded-xl" />
      <div><h3 className="font-bold">Reported {NAMES[r.language]} recording</h3><p className="text-sm text-soft">Reported by {people(r.reports)}. {r.hidden ? 'Nobody hears it until you decide.' : 'People can still hear it.'}</p></div></div>
    <Hear path={'owner/sound/' + r.clip} />
    <Problem>{problem}</Problem>
    <div className="mt-auto grid grid-cols-2 gap-3"><Big className="small" disabled={busy} onClick={() => say(true)}>Keep it</Big><Twice first="Delete it" then="Delete for good" disabled={busy} onClick={() => say(false)} /></div>
  </Panel>
}

function Known({ c, done }: { c: All['known']['known'][0]; done: () => void }) {
  const { busy, problem, run } = useDo()
  return <Panel>
    <div className="flex items-center gap-3"><img src={picture(c.picture)} alt="The picture this should describe" className="size-20 rounded-xl" />
      <div><h3 className="font-bold">{NAMES[c.language]}</h3><p className="text-sm text-soft">{c.answers ? `${c.right} of ${c.answers} listeners found it.` : 'Nobody has heard it yet.'}</p></div></div>
    <Hear path={'owner/sound/' + c.id} />
    <Problem>{problem}</Problem>
    <Twice first="Stop using it" then="Yes, stop using it" disabled={busy} onClick={() => run(() => api('owner/retire', { clip: c.id })).then(done)} />
  </Panel>
}

const KINDS = [['gold', 'Record known answers', 'They speak, and you sit beside them to check each clip.'], ['speak', 'Speak', ''], ['listen', 'Listen', ''], ['both', 'Speak and listen', '']] as const

function OnChain({ s }: { s: Subnet }) {
  const rows: [string, string][] = [
    ['Validator', s.validator_ready ? 'Working' : s.validator_joined ? 'On the subnet, and needs more stake' : 'Not on the subnet yet'],
    ['People with a place', `${s.places_ready} of ${s.places}`],
    ['Last pay round', s.pay ? `Round ${s.pay.epoch}, ${new Date(s.pay.at).toLocaleString('en-GB', { dateStyle: 'medium', timeStyle: 'short' })}. ${s.pay.clips} recordings judged, ${Math.round(s.pay.burned * 100)}% burned` : 'None yet'],
    ['Test tokens for new places', s.payer_has == null ? 'Checking' : s.payer_has.toFixed(3)]]
  return <Panel className="max-w-[60rem]"><dl className="flex flex-col">{rows.map(([k, v]) => <div key={k} className="flex flex-wrap justify-between gap-x-6 border-t border-line py-2.5 first:border-0"><dt className="text-soft">{k}</dt><dd className="font-bold">{v}</dd></div>)}</dl>
    {s.payer_has != null && s.payer_has < 0.05 && <><p>To give more people a place, send test tokens to this address:</p><p className="break-all font-medium">{s.payer}</p><Copy text={s.payer}>Copy the address</Copy></>}
  </Panel>
}

function Invite({ recorded, subnet }: { recorded: string[]; subnet: boolean }) {
  const [kind, setKind] = useState<string>('gold'), [on, setOn] = useState<string[]>([]), [read, setRead] = useState(false), [paid, setPaid] = useState(false), [link, setLink] = useState('')
  const { busy, problem, run } = useDo(), must = on.length > 0 && !on.some(x => recorded.includes(x))
  const make = () => run(async () => {
    const speaks = kind !== 'listen', listens = kind === 'listen' || kind === 'both'
    const { key: who } = await api('owner/invite', { speak: speaks, listen: listens, gold: kind === 'gold', languages: on, ...(subnet && paid && { subnet: true }), ...(must && { read_aloud: read }) })
    setLink(`${location.origin}/app#${who}`)
  })
  if (link) return <Panel className="max-w-[44rem]"><h3 className="font-bold">Send this link to that person only</h3><p className="break-all">{link}</p><p className="text-sm text-soft">It's their account, and we can't show it again.</p>
    <Copy text={link}>Copy the link</Copy><Big className="small" onClick={() => { setLink(''); setRead(false) }}>Invite someone else</Big></Panel>
  return <div className="flex flex-col gap-4">
    <fieldset className="grid gap-2 md:grid-cols-2 xl:grid-cols-4"><legend className="mb-2 font-medium">What will they do?</legend>{KINDS.map(([k, name, about]) =>
      <label key={k} className="flex min-h-14 items-center gap-3 rounded-xl bg-panel px-3 py-2 font-medium ring-1 ring-line has-checked:ring-2 has-checked:ring-ink"><input type="radio" name="kind" checked={kind === k} onChange={() => setKind(k)} /><span>{name}{about && <span className="block text-sm font-normal text-soft">{about}</span>}</span></label>)}</fieldset>
    <fieldset><legend className="mb-2 font-medium">Which languages do they speak?</legend><Pick names={NAMES} on={on} set={setOn} /></fieldset>
    {must && <label className="flex max-w-[44rem] items-center gap-3 rounded-xl bg-panel p-3 font-medium ring-1 ring-line"><input type="checkbox" checked={read} onChange={e => setRead(e.target.checked)} />I'll read them the consent words myself, in a language they understand, before they agree.</label>}
    {subnet && <label className="flex max-w-[44rem] items-center gap-3 rounded-xl bg-panel p-3 font-medium ring-1 ring-line"><input type="checkbox" checked={paid} onChange={e => setPaid(e.target.checked)} /><span>Put them on the test subnet<span className="block text-sm font-normal text-soft">Their results go on a public record. Known answers and listeners there are separate from the app's.</span></span></label>}
    <Problem>{problem}</Problem>
    <Big look="main" className="max-w-[27rem]" disabled={busy || !on.length || (must && !read)} onClick={make}>Make a link</Big>
  </div>
}

const COLUMNS: [string, (l: Language) => number][] = [['People', l => l.people], ['Waiting', l => l.waiting], ['Counted', l => l.passed], ['Didn\'t count', l => l.failed], ['Known answers', l => l.known], ['Trusted listeners', l => l.trusted], ['AI lessons', l => l.lessons]]
/** What stops a language from working, most basic first. */
const next = (l: Language) => !l.people ? '' : !l.known ? 'Needs known answers' : l.out_of_known ? 'Needs more known answers' : l.trusted < 5 ? 'Needs trusted listeners' : ''

function Control() {
  const { got, problem, turn } = useAsk(look), { busy, problem: wrong, run } = useDo()
  if (!got) return problem ? <><Title>We couldn't open this</Title><Enter label="Owner's key" problem={problem === 'Not Found' ? 'That key doesn\'t open this page.' : problem} /></> : <p>Loading…</p>
  const { sum, reports, known, ai } = got, waiting = ai.asking.length + reports.length, used = sum.languages.filter(l => COLUMNS.some(([, of]) => of(l)))
  return <>
    <div className="flex flex-col gap-1"><Title>{waiting ? `${waiting} ${waiting === 1 ? 'thing needs' : 'things need'} your answer` : 'Nothing needs you right now'}</Title>
      <p className="text-soft">{people(sum.people)} joined. {sum.today} here in the last day.</p></div>
    <Problem>{problem || wrong}</Problem>
    {!!waiting && <Section title="Waiting for you" note={ai.asking.length ? 'Check a team\'s link before you let it in. It will be given people\'s voices.' : undefined}>
      <div className={GRID + ' items-start'}>{ai.asking.map(t => <Team key={t.id} t={t} done={turn} />)}{reports.map(r => <Report key={r.clip} r={r} done={turn} />)}</div></Section>}
    <Section title="Languages">
      {!!used.length && <table className="numbers"><thead><tr><th scope="col">Language</th>{COLUMNS.map(([h]) => <th key={h} scope="col">{h}</th>)}</tr></thead>
        <tbody>{used.map(l => <tr key={l.code}><th scope="row">{l.name}{next(l) && <span>{next(l)}</span>}</th>{COLUMNS.map(([h, of]) => <td key={h} data-of={h}>{of(l).toLocaleString('en')}</td>)}</tr>)}</tbody></table>}
      {used.length < sum.languages.length && <p className="text-soft">Nobody yet: {sum.languages.filter(l => !used.includes(l)).map(l => l.name).join(', ')}</p>}
    </Section>
    <div className={sum.subnet ? 'grid items-start gap-10 xl:grid-cols-2' : 'contents'}>
    <Section title="Invite someone" note="Known answers come first. Until a language has them, listeners can't be checked and nothing counts."><Invite recorded={sum.consent_recorded} subnet={!!sum.subnet} /></Section>
    {sum.subnet && <Section title={`Subnet ${sum.subnet.netuid} on ${sum.subnet.network === 'test' ? 'testnet' : 'a private chain'}`} note="Test tokens have no cash value. Until the 20-clip test sets a language's rate, all of them are burned."><OnChain s={sum.subnet} /></Section>}
    </div>
    <Section title="Known-answer clips" note={known.known.length ? 'Worst first. If nearly everyone misses one, the clip is probably wrong.' : 'None yet. Invite someone to record them, and sit beside them while they do.'}>
      {!!known.known.length && <div className={GRID}>{known.known.map(c => <Known key={c.id} c={c} done={turn} />)}</div>}
      {!!known.more && <p>{known.more} more aren't shown.</p>}</Section>
    <Section title="AI teams" note={ai.teams.length ? undefined : 'None yet. They ask to join from the Teach AI page.'}>{!!ai.teams.length && <div className={GRID}>{ai.teams.map(t => <Panel key={t.name}>
      <div><h3 className="font-bold">{t.name}</h3><p className="text-soft">{speak(t.languages)}. {t.lessons} lessons given.</p></div>
      {t.stopped ? <p className="font-medium">Stopped</p> : <Twice first="Stop this team" then="Yes, stop their key" disabled={busy} onClick={() => run(() => api('owner/team/stop', { name: t.name })).then(turn)} />}</Panel>)}</div>}</Section>
  </>
}

const Door = () => <><Title>Control page</Title><p>This page is for the person who runs Regenesys.</p><Enter label="Owner's key"><p className="text-sm text-soft">It's the OWNER_KEY value in your server's settings on Railway. This browser forgets it when you close the tab.</p></Enter></>

createRoot(document.getElementById('root')!).render(<Desk name="Control" out={key ? () => { forget(); location.reload() } : undefined}>{key ? <Control /> : <Door />}</Desk>)
