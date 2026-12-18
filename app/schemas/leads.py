from datetime import datetime, timezone
from pydantic import BaseModel, EmailStr, Field, field_validator


class Lead(BaseModel):
    tenant_id: str
    name: str = Field(min_length=1)
    email: EmailStr
    phone: str | None = None
    interest: str | None = None
    score: int = Field(default=0, ge=0, le=100)
    created_at: datetime = Field(default_factory=lambda: datetime.now(timezone.utc))

    @field_validator("phone")
    @classmethod
    def clean_phone(cls, v: str | None) -> str | None:
        if v is None:
            return None
        cleaned = v.replace(" ", "").replace("-", "")
        digits = cleaned[1:] if cleaned.startswith("+") else cleaned
        if not digits.isdigit() or not 7 <= len(digits) <= 15:
            raise ValueError(
                "phone must be 7-15 digits, with an optional leading +"
            )
        return cleaned