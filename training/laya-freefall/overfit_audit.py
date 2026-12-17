"""Capture the actual public predict path for each trained model."""

import json
import sys
from unittest.mock import patch

import laya
import laya.agent as la
import laya.train as lt
import torch
from overfit import encode, floor, sample, work


def audit(mode):
    model, tok, cfg = lt.load_checkpoint(str(work / mode))
    model.eval()
    inputs = encode(tok, cfg)
    saved = []
    for i in range(0, 32, 4):
        batch = lt.collate_items([inputs[i : i + 4]], tok.pad_token_id)
        z = lt._forward(model, batch, torch.device("cpu"), False, False)
        saved.extend(z.detach().softmax(-1)[:, 1].tolist())
        del z
    del model
    agent = laya.load(str(work / mode), device="cpu")
    data = encode(agent.tok, agent.cfg)
    expected = json.loads((work / f"{mode}.json").read_text())[-1]["probs"]
    records = []
    for row, it, before in zip(sample(), data, expected, strict=True):
        with patch.object(agent, "_decode_answers", wraps=agent._decode_answers) as decode:
            response = agent.predict(row["state"], row["questions"])
        logits, _, items = decode.call_args.args[:3]
        assert all(items[0][k] == it[k] for k in ("ids", "markers", "qtype"))
        assert not response["usage"]["truncated"]
        assert not response["usage"]["state_tokens_dropped"]
        qt = it["qtype"]
        temp = agent.temperature_by_options.get(la.temp_bucket(qt, 2), agent.temperature[qt])
        z = torch.as_tensor(logits[0][:2]).float()
        raw = float(z.softmax(0)[1])
        predicted = float((z / temp).softmax(0)[1])
        actual = response["answers"]["confirm"]["noul"]
        assert abs(actual - predicted) < 0.00006
        records.append(
            dict(
                row=row,
                raw_before=before,
                saved=saved[len(records)],
                raw_after=raw,
                temperature=float(temp),
                reply=response,
            )
        )
    floor.write_json(work / f"{mode}-audit.json", records)
    print(
        mode,
        "verified",
        len(records),
        "max raw diff",
        max(abs(r["raw_before"] - r["raw_after"]) for r in records),
        "flips",
        sum((r["raw_before"] >= 0.5) != (r["reply"]["answers"]["confirm"]["noul"] >= 0.5) for r in records),
    )


if __name__ == "__main__":
    torch.set_num_threads(8)
    audit(sys.argv[1])
