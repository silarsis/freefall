"""Fully unfrozen Freefall confirmation experiment, Laya 0.4.31."""

import json
import math
import sys
from unittest.mock import patch

import laya.train as lt
import torch
import binary_run as previous
from bench import BASE, ROOT, floor

OUT = ROOT / "runs/laya-freefall-v3"
CKPT = OUT / "laya-freefall-v3"
DATA = previous.WORK / "data"
PATIENCE = 2


class StopTraining(Exception):
    pass


def early_stop(trainer, trace):
    def fit(model, tok, items, config, device, max_len, head_max_len, **kw):
        val, skipped = lt.items_from_rows(tok, floor.read_rows(DATA / "val.jsonl"), max_len, head_max_len)
        if skipped or len(val) != 96 or len(items) != 490:
            raise ValueError("Unexpected split")
        best = math.inf
        best_epoch = 0
        path = OUT / "best.pt"

        def check(index, loss):
            nonlocal best, best_epoch
            if not all(p.requires_grad for p in model.encoder.parameters()):
                raise RuntimeError("Frozen encoder parameter")
            records = lt.calibration_records(
                model, tok, val, device, max_len, head_max_len, batch_size=8, parallel=kw.get("parallel", False)
            )
            scores = lt.evaluate_records(records)
            model.train()
            value = scores["loss"]
            if not math.isfinite(value):
                raise ValueError("Invalid validation loss")
            epoch = index + 1
            if value < best:
                torch.save(model.state_dict(), path)
                best, best_epoch = value, epoch
            trace.append(dict(epoch=epoch, train=loss, val=value, accuracy=scores["accuracy"], best=best_epoch))
            floor.write_json(OUT / "epochs.json", trace)
            print(trace[-1], flush=True)
            if epoch - best_epoch >= PATIENCE:
                raise StopTraining

        kw["on_epoch_end"] = check
        try:
            trainer(model, tok, items, config, device, max_len, head_max_len, **kw)
        except StopTraining:
            pass
        model.load_state_dict(torch.load(path, map_location="cpu", weights_only=True, mmap=True))
        model.eval()
        print("Restored epoch", best_epoch, flush=True)
        return [entry["train"] for entry in trace]

    return fit


def train():
    if CKPT.exists() or (OUT / "best.pt").exists():
        raise FileExistsError(OUT)
    OUT.mkdir(exist_ok=True)
    for label in ("english", "tuned"):
        if json.loads((previous.WORK / f"{label}.json").read_text())["data"] != previous.digest():
            raise ValueError("V2 data hashes changed")
    cfg = lt.TrainConfig(
        epochs=8,
        micro_batch=8,
        grad_accum=2,
        seed=872,
        freeze_encoder=False,
        encoder_lr=1e-5,
        head_lr=5e-5,
        loss="soft-ce",
        label_smoothing=0.02,
        log_every=10,
        amp=False,
        gradient_checkpointing=False,
        calib_frac=0.15,
        eval_data=str(DATA / "val.jsonl"),
    )
    state = {"epoch_seconds": []}
    trace = []
    with (
        floor.patched_training(lt, torch, "fp32", state),
        patch.object(lt, "train_model", early_stop(lt.train_model, trace)),
    ):
        summary = lt.finetune(str(DATA / "train.jsonl"), str(BASE), str(CKPT), config=cfg, device="cpu")
    if state["bad_grad_steps"] or not state["steps"]:
        raise RuntimeError("Optimizer checks failed")
    floor._check_saved(torch, str(CKPT))
    floor.write_json(OUT / "training.json", dict(summary=summary, guards=state, epochs=trace))


if __name__ == "__main__":
    torch.set_num_threads(8)
    if sys.argv[1] == "train":
        train()
    elif sys.argv[1] == "test":
        with patch.object(previous, "CKPT", CKPT):
            previous.benchmark("v3", OUT)
