"""Test helpers: small files built in memory, and in-memory fakes for storage."""

import io
from datetime import datetime, timezone

from docx import Document
from openpyxl import Workbook
from pptx import Presentation
from pptx.util import Inches

from app.core.errors import RetrievalError
from app.repositories.answer_repo import missing_id
from app.repositories.chat_repo import title_for
from app.repositories.usage_repo import summarize
from app.schemas.assistant import AssistantSettings, MissingQuestion, QuickAnswer
from app.schemas.chat import ChatSummary, SavedChat, SavedTurn
from app.schemas.leads import Lead
from app.schemas.sources import Chunk, Source, SourceStatus
from app.schemas.usage import UsageReport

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


def make_xlsx(sheets: dict[str, list[list]], hidden: tuple[str, ...] = (),
              formats: dict[str, str] | None = None) -> bytes:
    """`formats`: cell -> number format, applied to the first sheet."""
    book = Workbook()
    book.remove(book.active)
    for title, rows in sheets.items():
        ws = book.create_sheet(title)
        for row in rows:
            ws.append(row)
        if title in hidden:
            ws.sheet_state = "hidden"
    for cell, number_format in (formats or {}).items():
        book.worksheets[0][cell].number_format = number_format
    buf = io.BytesIO()
    book.save(buf)
    return buf.getvalue()


def make_pptx(slides: list[list[str]], hidden: tuple[int, ...] = (), notes: str = "",
              table: list[list[str]] | None = None) -> bytes:
    """One text box per slide with a paragraph per entry; `table` goes on the last."""
    deck = Presentation()
    box = (Inches(1), Inches(1), Inches(5), Inches(3))
    for number, texts in enumerate(slides, start=1):
        slide = deck.slides.add_slide(deck.slide_layouts[6])
        slide.shapes.add_textbox(*box).text_frame.text = "\n".join(texts)
        if number in hidden:
            slide.element.set("show", "0")
        if notes:
            slide.notes_slide.notes_text_frame.text = notes
    if table:
        grid = slide.shapes.add_table(len(table), len(table[0]), *box).table
        for r, row in enumerate(table):
            for c, value in enumerate(row):
                grid.cell(r, c).text = value
    buf = io.BytesIO()
    deck.save(buf)
    return buf.getvalue()


# ---------- fakes ----------


class FakeSourceRepo:
    def __init__(self) -> None:
        self.items: dict[str, Source] = {}

    async def insert(self, source: Source) -> None:
        self.items[source.id] = source

    async def insert_many(self, sources: list[Source]) -> None:
        for source in sources:
            await self.insert(source)

    async def failed(self, owner: str | None, doc_names: list[str]) -> list[Source]:
        return [s for s in self.items.values()
                if s.owner == owner and s.status == "failed" and s.doc_name in doc_names]

    async def get(self, source_id: str) -> Source | None:
        return self.items.get(source_id)

    async def find_by_name(self, owner: str | None, doc_name: str) -> list[Source]:
        return [s for s in self.items.values() if s.owner == owner and s.doc_name == doc_name]

    async def ids(self, owner: str | None) -> list[str]:
        return [s.id for s in await self.list(owner) if s.status == "ready"]

    async def everyones_ids(self) -> list[str]:
        return list(self.items)

    async def list(self, owner: str | None) -> list[Source]:
        mine = [s for s in self.items.values() if s.owner == owner]
        return sorted(mine, key=lambda s: s.created_at, reverse=True)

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
        self.items: dict[tuple[str | None, str], Lead] = {}  # by owner and email

    async def upsert(self, owner: str | None, *, email: str, name: str, phone: str | None,
                     interest: str | None, score: int) -> None:
        old = self.items.get((owner, email))
        if old is None:
            self.items[owner, email] = Lead(name=name, email=email, phone=phone,
                                     interest=interest, score=score)
            return
        self.items[owner, email] = old.model_copy(update={
            "name": name,
            "phone": phone or old.phone,
            "interest": interest or old.interest,
            "score": max(old.score, score),
        })

    async def list(self, owner: str | None, min_score: int = 0) -> list[Lead]:
        leads = [lead for (who, _), lead in self.items.items()
                 if who == owner and lead.score >= min_score]
        return sorted(leads, key=lambda lead: lead.created_at, reverse=True)


class FakeChatRepo:
    """Same rules as ChatRepository, in memory."""

    def __init__(self) -> None:
        self.items: dict[tuple[str | None, str], SavedChat] = {}  # by owner and id

    async def save(self, owner: str | None, chat_id: str | None, turn: SavedTurn) -> str:
        now = datetime.now(timezone.utc)
        turn = turn.model_copy(deep=True)
        if chat := self.items.get((owner, chat_id)):
            chat.turns.append(turn)
            chat.updated_at = now
            return chat.id
        new = SavedChat(id=f"chat{len(self.items)}", title=title_for(turn.question),
                        updated_at=now, turns=[turn])
        self.items[owner, new.id] = new
        return new.id

    async def list(self, owner: str | None) -> list[ChatSummary]:
        mine = [ChatSummary(**c.model_dump()) for (who, _), c in self.items.items() if who == owner]
        return sorted(mine, key=lambda c: c.updated_at, reverse=True)

    async def get(self, owner: str | None, chat_id: str) -> SavedChat | None:
        return self.items.get((owner, chat_id))

    async def delete(self, owner: str | None, chat_id: str) -> bool:
        return self.items.pop((owner, chat_id), None) is not None


class FakeSettingsRepo:
    def __init__(self) -> None:
        self.items: dict[str | None, AssistantSettings] = {}

    async def get(self, owner: str | None) -> AssistantSettings:
        return self.items.get(owner, AssistantSettings())

    async def save(self, owner: str | None, settings: AssistantSettings) -> None:
        self.items[owner] = settings


class FakeMissingRepo:
    """Same rules as MissingRepository, in memory."""

    def __init__(self) -> None:
        self.items: dict[tuple[str | None, str], MissingQuestion] = {}  # by owner and id

    async def add(self, owner: str | None, key: str, question: str, about: str | None) -> None:
        qid = missing_id(owner, key)
        old = self.items.get((owner, qid))
        self.items[owner, qid] = MissingQuestion(
            id=qid, question=question, about=about, times=old.times + 1 if old else 1,
            last_asked=datetime.now(timezone.utc))

    async def list(self, owner: str | None) -> list[MissingQuestion]:
        mine = [q for (who, _), q in self.items.items() if who == owner]
        return sorted(mine, key=lambda q: (q.times, q.last_asked), reverse=True)

    async def delete(self, owner: str | None, question_id: str) -> bool:
        return self.items.pop((owner, question_id), None) is not None


class FakeQuickRepo:
    def __init__(self) -> None:
        self.items: dict[tuple[str | None, str], QuickAnswer] = {}  # by owner and id

    async def save(self, owner: str | None, answer: QuickAnswer) -> None:
        self.items[owner, answer.id] = answer

    async def list(self, owner: str | None) -> list[QuickAnswer]:
        mine = [a for (who, _), a in self.items.items() if who == owner]
        return sorted(mine, key=lambda a: a.updated_at, reverse=True)

    async def ids(self, owner: str | None) -> list[str]:
        return [a.id for a in await self.list(owner)]

    async def delete(self, owner: str | None, answer_id: str) -> bool:
        return self.items.pop((owner, answer_id), None) is not None


class FakeUsage:
    def __init__(self, used: int = 0) -> None:
        self.spent = used
        self.graph_requests = 0
        self.chats = []  # (owner, meter, answered)

    async def add_graph_request(self) -> None:
        self.graph_requests += 1

    async def add_chat(self, owner, meter, answered) -> None:
        self.chats.append((owner, meter, answered))

    async def report(self, per_day: int) -> UsageReport:
        return summarize([{"kind": "chat", "day": "today", "owner": owner, "questions": int(answered),
                           "ms": m.ms, "requests": m.requests, "cost": m.cost}
                          for owner, m, answered in self.chats], "today", per_day)

    async def used(self) -> int:
        return self.spent

    async def take(self, amount: int, limit: int) -> bool:
        if self.spent + amount > limit:
            return False
        self.spent += amount
        return True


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
