"""Knowledge graph (everyone signed in sees their own). See app/services/graph_service.py."""

from fastapi import APIRouter, BackgroundTasks, Query, status

from app.api.deps import AdminKey, Graphs, Owner
from app.schemas.graph import AnswerGraphRequest, Graph, GraphOverview, Passage

router = APIRouter(prefix="/graph", tags=["graph"], dependencies=[AdminKey])


@router.get("/sources")
async def graph_sources(owner: Owner, service: Graphs) -> GraphOverview:
    """Which sources have a graph, and how far running builds are."""
    return await service.overview(owner)


@router.get("")
async def read_graph(owner: Owner, service: Graphs, source_id: str | None = None) -> Graph:
    return await service.read(owner, source_id)


@router.post("/answer")
async def read_answer_graph(body: AnswerGraphRequest, owner: Owner, service: Graphs) -> Graph:
    """The topics behind a chat answer. A lookup only: it uses no AI request."""
    return await service.behind_answer(owner, body.passages, body.answer)


@router.get("/passages")
async def read_passages(owner: Owner, service: Graphs,
                        topic: str = Query(min_length=1, max_length=200),
                        other: str | None = Query(default=None, max_length=200),
                        source_id: str | None = None) -> list[Passage]:
    """The text behind a topic, or behind the link between two topics."""
    return await service.passages(owner, topic, other, source_id)


@router.post("/sources/{source_id}/build", status_code=status.HTTP_202_ACCEPTED)
async def build_graph(source_id: str, owner: Owner, service: Graphs,
                      tasks: BackgroundTasks) -> GraphOverview:
    source = await service.start(owner, source_id)
    if source is not None:
        tasks.add_task(service.build, source)
    return await service.overview(owner)
