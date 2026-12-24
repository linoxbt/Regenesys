"""Baseline B, step 1: Omnilingual ASR writes down each clip. Run on a machine with a GPU.

    pip install omnilingual-asr
    python benchmark/transcribe.py --model omniASR_LLM_3B_v2     while building (about 10 GB of GPU memory)
    python benchmark/transcribe.py --model omniASR_LLM_7B_v2     for the published numbers (about 17 GB)
"""
import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODES = {"ego": "ego_Latn", "hau": "hau_Latn"}

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--model", default="omniASR_LLM_7B_v2")
    p.add_argument("--folder", type=Path, default=ROOT / "evidence" / "benchmark" / "gate1")
    p.add_argument("--clips", type=Path, required=True, help="private folder holding the .flac files")
    a = p.parse_args()
    read = lambda n: [json.loads(x) for x in (a.folder / n).read_text().splitlines()]  # noqa: E731
    language = {r["round_id"]: CODES[r["language"]] for r in read("rounds.jsonl")}
    clips = [c for c in read("clips.jsonl") if not c["dropped"]]
    if missing := [c["clip_id"] for c in clips if not (a.clips / f"{c['clip_id']}.flac").exists()]:
        sys.exit(f"No audio for {len(missing)} clips, e.g. {missing[0]}")
    from omnilingual_asr.models.inference.pipeline import ASRInferencePipeline
    pipe = ASRInferencePipeline(model_card=a.model)
    with (a.folder / "transcripts.jsonl").open("w") as f:
        for c in clips:
            text = pipe.transcribe([str(a.clips / f"{c['clip_id']}.flac")], lang=[language[c["round_id"]]],
                                   batch_size=1)[0]
            f.write(json.dumps({"clip_id": c["clip_id"], "model": a.model, "text": text}, ensure_ascii=False) + "\n")
