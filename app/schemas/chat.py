from pydantic import BaseModel, Field, model_validator


class Citation(BaseModel):
    doc_name: str
    page: int | None = None
    line_start: int | None = None
    line_end: int | None = None
    url: str | None = None

    @property
    def label(self) -> str:
        if self.url:
            return self.url
        parts = [self.doc_name]
        if self.page is not None:
            parts.append(f"p.{self.page}")
        if self.line_start is not None and self.line_end is not None:
            parts.append(f"L{self.line_start}–{self.line_end}")
        elif self.line_start is not None:
            parts.append(f"L{self.line_start}")
        return " · ".join(parts)


class ChatRequest(BaseModel):
    tenant_id: str
    message: str = Field(min_length=1, max_length=2000)


class ChatAnswer(BaseModel):
    answer: str
    citations: list[Citation] = Field(default_factory=list)
    found: bool = True

    @model_validator(mode="after")
    def must_cite(self):
        if self.found and not self.citations:
            raise ValueError("an answer marked found must include at least one citation")
        return self