# Facts

Every rule, limit and price we rely on, with where it came from. Checked 24 December 2026 unless a line says otherwise. **Confirmed** means I read the live source or ran the command. **Not rechecked** means it still rests on the build spec alone.

## Hackathon

Source: [the event page](https://www.hackquest.io/hackathons/2026-Bittensor-Global-Hackathon). Its times are UTC+8. Lagos is UTC+1.

| Item | Value | Status |
|---|---|---|
| Track 1 pool | $11,000: $7,000, $2,000, $1,000 and ten of $100 | Confirmed |
| Judging | Incentive design 30, technical 25, market 15, Bittensor fit 10, scalability and economics 10, go-to-market 10 | Confirmed |
| Checkpoint #1 | 30 Nov to 9 Dec, already over | Confirmed |
| Checkpoint #2 | 13 to 25 Dec, closes 15:59, which is **25 Dec 08:59 Lagos** | Confirmed |
| Holiday break | 22 Dec to 3 Jan, so expect slow replies | Confirmed |
| Final deadline | 19 Jan 15:59, which is **19 Jan 2027 08:59 Lagos** | Confirmed. The rules also say 11:59 PM. We use the earlier one |
| Team | 1 to 5 people, 18 or older, identity check before payout | Confirmed |
| Old code | Must be disclosed | Confirmed |
| Does missing Checkpoint #1 matter? | The page doesn't say | **Open.** Only the organizers can answer |

The [community starter kit](https://github.com/abhirupinspace/Bittensor-Global-Hackathon-Track-1-Master-Repo) says the deadline is 12 January. The live event page says 19 January, so we follow the page.

## Eggon and AI

**We never say AI doesn't know Eggon, or that there's no Eggon data.** Both are false.

| Item | Value | Source |
|---|---|---|
| Meta's Omnilingual 7B on Eggon (`ego_Latn`) | 6.5 training hours, 32.3% character error | [Results table](https://github.com/facebookresearch/omnilingual-asr), `per_language_results_table_7B_llm_asr.csv` |
| Public Eggon recordings | 456 rows: 305, 68 and 83 by split. CC-BY-4.0 | [Meta's corpus](https://huggingface.co/datasets/facebook/omnilingual-asr-corpus) |
| Synthetic Eggon voices | Possible: OmniVoice lists Eggon | [arXiv 2604.00688](https://arxiv.org/abs/2604.00688) |
| Speakers | About 270,000 (2020). The page gives 268,000 | [Wikipedia](https://en.wikipedia.org/wiki/Eggon_language) |

All confirmed. The other languages in the same Meta table, also confirmed:

| Language | Code | Hours | Character error |
|---|---|---|---|
| Eloyi | afo | 7.6 | 40.4% |
| Eggon | ego | 6.5 | 32.3% |
| Migili | mgi | 3.2 | 25.0% |
| Alago | ala | 7.9 | 21.9% |
| Mada | mda | 29.5 | 2.1% |
| Hausa | hau | 836.4 | 3.5% |

Gwandara (`gwn`) and Tiv (`tiv`) aren't in the table. Other models may still know them.

## AI tools

| Item | Value | Status |
|---|---|---|
| `omniASR_LLM_3B_v2` and `7B_v2` | Names exist in `omnilingual-asr` 0.2.0 | Names confirmed. **These two haven't been loaded**, because this machine has no GPU |
| `omniASR_LLM_300M_v2` | Loads and transcribes with `ego_Latn` | Confirmed on one public clip, which only shows the pipeline runs |
| Clip limit | Under 40 seconds, except the Unlimited models | [Confirmed](https://github.com/facebookresearch/omnilingual-asr) |
| GPU memory | About 10 GB for 3B, 17 GB for 7B | Confirmed in the same README, not measured |
| Licence | Apache 2.0 | Confirmed |
| Gemini 3.8 Flash | $0.75 in and $3.75 out per million tokens to 31 Dec. **$1.50 and $7.50 from 1 Jan** | [Confirmed](https://ai.google.dev/gemini-api/docs/pricing) |
| Gemini 3.1 Pro preview | $2 in and $12 out. No free tier | Confirmed, same page |
| Gemini paid tier | Doesn't use our content to improve products. Keeps it for a limited time for abuse checks | [Confirmed](https://ai.google.dev/gemini-api/terms#data-use-paid) |
| Gemini free tier | May use content, and people may read it. **Never send voices there** | Confirmed, same page |

## Bittensor

| Item | Value | How |
|---|---|---|
| SDK | 11.3.17 is the latest. Python 3.10 to 3.14. `btcli` included | [PyPI](https://pypi.org/project/bittensor/) |
| Signed requests | `bt.http_auth.sign` and `verify`. A request expires after 10 seconds, with 2 seconds of clock slack | Read in the installed package |
| Spending limit | `bt.Policy(max_spend_tao=..., allowed_netuids=[...])` | Read in the installed package |
| Register a subnet, testnet | 1 test TAO | Live read near block 8,727,110. It changes |
| Register a neuron, testnet | 0.0005 test TAO | Live read |
| New subnets | One per 720 blocks, about 2.4 hours, across the network | Live read, `NetworkRateLimit` |
| Tempo | 360 blocks of 12 seconds, about 72 minutes | Live read |
| Commit-reveal | On, one-tempo delay | Live read |
| Weight updates | Every 100 blocks at most | Live read |
| Separate mechanisms | 2 at most per subnet | Live read |
| Default emission split | Owner 18, validators 41, miners 41 | Live read |
| Burn | Miner emission sent to the owner's hotkey is burned or recycled. Burn is the default. The subnet's own share doesn't fall | [Confirmed](https://www.bittensor.com/docs/concepts/emission-weights) |
| `127.0.0.1` refused as an endpoint | Yes: "An invalid IP address is passed to the serve function". `10.0.0.5` was accepted | Tried on the local chain |
| Local chain | `subtensor-localnet:devnet`, spec 602, pinned by hash in `scripts/localnet.sh`. Blocks every 0.25 s, ready in about 25 s | Ran it |
| Hidden weights | The chain fetches `api.drand.sh` to reveal them. Without it, the commit is accepted and **the weights never appear, with no error** | Seen on the local chain |
| Spending limit and new subnets | With `max_spend_tao` set, `RegisterSubnet` is refused, because its price isn't known beforehand. On testnet we read the price, get the owner's yes, then send that one step without the limit | Seen on the local chain |
| Trying too early for a new subnet | Refused with "rate limit", and nothing is spent | Tried on testnet, 25 December |
| How fast a free slot goes | Within seconds. The last ones were 720 or 721 blocks apart, so `scripts/subnet.py create --slots 1` waits for the block | Live read, testnet, 25 December |
| Our subnet | **NetUID 782** on testnet, made at block 8,737,800 for 1 test TAO | Read back from the chain, 25 December |
| A place on a new subnet | Starts at 1 test TAO, halves every 360 blocks (72 minutes) down to 0.0005, and goes up by about a quarter each time someone joins | Live read, `Burn`, `BurnHalfLife` and `BurnIncreaseMult` on subnet 782 |
| Stake a validator needs, testnet | Any amount above zero | Live read, `StakeThreshold` is 0 |
| Subnet settings | Can't be changed in the last blocks before an epoch. Wait and send again | Seen on the local chain |

So never mine on the owner's hotkey, because its pay would be burned.

## Rival, prior art and name

| Item | Status |
|---|---|
| [Ohùn](https://github.com/DrApkFile/Ohun), testnet NetUID 753, transcribes mixed English-Yoruba and is scored on human transcripts | Confirmed from its README |
| [Picture games between a speaker and a listener](https://arxiv.org/abs/2005.07064) already exist in research | Confirmed |
| [Ghanaian speech collected by describing images](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12301755/) | Confirmed |
| Noto Emoji: fonts are OFL 1.1, tools and most images Apache 2.0 | [Confirmed](https://github.com/googlefonts/noto-emoji). Not used, because we draw our own pictures |
| "Regenesys" is a US trademark, and a business school of that name has a Lagos office | **Not rechecked.** Get advice before launching commercially |
| Nigeria's Data Protection Act 2023: withdrawing consent must be as easy as giving it | **Not rechecked.** Get advice before collecting at scale |

## Where the two briefs disagree or leave gaps

The build spec wins on dates, gates and pass rules. The execution prompt wins on design and working style.

| Problem | What I did |
|---|---|
| The spec's picture rule (one target, five near copies of it) gives the answer away. Picking the picture most like the others finds the target **92.0%** of the time with no audio | Replaced it. Now 16.4%, and pure chance is 16.7%. Test: `tests/test_scenes.py` |
| The tested scoring module used 4 pictures, but rounds need 6 | Moved to 6 |
| "Best AI at most 8 of 20" doesn't say how to count three picture orders | 24 of 60 answers. Fixed in the [protocol](evidence/PROTOCOL.md) before recording |
| The spec says to report the helped AI separately, and also to use the best AI | Both: it's listed separately, and it counts towards "best", which is harder on us |
| The two briefs number their gates differently | We use the spec's numbers |
| Trust needs 10 gold rounds, but gold is 1 round in 5, so a new listener would do about 50 tasks before counting | New listeners will start with a set of gold rounds. To build in phase 2 |
| The share of clips to re-check isn't given | The simulation assumes 15%. To settle in phase 2 |
| Section 0 of the spec is blank: people, server, domain | Asked at Gate 1 |
| The repo is private, but must be public to submit | The owner switches it in January |

## Our own measurement: spotting a copied recording

Measured 24 December 2026 on Meta's public Eggon speech, with Chromaprint through ffmpeg. The score is the share of bits that differ at the best time shift.

| Clip length | Copies, worst score | Different clips, lowest score |
|---|---|---|
| 7 s | 0.213 | 0.276 (1,200 pairs) |
| 5 s | 0.265 for noisy copies | 0.243 (1,500 pairs) |

Copies were re-encoded, made quieter, sped up by 4%, given added noise or cut by 1.3 seconds. The app calls anything under 0.22 a copy. A 5-second clip cut by 1.3 seconds has too little left to compare, so it isn't caught.
