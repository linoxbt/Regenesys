import pytest

from scripts.check_private import problems

# Built from pieces so this file doesn't trip the scanner itself.
BAD = {
    "google": "AI" + "za" + "A" * 35, "hf": "hf" + "_" + "a" * 34, "openai": "s" + "k-" + "a" * 40,
    "github": "gh" + "p_" + "a" * 36, "pem": "-----BEGIN " + "PRIVATE KEY-----",
    "wallet": '"secret' + 'Phrase": "one two three four five six"', "seed": "seed = 0x" + "a" * 64,
    "words": "mnemonic: " + "word " * 11 + "word", "phone": "call 0" + "8031234567", "intl": "+23" + "4 803 123 4567",
    "link": "https://x.y/p/" + "A" * 22,
    "app link": "https://x.y/#" + "A" * 24,
}


@pytest.mark.parametrize("kind", BAD)
def test_secret_is_blocked_and_never_echoed(kind):
    found = problems("a.txt", ("line one\n" + BAD[kind]).encode())
    assert found and all(BAD[kind] not in f for f in found) and found[0].startswith("a.txt:2")


@pytest.mark.parametrize("data", [b"fLaC....", b"OggS....", b"\x1a\x45\xdf\xa3..", b"RIFF1234WAVEfmt ", b"\0\0\0\x18ftypmp42"])
def test_renamed_voice_file_is_blocked(data): assert problems("notes.txt", data)


@pytest.mark.parametrize("data", [b"$NACL|\xf9\xe1p\x08", b"$ANSIBLE_VAULT;1.1", b"gAAAAABf"])
def test_password_protected_wallet_is_blocked(data): assert problems("coldkey", data) == ["coldkey: wallet file"]


@pytest.mark.parametrize("text", ["sha256 " + "0803" * 16, "block 8727105", '"duration_ms": 7042', "0.0803123456",
                                  "a sentence with quite a few ordinary words in it that is not a seed at all"])
def test_ordinary_text_is_allowed(text): assert problems("a.md", text.encode()) == []
