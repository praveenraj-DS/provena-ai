"""Chat usage of everyone together: only the main account may see it."""

from fastapi import APIRouter

from app.api.deps import AdminKey, Owner, Usage
from app.core.config import get_settings
from app.schemas.usage import UsageReport

router = APIRouter(tags=["usage"], dependencies=[AdminKey])


@router.get("/usage")
async def read_usage(owner: Owner, usage: Usage) -> UsageReport | None:
    """None for anyone but the main account: their Home page then has no such card."""
    if owner is not None:
        return None
    return await usage.report(get_settings().groq_requests_per_day)
