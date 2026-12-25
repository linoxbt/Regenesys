# Build log

Newest first. AI coding tools wrote most of the code and docs, under the owner's direction.

## 25 December 2026: the repo is public, and two faults its checks found

- **A test asked too early.** The hosted round looked for a scripted speaker's recordings before that speaker had agreed to take part. The server rightly refused. The test now waits. Its pass rule is the same
- **A stopping server didn't wait for its validator.** The validator could run on for a moment by itself. The server now waits up to 10 seconds, then ends it, and none can start while the server is stopping: `test_the_server_never_leaves_its_validator_running`, `test_no_validator_starts_once_the_server_is_stopping`

## 25 December 2026: a list to choose from, and testnet

The owner asked for two things: let listeners browse, and connect the chain, using the test tokens claimed the day before. That opens testnet before the 20-clip test. The test and its pass rule are unchanged.

**Built**

- **Listeners choose from a list** of up to six recordings. Which six is drawn by lot, and the list shows only the language and length, so nobody can go looking for a friend's clip. Once they start one they must finish it, or say it's bad
- The dashboard says how many recordings are waiting, and tells speakers that someone else has to listen
- **The hosted server can be on the subnet.** It makes and holds its own keys, gives each invited person a place, and runs its own validator beside the app. If the chain is down, the app carries on
- The control page shows the subnet: the validator, places, the last pay round, and when to add test tokens

**Went wrong**

- The first try to make the subnet on testnet was refused, because someone else had taken the slot seconds before. Nothing was spent. The script now waits for the block a slot opens
- Stopping the server left its validator running. It now stops with it
- On the live server the chain couldn't be read. The server gives up root's powers but still had root's home folder, where the Bittensor library looks for a cache. My GitHub test never got that far, because its chain can't be reached. The app and the 20-clip test weren't touched
- The live validator crashed the first time it ran: it asks Git which code it's running, and the hosted image has no Git. Nothing was sent. GitHub's test of the image only loaded the validator and never started it
- Our first stake was refused, with nothing staked. A new subnet's pool is so small that 0.1 test tokens would move the price about 19%, so we staked 0.02
- The server could have paid twice for one person's place, by trusting an old copy of the subnet. It now looks at the chain first, and there's a test for it
- Opening testnet made one of our own checks weaker. A validator that calls a simulated run a testnet run used to be caught twice, and is now caught once, by the language rates. We still catch 20 of 24 lies. `evidence/attacks/validator.md` has the new result

**On testnet:** Regenesys is subnet 782. The second try got the slot for 1 test token. A place on it costs about 1 token at first and halves every 72 minutes, so the validator can't join cheaply until the evening. It joined at about 15:07 UTC for 0.116, got its permit, and sent its first shares at 16:32 UTC. All of them are burned, because no language has a measured rate yet. They stay hidden on the chain for a while. By 18:11 UTC they were readable: all of them go to the burn. The chain didn't act on them, because our owner's place holds about 40 times the validator's stake and sends nothing. So the checker now allows one gap, and says so when it uses it: everything was to be burned, and the chain gave nobody a share. If anyone is owed pay, a gap still fails. It still catches 20 of our 24 lies. The testnet validator's first round is now in `evidence/runs`, and `scripts/on_chain.py` finds its signed shares in block 8,739,342.

**Tried on a private chain, with scripted people:** `scripts/hosted_round.py`. With no language rate, every token was burned, as it should be.

## 25 December 2026: one dashboard, one account page

The owner found the app's pages scattered. Recordings, pay, languages, choices and sign-in each had a page of their own.

- **Dashboard:** speak, listen, pay, what counted, and every recording
- **Account:** sign-in, languages, choices, where pay will go, and deleting
- The menu went from nine places in the app to five. Deleting stays in it, because the words people agree to say it's there. The old addresses lead to the page that has each thing now
- The logo and name lead to the front page. For someone whose key is only in their link it opens beside the app, or they'd lose their place
- On the website, "Sign in" says "Dashboard" on a phone that's already signed in

## 25 December 2026: pages for the owner, for AI teams, and for pay

The owner asked whether every page was built. Three weren't: running the app needed a command line, AI teams had no way in, and nobody could see their pay.

**Built, and live since 25 December, 08:35 UTC**

- `/owner`: answer AI teams, hear reported recordings and keep or delete them, take out bad known answers, invite people, and see what each language needs next
- `/team`: a team asks to join, waits for a yes, then downloads lessons and starts a test
- My pay, in the app's menu. It says "No pay yet", because nobody has been paid. People can save a public wallet address. Anything that looks like secret words is stopped on the phone and never sent
- A clip the subnet paid for can become a lesson, if its speaker said yes. That changed what subnet speakers agree to, so the wording is now version 3.1

**Went wrong**

- The new wording made our own published runs fail `make verify`, which compared every clip with today's version. A run now names the version its speakers agreed to, and every clip must match it. The first runs are held to 3.0
- A team waiting for an answer would have been let in if we ever went back to the version that's live now. It's stored as stopped until the owner says yes

**Checked on the live site:** the owner's page with and without its key, a made-up team key refused, and My pay with a throwaway account that was then deleted. An upgrade rehearsal kept every old clip and vote, and this time going back also works.

**Not done:** no real person or AI team has used any of this. The new sentences in seven languages are unchecked. There's still no public address where people can write to us.

## 24 December 2026: smaller on a computer

The owner found everything too big on their monitor. I had made words and pictures grow with the screen so the wider page wouldn't look empty. That was the wrong fix.

- Nothing grows on a big monitor now, and everything on a computer is a tenth smaller. The home page headline went from about 82 to 55 pixels
- The page still fills the width. Phones haven't changed

## 24 December 2026: signing in, and AI that learns

The owner asked for a login, and for AI and AI agents to learn languages from people.

**Built, and live since 24 December, 22:21 UTC**

- Sign in with a fingerprint, face or phone PIN (a passkey). No email and no password, so there's still no name beside a voice. A private link is the way in for phones that can't
- A third question for speakers: may AI learn from your recordings? It starts at no
- Clips that strangers understood become lessons for AI teams we let in. Other clips are kept for tests, and their answers are never given out
- A public page, Teach AI, with each team's score beside the people who heard the same clips
- A small example agent. In our test it found 0 of 20 pictures before any lesson and 20 of 20 after 180. The "language" was made-up tones, so that proves the plumbing and nothing about real speech

**Decided**

- AI doesn't vote, isn't paid, and doesn't change a language's rate by scoring well here
- A clip given out as a lesson stops being a known-answer check, or a cheat could buy the answers

**Checked on the live site:** joining, turning on sign-in, signing out and in again, and deleting, with a software fingerprint and no recording. An upgrade rehearsal kept every old clip and vote. Going back to the version before would stop new people from joining, so a fault has to be fixed forward. The first check stopped halfway and left one empty test account behind, with no recordings.

**Not done:** no real person has said yes, so there are no real lessons. No real phone or fingerprint has been tried, only a software one. The new sentences in seven languages are unchecked.

## 24 December 2026: the whole width of a computer screen

The owner opened the site on a big monitor and found empty bands down both sides. The app was worse: a strip 576 pixels wide.

- The site and the app now use the whole width. On a computer the app puts the pictures on one side and the keys on the other
- Phones look the same as before
- Checked at 1905 by 962 and 1366 by 650 on every page and app screen, with a test beep for a voice

## 24 December 2026: an app anyone can use

The owner said it plainly: they had asked for languages people can speak, and got translated screens. And the site was tests and results, with no way for a visitor to start. Both were right.

**Built**

- Start with no invitation: pick one of eight languages, speak or listen, agree, record
- My recordings, with what happened to each, languages, inviting a friend, reporting a clip
- Speaking works before anyone is there to listen. The clip waits up to 30 days
- The home page leads to the app. Simulated runs, attacks and results moved to small links at the bottom

**Fixed, from two fresh reviews**

- One person could stop every round and all pay on the subnet, in two ways
- Leaving and coming back gave a second vote on a clip
- The rest is in `docs/AUDIT.md`

**Fixed, from a third review of the open app only**

- 70 half-sent recordings took the server from 64 MB to 456 MB, near its 500 MB limit. The same attack now ends at 78 MB
- Small sounds that are slow to decode held up every page, the 20-clip test included. Other pages now answer at once
- Speakers would have been stuck for 30 days after ten recordings, however many strangers had heard them
- Nine more, all in `docs/AUDIT.md`

**Decided**

- People who join by themselves are held back when it's crowded. Invited people aren't
- Early listens, before a language has known answers, never count. Speakers still see how they did
- The doors stay shut on the server until the owner sets `OPEN=yes`
- No pay in the open app, and it says so before anyone starts

**Put live, with the owner's yes**

- The server first, with sign-up open, then the site. The 20-clip session's 15 links gave exactly the same answers before and after
- One join, agree, record, play back and delete through the public address. The sound was a synthetic beep in the live app's storage, minutes after sign-up opened, and it was deleted straight away. It wasn't in the 20-clip session

**Not done:** no real person has used it.

## 24 December, the audit

The owner asked for a hard audit of everything, then for every issue to be fixed. Each issue, its fix and its test is in [docs/AUDIT.md](docs/AUDIT.md).

**The worst ones**

- In a busy pay round, rounding could make the burn -0.000000002. The chain refused it, and the same round was then retried for ever. Nobody would have been paid again
- A trusted listener could press "I can't tell" on everything and be paid. Trust also never ran out, so our published 0% for random clicking was only true of someone who started early
- `make verify` passed 12 kinds of false record, including a simulated run called real. It now fails anything that's left out, not only what's wrong
- On the phone, any refused upload deleted the recording

**Decided**

- Someone who presses "I can't tell" isn't replaced on the panel. Replacing them would swap strangers out of a secret-code clip until only friends were left
- Known answers now come from clips two groups agreed on, as well as from people recording beside the owner. That makes them harder to spot, and it grows by itself
- A clip counts once in the language rate. Three listeners on one clip, or three picture orders, aren't three separate tests
- The AI comparison refuses to start if it can't finish inside the cap
- An invitation is refused where nobody has recorded the consent words, unless the owner promises to read them aloud
- The older published runs were taken out of `evidence/runs`. They don't meet the stricter checks, and they're still in Git's history at `93dc42a`

**Went wrong**

- The new limit of one upload at a time per link broke our own scripted phone in the hard round, because it gave up on "busy" where the app waits. The script now waits too
- The first version of the "long honest past" attack counted the honest pay as well, which made cheating look better than it was

**Not done:** anything that needs people, money or the owner's yes. The live server still runs the version from before the audit.

## 24 December, a fuller home page

The owner found the home page too brief, so it now tells the whole story in about 800 words, up from about 100: the problem and its figures, a round step by step, who takes part, how pay follows the gap, the record of votes, the attacks, why Bittensor, privacy, what's built and what isn't, and six common questions.

- What beats us is on the home page too: the lucky code word over our limit, and the machine voice we can't detect
- Every number is listed in a test that ties it to `FACTS.md` or the code. A new number fails the test until it has a source
- The chart of how pay follows the gap uses made-up scores and says so
- All 98 new sentences are drafted in the seven languages, still unchecked

**Went wrong:** the new lists borrowed a class name from the menu icon and collapsed on top of the next section. The browser test missed it and a screenshot showed it, so the test now looks for text that spills out of its section. It also caught a French label too wide for phones.

## 24 December, seven languages

**Built**

- The owner asked for Mandarin, French, Spanish, Korean, Yoruba and Igbo. With Hausa, that makes seven languages beside English
- **The app:** every screen in all seven, picked from a list in the header. A language's words load only when it's chosen. If they can't load, the screens stay in English, and that's what the consent record says
- **The website:** the home page, how it works and the practice round, at addresses such as `/yo` and `/fr/how`. The build stops if a sentence has no translation. The evidence pages stay in English
- **Speaking:** people can be invited in all of them. A language nobody has measured pays nothing, which now has its own test

**Decided**

- An AI drafted every translation, so the app offers none of them to real people until a native speaker has checked its sheet in `docs`. The website's drafts are public, say so in the footer, and ask search engines to skip them
- Chinese and Korean use the phone's own fonts, because ours would be megabytes. Yoruba and Igbo needed dotted letters and tone marks our fonts lacked, so those are cut from the same open fonts, about 16 KB in all

**Went wrong**

- The new language button made the site 6 pixels too wide on a 320-pixel phone, and pushed the app's menu button to a second line. The browser test caught the first. I only saw the second in a screenshot, so it's now tested too

## 24 December, core phase 5: the subnet's evidence on the site

**Built**

- A page for one published run, `/run`. Each clip is a column of its five votes. Pick one to read what happened. Below it: how the pay split, what each account earned next to what the chain paid, and the ten lies we told, with the two that weren't caught listed first
- The cheat page now shows the 18 attacks on the real code instead of the formula table. The code word that's over our limit and the machine voice have their own buttons, marked "Over our limit" and "Not solved"
- The home page shows the same run. "Faking it doesn't pay" became "Most tricks don't pay", because a machine voice does

**Went wrong**

- On a phone, tapping a clip changed text that was off the screen. The result now sits above the clips
- The first labels said a listener "didn't find it" when they had, but in the wrong language. They now say yes vote and no vote
- On a small phone the clips are taller than the screen, so the result could still be out of sight. It now stays at the top while any clip is showing
- The practice round check failed at random on a busy machine, 5 times in 24. The test tool tapped keys that were still sliding in, and moved the page about. The test now waits for them. 24 of 24 since
- A new subnet takes the commit-reveal setting for only a few seconds in every 20 or so. My script gave up too soon and failed one GitHub run before the round began. It now waits through more than one cycle
- The app crashed after someone's first clip when the server was a version behind, because that server doesn't send earnings. I found it before the merge by running the new app against the live server's version. One person in the browser test now always has an older server
- One GitHub round failed because the warm-up never ended. My script waited for ten known answers per language from everyone, and clips planted in another language don't count. A guesser can hear all 40 clips and still fall short: 4 times in 1,200 with the real scheduler. That fits the failure, but its log didn't name who was short, so it isn't proven. The guesser may now stop once nothing is left to hear, honest listeners still need all ten, and a timeout names who is short

**Decided**

- Every number on these pages is read from `evidence/` when the site is built. The build stops if the run it shows isn't marked as simulated on a private chain, so the words can't be left on a real run by mistake, or the other way round
- The formula-only table stays in `evidence/attacks/simulation.md` and `make verify` still repeats it

**Not done:** nobody outside the project has tried the pages.

## 24 December, core phase 4: every attack

**Built**

- `attacks/system.py`: 18 attacks against the real station, validator and pay code, on a simulated clock, 300 clips each. The people are scripts. Results are in `evidence/attacks/system.md`, with everything over its limit marked
- `attacks/validator.py`: ten lies a corrupt validator could tell, written on a copy of a published run. `make verify` catches eight
- `scripts/local_round.py --hard`: every cheat at once on the private chain, 29 hotkeys, all ours. Three stations are up, two are killed without warning, one never comes back, and the validator is killed too. One speaker sends every clip three times. At the end the validator pays a friend behind the record's back, and reading the chain catches it

**Went wrong**

- **Quick friends got more than their share of the panel.** Work went to whoever was free first, so friends who never left got 45% of the seats with 30% of the listeners, and 23 of 200 coded clips passed. Listeners are now drawn by lot from everyone present. The same attack then got 33% of the seats and 5 of 300 clips. Pay fell from 6.3% to 1.9% of honest pay. Both were under the 10% limit
- 1 of 12 attacks with a limit went over it: secret code that strangers all take for the same picture, 30% friends (22.0%, limit 10%)
- The first full attack run said one copied clip got paid. That was the cheat's own honest original, counted by mistake. Copies are now of somebody else's clip
- The first hard round failed: 1 of 6 secret-code clips passed both panels. The scripted strangers could read the code, all in the same way, and it happened to fit. The code is now one that strangers can't read, and the case where they all misread it became its own attack
- The validator worked out everyone's trust again for every seat it handed out, which got slow as rounds piled up. It now does it once per look

**Decided**

- No limit was changed after seeing a result. Attacks the spec sets no limit for say "reported only"
- A phone holds two clips at a time. The rest wait at the validator, and the 15 minutes to answer start when the phone gets the clip
- Listeners have 30 seconds instead of 15 minutes in the hard round, so a dead station's seats come free in time. That option only works on a local chain

**Not done:** no real person has tried to cheat it. No detector for machine voices.

## 24 December, core phase 3: the phone app on the subnet

**Built**

- The real app now works on top of the miner. `scripts/local_round.py --phones` runs the whole round with four of the scripted people in phone-sized browsers: an Eggon speaker, a Hausa speaker and two listeners, half of them on the draft Hausa screens. They only press the app's own buttons
- A consent screen for the subnet, version 3.0. It says results go on a public record, and that test tokens have no cash value. Older consent doesn't count there
- The app shows the test tokens the chain holds for that person. The number is read from the chain, never worked out by us
- The record now notes when the chain paid, and in what shares

**Went wrong**

- **A new epoch's weights could replace the old ones before the chain had paid on them.** Everyone in the older epoch would have earned nothing. The next epoch now waits for the chain
- **Anyone who earned enough got a validator permit, and the station let any permit holder ask people for recordings.** On a small subnet that's nearly everyone. The owner now names the validators a station trusts
- The made-up tones didn't survive phone audio compression, so every browser clip failed at first. That was the test's fault, not the app's
- One full round failed on GitHub after passing here. The scripted listeners ignored tones that should have been there and weren't, so about 1 honest clip in 25 could not be understood. Fixed in the test script. No scoring rule changed
- A second full round failed on GitHub because one listener earned nothing. That log couldn't say why. Work goes to whoever is free, so the likely reason is that a slower listener was never given a stranger's clip. The check now fails if anyone judged a clip and wasn't paid, allows at most two listeners with no work, and prints the counts
- The first version showed a share of the pay, which drops to zero in every quiet epoch. It shows tokens earned instead

**Decided**

- The microphone in this test is synthetic and the ears are a decoder. Everything between them is the real app
- One speaker loses signal, closes the page and comes back. Another deletes everything at the end, and both programs are searched for leftover copies

**Not done:** no real phone, no iPhone browser, no real people. Gate 3 needs them.

## 24 December, core phase 2: miner, validator and pay

**Built**

- The validator is its own program (`python -m validator run`). It reaches people only through requests signed for their hotkey, and the station checks the signature, the receiver, the time, replays and the validator permit
- Votes become points, points become pay, and pay becomes weights on the chain. Each clip is paid once. A failed second panel leaves a debt that carries over
- A record of each run: votes, scores, weights and what the chain showed. Each file holds the hash of the one before
- `make verify` redoes the sums with plain Python. No keys, nothing to install
- `scripts/local_round.py`: a whole round on a private chain. Scripted phones speak in tones, other scripted phones decode them, and nobody is told the answer. One mumbles, one copies, one guesses, and the validator is killed halfway

**Went wrong**

- **Clips picked for a second panel could never be paid when there were fewer than ten good listeners.** The first full run showed it. Now a second panel is drawn only when it can be filled, and dropped after a day if nobody comes
- A clip sent back after a judge lost trust could get stuck unpaid
- A hostile station could have dripped bytes at the validator forever, or sent a small packed file that grows huge. Replies are now capped in time and size and never unpacked
- The SDK read the hotkey from disk for every signature. It's now loaded once

**Decided**

- Listen tasks carry the sound inside them. A link would have told a listener's station whose recording it was
- One person, one hotkey. Votes count by coldkey, taken from the chain, never from the station
- Language rates come only from the benchmark file. Without one, everything is burned. Made-up rates are refused off the local chain
- The code can only reach the local chain. Testnet has to be added on purpose, after the owner's yes
- The hosted app is unchanged: one program, no chain

**Not done:** no testnet, no real people. Recordings aren't encrypted between station and validator yet, so they stay on one machine.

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
