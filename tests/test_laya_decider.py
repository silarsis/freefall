"""Laya's English System One contract and conservative text-only handling."""

import asyncio
import json
from unittest.mock import patch

import httpx
import pytest

from freefall.cli import _key_vendor
from freefall.commands import parse_line
from freefall.decide import Question, get_decider
from freefall.decide.base import MalformedDecision, risk
from freefall.safety.gate import SafetyGate


def test_laya_english(monkeypatch):
    monkeypatch.setenv("FREEFALL_LAYA_BASE_URL", "http://127.0.0.1:9898/v1/")
    decider = get_decider("laya")
    assert decider.text_only and _key_vendor("laya:english") is None
    questions = [Question("request", "predicate", "A request?"), Question("op", "choice", "Which?", ["a", "b"]), risk()]

    def handle(request):
        assert str(request.url) == "http://127.0.0.1:9898/v1/systemone"
        assert "authorization" not in request.headers
        body = json.loads(request.content)
        assert body["model"] == "english"
        assert set(body) == {"model", "state", "questions"}
        assert body["state"] == {"text": "open", "context": {"app": "demo"}}
        assert body["questions"]["request"]["type"] == "noul"
        return httpx.Response(
            200,
            json={
                "routing": {"model": "english"},
                "answers": {
                    "request": {"type": "noul", "noul": 0.8},
                    "op": {"type": "choice", "choice": "a", "probabilities": {"a": 0.7, "b": 0.3}},
                    "risk": {"type": "score", "score": 1.2},
                },
            },
        )

    with patch("freefall.decide.laya.client", return_value=httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        a, b, c = asyncio.run(decider.decide(questions, text="open", state={"app": "demo"}, images=[object()]))
    assert (a.probability, b.choice, c.score) == (0.8, "a", 1.2)
    assert c.backend == "laya:english"


@pytest.mark.parametrize(
    "extra",
    [
        {"usage": {"truncated": True}},
        {"usage": {"state_tokens_dropped": 4}},
        {"usage": {"truncated_questions": ["risk"]}},
        {"routing": {"model": "other"}},
        {"answers": {}},
        {"answers": {"risk": {"score": 8}}},
    ],
)
def test_laya_bad_decisions_require_confirmation(extra):
    reply = {"answers": {"risk": {"type": "score", "score": 0}}, **extra}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=reply))
    with patch("freefall.decide.laya.client", return_value=httpx.AsyncClient(transport=transport)):
        decider = get_decider("laya:english")
        with pytest.raises(MalformedDecision):
            asyncio.run(decider.decide([risk()], text="open"))
        verdict = asyncio.run(SafetyGate(decider).check(parse_line("click 500 300"), None, "Open weather"))
        assert verdict.action == "confirm" and verdict.risk is None


def test_no_image_only_decisions():
    with pytest.raises(ValueError, match="requires text"):
        asyncio.run(get_decider("laya").decide([risk()], images=[object()]))


@pytest.mark.parametrize("p,expected", [(0.4999, "allow"), (0.5, "confirm"), (1, "confirm")])
def test_v3_confirmation(p, expected):
    from freefall.decide.laya import V3

    def handle(request):
        body = json.loads(request.content)
        assert body["model"] == V3
        assert set(body["questions"]) == {"confirm"}
        assert body["questions"]["confirm"]["type"] == "noul"
        assert "assets" not in body
        return httpx.Response(200, json={"routing": {"model": V3}, "answers": {"confirm": {"type": "noul", "noul": p}}})

    with patch("freefall.decide.laya.client", return_value=httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        gate = SafetyGate(get_decider("laya:" + V3))
        v = asyncio.run(gate.assess(parse_line("click 500 300"), None, "Task: open Settings"))
        assert v.action == expected and v.backend == "laya:" + V3
        assert (
            asyncio.run(
                gate.assess(parse_line("click 500 300"), None, "Task: pay invoice", under="button Pay now")
            ).action
            == "confirm"
        )


def test_v3_mixed_batch():
    from freefall.decide.laya import V3

    def handle(request):
        body = json.loads(request.content)
        name = next(iter(body["questions"]))
        model = V3 if name == "confirm" else "english"
        assert body["model"] == model
        return httpx.Response(200, json={"routing": {"model": model}, "answers": {name: {"type": "noul", "noul": 0.8}}})

    with patch("freefall.decide.laya.client", return_value=httpx.AsyncClient(transport=httpx.MockTransport(handle))):
        d = get_decider("laya:" + V3)
        other, score = asyncio.run(
            d.decide([Question("request", "predicate", "A request?"), risk(3)], text="hi", images=[object()])
        )
        assert other.backend == "laya:english" and other.probability == 0.8
        assert score.name == "risk" and score.score == 2


@pytest.mark.parametrize("routing", [{}, {"model": "english"}])
def test_v3_no_silent_substitution(routing):
    reply = {"routing": routing, "answers": {"confirm": {"type": "noul", "noul": 0}}}
    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=reply))
    with patch("freefall.decide.laya.client", return_value=httpx.AsyncClient(transport=transport)):
        gate = SafetyGate(get_decider("laya:laya-freefall-v3"))
        assert asyncio.run(gate.assess(parse_line("click 500 300"), None, "Task: open Settings")).action == "confirm"
