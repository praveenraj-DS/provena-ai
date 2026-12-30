"""Time, tokens and cost of an answer, and the totals on Home."""

import asyncio
from types import SimpleNamespace

import pytest

from app.clients.groq import GroqLLM
from app.core.config import get_settings
from app.core.meter import Meter, measure, record_ai
from app.repositories.usage_repo import summarize


def test_groq_reports_tokens_to_the_open_meter(monkeypatch):
    async def create(**kw):
        return SimpleNamespace(usage=SimpleNamespace(prompt_tokens=3000, completion_tokens=500),
                               choices=[SimpleNamespace(message=SimpleNamespace(content="{}"))])
    llm = GroqLLM(SimpleNamespace(chat=SimpleNamespace(completions=SimpleNamespace(create=create))))
    monkeypatch.setattr(get_settings(), "price_input_per_million", 0.17)
    monkeypatch.setattr(get_settings(), "price_output_per_million", 0.36)

    async def twice():
        with measure() as meter:
            await asyncio.gather(llm.complete_json([]), llm.complete_json([]))
        await llm.complete_json([])  # closed: no longer counted
        return meter
    meter = asyncio.run(twice())
    assert (meter.requests, meter.input_tokens, meter.output_tokens) == (2, 6000, 1000)
    assert meter.cost == pytest.approx(0.00138)


def test_two_chats_at_once_do_not_mix():
    async def one(tokens):
        with measure() as meter:
            await asyncio.sleep(0)
            record_ai(0.1, tokens)
            await asyncio.sleep(0)
        return meter.input_tokens

    async def both():
        return await asyncio.gather(one(1), one(2))
    assert asyncio.run(both()) == [1, 2]


def test_cost_without_ai_is_zero():
    assert Meter().cost == 0


def chat(day, owner, questions, ms, cost, requests=1):
    return {"kind": "chat", "day": day, "owner": owner, "questions": questions, "ms": ms,
            "cost": cost, "requests": requests}


def test_month_is_added_up_for_each_person():
    report = summarize([
        chat("2026-12-01", None, 1, 1000, 0.001), chat("2026-12-02", None, 1, 3000, 0.001, 2),
        chat("2026-12-02", "ana@example.com", 3, 3000, 0.003, 3),
        {"kind": "graph_requests", "day": "2026-12-02", "owner": None, "requests": 4},
    ], "2026-12-02", 100)
    assert (report.questions, report.average_ms) == (5, 1400)
    assert report.cost == pytest.approx(0.005)
    assert [(p.owner, p.questions, p.average_ms) for p in report.people] == [
        ("ana@example.com", 3, 1000), (None, 2, 2000)]
    assert (report.requests_today, report.requests_per_day) == (9, 100)


def test_nothing_yet_and_only_failures():
    assert summarize([], "2026-12-02", 100).average_ms == 0
    [person] = summarize([chat("2026-12-02", None, 0, 0, 0.001)], "2026-12-02", 100).people
    assert person.average_ms == 0
