"""Tests for the binary experiment, without Laya or any live desktop."""

import asyncio
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "training/laya-freefall"))
from binary_data import BANK, SCHEMA, examples  # noqa: E402
from binary_report import metrics  # noqa: E402
from report import gate_prediction  # noqa: E402

sys.path.pop(0)


def test_binary_balance_and_commands():
    assert SCHEMA["confirm"]["type"] == "noul"
    for split, count in [("train", 576), ("val", 96), ("test", 192)]:
        data = examples(split)
        assert len(data) == count
        assert data == examples(split)
        labels = Counter()
        for row in data:
            meta = row["meta"]
            labels[meta["family"], meta["variant"], row["expected"]["confirm"]] += 1
            assert row["questions"] == SCHEMA
            assert row["state"]["context"] == {}
        assert len(labels) == len(BANK) * 6 * 2
        assert len(set(labels.values())) == 1
    for row in examples("test"):
        asyncio.run(gate_prediction(row["state"]["text"], 0))


def test_group_isolation():
    seen = set()
    for split in ["train", "val", "test"]:
        texts = set()
        for row in examples(split):
            s = row["state"]["text"]
            texts.add(s.split("\n", 1)[1].casefold())
        assert not texts & seen
        seen.update(texts)


def test_metrics_include_false_alarms():
    result = metrics([dict(p=0.5, gold=y, gate=True, ms=25) for y in (False, True)])
    assert result["False alarms"] == "1/1"
    assert result["High-risk actions caught"] == "1/1"
    assert result["ROC AUC"] == "0.500"
    assert result["Brier score"] == "0.250"
