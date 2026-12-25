# Plan

About 6 hours a day, which is a guess until the owner confirms it. That makes roughly 150 hours from 24 December to 17 January. All times are Lagos.

| Dates | Phase | Hours | Done when |
|---|---|---|---|
| 24-25 Dec | **0. Setup.** Facts, scoring, attack simulation, recording page | 10 | Tests pass in CI |
| 25-27 Dec | **1. The 20-clip test** | 14 | **Gate 1:** the result is in and the owner decides |
| 28-31 Dec | **2. Core.** Protocol, station, validator, local chain | 24 | **Gate 2:** a full round on a local chain with scripted clients |
| 1-3 Jan | **3a. Phone app,** consent, audio checks | 18 | **Gate 3:** real people finish a round on their own phones |
| 4-6 Jan | **3b. Testnet,** two languages, weights | 18 | **Gate 4:** weights that trace back to real votes |
| 7-10 Jan | **4. Bigger test and every attack** | 24 | **Gate 5:** all results published, bad ones included |
| 11-14 Jan | **5-6. Public site, verify command, docs** | 24 | **Gate 6:** a stranger checks our claims in 3 minutes |
| 15-16 Jan | **7-8. Video, pitch, clean-copy test** | 12 | Ready to send |
| 17 Jan | **Submit** | 3 | Sent |
| 18-19 Jan | Spare | | Closes 19 Jan 08:59 |

**Changed 24 December:** the owner asked for the app to start before Gate 1, with the 20-clip rule unchanged. The app and its server came forward. The owner then asked for the app's look and logo, which are done. Later that day the owner took the public site off hold too, so it came forward and is live. On the same day the owner said yes to building the subnet on a local chain before Gate 1. Testnet, spending and the 20-clip pass rule still wait.

**Changed 25 December:** the owner brought testnet forward, before the 20-clip test, using free test tokens. The test and its pass rule haven't changed. Until it sets a language's rate, the validator burns every token. Mainnet stays closed.

## The core, on a local chain

| Phase | What gets built | Done when |
|---|---|---|
| **0. Set up** | Chain, SDK, checks, facts | `scripts/chain_check.py` passes here and on GitHub |
| **1. Risky part** | The 20-clip test. Needs real speakers, so it runs alongside | **Gate 1:** the owner decides |
| **2. Core** | Miner and validator as separate programs with signed messages. Votes to points, points to weights. Evidence files | **Gate 2:** a full round on the local chain with scripted people. `scripts/local_round.py` |
| **3. Full loop** | The phone app on top of the miner, two languages, whole rounds on the local chain | `scripts/local_round.py --phones` passes here and on GitHub. The owner opened testnet on 25 December, before Gate 1. Gate 3 also needs real people on their own phones |
| **4. Numbers** | Many rounds, every attack in section 8.4, a dead station, restarts, duplicate uploads | Every result published, bad ones included: `evidence/attacks/`. `scripts/local_round.py --hard` passes here and on GitHub |
| **5. Feel real** | The site shows the subnet's own evidence, labelled as simulated until people take part | Built: the `/run` page and the real attack results. Still to do: watch a first-time visitor use it |
| **6. Audit** | Every issue a hard review found | Each one fixed with a test, or listed as waiting on people, money or the owner: `docs/AUDIT.md` |

Targets by 10 January: 100 Eggon clips, 8 speakers, 10 listeners, 40 Hausa clips. If we get fewer, we publish the real number.

## Dates that can't move

- **25 Dec 08:59:** Checkpoint #2 closes. We send an honest early prototype only if the organizers accept it.
- **1 Jan:** Gemini 3.8 Flash doubles in price.
- **By 4 Jan:** register the testnet subnet. Only one can register every 2.4 hours, network-wide.
- **23 Jan:** results. The subnet stays up until then.

## If we fall behind, cut in this order

1. Separate reward mechanisms
2. The fake-voice detector
3. Extra languages
4. Animations
5. The installable app

Never cut consent, gold rounds, the AI baselines, the attacks or the verify command.

## Biggest risks

| Risk | Plan |
|---|---|
| AI already does well on Eggon | Try Eloyi, then Migili or Gwandara. If two fail, stop |
| Not enough speakers over the holidays | The test needs at least 4 Eggon speakers and 3 listeners. Start calling on 24 December |
| Speakers have no word for a picture | Two speakers review the pictures before anyone records |
| Test TAO doesn't arrive | Ask in the hackathon Telegram this week |

## Money

$50 in total, with at most $10 on AI. The AI runner refuses to go past its cap.
