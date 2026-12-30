"""How one person's assistant talks, and the answers they typed themselves."""

from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints, field_validator

Tone = Literal["friendly", "formal", "brief"]
MAX_STARTERS = 4  # more would hide the chat


def _text(limit: int, least: int = 0):
    return Annotated[str, StringConstraints(strip_whitespace=True, min_length=least,
                                            max_length=limit)]


class AssistantSettings(BaseModel):
    business_name: _text(80) = ""  # empty: BUSINESS_NAME from the server's settings
    tone: Tone = "friendly"
    greeting: _text(200) = ""  # opens a new chat and answers "Hello"; empty: the built-in one
    fallback: _text(400) = ""  # said when nothing was found; empty: the built-in text
    starter_questions: list[_text(150)] = Field(default_factory=list, max_length=MAX_STARTERS)
    instructions: _text(1000) = ""

    @field_validator("business_name")
    @classmethod
    def one_line(cls, v: str) -> str:
        return " ".join(v.split())

    @field_validator("starter_questions")
    @classmethod
    def no_empty_ones(cls, v: list[str]) -> list[str]:
        return list(dict.fromkeys(q for q in (" ".join(q.split()) for q in v) if q))


class MissingQuestion(BaseModel):
    """A question the documents could not answer."""

    id: str
    question: str
    about: str | None = None  # the question before it, when it makes no sense alone
    times: int
    last_asked: datetime


class QuickAnswerInput(BaseModel):
    question: _text(300, 3)
    answer: _text(2000, 1)
    missing_id: _text(64) | None = None  # the missing question this answers

    @field_validator("question")
    @classmethod
    def one_line(cls, v: str) -> str:
        return " ".join(v.split())


class QuickAnswer(BaseModel):
    id: str
    question: str
    answer: str
    updated_at: datetime


class Answers(BaseModel):
    missing: list[MissingQuestion]  # most asked first
    quick: list[QuickAnswer]        # newest first
