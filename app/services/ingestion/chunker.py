"""Group lines into chunks small enough to embed and precise enough to cite.

Rules:
- A chunk is whole lines, never half a line, so its line range is exact.
- A chunk never spans two PDF pages, slides or Excel sheets, so it cites one place.
- Neighbouring chunks share up to `overlap_chars` of lines, so a sentence
  split across a boundary is still found whole in one of them.
- A CSV or Excel table row is always its own chunk (one product or record per chunk), unless
  it is longer than `ROW_MAX_CHARS`: then it is split like a long line.
- A single line longer than `max_chars` is cut at spaces into several
  chunks that all cite that same line.
- Web pages: every chunk after the first starts with the page's title, so
  "How to use" on a product's page still says which product it is about.
"""

from dataclasses import replace
from itertools import groupby

from app.schemas.sources import Chunk, ChunkMetadata, SourceType
from app.services.ingestion.loaders import Line

MAX_CHARS = 800
OVERLAP_CHARS = 100
ROW_MAX_CHARS = 2000  # beyond this, search ignores the end of the text
TITLE_MAX_CHARS = 150
TITLE_PREFIX = "Page: "


def _split_long(line: Line, max_chars: int) -> list[Line]:
    if len(line.text) <= max_chars:
        return [line]
    pieces, current = [], ""
    for word in line.text.split(" "):
        if current and len(current) + 1 + len(word) > max_chars:
            pieces.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    if current:
        pieces.append(current)
    # A single "word" longer than max_chars (e.g. a long URL) is hard-cut.
    out = []
    for p in pieces:
        out.extend(p[i:i + max_chars] for i in range(0, len(p), max_chars))
    return [replace(line, text=p) for p in out]


def _windows(lines: list[Line], max_chars: int, overlap_chars: int) -> list[list[Line]]:
    windows: list[list[Line]] = []
    current: list[Line] = []
    size = 0
    for line in lines:
        add = len(line.text) + 1  # +1 for the newline that joins lines
        if current and size + add > max_chars:
            windows.append(current)
            # Carry the last few lines forward as overlap.
            tail: list[Line] = []
            tail_size = 0
            for prev in reversed(current):
                if tail_size + len(prev.text) + 1 > overlap_chars:
                    break
                tail.insert(0, prev)
                tail_size += len(prev.text) + 1
            if len(tail) == len(current):  # never repeat a whole chunk
                tail, tail_size = [], 0
            current, size = tail, tail_size
        current.append(line)
        size += add
    if current:
        windows.append(current)
    return windows


def chunk_lines(
    lines: list[Line],
    *,
    source_id: str,
    doc_name: str,
    source_type: SourceType,
    url: str | None = None,
    title: str | None = None,
    max_chars: int = MAX_CHARS,
    overlap_chars: int = OVERLAP_CHARS,
) -> list[Chunk]:
    windows: list[list[Line]] = []
    # Lines arrive in page order; group so no chunk crosses a page or a sheet.
    for (_, _, is_row), group in groupby(
            lines, key=lambda ln: (ln.page, ln.sheet, ln.row_id is not None)):
        if is_row:
            windows += [[piece] for line in group for piece in _split_long(line, ROW_MAX_CHARS)]
        else:
            expanded = [piece for line in group for piece in _split_long(line, max_chars)]
            windows += _windows(expanded, max_chars, overlap_chars)

    chunks = []
    for n, window in enumerate(windows):
        first, last = window[0], window[-1]
        text = "\n".join(line.text for line in window)
        if title and n > 0:
            text = f"{TITLE_PREFIX}{title[:TITLE_MAX_CHARS]}\n{text}"
        chunks.append(Chunk(
            id=f"{source_id}:{n}",
            text=text,
            metadata=ChunkMetadata(
                source_type=source_type,
                doc_name=doc_name,
                source_id=source_id,
                page=first.page,
                sheet=first.sheet,
                line_start=first.number,
                line_end=max(line.number for line in window),
                url=url,
                row_id=first.row_id,
            ),
        ))
    return chunks
