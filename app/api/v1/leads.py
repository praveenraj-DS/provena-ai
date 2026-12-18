"""Leads: visitors submit (public), the business owner lists (admin)."""

from fastapi import APIRouter, Depends, Query, status

from app.api.deps import AdminKey, Leads
from app.core.rate_limit import limit_public
from app.schemas.leads import Lead, LeadCreate, LeadReceived

router = APIRouter(prefix="/leads", tags=["leads"])


@router.post("", status_code=status.HTTP_202_ACCEPTED, dependencies=[Depends(limit_public)])
async def submit_lead(body: LeadCreate, service: Leads) -> LeadReceived:
    await service.capture(body)
    # Same reply for new and existing emails: reveals nothing stored.
    return LeadReceived()


@router.get("", dependencies=[AdminKey])
async def list_leads(service: Leads,
                     min_score: int = Query(default=0, ge=0, le=100)) -> list[Lead]:
    return await service.list(min_score)
