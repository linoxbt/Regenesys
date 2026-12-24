# Regenesys

Regenesys pays people to speak languages AI still gets wrong, and proves each recording carries real meaning because strangers who speak the language can pick the right picture from it.

It's being built for the 2026 Bittensor Global Hackathon, Track 1. Testnet rewards have no cash value.

## Where it stands

**Early prototype. There are no results yet and no subnet.** The first test, 20 Eggon clips with real speakers, hasn't been recorded. Its [pass rule](evidence/PROTOCOL.md) was fixed first.

| Works today | See |
|---|---|
| Scoring and picture rounds | `packages/core` |
| Simulated attacks, using assumed listener accuracy | [Results](evidence/attacks/simulation.md) |
| Recording and listening page for the first test | `benchmark/gate1.py` |
| AI comparison and report, not yet run on real clips | `benchmark/run_ai.py`, `benchmark/report.py` |

## Run it

You need Python 3.12 and ffmpeg.

```bash
python3 -m venv .venv && . .venv/bin/activate
pip install -e ".[dev]"
git config core.hooksPath .githooks
pytest
python attacks/simulate.py
```

To try the recording page on your own computer:

```bash
export REGENESYS_DATA=~/regenesys-private/try
python benchmark/gate1.py setup
python benchmark/gate1.py links --base http://localhost:8000
python benchmark/gate1.py serve
```

Phones need HTTPS to use the microphone. The `Dockerfile` runs the same page on a server, with voices kept on a private volume.

## Read more

[Facts and sources](FACTS.md) · [Plan](PLAN.md) · [Build log](BUILDLOG.md) · [Consent](docs/CONSENT.md) · [What isn't solved](docs/LIMITS.md)

## Credit

- [Ohùn](https://github.com/DrApkFile/Ohun), a testnet subnet for mixed English-Yoruba transcription. It scores against existing transcripts. We make new speech where none exist.
- [Speaker-listener picture games](https://arxiv.org/abs/2005.07064) and a [Ghanaian project](https://www.ncbi.nlm.nih.gov/pmc/articles/PMC12301755/) that collected speech from image descriptions came first.

MIT licence.
