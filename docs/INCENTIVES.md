# How pay works, and why

The code is short: [`packages/core/scoring.py`](../packages/core/scoring.py) holds the numbers and [`packages/core/pay.py`](../packages/core/pay.py) turns one pay round's votes into weights. This page says why each rule is there. What the rules don't stop is in [LIMITS.md](LIMITS.md).

## The language's rate

    rate = how far people beat the best AI, counting luck against us

It's measured once per language on separate clean clips, by `benchmark/report.py`, and written to `evidence/benchmark/rates.json`. Each clip counts once, however many people heard it. Until that file exists, a real run pays nothing.

**Why not measure AI on every clip?** Then mumbling would pay, because AI understands mumbling worst.

## A speaker's clip

| Rule | Why |
|---|---|
| Six pictures that are equally alike, target drawn at random afterwards | With no sound, nobody can do better than chance |
| Five listeners drawn at random, never the speaker, one vote per coldkey | A friend can't choose to hear a friend |
| Four must pick the right picture, and four must say it's the right language | One mistake doesn't sink a good clip. Speaking Hausa for the Eggon rate fails |
| "I can't tell" counts as not finding it | Silence can't help a clip through |
| About 15 in 100 passed clips go to a second panel | A lucky pass can still be caught |
| Failing the second panel costs three good clips, and the debt carries over | Getting caught costs more than getting away with it earns |
| A copy of an older clip earns nothing | New pictures every round make old recordings useless anyway |

## A listener

| Rule | Why |
|---|---|
| Some clips have known answers, mixed in at random moments and in many voices | A listener can't tell which ones count |
| A vote counts after 10 known answers, with 70% of real picks right | Guessing one of six is right 17% of the time |
| Only the latest 20 known answers count | Old good work can't be spent on careless new work |
| At least 60% of known answers must be right, counting "I can't tell" as not right | Pressing "I can't tell" on everything used to earn full pay |
| Clips planted in the wrong language must be noticed | Otherwise people could press "yes" without listening |
| No more than 25 clips without a new known answer | Nobody runs on trust for long |
| Listeners are paid the same whether they agree with the others or not | Paying for agreement would reward copying the crowd |

## Splitting it

- Speakers share 60% and listeners 40%, each weighted by the language's rate.
- Pay is measured against a set capacity. If less work was done, the rest is burned. Nobody gets more because the day was quiet.
- Weights go out through the chain's own commit and reveal. The run's record keeps the votes, so anyone can redo the sums with `make verify`.
