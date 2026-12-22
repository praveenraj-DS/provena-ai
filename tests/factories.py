"""Test helpers: small files built in memory, and in-memory fakes for storage."""

import io

from docx import Document

from app.core.errors import RetrievalError
from app.schemas.leads import Lead
from app.schemas.sources import Chunk, Source, SourceStatus

# ---------- files ----------


def make_pdf(pages: list[list[str]]) -> bytes:
    """A real PDF with one text line per entry; an empty list = a blank page."""
    objs = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [{}] /Count {} >>".format(
            " ".join(f"{4 + 2 * i} 0 R" for i in range(len(pages))), len(pages)),
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    for i, lines in enumerate(pages):
        objs.append(
            "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            f"/Resources << /Font << /F1 3 0 R >> >> /Contents {5 + 2 * i} 0 R >>")
        ops = ["BT", "/F1 12 Tf", "14 TL", "72 720 Td"]
        for line in lines:
            esc = line.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
            ops.append(f"({esc}) Tj T*")
        ops.append("ET")
        stream = "\n".join(ops)
        objs.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")

    out = "%PDF-1.4\n"
    offsets = []
    for n, obj in enumerate(objs, start=1):
        offsets.append(len(out))
        out += f"{n} 0 obj\n{obj}\nendobj\n"
    xref = len(out)
    out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n"
    out += "".join(f"{o:010d} 00000 n \n" for o in offsets)
    out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n"
    return out.encode("latin-1")


def make_docx(paragraphs: list[str], table: list[list[str]] | None = None,
              after_table: list[str] | None = None) -> bytes:
    doc = Document()
    for p in paragraphs:
        doc.add_paragraph(p)
    if table:
        t = doc.add_table(rows=len(table), cols=len(table[0]))
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                t.cell(r, c).text = value
    for p in after_table or []:
        doc.add_paragraph(p)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


# ---------- fakes ----------


class FakeSourceRepo:
    def __init__(self) -> None:
        self.items: dict[str, Source] = {}

    async def insert(self, source: Source) -> None:
        self.items[source.id] = source

    async def get(self, source_id: str) -> Source | None:
        return self.items.get(source_id)

    async def find_by_name(self, doc_name: str) -> list[Source]:
        return [s for s in self.items.values() if s.doc_name == doc_name]

    async def list(self) -> list[Source]:
        return sorted(self.items.values(), key=lambda s: s.created_at, reverse=True)

    async def set_status(self, source_id: str, status: SourceStatus, *,
                         chunk_count: int = 0, error: str | None = None,
                         notice: str | None = None) -> bool:
        s = self.items.get(source_id)
        if s is None:
            return False
        self.items[source_id] = s.model_copy(update={
            "status": status, "chunk_count": chunk_count, "error": error, "notice": notice})
        return True

    async def delete(self, source_id: str) -> None:
        self.items.pop(source_id, None)


class FakeLeadRepo:
    """Same rules as LeadRepository.upsert, in memory."""

    def __init__(self) -> None:
        self.items: dict[str, Lead] = {}  # by email

    async def upsert(self, *, email: str, name: str, phone: str | None,
                     interest: str | None, score: int) -> None:
        old = self.items.get(email)
        if old is None:
            self.items[email] = Lead(name=name, email=email, phone=phone,
                                     interest=interest, score=score)
            return
        self.items[email] = old.model_copy(update={
            "name": name,
            "phone": phone or old.phone,
            "interest": interest or old.interest,
            "score": max(old.score, score),
        })

    async def list(self, min_score: int = 0) -> list[Lead]:
        leads = [lead for lead in self.items.values() if lead.score >= min_score]
        return sorted(leads, key=lambda lead: lead.created_at, reverse=True)


class FakeVectorStore:
    def __init__(self, fail_upsert: bool = False) -> None:
        self.chunks: dict[str, Chunk] = {}
        self.fail_upsert = fail_upsert

    async def upsert(self, chunks: list[Chunk]) -> None:
        if self.fail_upsert:
            raise RetrievalError("Pinecone request failed.")
        for c in chunks:
            self.chunks[c.id] = c

    async def delete_source(self, source_id: str) -> int:
        ids = [i for i in self.chunks if i.startswith(f"{source_id}:")]
        for i in ids:
            del self.chunks[i]
        return len(ids)

    def ids_for(self, source_id: str) -> list[str]:
        return sorted(i for i in self.chunks if i.startswith(f"{source_id}:"))
