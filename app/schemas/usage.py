from pydantic import BaseModel


class PersonUsage(BaseModel):
    owner: str | None  # None: the main account
    questions: int
    average_ms: int
    cost: float


class UsageReport(BaseModel):
    """This month's chats (UTC). Numbers only, never what was asked."""

    questions: int
    average_ms: int
    cost: float  # US dollars, estimated at the paid plan's prices
    people: list[PersonUsage]  # most questions first
    requests_today: int  # to the AI, for chat and graphs together
    requests_per_day: int  # what the plan allows; 0: no limit
