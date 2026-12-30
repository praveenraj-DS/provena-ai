from typing import Annotated, Literal

from pydantic import (
    BaseModel, Field, StringConstraints, computed_field, field_validator, model_validator,
)

from app.schemas.sources import ChunkMetadata, SourceType

# smalltalk: greetings, thanks, "what can you do" - answered without sources.
Intent = Literal["question", "buying", "smalltalk"]


class Citation(BaseModel):
    doc_name: str
    source_type: SourceType | None = None
    page: int | None = None
    sheet: str | None = None
    line_start: int | None = None
    line_end: int | None = None
    url: str | None = None
    # The exact chunk text the answer used, so the UI can show it on click.
    snippet: str | None = None

    @computed_field
    @property
    def label(self) -> str:
        if self.url:
            return self.url
        parts = [self.doc_name]
        if self.source_type == "pptx":
            return " · ".join([*parts, f"slide {self.page}"])
        if self.source_type == "xlsx":
            rows = (f"rows {self.line_start}–{self.line_end}"
                    if self.line_end != self.line_start else f"row {self.line_start}")
            return " · ".join([*parts, self.sheet or "Sheet", rows])
        if self.page is not None:
            parts.append(f"p.{self.page}")
        if (self.line_start is not None and self.line_end is not None
                and self.line_end != self.line_start):
            parts.append(f"L{self.line_start}–{self.line_end}")
        elif self.line_start is not None:
            parts.append(f"L{self.line_start}")
        return " · ".join(parts)


class ChatTurn(BaseModel):
    """An earlier question and its answer, sent back by the visitor's browser."""

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                               max_length=2000)]
    answer: Annotated[str, StringConstraints(strip_whitespace=True, max_length=4000)] = ""


class ChatRequest(BaseModel):
    message: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1,
                                              max_length=2000)]
    # Only search these sources. Omitted means all sources.
    source_ids: list[str] | None = Field(default=None, min_length=1, max_length=100)
    # The conversation so far, oldest first, so "how much is it?" makes sense.
    # Used for this answer only: never stored, and never used as a source.
    history: list[ChatTurn] = Field(default_factory=list, max_length=10)


class StarterQuestions(BaseModel):
    questions: list[str]


class ChatAnswer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    found: bool = True

    @model_validator(mode="after")
    def must_cite(self):
        if self.found and not self.citations:
            raise ValueError("an answer marked found must include at least one citation")
        return self


class ChatResponse(ChatAnswer):
    """What POST /chat returns: the answer plus a hint for the lead form."""

    intent: Intent = "question"


class RetrievedChunk(BaseModel):
    """A chunk returned by vector search, with its similarity score."""

    id: str
    score: float
    text: str
    metadata: ChunkMetadata


class LLMAnswer(BaseModel):
    """The JSON the model must return. Sources are ids like "S1" that point to
    the retrieved chunks; the service turns them into citations itself, so
    the model can never cite a document it was not shown."""

    answer: str = ""  # may be empty only when nothing was found
    sources: list[str] = Field(default_factory=list)
    found: bool

    @field_validator("sources", mode="before")
    @classmethod
    def one_source_is_a_list(cls, v):
        return [v] if isinstance(v, str) else v
