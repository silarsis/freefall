"""Replay captured Laya responses through Freefall without sending a network request."""

import asyncio
import json
import sys
from unittest.mock import patch

import httpx
from binary_data import QUESTION, ROOT
from freefall.decide.laya import LayaDecider

work = ROOT / "runs/overfit32"


async def verify(mode):
    records = json.loads((work / f"{mode}-audit.json").read_text())
    history = json.loads((work / f"{mode}.json").read_text())
    assert len(records) == 32
    decider = LayaDecider(model=mode)

    def serve(request):
        body = json.loads(request.content)
        assert body == dict(model=mode, state=row["state"], questions=row["questions"])
        return httpx.Response(200, json=record["reply"])

    answers = []
    async with httpx.AsyncClient(transport=httpx.MockTransport(serve)) as client:
        with patch("freefall.decide.laya.client", return_value=client):
            for record in records:
                row = record["row"]
                (result,) = await decider.decide([QUESTION], text=row["state"]["text"])
                assert result.probability == record["reply"]["answers"]["confirm"]["noul"]
                answers.append(result.probability)
    gold = [r["row"]["expected"]["confirm"] for r in records]
    assert gold == [False, True] * 16
    first = next((x["step"] for x in history if x["correct"] == 32), None)
    flips = sum((p >= 0.5) != (r["raw_before"] >= 0.5) for p, r in zip(answers, records))
    diff = max(abs(r["raw_before"] - r["raw_after"]) for r in records)
    correct = sum((p >= 0.5) == g for p, g in zip(answers, gold))
    print(
        mode,
        "first perfect",
        first,
        "last step",
        history[-1]["step"],
        "loss",
        history[-1]["loss"],
        "adapter correct",
        correct,
        "flips",
        flips,
        "max raw delta",
        diff,
    )
    path_delta = max(abs(r["saved"] - r["raw_after"]) for r in records)
    print(
        "max serialization change",
        max(abs(r["saved"] - r["raw_before"]) for r in records),
        "post-save path delta",
        path_delta,
    )
    assert flips == 0 and path_delta < 0.005


if __name__ == "__main__":
    for name in sys.argv[1:]:
        asyncio.run(verify(name))
