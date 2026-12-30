"""Shared route dependencies.

    from app.api.deps import AdminKey, Database, Ingestion

    @router.get("/sources", dependencies=[AdminKey])
    async def list_sources(service: Ingestion): ...

Tests replace a service with app.dependency_overrides[get_ingestion_service].
"""

from typing import Annotated

from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.clients import neo4j
from app.clients.groq import GroqLLM
from app.clients.mongo import get_db
from app.clients.pinecone import get_index
from app.core.security import require_admin
from app.repositories.answer_repo import MissingRepository, QuickAnswerRepository
from app.repositories.chat_repo import ChatRepository
from app.repositories.graph_repo import GraphRepository
from app.repositories.lead_repo import LeadRepository
from app.repositories.settings_repo import SettingsRepository
from app.repositories.source_repo import SourceRepository
from app.repositories.usage_repo import UsageRepository
from app.repositories.vector_store import VectorStore
from app.services.answer_service import AnswerService
from app.services.chat_service import ChatService
from app.services.graph_service import GraphService
from app.services.ingestion.pipeline import IngestionService
from app.services.lead_service import LeadService

# Add to a route's `dependencies=[...]` to make it admin-only.
AdminKey = Depends(require_admin)

# Whose data the request may read and change: an email, or None for the main
# account (see require_admin). Pass it to every service call.
Owner = Annotated[str | None, Depends(require_admin)]

# Use as a parameter type to receive the MongoDB database.
Database = Annotated[AsyncDatabase, Depends(get_db)]


def get_ingestion_service(db: Database) -> IngestionService:
    if not neo4j.is_configured():
        return IngestionService(SourceRepository(db), VectorStore(get_index))
    return IngestionService(SourceRepository(db), VectorStore(get_index), GraphRepository(),
                            get_graph_service(db))


Ingestion = Annotated[IngestionService, Depends(get_ingestion_service)]


def get_chat_service(db: Database) -> ChatService:
    return ChatService(VectorStore(get_index), GroqLLM(), SourceRepository(db),
                       QuickAnswerRepository(db), SettingsRepository(db))


Chat = Annotated[ChatService, Depends(get_chat_service)]


def get_chat_repository(db: Database) -> ChatRepository:
    return ChatRepository(db)


Chats = Annotated[ChatRepository, Depends(get_chat_repository)]


def get_answer_service(db: Database) -> AnswerService:
    return AnswerService(MissingRepository(db), QuickAnswerRepository(db), VectorStore(get_index))


Answering = Annotated[AnswerService, Depends(get_answer_service)]


def get_settings_repository(db: Database) -> SettingsRepository:
    return SettingsRepository(db)


AssistantStore = Annotated[SettingsRepository, Depends(get_settings_repository)]


def get_lead_service(db: Database) -> LeadService:
    return LeadService(LeadRepository(db))


Leads = Annotated[LeadService, Depends(get_lead_service)]


def get_graph_service(db: Database) -> GraphService:
    return GraphService(SourceRepository(db), VectorStore(get_index), GroqLLM(), GraphRepository(),
                        usage=UsageRepository(db))


def get_usage_repository(db: Database) -> UsageRepository:
    return UsageRepository(db)


Usage = Annotated[UsageRepository, Depends(get_usage_repository)]


Graphs = Annotated[GraphService, Depends(get_graph_service)]
