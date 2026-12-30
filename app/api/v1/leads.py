"""Leads: the contact form in the chat adds them, the Leads screen lists them.
Everyone signed in has their own."""

from fastapi import APIRouter, Query, status

from app.api.deps import AdminKey, Leads, Owner
from app.schemas.leads import Lead, LeadCreate, LeadReceived

router = APIRouter(prefix="/leads", tags=["leads"], dependencies=[AdminKey])


@router.post("", status_code=status.HTTP_202_ACCEPTED)
async def submit_lead(body: LeadCreate, owner: Owner, service: Leads) -> LeadReceived:
    await service.capture(owner, body)
    # Same reply for new and existing emails: reveals nothing stored.
    return LeadReceived()


@router.get("")
async def list_leads(owner: Owner, service: Leads,
                     min_score: int = Query(default=0, ge=0, le=100)) -> list[Lead]:
    return await service.list(owner, min_score)
