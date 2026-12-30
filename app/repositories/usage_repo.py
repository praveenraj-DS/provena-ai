"""What the AI was used for, one record a day (collection: usage): requests spent on
automatic graphs, everything sent for graphs, and each person's chats.

In the database, not in memory: the free server restarts often, and local and
live runs share the same AI allowance.
"""

from datetime import datetime, timezone

from pymongo.asynchronous.database import AsyncDatabase

from app.core.meter import Meter
from app.schemas.usage import PersonUsage, UsageReport


def _day() -> str:
    return f"{datetime.now(timezone.utc):%Y-%m-%d}"


def _today() -> str:
    return f"graph:{_day()}"


def summarize(records: list[dict], day: str, per_day: int) -> UsageReport:
    """`records`: this month's, as `_add` saves them."""
    people: dict[str | None, dict[str, float]] = {}
    for r in records:
        if r["kind"] != "chat":
            continue
        person = people.setdefault(r["owner"], {"questions": 0, "ms": 0, "cost": 0.0})
        for name in person:
            person[name] += r.get(name, 0)
    questions = sum(p["questions"] for p in people.values())
    ms = sum(p["ms"] for p in people.values())
    return UsageReport(
        questions=questions, average_ms=round(ms / questions) if questions else 0,
        cost=sum(p["cost"] for p in people.values()),
        people=sorted((PersonUsage(owner=owner, questions=p["questions"], cost=p["cost"],
                                   average_ms=round(p["ms"] / p["questions"]) if p["questions"] else 0)
                       for owner, p in people.items()), key=lambda p: p.questions, reverse=True),
        requests_today=sum(r.get("requests", 0) for r in records if r["day"] == day),
        requests_per_day=per_day)


class UsageRepository:
    def __init__(self, db: AsyncDatabase) -> None:
        self._col = db.usage

    async def used(self) -> int:
        return (await self._col.find_one({"_id": _today()}) or {}).get("used", 0)

    async def take(self, amount: int, limit: int) -> bool:
        """Reserve `amount` of today's `limit`; False when it does not fit."""
        day = _today()
        await self._col.update_one({"_id": day}, {"$setOnInsert": {"used": 0}}, upsert=True)
        res = await self._col.update_one({"_id": day, "used": {"$lte": limit - amount}},
                                         {"$inc": {"used": amount}})
        return res.matched_count > 0

    async def _add(self, kind: str, owner: str | None, amounts: dict[str, float]) -> None:
        day = _day()
        await self._col.update_one(
            {"_id": f"{kind}:{day}:{owner or ''}"},
            {"$inc": amounts, "$setOnInsert": {"kind": kind, "day": day, "owner": owner}}, upsert=True)

    async def add_chat(self, owner: str | None, meter: Meter, answered: bool) -> None:
        """`answered`: False when it failed. Its AI requests were still used."""
        await self._add("chat", owner, {
            "questions": int(answered), "ms": meter.ms if answered else 0,
            "requests": meter.requests, "input_tokens": meter.input_tokens,
            "output_tokens": meter.output_tokens, "cost": meter.cost})

    async def add_graph_request(self) -> None:
        await self._add("graph_requests", None, {"requests": 1})

    async def report(self, per_day: int) -> UsageReport:
        day = _day()
        cursor = self._col.find({"day": {"$gte": f"{day[:7]}-01"}})
        return summarize([r async for r in cursor], day, per_day)
