"""Shared route dependencies.

    from app.api.deps import AdminKey, Database, Ingestion

    @router.get("/sources", dependencies=[AdminKey])
    async def list_sources(service: Ingestion): ...

Tests replace a service with app.dependency_overrides[get_ingestion_service].
"""

from typing import Annotated

from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.clients.groq import GroqLLM
from app.clients.mongo import get_db
from app.clients.pinecone import get_index
from app.core.security import require_admin
from app.repositories.lead_repo import LeadRepository
from app.repositories.source_repo import SourceRepository
from app.repositories.vector_store import VectorStore
from app.services.chat_service import ChatService
from app.services.ingestion.pipeline import IngestionService
from app.services.lead_service import LeadService

# Add to a route's `dependencies=[...]` to make it admin-only.
AdminKey = Depends(require_admin)

# Use as a parameter type to receive the MongoDB database.
Database = Annotated[AsyncDatabase, Depends(get_db)]


def get_ingestion_service(db: Database) -> IngestionService:
    return IngestionService(SourceRepository(db), VectorStore(get_index))


Ingestion = Annotated[IngestionService, Depends(get_ingestion_service)]


def get_chat_service() -> ChatService:
    # No database needed: chat reads Pinecone and calls Groq only.
    return ChatService(VectorStore(get_index), GroqLLM())


Chat = Annotated[ChatService, Depends(get_chat_service)]


def get_lead_service(db: Database) -> LeadService:
    return LeadService(LeadRepository(db))


Leads = Annotated[LeadService, Depends(get_lead_service)]
