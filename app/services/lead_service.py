"""Lead capture: score someone's details and save them, one lead per email
in each signed-in person's own list."""

from typing import Protocol

from app.schemas.leads import Lead, LeadCreate
from app.services.chat_service import detect_intent

# Agreed scoring rule (LEAD-2); maximum 100.
POINTS_EMAIL = 30
POINTS_PHONE = 20
POINTS_INTEREST = 20
POINTS_BUYING_INTENT = 30


class LeadStore(Protocol):
    async def upsert(self, owner: str | None, *, email: str, name: str, phone: str | None,
                     interest: str | None, score: int) -> None: ...
    async def list(self, owner: str | None, min_score: int = 0) -> list[Lead]: ...


def has_buying_intent(lead: LeadCreate) -> bool:
    """Checked on the server, from what the visitor actually wrote."""
    return any(detect_intent(text) == "buying"
               for text in (lead.message, lead.interest) if text)


def score_lead(lead: LeadCreate) -> int:
    score = POINTS_EMAIL  # email is required, so always present
    if lead.phone:
        score += POINTS_PHONE
    if lead.interest:
        score += POINTS_INTEREST
    if has_buying_intent(lead):
        score += POINTS_BUYING_INTENT
    return score


class LeadService:
    def __init__(self, leads: LeadStore) -> None:
        self.leads = leads

    async def capture(self, owner: str | None, lead: LeadCreate) -> int:
        score = score_lead(lead)
        await self.leads.upsert(owner, email=lead.email, name=lead.name, phone=lead.phone,
                                interest=lead.interest, score=score)
        return score

    async def list(self, owner: str | None, min_score: int = 0) -> list[Lead]:
        return await self.leads.list(owner, min_score)
