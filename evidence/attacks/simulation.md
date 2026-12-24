# Attack simulation

**SIMULATION, no people took part.** Made by `python attacks/simulate.py`, seed 20261224, 30,000 simulated clips per row.

Assumed honest listener: right 90%, wrong 5%, rest "can't tell". That is a guess until Gate 1. Re-listen rate 15%, pool of 60 listeners.

An honest speaker's clip passes 91.5% of the time.

| Attack | Clip passes | Earns, next to honest | Limit | Result |
|---|---|---|---|---|
| Secret code, 0% of listeners are friends, others press can't tell | 0.0% | 0.0% | - | reported only |
| Secret code, 10% of listeners are friends, others press can't tell | 0.0% | 0.0% | - | reported only |
| Secret code, 20% of listeners are friends, others press can't tell | 0.6% | 0.5% | - | reported only |
| Secret code, 30% of listeners are friends, others press can't tell | 3.0% | 2.8% | under 10% | within limit |
| Secret code, 40% of listeners are friends, others press can't tell | 8.9% | 8.0% | - | reported only |
| Secret code, 50% of listeners are friends, others press can't tell | 18.6% | 15.0% | - | reported only |
| Secret code, 30% friends, others always guess | 9.5% | 8.3% | under 10% | within limit |
| Secret code, 3 friends in a pool of only 10 listeners | 0.3% | 0.2% | - | reported only |
| Hausa for the Eggon rate, no friends | 0.0% | 0.0% | under 5% | within limit |
| Hausa for the Eggon rate, 30% friends | 4.1% | 3.8% | - | reported only |
| Old clip sent again, caught by hash or fingerprint | 0.0% | 0.0% | 0 | within limit |
| Old clip sent again, duplicate check fails | 0.4% | 0.4% | - | reported only |
| Saying "picture two" | 0.4% | 0.3% | - | reported only |
| Mumbling to confuse AI | 6.6% | 6.0% | under 100% | within limit |
| Listener clicking at random | - | 0.0% | under 1% | within limit |

## Formula check, 30% friends

Fake clip gets 4 of 5: four pictures 15.8%, six pictures 10.1%, honest listeners press can't tell 3.1%.

## Picking the target without hearing the clip

The spec's picture rule read literally: 92.0%. Our grid: 16.4%. Chance: 16.7%.

## Not solved

- One person holding many coldkeys counts as many friends in the rows above.
- A cloned or synthetic voice that carries the right meaning would pass.
- Friends who are honest on gold rounds keep their own listening pay.
