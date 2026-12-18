"""Shared route dependencies.

    from app.api.deps import AdminKey, Database

    @router.get("/leads", dependencies=[AdminKey])
    async def list_leads(db: Database): ...
"""

from typing import Annotated

from fastapi import Depends
from pymongo.asynchronous.database import AsyncDatabase

from app.clients.mongo import get_db
from app.core.security import require_admin

# Add to a route's `dependencies=[...]` to make it admin-only.
AdminKey = Depends(require_admin)

# Use as a parameter type to receive the MongoDB database.
Database = Annotated[AsyncDatabase, Depends(get_db)]
