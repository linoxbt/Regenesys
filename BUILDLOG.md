# Build log

Newest first. AI coding tools wrote most of the code and docs, under the owner's direction.

## 24 December 2026: phase 0

**Built**

- Scoring for six pictures, with "I can't tell", listener pay and gold rounds
- Picture rounds that can't be solved without the audio
- A simulation of the attacks that don't need a chain. A dishonest validator and a synthetic voice aren't tested yet
- The Gate 1 recording and listening page, the AI runner and the result report
- A check that stops keys, voices, names and phone numbers reaching Git

**Checked**

- `pytest`, plus a phone-sized browser run with a fake microphone: record, send, drop the connection, listen, delete
- One public Eggon clip through Meta's 300M model, to prove the pipeline works. It isn't a result
- Testnet prices and limits, read live. Nothing was registered or spent

- The recording page is live on Railway with a private volume, in Europe, pinned to commit `85f34e6`. A synthetic beep was recorded and heard over HTTPS in throwaway storage, never in the real session. The real session kept its links through a move and two restarts

**Went wrong**

- The spec's way of making pictures gave the answer away. A picker with no audio found it 92.0% of the time. The new layout brings that to 16.4%, against 16.7% for chance.
- My first version of the new layout mixed up its second feature between rows. The property tests caught it.
- The page's "too short" message was wiped by a background save. Fixed.
- The spending cap reserved a typical cost, so one long answer could have passed it. It now reserves the worst case.

**Decided**

- AI is asked three times per clip, in different picture orders, so "8 of 20" is read as 24 of 60
- "Best AI" includes the version that gets a word list and examples. That's harder on us
- "I can't tell" costs a listener nothing in trust, but a clip with too few real answers isn't decided
- We draw our own pictures instead of using an icon set
- The page uses plain JavaScript with no build step, so it loads fast on cheap phones
- The finished session downloads only with the operator key, and only when every clip and listen is in
- Railway's usage is estimated at about $1 a month for this page, from 0.1 GB of memory at $10 per GB. It's capped at 0.5 GB and 1 CPU

**Not done:** no recordings, no paid AI run, no GPU run, no subnet.
