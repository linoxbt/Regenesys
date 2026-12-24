"""AI baselines for the picture test. Free dry run unless you pass --paid.

    python benchmark/run_ai.py                      count calls and estimate the cost, send nothing
    python benchmark/run_ai.py --paid --limit 2     one small paid run
    python benchmark/run_ai.py --paid               the rest, up to --max-usd

A  audio + six pictures straight into Gemini.
B  Omnilingual writes the words (benchmark/transcribe.py, on a GPU), then Gemini picks from exact
   written descriptions of the six pictures.
C  A and B again with a word list and example clips from other speakers and other rounds.
deaf  A with silence instead of the clip. Must sit at chance, or the pictures leak the answer.

Every clip is asked in three picture orders. Raw answers, prompts and model versions are saved.
"""
from __future__ import annotations

import argparse
import functools
import hashlib
import io
import json
import os
import random
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "packages")]
from core.scenes import Scene, png as draw  # noqa: E402

png = functools.cache(draw)      # the same few hundred pictures, asked for thousands of times

NAMES = {"ego": "Eggon", "hau": "Hausa"}
SHUFFLES = 3
OWNER_CAP = 10          # dollars. Only the owner changes this
EXAMPLES = 4
# USD per million tokens (input, output), standard tier. ai.google.dev/gemini-api/docs/pricing, 24 Dec 2026.
# gemini-3.8-flash doubles on 1 January 2027, so the later price is used here to stay under the cap.
PRICES = {"gemini-3.8-flash": (1.50, 7.50), "gemini-3.1-pro-preview": (2.00, 12.00)}
IMAGE_TOKENS, AUDIO_TOKENS_PER_S = 1120, 32     # high side, per image and per second
TYPICAL_OUT, MAX_OUT = 2000, 16000              # thinking included; MAX_OUT is enforced by the API
ANSWER = {"type": "object", "properties": {"pick": {"type": "integer", "minimum": 1, "maximum": 6}},
          "required": ["pick"]}


def orders(clip_id: str) -> list[list[int]]:
    """Three picture orders, fixed by the clip id, with the same picture never in the same place twice."""
    rng = random.Random(hashlib.sha256(f"regenesys-ai-order:{clip_id}".encode()).digest())
    first = rng.sample(range(6), 6)
    return [first[k:] + first[:k] for k in rng.sample(range(6), SHUFFLES)]


def silence(seconds: float) -> bytes:
    import numpy as np
    import soundfile as sf
    out = io.BytesIO()
    sf.write(out, np.zeros(int(16000 * seconds), dtype="int16"), 16000, format="FLAC")
    return out.getvalue()


def load(folder: Path) -> tuple[dict, list]:
    read = lambda n: [json.loads(x) for x in (folder / n).read_text().splitlines()]  # noqa: E731
    return {r["round_id"]: r for r in read("rounds.jsonl")}, [c for c in read("clips.jsonl") if not c["dropped"]]


def examples_for(clip: dict, clips: list, rounds: dict) -> list[dict]:
    """Clips by other speakers of the same language, from other rounds, chosen by hash so nobody can tune them."""
    language = rounds[clip["round_id"]]["language"]
    pool = [c for c in clips if c["speaker"] != clip["speaker"] and rounds[c["round_id"]]["language"] == language]
    return sorted(pool, key=lambda c: hashlib.sha256((clip["clip_id"] + c["clip_id"]).encode()).digest())[:EXAMPLES]


def words_text(words: dict, language: str) -> str:
    return "\n".join(f"{english} = {native}" for english, native in sorted(words.get(language, {}).items()) if native)


def build(kind: str, clip: dict, order: list[int], rounds: dict, clips: list, voice, transcripts: dict,
          words: dict) -> list:
    """Request as a list of ("text", str) | ("image", bytes) | ("audio", bytes). voice(clip_id) returns FLAC."""
    r = rounds[clip["round_id"]]
    language = NAMES[r["language"]]
    shown = [Scene(**r["scenes"][i]) for i in order]
    parts: list = [("text", f"A person describes one of six pictures in {language}, a language of Nigeria. "
                            "Decide which picture they describe. If you are not sure, give your best guess.")]
    helped = kind.startswith("C")
    if helped:
        if text := words_text(words, r["language"]):
            parts.append(("text", f"Word list, English = {language}:\n{text}"))
        for i, e in enumerate(examples_for(clip, clips, rounds), 1):
            er = rounds[e["round_id"]]
            meaning = Scene(**er["scenes"][er["target"]]).describe()
            if kind == "C-audio":
                parts += [("text", f"Example {i} means: {meaning}"), ("audio", voice(e["clip_id"]))]
            else:
                parts.append(("text", f"Example {i}: \"{transcripts[e['clip_id']]}\" means: {meaning}"))
    if kind in ("A", "C-audio", "deaf"):
        parts.append(("text", "The recording:"))
        parts.append(("audio", silence(clip["duration_ms"] / 1000) if kind == "deaf" else voice(clip["clip_id"])))
        for i, s in enumerate(shown, 1):
            parts += [("text", f"Picture {i}:"), ("image", png(s))]
    else:
        parts.append(("text", "Speech software wrote down what it heard. It may contain spelling mistakes:\n"
                              f"\"{transcripts[clip['clip_id']]}\""))
        parts.append(("text", "\n".join(f"Picture {i}: {s.describe()}" for i, s in enumerate(shown, 1))))
    parts.append(("text", 'Answer as JSON: {"pick": n}, where n is the picture number from 1 to 6.'))
    return parts


def cost(tokens_in: int, tokens_out: int, model: str) -> float:
    a, b = PRICES[model]
    return (tokens_in * a + tokens_out * b) / 1e6


def estimate(parts: list, model: str, seconds: float, tokens_out: int = TYPICAL_OUT) -> float:
    tokens = sum(len(p[1]) // 2 if p[0] == "text" else IMAGE_TOKENS if p[0] == "image"
                 else int(AUDIO_TOKENS_PER_S * max(seconds, 15)) for p in parts)
    return cost(tokens, tokens_out, model)


def gemini(client, model: str, parts: list) -> dict:
    from google.genai import types
    contents = [types.Part.from_text(text=v) if k == "text" else
                types.Part.from_bytes(data=v, mime_type="image/png" if k == "image" else "audio/flac")
                for k, v in parts]
    r = client.models.generate_content(model=model, contents=contents, config=types.GenerateContentConfig(
        temperature=0, max_output_tokens=MAX_OUT, response_mime_type="application/json", response_json_schema=ANSWER))
    u = r.usage_metadata
    return {"text": r.text, "model_version": r.model_version,
            "finish": str(r.candidates[0].finish_reason) if r.candidates else "none", "tokens_in": u.prompt_token_count or 0,
            "tokens_out": (u.candidates_token_count or 0) + (u.thoughts_token_count or 0)}


def parse_pick(text: str | None) -> int | None:
    """Zero-based position, or None. An unreadable answer counts as wrong, never as missing."""
    try:
        pick = json.loads(text or "")["pick"]
    except (ValueError, KeyError, TypeError):
        return None
    return pick - 1 if type(pick) is int and 1 <= pick <= 6 else None


def digest(parts: list) -> str:
    h = hashlib.sha256()
    for k, v in parts:
        raw = v.encode() if isinstance(v, str) else v
        h.update(f"{k}:{len(raw)}:".encode() + raw)
    return h.hexdigest()


def run(folder: Path, voice, ask, models: list[str], kinds: list[str], transcripts: dict, words: dict,
        max_usd: float, limit: int | None = None, log=print) -> dict:
    """ask=None is the dry run. Finished questions are kept, so a stopped run picks up where it left off."""
    rounds, clips = load(folder)
    out = folder / "ai.jsonl"
    old = [json.loads(x) for x in out.read_text().splitlines()] if out.exists() else []
    done = {(a["kind"], a["model"], a["clip_id"], a["shuffle"]) for a in old}
    spent = sum(a["usd"] for a in old)
    if ask and limit is None:
        # A test that runs out of money halfway is money wasted. What was really paid so far replaces the guess where there is any.
        paid = {}
        for a in old:
            paid.setdefault((a["model"], a["kind"]), []).append(a["usd"])
        left = 0.0
        for model in models:
            for kind in kinds:
                asked = [(c, n) for c in clips for n in range(SHUFFLES) if (kind, model, c["clip_id"], n) not in done]
                real = paid.get((model, kind))
                left += sum(sum(real) / len(real) if real else estimate(build(kind, c, orders(c["clip_id"])[n], rounds, clips, voice, transcripts, words),
                                                                          model, c["duration_ms"] / 1000) for c, n in asked)
        if spent + left > max_usd:
            raise SystemExit(f"Not started: finishing would cost about ${spent + left:.2f}, over the ${max_usd:.2f} cap. Nothing was sent. "
                             "Run a few clips first with --limit 2, which replaces the guess with real prices, or raise the cap.")
    planned = calls = 0
    for model in models:
        for kind in kinds:
            for clip in clips[:limit]:
                for n, order in enumerate(orders(clip["clip_id"])):
                    if (kind, model, clip["clip_id"], n) in done:
                        continue
                    parts = build(kind, clip, order, rounds, clips, voice, transcripts, words)
                    guess = estimate(parts, model, clip["duration_ms"] / 1000)
                    planned += guess
                    calls += 1
                    if ask is None:
                        continue
                    # Reserve the most this call can cost, not what it probably costs.
                    if spent + estimate(parts, model, clip["duration_ms"] / 1000, MAX_OUT) > max_usd:
                        raise SystemExit(f"Stopped at ${spent:.2f}: the next call could pass the ${max_usd:.2f} cap.")
                    a = ask(model, parts)
                    at = parse_pick(a["text"])
                    usd = cost(a["tokens_in"], a["tokens_out"], model)
                    spent += usd
                    row = {"kind": kind, "model": model, "model_version": a["model_version"],
                           "clip_id": clip["clip_id"], "shuffle": n, "order": order,
                           "pick": None if at is None else order[at], "raw": a["text"],
                           "finish": a.get("finish"),
                           "prompt": [v if k == "text" else f"<{k} sha256 {hashlib.sha256(v).hexdigest()}>"
                                      for k, v in parts],
                           "prompt_sha256": digest(parts), "tokens_in": a["tokens_in"],
                           "tokens_out": a["tokens_out"], "usd": round(usd, 6)}
                    with out.open("a") as f:
                        f.write(json.dumps(row, sort_keys=True, ensure_ascii=False) + "\n")
    if ask and calls:
        # What these really cost, per model and kind, times what's left. A small paid run turns the guess into a measurement.
        each, asked = {}, [json.loads(x) for x in out.read_text().splitlines()]
        for a in asked:
            each.setdefault((a["model"], a["kind"]), []).append(a["usd"])
        whole = sum(sum(v) / len(v) * len(clips) * SHUFFLES for v in each.values())
        missing = [f"{m} {k}" for m in models for k in kinds if (m, k) not in each]
        log(f"At what these calls really cost, all {len(clips)} clips would come to ${whole:.2f}"
            + (f", not counting {', '.join(missing)}." if missing else "."))
    log(f"{calls} calls, rough estimate ${planned:.2f}, already spent ${spent:.2f}, cap ${max_usd:.2f}."
        + ("" if ask else " Dry run: nothing was sent."))
    return {"calls": calls, "estimate": planned, "spent": spent}


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--folder", type=Path, default=ROOT / "evidence" / "benchmark" / "gate1")
    p.add_argument("--models", nargs="+", default=list(PRICES), choices=list(PRICES))
    p.add_argument("--kinds", nargs="+", default=["A", "deaf", "B", "C-audio", "C-text"])
    p.add_argument("--words", type=Path, help='JSON: {"ego": {"red": "..."}, "hau": {...}}')
    p.add_argument("--limit", type=int, help="first N clips only")
    p.add_argument("--max-usd", type=float, default=OWNER_CAP)
    p.add_argument("--paid", action="store_true")
    a = p.parse_args()
    if a.max_usd > OWNER_CAP:
        raise SystemExit(f"The owner's cap for AI APIs is ${OWNER_CAP}.")
    from benchmark.gate1 import clip_path
    t = a.folder / "transcripts.jsonl"
    transcripts = {x["clip_id"]: x["text"] for x in map(json.loads, t.read_text().splitlines())} if t.exists() else {}
    kinds = a.kinds
    if not transcripts:
        kinds = [k for k in kinds if k not in ("B", "C-text")]
        print("No transcripts yet, so B and C-text are left out. Run benchmark/transcribe.py on a GPU first.")
    words = json.loads(a.words.read_text()) if a.words else {}
    if a.paid and any(k.startswith("C") for k in kinds) and not all(any(words.get(k, {}).values()) for k in NAMES):
        raise SystemExit("Baseline C needs --words with Eggon and Hausa filled in, or the AI isn't getting a fair fight.")
    ask = None
    if a.paid:
        from google import genai
        # The key must belong to a billed project: on the free tier Google may use the voices to improve products.
        client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY") or sys.exit("Set GEMINI_API_KEY first."))

        def ask(model, parts):
            for wait in (5, 20, 60, None):
                try:
                    return gemini(client, model, parts)
                except genai.errors.APIError as e:
                    if wait is None or e.code not in (429, 500, 503):
                        raise
                    time.sleep(wait)
    run(a.folder, lambda c: clip_path(c).read_bytes(), ask, a.models, kinds, transcripts, words, a.max_usd, a.limit)


if __name__ == "__main__":
    main()
