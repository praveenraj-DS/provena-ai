"""Source management: add files and URLs, list, check, delete. Everyone signed in
has their own sources.

Adding returns 202 at once with status "processing"; the work continues in
the background. Poll GET /sources/{id} until status is "ready" or "failed".
"""

from fastapi import APIRouter, BackgroundTasks, UploadFile, status

from app.api.deps import AdminKey, Ingestion, Owner
from app.core.errors import IngestionError
from app.schemas.sources import SitePages, Source, UrlSourceRequest, UrlSourcesRequest
from app.services.ingestion.pipeline import MAX_FILE_BYTES
from app.services.ingestion.site import find_pages

router = APIRouter(prefix="/sources", tags=["sources"], dependencies=[AdminKey])


@router.post("/upload", status_code=status.HTTP_202_ACCEPTED)
async def upload_source(file: UploadFile, owner: Owner, service: Ingestion,
                        tasks: BackgroundTasks) -> Source:
    # Read one byte past the limit, so an oversized file is caught without
    # reading all of it.
    data = await file.read(MAX_FILE_BYTES + 1)
    filename = file.filename or ""
    if not filename:
        raise IngestionError("The upload has no file name.")
    source = await service.create_file_source(owner, filename, data)
    tasks.add_task(service.process_file, source, data)
    return source


@router.post("/url", status_code=status.HTTP_202_ACCEPTED)
async def add_url_source(body: UrlSourceRequest, owner: Owner, service: Ingestion,
                         tasks: BackgroundTasks) -> Source:
    source = await service.create_url_source(owner, str(body.url))
    tasks.add_task(service.process_url, source)
    return source


@router.post("/site")
async def find_site_pages(body: UrlSourceRequest) -> SitePages:
    """The pages of a website, to choose from. Stores nothing."""
    return await find_pages(str(body.url))


@router.post("/urls", status_code=status.HTTP_202_ACCEPTED)
async def add_url_sources(body: UrlSourcesRequest, owner: Owner, service: Ingestion,
                          tasks: BackgroundTasks) -> list[Source]:
    sources = await service.create_url_sources(owner, [str(url) for url in body.urls])
    tasks.add_task(service.process_urls, sources)
    return sources


@router.get("")
async def list_sources(owner: Owner, service: Ingestion) -> list[Source]:
    return await service.list(owner)


@router.get("/{source_id}")
async def get_source(source_id: str, owner: Owner, service: Ingestion) -> Source:
    return await service.get(owner, source_id)


@router.delete("/{source_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_source(source_id: str, owner: Owner, service: Ingestion) -> None:
    await service.delete(owner, source_id)
