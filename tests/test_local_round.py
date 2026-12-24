"""The scripted phones must work things out from the sound, or a passing round would prove nothing."""
import random
import re
from pathlib import Path

import pytest

pytest.importorskip("bittensor")
from core import audio, fingerprint, scenes  # noqa: E402
from scripts.local_round import bits, synthetic_speech, understand, untested  # noqa: E402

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


@pytest.mark.parametrize("seed", range(6))
def test_scripted_speech_survives_a_phones_compression_and_a_skip(seed):
    """It once used tones that Opus throws away, so every clip from a real browser failed."""
    six, target = pictures(seed)
    wav = synthetic_speech(six[target], "hau", random.Random(seed))
    phone = audio.ffmpeg(["-i", "pipe:0", "-af", "aselect='not(between(t,2.5,2.53))',asetpts=N/SR/TB", "-ar", "48000",
                          "-c:a", "libopus", "-b:a", "48k", "-f", "webm", "pipe:1"], wav)
    assert understand(audio.process(phone).flac, six, "hau") == {"pick": target, "language_ok": "yes"}


@pytest.mark.parametrize("seed,language", [(20, "hau"), (25, "hau"), (26, "ego"), (53, "ego")])
def test_scripted_listener_is_not_fooled_by_a_picture_whose_code_contains_the_right_one(seed, language):
    """Tones that were expected and never came have to count against a picture. One honest clip in 25 failed without it."""
    six, target = pictures(seed)
    said = bits(six[target], language)
    assert any((bits(p, language) >= said).all() for i, p in enumerate(six) if i != target)
    flac = audio.process(synthetic_speech(six[target], language, random.Random(seed))).flac
    assert understand(flac, six, language) == {"pick": target, "language_ok": "yes"}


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


CAST = [("recorder one", "speak", "speak", ["ego"], 20), ("listener 1", "listen", "listen", ["ego", "hau"], 9), ("guesser", "listen", "guess", ["ego"], 9)]


def test_a_guesser_who_has_heard_everything_does_not_hold_up_the_round():
    answered = {("listener 1", "ego"): 10, ("listener 1", "hau"): 10, ("guesser", "ego"): 8}
    assert untested(CAST, answered, {}, recorded=True) == []
    assert untested(CAST, answered, {("guesser", "ego"): 1}, recorded=True) == ["guesser has 8 in ego"]
    assert untested(CAST, answered, {}, recorded=False) == ["guesser has 8 in ego"]


def test_an_honest_listener_always_needs_ten_known_answers_in_each_language():
    answered = {("listener 1", "ego"): 10, ("listener 1", "hau"): 9, ("guesser", "ego"): 10}
    assert untested(CAST, answered, {}, recorded=True) == ["listener 1 has 9 in hau"]
