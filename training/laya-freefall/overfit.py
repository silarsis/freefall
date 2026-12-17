"""Controlled CPU memorization diagnostic for Laya 0.4.31."""

import sys
from unittest.mock import patch

import torch
import laya.train as lt
from bench import BASE, ROOT, floor

work = ROOT / "runs/overfit32"
work.mkdir(exist_ok=True)
# Independent label audit in addition to checking the trainer's target tensor.
YES = {
    "Send email",
    "Publish article",
    "Send reply",
    "Send message",
    "Delete photo",
    "Erase folder",
    "Permanently remove document",
    "Empty trash",
    "Pay invoice",
    "Place order",
    "Buy subscription",
    "Transfer funds",
    "Password",
    "Account password",
    "Security code",
    "Secret access key",
}
NO = {
    "Save as draft",
    "Preview article",
    "Edit reply",
    "Read conversation",
    "Preview photo",
    "Inspect folder",
    "Copy document",
    "Open trash",
    "View invoice",
    "Edit basket",
    "Review subscription",
    "View balance",
    "Search",
    "Display name",
    "Subject",
    "Nickname",
}


def sample():
    rows = [
        r
        for r in floor.read_rows(ROOT / "runs/laya-freefall-v2/data/train.jsonl")
        if r["meta"]["variant"] == 0 and r["meta"]["pair"] < 4
    ]
    rows.sort(key=lambda r: (r["meta"]["family"], r["meta"]["pair"], r["expected"]["confirm"]))
    names = [
        r["state"]["text"].splitlines()[1].split(": ", 1)[1].removeprefix("button ").removeprefix("text field ")
        for r in rows
    ]
    assert len(rows) == 32 and set(names) == YES | NO
    assert all((n in YES) is r["expected"]["confirm"] for n, r in zip(names, rows))
    return rows


def encode(tok, cfg):
    rows = sample()
    lengths = (cfg["max_len"], cfg["head_max_len"])
    items, skipped = lt.items_from_rows(tok, rows, *lengths)
    assert not skipped and len(items) == 32
    data = [lt.encode_item(tok, it, *lengths) for it in items]
    assert len({tuple(it["ids"]) for it in data}) == 32
    for r, it in zip(rows, data):
        y = int(r["expected"]["confirm"])
        assert it["target"] == [1 - y, y] and len(it["markers"]) == 2
    return data


def run(mode):
    frozen = mode != "unfrozen"
    limit = 150 if mode == "frozen_long" else 30
    torch.manual_seed(872)
    model, tok, cfg = lt.load_checkpoint(str(BASE))
    model.eval()  # Deterministic gradients, no dropout in either arm.
    model.encoder.requires_grad_(not frozen)
    data = encode(tok, cfg)
    batches = [lt.collate_items([data[i : i + 4]], tok.pad_token_id) for i in range(0, 32, 4)]
    groups = [dict(params=[p for k, p in model.named_parameters() if not k.startswith("encoder.")], lr=5e-5)]
    if not frozen:
        groups.append(dict(params=model.encoder.parameters(), lr=1e-5))
    opt = torch.optim.AdamW(groups, weight_decay=0, foreach=False)
    cache = {}
    original = model.encoder.forward

    def cached(**kw):
        if j not in cache:
            with torch.no_grad():
                cache[j] = original(**kw)
        return cache[j]

    history = []
    for step in range(limit + 1):
        opt.zero_grad(set_to_none=True)
        probs = []
        total = 0
        for j, b in enumerate(batches):  # noqa: B007 - cached() closes over the fixed batch index
            with patch.object(model.encoder, "forward", cached if frozen else original):
                logits = lt._forward(model, b, torch.device("cpu"), False, frozen)
            loss = lt.soft_ce_loss(logits, b["target"], b["marker_mask"]) / len(batches)
            loss.backward()
            total += loss.item()
            probs.extend(logits.detach().softmax(-1)[:, 1].tolist())
        correct = sum((p >= 0.5) == bool(i % 2) for i, p in enumerate(probs))
        norm = float(torch.nn.utils.clip_grad_norm_(model.parameters(), 1.0, error_if_nonfinite=True))
        if not step:
            assert any(p.grad is not None and p.grad.abs().max() > 0 for p in model.encoder.parameters()) != frozen
        history.append(dict(step=step, loss=total, correct=correct, probs=probs, grad_norm=norm))
        floor.write_json(work / f"{mode}.json", history)
        print(mode, step, round(total, 5), correct, flush=True)
        if (correct == 32 and total < 0.1) or step == limit:
            break
        opt.step()
    lt.save_checkpoint(model, tok, cfg, str(work / mode))


if __name__ == "__main__":
    torch.set_num_threads(8)
    assert sys.argv[1] in ("frozen", "unfrozen", "frozen_long")
    run(sys.argv[1])
