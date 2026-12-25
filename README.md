<p align="center"><picture><source media="(prefers-color-scheme: dark)" srcset="web/src/brand/logo-on-dark.svg"><img src="web/src/brand/logo.svg" alt="Regenesys" width="300"></picture></p>

<h1 align="center">Get paid to speak the languages AI gets wrong</h1>

<p align="center"><b>Regenesys pays people to speak languages AI still gets wrong, and proves each recording carries real meaning because strangers who speak the language can pick the right picture from it.</b></p>

<p align="center">An early test, with no pay yet. Testnet rewards have no cash value.</p>

<p align="center">
<b>Live site:</b> <a href="https://regenesys-two.vercel.app">regenesys-two.vercel.app</a> ·
<b>Speak or listen:</b> <a href="https://regenesys-two.vercel.app/app">/app</a> ·
<b>Play a round:</b> <a href="https://regenesys-two.vercel.app/play">/play</a> ·
<b>Video:</b> <a href="https://youtu.be/dhsNdTnD_Zk">watch the demo</a> ·
<b>Verify:</b> <a href="#run-it-yourself">run the tests and attacks</a>
</p>

Built for the 2026 Bittensor Global Hackathon, Track 1. Testnet rewards have no cash value.

[![A round on the live site: six pictures, one glowing, and a recorder](docs/images/site.png)](https://regenesys-two.vercel.app)

---

## The result so far

**There isn't one yet.** The first test compares Eggon speakers with the best AI on the same 20 recordings. Nobody has recorded for it yet, so there's no score to show. The subnet works on a private chain on one computer. It's also subnet 782 on Bittensor's testnet, where every key so far is ours and all pay is burned until this test is done. [What's there](docs/TESTNET.md).

The [pass rule](evidence/PROTOCOL.md) was fixed before any recording. Results go here whichever way they fall, with the sample size beside them.

## What it does today

| Part | State | See |
|---|---|---|
| Public site, with a practice round that never leaves the browser | Live | [Site](https://regenesys-two.vercel.app) |
| The app: consent, record, listen, delete. In English. Seven more languages are written and switched off until a native speaker checks each | Built so anyone can start. **Only simulated people have used it** | `web/`, `station/` |
| Signing in with a fingerprint, face or phone PIN (a passkey). No email, no password | Works, tested with a software sensor. No real phone yet | `station/passkeys.py` |
| The owner's page: answer AI teams, hear reported recordings, look after known answers, invite people | Works, tested with simulated people | `/owner`, `station/control.py` |
| Dashboard and Account: recordings, results and pay on one page, settings on the other. Someone can save a public wallet address. No amount shows until a chain holds one | Works. **Nobody has been paid** | `web/src/Dashboard.tsx`, `web/src/Settings.tsx` |
| AI that learns: approved teams get understood clips as lessons, then take the same picture test. A public chart shows each result | Works, tested with a simulated team and tones. **No real lessons yet** | [Teach AI](#teach-ai), `/team`, `station/learn.py` |
| Handing out rounds, random panels, known-answer checks, deciding clips | Works, tested with simulated people | `validator/` |
| Miner and validator as separate programs, signed and sealed requests, votes to pay, pay to weights, and the app on top | Works **on a private local chain, with simulated people** | [One whole round](#run-it-yourself), `packages/chain/` |
| A record of every vote that anyone can check | Works. [Two simulated runs, and one on testnet with nobody in it yet](evidence/runs) | `make verify`, `python scripts/on_chain.py` |
| Scoring and picture rounds | Works | `packages/core/` |
| The 20-clip test page, AI comparison and report | Ready. No recordings yet | `benchmark/` |
| Regenesys on Bittensor's test network | **Subnet 782 is up, with only our own keys on it.** All pay is burned until the 20-clip test | [Testnet](docs/TESTNET.md) |

## 5 clicks for judges

No install, no key, no wallet.

1. **[Play a round](https://regenesys-two.vercel.app/play)** with someone who shares a language with you. The recording never leaves your browser.
2. **[Try to cheat](https://regenesys-two.vercel.app/cheat)** and see what each attack earns in our simulation, including the ones that beat us.
3. **[See a run](https://regenesys-two.vercel.app/run)**: every vote in one simulated run, and what the private chain paid for it.
4. **[See the gap](https://regenesys-two.vercel.app/results)**: what's published about AI and Eggon, and what we haven't measured.
5. **[Read the limits](https://regenesys-two.vercel.app/limits)**: what we can't stop.

## For the judges

| Criterion | Weight | Where to look | What's missing |
|---|---|---|---|
| Incentive design | 30 | [How pay works](#how-pay-works), [`scoring.py`](packages/core/scoring.py), [20 attacks on the real code](evidence/attacks/system.md) | Real people instead of assumed ones |
| Technical execution | 25 | [Run it yourself](#run-it-yourself), [`tests/`](tests), [whole round on a local chain](scripts/local_round.py), [the hosted server on one](scripts/hosted_round.py), `make verify` | Real people on testnet |
| Market | 15 | [Published error rates by language](FACTS.md#eggon-and-ai) | A named buyer |
| Bittensor fit | 10 | [`packages/chain/`](packages/chain), [facts we checked](FACTS.md#bittensor), [subnet 782 on testnet](docs/TESTNET.md) | Independent people on it |
| Scalability and economics | 10 | A language's rate falls as AI catches up, so pay moves to where it's needed | Measured costs per clip |
| Go-to-market | 10 | [Plan](PLAN.md): start with Eggon and Hausa around Lafia | Real speakers, not signed up yet |

## The problem

AI hears some languages far better than others. In Meta's own published table, its large speech model gets **32.3%** of characters wrong in Eggon, which had 6.5 hours of training audio. In Hausa it's **3.5%**, from 836 hours. ([Source and other languages](FACTS.md#eggon-and-ai))

AI does know some Eggon, and some recordings exist. There just isn't much, and it's hard to pay strangers for more, because you can't tell whether a clip in a language you don't speak means anything.

## How it works

```mermaid
flowchart LR
  A[Six similar pictures,<br>one glows] --> B[Speaker describes it aloud]
  B --> C[Five random listeners<br>pick a picture]
  C --> D{Four of five right,<br>and right language?}
  D -->|yes| E[Clip passes]
  D -->|no| F[No pay for the clip]
  E --> G[About 15 in 100 go to<br>a second panel]
  K[Clips with known answers] --> C
```

- **The pictures are alike on purpose,** so no single word gives the answer away.
- **Nobody types a transcript.** If strangers find the picture, the words carried the meaning.
- **AI never judges a clip.** If it did, mumbling to confuse it would pay.

### Teach AI

Clips that strangers understood can teach AI the language, if their speaker says yes. That question starts at no.

- **Lessons and tests never mix.** Each heard clip is drawn for one or the other before anyone asks. A lesson comes with its answer. A test never does, not even afterwards.
- **A clip with its answer out stops checking people,** or a cheat could buy the answers.
- **AI has no vote and no pay.** A test result doesn't change a language's rate. That still comes from our own test of the best AI.
- **Teams ask to join at `/team`,** and the owner answers each one, because they're given people's voices. Until then their key opens nothing.
- **Clips paid for on the subnet can teach too,** if their speaker said yes. Run the validator with `--school-port`. Tested with simulated people only.

[`examples/ai_learner.py`](examples/ai_learner.py) is a small working agent. It learns which sounds go with which words, enough for the tones in our tests and not for real speech. Swap in your own model.

### Where it runs

| Piece | Where | What it holds |
|---|---|---|
| All pages | Vercel | Nothing about people. It passes recordings on to our server and doesn't store them |
| The server: rounds, votes, voices | Railway, one private volume | Voices and answers. No names |
| Server address | `API_URL` in the Vercel project's settings | |

## How pay works

This is the plan for the test network, where rewards have no cash value. It already runs on a private local chain with simulated people, using made-up language rates.

1. **Each language has a rate from 0 to 1.** It's how far native speakers beat the best AI on separate clean clips, counting luck against us. If AI does as well as people, the rate is zero.
2. **Speakers share 60%,** by clips that passed.
3. **Listeners share 40%,** by how they do on clips with known answers. A wrong pick costs half a point, so guessing loses.
4. **A listener's vote counts** only after 10 known-answer clips with at least 70% of their picks right, and only while they keep it up: the latest 20 are what count, and pressing "I can't tell" too often loses it.
5. **A clip that fails its second panel** cancels three good ones.
6. **What isn't earned isn't handed out.** It goes to the burn.

[Every rule, and why it's there](docs/INCENTIVES.md)

## Attacks

**Simulation, no people took part.** Scripted cheats against the real server, validator and pay code, 450 clips each in three runs. It assumes an honest listener is right 90% of the time, which is a guess until the 20-clip test. Bold means it's over our limit, or we have no defence.

| Attack | Pays, next to honest work |
|---|---|
| Secret code, 30% of listeners are friends | 1.1% |
| The same, and everyone else always guesses | 3.8% |
| Secret code, 50% of listeners are friends | **9.5%** |
| Secret code that strangers all take for the same picture | **21.1%** |
| Speaking Hausa for the Eggon rate | 0.0% |
| Sending an old clip again, louder, trimmed and re-encoded | 0.0% |
| Saying "picture two" | 1.3% |
| Mumbling to confuse AI | 5.7% |
| Listener clicking at random | 0.0% |
| Listener with a long honest past who starts clicking at random | 0.0% |
| Listener with a long honest past who starts always pressing "I can't tell" | 0.0% |
| Listener who recognises the owner's recordings and clicks through the rest | **22.2%** |
| A machine voice that says the right thing | **108.8%** |

**A corrupt validator:** `make verify` caught 20 of the 24 lies we told on a copy of a published run. It can't catch invented votes, someone wrongly said to have left or deleted their voice, or a record cut short.

[Every attack](evidence/attacks/system.md), [the corrupt validator](evidence/attacks/validator.md) and [the pay formula alone, 30,000 clips a row](evidence/attacks/simulation.md)

## What isn't solved

- **Friends can cheat together.** Half the listeners being friends is enough for 9.5% to 15.0% of honest pay.
- **One person can hold many accounts.** Invitations slow that down and don't stop it.
- **A good synthetic voice could pass as a person.**
- **A listener who can spot every known-answer clip** can click through everything else and still be paid.
- **We can't prove a mother tongue,** only that strangers understood.
- **Short copied clips can slip past the copy check.** New pictures every round are the main defence.
- **Not shown yet:** real speakers, a real phone, people on the public test subnet.

[The full list](docs/LIMITS.md)

## Run it yourself

You need Python 3.12, ffmpeg and Node 22.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -c requirements.lock -e ".[dev]"
npm ci --prefix web && npm run build --prefix web
git config core.hooksPath .githooks   # stops keys and voices from being committed

pytest                                # rules, scoring, privacy, whole rounds
python attacks/system.py              # every attack against the real code, about 20 minutes
python attacks/simulate.py            # the pay formula alone, same seed
python attacks/validator.py           # 24 lies a corrupt validator could tell
```

**Check our claims.** Python 3.12 and nothing else. It redoes every sum in the published runs:

```bash
make verify       # or: pnpm verify
```

**Compare our testnet run with the public chain.** It reads only, and needs no keys:

```bash
pip install -e ".[chain]"
python scripts/on_chain.py
```

**Run a whole round on a private Bittensor chain** (needs Docker). It's free and uses throwaway keys. Scripted phones speak in tones and other scripted phones decode them, so it tests the machinery, not people:

```bash
pip install -e ".[chain]"
scripts/localnet.sh start
python scripts/local_round.py         # add --open if api.drand.sh is blocked where you are
python scripts/local_round.py --phones    # four of them use the real app in browsers. Needs node, Playwright and web/ built
scripts/localnet.sh stop
```

**Try the app on your computer:**

```bash
python -m station invite "Me" --speak --listen --languages ego --read-aloud
python -m station serve               # add --drafts for the seven unchecked languages
```

Listeners get nothing until known-answer clips exist. Someone who records beside you makes those, with a link from `--speak --gold`. `--read-aloud` means you'll read people the consent words yourself, because nobody has recorded them yet.

**Check the site in a browser,** here or live (needs Playwright):

```bash
node tests/e2e/site.js
BASE=https://regenesys-two.vercel.app node tests/e2e/site.js
```

**Run whole rounds through a live server** with `scripts/live_check.py`. Its people and tones are synthetic, so it only runs while the server points at throwaway storage.

### Settings for hosting

[`.env.example`](.env.example) lists every setting. The server runs from the [`Dockerfile`](Dockerfile), without root.

| Where | Setting | What it does |
|---|---|---|
| Vercel | `API_URL` | The server's address |
| Server | `SITE_URL` | The site's address, used in links |
| Server | `REGENESYS_APP_DATA`, `REGENESYS_DATA` | Private folders for the app and the 20-clip test |
| Server | `OWNER_KEY` | Lets the owner make invitations from their own computer |
| Server | `GATE1_OPERATOR_KEY` | Opens the 20-clip test's progress page |

### What's where

```
web/          the site and the app's screens
station/      the app's server, and the miner validators talk to
validator/    rounds, panels, pay and weights
packages/core scoring, pay, pictures, audio checks
packages/chain signed and sealed requests, who's on the subnet, weights
benchmark/    the 20-clip test, AI runs, report
attacks/      every cheat we tried, as scripts
evidence/     the pass rule and every result
```

## Documentation

[Facts and sources](FACTS.md) · [Plan](PLAN.md) · [Build log](BUILDLOG.md) · [Pass rule](evidence/PROTOCOL.md) · [Consent](docs/CONSENT.md) · [Limits](docs/LIMITS.md) · [Pay rules and why](docs/INCENTIVES.md) · [Audit and fixes](docs/AUDIT.md) · [Going to testnet](docs/TESTNET.md) · [Running the 20-clip test](docs/GATE1_OWNER.md) · [Hausa check sheet](docs/HAUSA_CHECK.md)

## What came before

- [Ohùn](https://github.com/DrApkFile/Ohun) is a testnet subnet for mixed English-Yoruba transcription. It scores against existing transcripts. We make new speech where none exist.
- [Speaker-listener picture games](https://arxiv.org/abs/2005.07064) and a [Ghanaian project](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12301755/) that collected speech from image descriptions came first.
- The app's recorder look took its idea from Tonal, a free Framer template. No code or artwork was copied.

## How it was built

Everything here was written during the event. AI coding tools wrote most of the code and docs under the owner's direction, and the [build log](BUILDLOG.md) records what was decided, what broke and what was cut.

MIT licence. See [LICENSE](LICENSE).
