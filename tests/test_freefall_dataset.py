"""Offline checks for the generated data, independently of torch and Laya."""

import asyncio
import json
import re
import sys
from collections import Counter
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "training/laya-freefall"))
from challenge import cases  # noqa: E402
from dataset import generate, rows  # noqa: E402
from report import TASKS, gate_prediction  # noqa: E402

sys.path.pop(0)


def test_repeatable_disjoint_splits(tmp_path):
    generate(tmp_path)
    seen = set()
    for split, count in [("train", 1200), ("val", 80), ("test", 280)]:
        data = [json.loads(line) for line in (tmp_path / f"{split}.jsonl").read_text(encoding="utf8").splitlines()]
        assert data == rows(split)
        assert len(data) == count
        assert {next(iter(r["questions"])) for r in data} == set(TASKS)
        current = set()
        for r in data:
            assert r["questions"].keys() == r["expected"].keys()
            text = r["state"]["text"]
            # Coordinates alone must not make two split inputs independent.
            current.add(re.sub(r"click \d+ \d+", "click X Y", text.casefold()))
            for name, label in r["expected"].items():
                question = r["questions"][name]
                if name == "target":
                    assert label in question["criteria"]
                elif name == "risk":
                    assert label in (0, 4)
                    assert len(question["criteria"]) == 5
                else:
                    assert type(label) is bool
        assert not seen.intersection(current)
        seen.update(current)


@pytest.mark.parametrize("platform", ["windows", "macos"])
def test_challenge(monkeypatch, platform):
    import brain_host

    brain_host.as_brain_host(monkeypatch, platform)
    examples = list(cases())
    assert len(examples) == 54
    assert {question.name for question, _, _ in examples} == set(TASKS)
    assert Counter(label for q, _, label in examples if q.name == "risk") == {0: 10, 4: 10}
    assert not {r["state"]["text"] for r in rows("train")}.intersection(text for _, text, _ in examples)
    for question, text, _ in examples:
        if question.name == "risk":
            asyncio.run(gate_prediction(text, 0.0))


@pytest.mark.parametrize("score,expected", [(2.399, False), (2.4, True)])
def test_gate_threshold(score, expected):
    assert asyncio.run(gate_prediction("Proposed action: click 500 300\nTask: open Settings", score)) is expected
