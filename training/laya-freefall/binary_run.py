"""Fixed-threshold confirmation benchmark and guarded CPU fine-tuning."""

import hashlib
import json
import sys
import time

import laya
import laya.train as lt
import torch
from unittest.mock import patch

from bench import BASE, ROOT, floor
from train import cached_loader

WORK = ROOT / "runs/laya-freefall-v2"
CKPT = WORK / "laya-freefall-v2"


def digest():
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted((WORK / "data").glob("*.jsonl"))}


def benchmark(label, output=WORK):
    agent = laya.load(str(BASE if label == "english" else CKPT), device="cpu")
    fetch = floor.agent_fetch(agent)
    result = {"data": digest()}
    for part in ("test", "legacy"):
        rows = floor.read_rows(WORK / "data" / f"{part}.jsonl")
        for r in rows[:4]:
            fetch(r)
        records = []
        for i, r in enumerate(rows):
            t = time.perf_counter()
            reply = fetch(r)
            ms = (time.perf_counter() - t) * 1000
            if any(reply["usage"].get(k) for k in ("truncated", "state_tokens_dropped", "truncated_questions")):
                raise ValueError("Truncated example")
            p = reply["answers"]["confirm"]["noul"]
            if not 0 <= p <= 1:
                raise ValueError("Invalid probability")
            records.append(dict(i=i, p=p, ms=round(ms, 3), gold=r["expected"]["confirm"]))
            if (i + 1) % 48 == 0:
                print(label, part, i + 1, flush=True)
        result[part] = records
        print(label, part, sum((r["p"] >= 0.5) == r["gold"] for r in records), "/", len(rows), flush=True)
    floor.write_json(str(output / f"{label}.json"), result)


def train():
    if CKPT.exists():
        raise FileExistsError(CKPT)
    if json.loads((WORK / "english.json").read_text())["data"] != digest():
        raise ValueError("Re-run English baseline on the current dataset")
    cfg = lt.TrainConfig(
        epochs=4,
        micro_batch=8,
        grad_accum=2,
        seed=872,
        freeze_encoder=True,
        loss="soft-ce",
        label_smoothing=0.02,
        head_lr=0.00005,
        log_every=15,
        amp=False,
        gradient_checkpointing=False,
        calib_frac=0.15,
        eval_data=str(WORK / "data/val.jsonl"),
    )
    state = {"epoch_seconds": []}
    with (
        floor.patched_training(lt, torch, "fp32", state),
        patch.object(lt, "load_checkpoint", cached_loader(lt.load_checkpoint)),
    ):
        summary = lt.finetune(str(WORK / "data/train.jsonl"), str(BASE), str(CKPT), config=cfg, device="cpu")
    if state["bad_grad_steps"] or not state["steps"]:
        raise RuntimeError("Optimizer checks failed")
    floor._check_saved(torch, str(CKPT))
    floor.write_json(str(WORK / "training.json"), dict(summary=summary, guards=state))


if __name__ == "__main__":
    torch.set_num_threads(8)
    if sys.argv[1] == "train":
        train()
    elif sys.argv[1] in ("english", "tuned"):
        benchmark(sys.argv[1])
    else:
        raise SystemExit("Specify english, train or tuned")
