from datetime import datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, HttpUrl, model_validator

SourceType = Literal["pdf", "docx", "web", "csv", "image", "xlsx", "pptx", "txt",
                     "quick"]  # quick: an answer typed by the owner, never a Source
MAX_SITE_PAGES = 250  # listed, and added at once
SourceStatus = Literal["processing", "ready", "failed"]


def _now() -> datetime:
    return datetime.now(timezone.utc)


class ChunkMetadata(BaseModel):
    source_type: SourceType
    doc_name: str
    source_id: str | None = None
    page: int | None = Field(default=None, ge=1)  # PDF page or PowerPoint slide
    sheet: str | None = None  # Excel only
    line_start: int | None = Field(default=None, ge=1)
    line_end: int | None = Field(default=None, ge=1)
    url: str | None = None
    row_id: int | None = None

    @property
    def page_name(self) -> str | None:
        """"page 3", or "slide 3" for PowerPoint; None for formats without pages."""
        if self.page is None:
            return None
        return f"{'slide' if self.source_type == 'pptx' else 'page'} {self.page}"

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


class Source(BaseModel):
    """A file or web page the business added, and how far its ingestion got."""

    id: str
    owner: str | None = None  # an email; None: the main account
    doc_name: str
    source_type: SourceType
    status: SourceStatus = "processing"
    chunk_count: int = Field(default=0, ge=0)
    error: str | None = None
    # Shown with a ready source, e.g. "text was read from images (OCR)".
    notice: str | None = None
    url: str | None = None
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class UrlSourceRequest(BaseModel):
    url: HttpUrl


class UrlSourcesRequest(BaseModel):
    urls: list[HttpUrl] = Field(min_length=1, max_length=MAX_SITE_PAGES)


class SitePages(BaseModel):
    """The pages found on a website. Nothing is stored until they are added."""

    host: str
    pages: list[str]  # at most MAX_SITE_PAGES
    total: int        # how many there are
