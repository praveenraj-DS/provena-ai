from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

TOPIC_TYPES = ("topic", "person", "organization", "product", "place", "date", "money")
TopicType = Literal["topic", "person", "organization", "product", "place", "date", "money"]
GraphStatus = Literal["none", "waiting", "building", "ready", "failed"]


class Topic(BaseModel):
    """One node. `key` is the name in a plain form, so "LLMs" and "llm" are one."""

    key: str
    name: str
    type: TopicType = "topic"
    passages: list[str]  # ids of the chunks that mention it


class Link(BaseModel):
    """One edge: `source` -[label]-> `target`, as stated in `passage`."""

    source: str
    target: str
    label: str
    passage: str
    quote: str  # the passage's own words that state it


class GraphNode(BaseModel):
    key: str
    name: str
    type: TopicType
    mentions: int
    named: bool = False  # the answer names it (only set by POST /graph/answer)


class GraphEdge(BaseModel):
    source: str
    target: str
    labels: list[str]


class Graph(BaseModel):
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    total_nodes: int  # may be more than `nodes`: only the best connected are sent


class AnswerGraphRequest(BaseModel):
    """A chat answer and the ids of the passages it cites."""

    passages: list[Annotated[str, StringConstraints(max_length=200)]] = Field(min_length=1,
                                                                              max_length=50)
    answer: str = Field(default="", max_length=20_000)


class SourceGraph(BaseModel):
    """How far a source's graph is."""

    source_id: str
    doc_name: str
    status: GraphStatus = "none"
    requests: int  # AI requests a full build needs
    done: int = 0  # of those, finished so far
    error: str | None = None
    built_at: datetime | None = None


class GraphOverview(BaseModel):
    configured: bool
    # AI requests a day that build graphs of new documents by themselves; 0: off.
    auto_limit: int = 0
    auto_left: int = 0
    sources: list[SourceGraph]


class Passage(BaseModel):
    id: str
    label: str
    text: str
    quotes: list[str] = []  # parts of `text` that state the chosen link
