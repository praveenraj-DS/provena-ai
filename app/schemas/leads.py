import re
import uuid
from datetime import datetime, timezone

from pydantic import BaseModel, EmailStr, Field, field_validator


def _now() -> datetime:
    return datetime.now(timezone.utc)


class _Contact(BaseModel):
    """Fields shared by what visitors send and what is stored."""

    name: str = Field(min_length=1, max_length=200)
    email: EmailStr
    phone: str | None = None
    interest: str | None = Field(default=None, max_length=500)

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("name must not be blank")
        return v

    @field_validator("email")
    @classmethod
    def lower_email(cls, v: str) -> str:
        # One lead per email: Asha@X.com and asha@x.com are the same person.
        return v.lower()

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        # People write (555) 123-4567, 555.123.4567, +91 98765 43210...
        cleaned = re.sub(r"[\s\-‐‑–().\/]", "", v)
        digits = cleaned[1:] if cleaned.startswith("+") else cleaned
        if not (digits.isascii() and digits.isdigit()) or not 7 <= len(digits) <= 15:
            raise ValueError(
                "phone must be 7-15 digits, with an optional leading +"
            )
        return cleaned


class LeadCreate(_Contact):
    """What the lead form sends (public)."""

    # The chat question that led to the form; the server checks it for
    # buying intent, so the client cannot simply claim a higher score.
    message: str | None = Field(default=None, max_length=2000)

    @field_validator("phone", "interest", "message", mode="before")
    @classmethod
    def blank_is_none(cls, v):
        # An empty form field means "not given", not an invalid value.
        if isinstance(v, str) and not v.strip():
            return None
        return v.strip() if isinstance(v, str) else v


class Lead(_Contact):
    """A stored lead."""

    id: str = Field(default_factory=lambda: uuid.uuid4().hex)
    score: int = Field(default=0, ge=0, le=100)
    created_at: datetime = Field(default_factory=_now)
    updated_at: datetime = Field(default_factory=_now)


class LeadReceived(BaseModel):
    """The public reply. It never echoes stored data back to the visitor."""

    status: str = "received"
