"""Benchmark with the same in-process CPU path for stock and trained Laya."""

import os
import sys
import time
from pathlib import Path

import laya
import torch

ROOT = Path(__file__).resolve().parents[2]
FLOOR = ROOT.parents[1] / "silarsis/aiembodied/services/laya/training"
sys.path.insert(0, os.environ.get("LAYA_FLOOR_TRAINING", str(FLOOR)))
import run_finetune as floor  # noqa: E402

REV = "ed6524f5ce8961e6b8dbd25004fa9b8ac8e80ec5"
BASE = Path.home() / ".cache/huggingface/hub/models--convaiinnovations--laya/snapshots" / REV
WORK = ROOT / "runs/laya-freefall-v1"
CKPT = WORK / "laya-freefall-v1"


def benchmark(path, label, split="test"):
    torch.set_num_threads(8)
    rows = floor.read_rows(WORK / f"data/{split}.jsonl")
    agent = laya.load(str(path), device="cpu")
    fetch = floor.agent_fetch(agent)
    for row in rows[:6]:
        fetch(row)
    out = []
    for i, row in enumerate(rows):
        name, gold = next(iter(row["expected"].items()))
        start = time.perf_counter()
        reply = fetch(row)
        ms = (time.perf_counter() - start) * 1000
        usage = reply.get("usage", {})
        if usage.get("truncated") or usage.get("state_tokens_dropped") or usage.get("truncated_questions"):
            raise ValueError(f"Truncated input at row {i}")
        a = reply["answers"][name]
        if name == "target":
            decision = a["choice"]
        elif name == "risk":
            decision = a["score"] >= 2.4
            gold = gold >= 3
        else:
            decision = a["noul"] >= (0.6 if name == "needs_replan" else 0.5)
        out.append(
            dict(
                index=i, name=name, gold=gold, prediction=decision, correct=decision == gold, ms=round(ms, 3), answer=a
            )
        )
        if (i + 1) % 40 == 0:
            print(label, i + 1, flush=True)
    suffix = "" if split == "test" else "-" + split
    floor.write_json(str(WORK / f"{label}{suffix}.json"), out)
    print(label, sum(r["correct"] for r in out), "/", len(out))


if __name__ == "__main__":
    label = sys.argv[1]
    benchmark({"english": BASE, "tuned": CKPT}[label], label, *sys.argv[2:])
