from fastapi import APIRouter

from app.api.deps import AdminKey
from app.clients import mongo
from app.core.config import get_settings

# Public, mounted at the root: GET /health
public_router = APIRouter(tags=["health"])

# Admin, mounted under /api/v1: GET /api/v1/admin/ping
admin_router = APIRouter(prefix="/admin", tags=["admin"], dependencies=[AdminKey])


# HEAD too: uptime monitors use it.
@public_router.head("/health", include_in_schema=False)
@public_router.get("/health")
async def health() -> dict:
    return {
        "status": "ok",
        "app": get_settings().app_name,
        "mongo": "up" if await mongo.ping() else "down",
    }


@admin_router.get("/ping")
async def admin_ping() -> dict:
    """Confirms the admin key works; used by the UI to check a saved key."""
    return {"status": "ok", "admin": True}
