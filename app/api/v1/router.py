"""Every /api/v1 route is included here. Later phases add:

    Phase 2: sources.router   Phase 3: chat.router   Phase 4: leads.router
"""

from fastapi import APIRouter

from app.api.v1 import answers, auth, chat, graph, health, leads, settings, sources, usage

api_router = APIRouter(prefix="/api/v1")
api_router.include_router(health.admin_router)
api_router.include_router(auth.router)
api_router.include_router(sources.router)
api_router.include_router(chat.router)
api_router.include_router(leads.router)
api_router.include_router(graph.router)
api_router.include_router(answers.router)
api_router.include_router(settings.router)
api_router.include_router(usage.router)
