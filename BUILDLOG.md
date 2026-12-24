# Build log

Newest first. AI coding tools wrote most of the code and docs, under the owner's direction.

## 24 December, core phase 0: the chain

The owner said yes to building the subnet on a local chain before the 20-clip test. Testnet, spending and the pass rule still wait.

**Built**

- `scripts/localnet.sh` starts a private Bittensor chain, pinned to one exact version and closed to other machines
- `scripts/chain_check.py` makes a subnet, registers a validator and two miners, sends weights, reads them back and checks who gets paid. Throwaway keys, no people
- A GitHub job that runs it with hidden weights, the way testnet works

**Went wrong**

- Hidden weights never appeared on the build machine, and nothing said why. The chain needs `api.drand.sh`, and its container can't reach it from there. The check now says so. `--open` turns hidden weights off for that machine only
- Our leak check missed password-protected wallet files. Fixed, with a test
- The SDK's spending limit refuses to register a subnet. Written into `FACTS.md` for testnet
- The browser test for deleting a voice failed once on GitHub. Deleting worked, but the test only gave the validator one second to drop its copy. It now waits up to 15, and still fails if the copy never goes

**Not done:** Regenesys itself isn't on the chain. No round, vote or score reaches it yet. That's phase 2.

## 24 December, fewer words

The owner found the site and app too wordy: "a professional app, not some documentations frontend".

**Changed**

- Every page and app screen says less. Detail on the site sits in fold-outs. What people agree to stays in full view
- The menu shows names only, behind an icon
- The app's footer is gone, because the menu already had both links
- The app's consent text makes the same promises in fewer words, so it's now version 2.1. Its Hausa draft changed too

**Fixed**

- The home page jumped while loading (layout shift 0.333, now 0)
- On a small phone, a practice listener couldn't see all six pictures and the play key together
- After an answer, the practice round stopped partway down
- A message in the app's listening page covered some pictures
- Opening the menu left a practice recording running

**Seen, not a fault in our code:** Vercel's bot check sometimes challenged our automated browser on the live site. We haven't seen it happen to a person.

## 24 December 2026: the public site, and going live

The owner took the public site off hold and asked for separate pages, a menu, Vercel for the pages and Railway for the server only.

**Built**

- Seven public pages, each with its own address, and a menu on every one. The app's screens have their own addresses and menu too
- A practice round for two people that works without a login. The recording stays in the browser
- Numbers on the site come from the evidence files when it's built, so they can't drift apart
- Pages on Vercel, a server without pages on Railway. The old front page is gone and its address leads to the site. The 20-clip test kept its links and data
- `scripts/live_check.py` runs whole rounds through a live address with synthetic people

**Broke, and fixed**

- Vercel doesn't see the project's settings when it reads a `vercel.ts` file, so the server's address was missing. `vercel.json` has a documented form for it
- The practice round failed once on the live site. It didn't happen again on demand. The likely cause: the "too short" message pushed the record button down, so a quick second press missed. The message now shows on the recorder's own screen, in the app as well, and the browser test checks that the button stays put, on a slowed-down phone
- A phone losing signal during an upload filled the server log with errors. It's handled quietly now

**Decided**

- The owner wrote "add the railway service to the Netlify environment". Regenesys has nothing on Netlify, so the server's address went into the Vercel project's settings
- `regenesys.vercel.app` belongs to someone else. Ours is `regenesys-two.vercel.app`

**Not done:** no real phone, no real people, no real recordings.

## 24 December 2026: the look and the logo

The owner asked for a real design now, taken from a Framer template, and picked the logo. That lifts the hold on the app's look only. The 20-clip rule, the subnet and the public site haven't moved.

**Built**

- The direction comes from Tonal, a free Framer template that looks like a tabletop recorder. We took the idea: a dark display, keys that go down, a dial. No code, pictures or files were copied
- The display draws the person's own voice as they speak, along a dial from 0 to 20 seconds. The gold part starts at 5 seconds, when the clip is long enough
- Gold only means the voice: the picture to describe, the sound, and the next key to press
- The picture to describe is big and always first, so its place on the speaker's screen says nothing about its place on a listener's
- All six pictures fit above the keys on a 360 x 740 screen
- The logo is an R made from one loop with a gold dot. The dot is the voice, the loop is the listener. Files are in `web/src/brand/`

**Checked:** all 279 tests, and both phone-sized browser runs. There is one test fewer because one sentence left the app. Everything on screen in the test pictures is a beep from a fake microphone, not a person.

**Decided**

- Onest for text, because it has the Hausa letters, and Unbounded for the name and the dial numbers. Both are under the Open Font License and served by us, 38 kB in all
- The name next to the logo is still text from `config.py`, so it can change in one place. `logo.svg` and `logo-on-dark.svg` would need redrawing

**Not done:** no real phone, no real people, not online. The logo hasn't been checked against registered trademarks.

## 24 December 2026: Hausa

**Built**

- The whole app in Hausa, including error messages, with a button to switch between Hausa and English
- A sheet for a Hausa speaker to check it, which also has draft Hausa words for the pictures: `docs/HAUSA_CHECK.md`

**Checked:** a phone-sized run in Hausa from consent to listening, with no English left on any screen. Eggon and Hausa rounds also run side by side in simulation, and only trusted Hausa listeners decide Hausa clips.

**Decided**

- An AI tool drafted the Hausa, and people agree to things on those screens. So it's off for real people until a Hausa speaker checks it
- The Hausa picture words stay out of `words_to_fill.json` until someone confirms them
- The live page for the 20-clip test isn't changed

## 24 December 2026: the app, started early

The owner asked for the app now and kept the 20-clip rule. So there's no chain code, visual design or public site here.

**Built**

- The app: invite link, consent, hold to record, listen back, send, choose a picture, delete everything
- A station that looks after people and their recordings, and never learns whether an answer was right
- A scheduler that makes rounds, picks listeners at random, slips in known-answer clips, decides clips and has 15% checked by a second panel
- A check for the same recording sent twice

**Checked, with simulated people and synthetic sounds only**

- `pytest`, and a phone-sized browser run: record, lose signal, close the page, come back, and the clip sends itself once
- Deleting removes all seven copies of a voice in the middle of a panel
- Known-answer and real rounds look the same to a listener

**Went wrong**

- Recognising that a clip *wasn't* Hausa counted as proof of understanding Hausa. Now it only costs trust when missed.
- If a whole panel ran out of time, the clip was stuck forever. Fixed.
- The record button moved while held, so letting go was missed. Fixed.
- If the connection dropped just after sending, the page sat on "Sending…". Fixed.
- Measuring loudness took 0.15 seconds a clip, done the slow way. It now takes almost none and gives the same numbers.

**Decided**

- Newcomers hear only known-answer clips until they've done 10. Otherwise about 50 of their answers would be wasted
- Speakers wait when nobody is free to listen
- Clips are 5 to 20 seconds, because the copy check is unreliable below 5
- The link key sits after a `#`, so it never reaches a server log, and only its hash is stored
- Installing the app on a home screen is skipped. It's on the cut list

**Not done:** no real phone, no real people, not online. Signed requests between station and scheduler come with the subnet.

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
