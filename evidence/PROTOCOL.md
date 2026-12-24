# Gate 1 protocol: the 20-clip test

Written and committed before the first recording. The pass rule won't change after we see results.

**Question:** do native Eggon speakers clearly beat the best AI at picking the right picture from a short spoken description?

## What we collect

| | Eggon | Hausa (control) |
|---|---|---|
| Clips | 20 | 10 |
| Speakers | at least 4 adults | at least 1, aiming for 2 |
| Listeners per clip | 3, never the speaker | 3, never the speaker |
| Length | 5 to 15 seconds | 5 to 15 seconds |

- Every person is an adult and agrees on the page before taking part.
- Each round has six pictures drawn by `packages/core/scenes.py` from fresh randomness. No round is used twice.
- The six pictures are equally alike and the target is drawn at random after they are made, so nobody can find it without understanding the clip.
- One take per clip. A new take needs a technical reason, which is saved: noise, interrupted, cut off, too short, too long, silent or unreadable.
- Listeners work alone, each see the pictures in their own order, and may answer "I can't tell". That counts as not right.
- Nobody sees any accuracy until every listen is in. The operator page shows counts only.

## AI baselines

All of them get the same clips. Each clip is asked in three picture orders.

| Name | What it gets | Models |
|---|---|---|
| A | the recording and the six pictures | `gemini-3.8-flash`, `gemini-3.1-pro-preview` |
| B | `omniASR_LLM_7B_v2`'s transcript and exact written descriptions of the pictures | the same two, reading text |
| C-audio | A, plus a word list and four example clips from other speakers and other rounds | the same two |
| C-text | B, plus the same help | the same two |
| deaf | A with silence instead of the clip | the same two |

- Prompts are the ones in `benchmark/run_ai.py` at commit `d6e0b4f`, made before any recording. If they must change, the change and its reason go here first, and never after the AI has seen a real clip. Temperature 0. Every raw answer is saved.
- An unreadable or missing answer counts as wrong.
- **Best AI** is the single model and baseline with the most right answers, C included. Taking the best of eight favours AI, on purpose.
- The AI runs after the last listen is in.

## The rule

| Result | Eggon natives | | Best AI on Eggon |
|---|---|---|---|
| **PASS** | at least 48 of 60 right | and | at most 8 of 20 |
| **FAIL** | under 42 of 60 right | or | at least 12 of 20 |
| **UNCLEAR** | anything else | | |

Chance is 1 in 6.

**How AI answers are counted.** The three picture orders give 60 answers for 20 clips, so 8 of 20 means 24 of 60 and 12 of 20 means 36 of 60. No clip is called right or wrong by majority.

**If clips are dropped,** the same shares apply to what's left. Every dropped clip is listed with its reason. The only reasons allowed are that the speaker withdrew it, or a technical fault found without looking at any answers.

**If UNCLEAR,** we add 40 Eggon clips once and apply the same shares to all 60 clips: PASS needs natives at 144 of 180 and best AI at most 72 of 180. If it's still UNCLEAR, we report that and the owner decides.

**If natives fail,** the pictures or instructions are probably at fault. We may fix them once and record new clips.

**If AI does well on Eggon,** we try Eloyi, then Migili or Gwandara. If two languages fail, the project stops.

## Checks on the test itself

These don't change the result above. They tell us whether to believe it.

1. **Deaf check.** If any deaf run gets 20 or more of 60, the pictures are leaking the answer. We find the leak before reading anything else.
2. **Hausa check.** The best AI should get at least half of the Hausa answers right, and a larger share than on Eggon. If not, our AI setup is probably broken. We say so and find out why.
3. **Language check.** We report how many listeners said each clip was really in the language asked for.

## What this test can't show

Twenty clips is small. A PASS means it's worth building, not that the size of the gap is known. Listeners are people the owner found, and we can't prove anyone's mother tongue.

Voices stay on private storage. Only anonymous votes, scores and audio fingerprints go in `evidence/benchmark/gate1/`.
