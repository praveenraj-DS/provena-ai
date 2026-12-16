from typing import Literal
from pydantic import BaseModel, Field, model_validator

SourceType = Literal["pdf", "docx", "web", "csv"]


class ChunkMetadata(BaseModel):
    tenant_id: str
    source_type: SourceType
    doc_name: str
    page: int | None = Field(default=None, ge=1)
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    url: str | None = None
    row_id: int | None = None

    @model_validator(mode="after")
    def check_lines(self):
        if (
            self.line_start is not None
            and self.line_end is not None
            and self.line_end < self.line_start
        ):
            raise ValueError("line_end must be >= line_start")
        if self.source_type == "web" and not self.url:
            raise ValueError("url is required when source_type is 'web'")
        return self


class Chunk(BaseModel):
    id: str
    text: str = Field(min_length=1)
    metadata: ChunkMetadata