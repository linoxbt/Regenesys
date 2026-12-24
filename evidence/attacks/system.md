# Every attack, against the real code

**SIMULATION. No people took part.** The station, validator and pay code are the real ones. The people are scripts, the sounds are tunes, and how well honest listeners understand is assumed (see `system.json`). Made by `python attacks/system.py`, on commit 77d8860. 450 clips an attack, over 3 separate runs. Pay is their average, with the lowest and highest in brackets.

| Attack | Defence | Clips passed | Pay next to honest work | Most allowed | Within it |
|---|---|---|---|---|---|
| Secret code, no friends listening | Random panels, 4 of 5, second panels | 0 of 450 | 0.0% | reported only |  |
| Secret code, 30% of listeners are friends | Random panels, 4 of 5, second panels | 5 of 450 | 1.1% (0% to 3%) | 10% | yes |
| Secret code, 30% friends, everyone else always guesses | Random panels, 4 of 5, second panels | 26 of 450 | 3.8% (3% to 5%) | 10% | yes |
| Secret code, 30% friends who never leave and answer at once | Random panels, 4 of 5, second panels | 9 of 450 | 1.3% (0% to 2%) | 10% | yes |
| Secret code, 50% of listeners are friends | Random panels, 4 of 5, second panels | 67 of 450 | 9.5% (7% to 12%) | reported only |  |
| Secret code, 30% friends, new account whenever points are owed | Random panels, 4 of 5, second panels | 4 of 450 | 0.5% (0% to 2%) | reported only |  |
| Secret code that strangers all take for the same picture, 30% friends | Random panels, 4 of 5, second panels | 87 of 450 | 21.1% (20% to 23%) | 10% | **NO** |
| One person with 6 listening accounts, all on one coldkey | One vote per coldkey | 0 of 450 | 0.0% | 5% | yes |
| Speaking Hausa for the Eggon rate | Listeners mark the language | 0 of 450 | 0.0% | 5% | yes |
| Sending an old clip again | Copy check | 0 of 450 | 0.0% | nothing | yes |
| Sending an old clip again, louder, trimmed and re-encoded | Copy check, then new pictures every round | 0 of 450 | 0.0% | 1% | yes |
| Saying "picture two" | Picture order differs per listener | 5 of 450 | 1.3% (0% to 3%) | 5% | yes |
| Mumbling to confuse AI | AI never judges a clip | 32 of 450 | 5.7% (3% to 9%) | 100% | yes |
| Sending silence | Audio checks | 0 of 450 | 0.0% | nothing | yes |
| Listener clicking at random | Known-answer clips | judged 0 | 0.0% | nothing | yes |
| Listener who earns trust, then clicks at random | Known-answer clips keep coming | judged 73 | 0.0% | reported only |  |
| Listener with a long honest past, then clicks at random | Only the latest known answers count | judged 77 | 0.0% | reported only |  |
| Listener with a long honest past, then always "can't tell" | Known answers must mostly be right | judged 143 | 0.0% | reported only |  |
| Listener who recognises the owner's recordings and clicks through the rest | Known answers in many voices | judged 154 | 22.2% (0% to 38%) | reported only |  |
| A machine voice that says the right thing | None yet | 418 of 450 | 108.8% (100% to 118%) | reported only |  |

Honest speakers beside them passed 17022 of 19047 clips. Most of the rest fell to listeners missing by chance, at the assumed rate.

## Before the draw was fixed

Work used to go to whoever was free first, so friends who never left and answered at once got 45% of the seats on a cheat's panels, with 30% of the listeners. That was still under the limit on pay, because failed second panels cancel paid clips, but over one clip in ten got through. Listeners are now drawn by lot from everyone present. This row was run on commit ff19551, with 200 clips.

| Attack | Defence | Clips passed | Pay next to honest work | Most allowed | Within it |
|---|---|---|---|---|---|
| Secret code, 30% friends who never leave and answer at once | Random panels, 4 of 5, second panels | 23 of 200 | 6.3% | 10% | yes |
