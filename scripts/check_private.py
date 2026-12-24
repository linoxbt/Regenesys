"""Block keys, phone numbers and voice files from entering Git.

    python scripts/check_private.py            staged files (used by the pre-commit hook)
    python scripts/check_private.py --history  every file in every commit (used by CI)
"""
import re
import subprocess
import sys

VOICE_NAMES = re.compile(r"\.(wav|flac|mp3|m4a|webm|ogg|opus|aac|amr|3gp|sqlite3?|db)$", re.I)
VOICE_BYTES = (b"fLaC", b"OggS", b"\x1a\x45\xdf\xa3", b"ID3", b"SQLite format 3")
LOCKED_WALLETS = (b"$NACL", b"$ANSIBLE_VAULT", b"gAAAAA")     # password-protected Bittensor keys
RULES = {
    "private key": rb"-----BEGIN [A-Z ]*PRIVATE KEY-----",
    "wallet file": rb'"(secretPhrase|secretSeed|privateKey)"\s*:\s*"[^"]{12,}"',
    "seed phrase": rb"(?i)(mnemonic|seed phrase|secret phrase)\W{1,6}([a-z]{3,8} ){11,23}[a-z]{3,8}\b",
    "seed": rb"(?i)seed\W{1,6}0x[0-9a-f]{64}\b",
    "Google key": rb"\bAIza[0-9A-Za-z_\-]{35}",
    "Hugging Face token": rb"\bhf_[A-Za-z0-9]{30,}",
    "OpenAI or Anthropic key": rb"\bsk-[A-Za-z0-9_\-]{20,}",
    "GitHub token": rb"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,})",
    "AWS key": rb"\bAKIA[0-9A-Z]{16}\b",
    "participant link": rb"/((p|op)/[A-Za-z0-9_\-]{22}|#[A-Za-z0-9_\-]{24})(?![A-Za-z0-9_\-])",
    "phone number": rb"(?<![\w.])(\+?234[ -]?|0)[789][01]\d[ -]?\d{3}[ -]?\d{4}(?!\w)",
}
COMPILED = {k: re.compile(v) for k, v in RULES.items()}


def problems(name: str, data: bytes) -> list[str]:
    """Names the rule and line, never the secret itself."""
    found = []
    if VOICE_NAMES.search(name) or data.startswith(VOICE_BYTES) or (data[:4] == b"RIFF" and data[8:12] == b"WAVE") \
            or data[4:8] == b"ftyp":
        found.append(f"{name}: voice, video or database file")
    if data.startswith(LOCKED_WALLETS):
        found.append(f"{name}: wallet file")
    for rule, pattern in COMPILED.items():
        for m in pattern.finditer(data):
            found.append(f"{name}:{data.count(b'\n', 0, m.start()) + 1}: {rule}")
    return found


def git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def staged():
    for name in git("diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z").decode().split("\0"):
        if name:
            yield name, git("show", f":{name}")


def history():
    seen = set()
    for line in git("rev-list", "--objects", "--all").decode().splitlines():
        sha, _, name = line.partition(" ")
        if name and sha not in seen:
            seen.add(sha)
            if git("cat-file", "-t", sha).strip() == b"blob":
                yield name, git("cat-file", "blob", sha)


if __name__ == "__main__":
    found = [p for name, data in (history() if "--history" in sys.argv else staged()) for p in problems(name, data)]
    print("\n".join(found) if found else "No keys, phone numbers or voice files found.")
    sys.exit(bool(found))
