"""The scripted phones must work things out from the sound, or a passing round would prove nothing."""
import random
import re
from pathlib import Path

import pytest

pytest.importorskip("bittensor")
from core import audio, fingerprint, scenes  # noqa: E402
from scripts.local_round import synthetic_speech, understand  # noqa: E402

CODE = (Path(__file__).parents[1] / "scripts" / "local_round.py").read_text()


def pictures(seed):
    r = scenes.make_round(random.Random(seed))
    return [{k: v for k, v in vars(s).items() if k in ("subject", "count", "colour", "thing", "position")} for s in r.scenes], r.target


@pytest.mark.parametrize("seed", range(6))
def test_scripted_listener_finds_the_picture_from_the_sound_alone(seed):
    six, target = pictures(seed)
    for language, other in (("ego", "hau"), ("hau", "ego")):
        flac = audio.process(synthetic_speech(six[target], language, random.Random(seed))).flac
        assert understand(flac, six, language) == {"pick": target, "language_ok": "yes"}
        assert understand(flac, six, other)["language_ok"] == "no"


def test_scripted_mumble_means_nothing():
    six, _ = pictures(1)
    flac = audio.process(synthetic_speech(None, "ego", random.Random(1))).flac
    assert understand(flac, six, "ego") == {"pick": None, "language_ok": "yes"}


def test_two_scripted_clips_of_one_picture_are_not_taken_for_copies():
    six, target = pictures(1)
    a, b = (fingerprint.fingerprint(audio.process(synthetic_speech(six[target], "ego", random.Random(n))).flac) for n in (1, 2))
    assert fingerprint.distance(a, b) > fingerprint.SAME


def test_local_round_only_uses_the_local_chain_and_says_it_is_simulated():
    assert set(re.findall(r"bt\.Subtensor\((\w+)", CODE)) == {"LOCAL"} and "from scripts.chain_check import LOCAL" in CODE
    assert "SIMULATED" in CODE and '"simulated": True' in CODE
