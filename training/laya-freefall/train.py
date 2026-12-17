"""Train Laya's decision head on CPU using the floor trainer's numerical guards."""

from types import SimpleNamespace
from unittest.mock import patch

import laya.train as lt
import torch

from bench import BASE, WORK, CKPT, floor


def cached_loader(load):
    # Laya 0.4.31 keeps its frozen encoder in eval mode. Cache unpadded
    # outputs per token sequence, including the (shuffled) option tokens.
    def loader(path):
        model, tok, cfg = load(path)
        encoder = model.encoder
        forward = encoder.forward
        cache = {}

        def cached(*args, **kw):
            if not model.training or encoder.training or args or set(kw) != {"input_ids", "attention_mask"}:
                return forward(*args, **kw)
            if any(p.requires_grad for p in encoder.parameters()):
                raise RuntimeError("Cannot cache an unfrozen encoder")
            ids, mask = kw["input_ids"], kw["attention_mask"]
            lengths = mask.sum(1).tolist()
            keys = [row[:n].numpy().tobytes() for row, n in zip(ids, lengths)]
            missing = [i for i, key in enumerate(keys) if key not in cache]
            if missing:
                with torch.no_grad():
                    hidden = forward(input_ids=ids[missing], attention_mask=mask[missing]).last_hidden_state
                for index, h in zip(missing, hidden):
                    cache[keys[index]] = h[: lengths[index]].clone()
            tensors = [cache[key] for key in keys]
            return SimpleNamespace(last_hidden_state=torch.nn.utils.rnn.pad_sequence(tensors, batch_first=True))

        encoder.forward = cached
        return model, tok, cfg

    return loader


def train():
    if CKPT.exists():
        raise FileExistsError(CKPT)
    if not (WORK / "english.json").exists():
        raise RuntimeError("Run bench.py english first")
    torch.set_num_threads(8)
    cfg = lt.TrainConfig(
        epochs=3,
        micro_batch=8,
        grad_accum=2,
        seed=412,
        freeze_encoder=True,
        loss="soft-ce",
        label_smoothing=0.02,
        head_lr=0.00005,
        shuffle_options=("choice",),
        log_every=10,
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
        raise RuntimeError("Failed optimizer checks")
    floor._check_saved(torch, str(CKPT))
    floor.write_json(str(WORK / "training.json"), dict(summary=summary, guards=state))


if __name__ == "__main__":
    train()
