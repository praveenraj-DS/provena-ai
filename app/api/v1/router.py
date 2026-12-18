"""Every /api/v1 route is included here. Later phases add:

    Phase 2: sources.router   Phase 3: chat.router   Phase 4: leads.router
"""

from fastapi import APIRouter

from app.api.v1 import health

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.admin_router)
