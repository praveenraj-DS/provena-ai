"""Custom exceptions for Provena AI. Each maps to an HTTP status in the API layer.

One base exception lets the API catch every Provena error in one place, and the
specific subclasses map to different HTTP codes: LLMError to 503, TenantNotFound
to 401, ValidationFailed to 502.

Each class carries its own `status_code` and machine-readable `code`, so the API
layer needs only one handler:

    @app.exception_handler(ProvenaError)
    async def handle_provena_error(request, exc: ProvenaError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())
"""

from typing import Any


class ProvenaError(Exception):
    """Base class for all Provena errors. Catch this to handle any of them."""

    status_code: int = 500
    code: str = "internal_error"
    default_message: str = "An internal error occurred."

    def __init__(self, message: str | None = None, **details: Any) -> None:
        self.message = message or self.default_message
        self.details = details
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """JSON-safe body for API error responses."""
        body: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        return body

    def __repr__(self) -> str:
        return f"{type(self).__name__}(message={self.message!r}, details={self.details!r})"


class LLMError(ProvenaError):
    """LLM provider call failed (timeout, rate limit, 5xx)."""

    status_code = 503
    code = "llm_unavailable"
    default_message = "The language model is temporarily unavailable. Please retry."


class RetrievalError(ProvenaError):
    """Vector search or reranking failed."""

    status_code = 503
    code = "retrieval_failed"
    default_message = "Could not retrieve relevant documents. Please retry."


class IngestionError(ProvenaError):
    """A document, website or CSV could not be processed."""

    status_code = 422
    code = "ingestion_failed"
    default_message = "The source could not be processed."


class ValidationFailed(ProvenaError):
    """LLM output still failed schema validation after retries."""

    status_code = 502
    code = "llm_output_invalid"
    default_message = "The model returned an invalid response after retries."


class TenantNotFound(ProvenaError):
    """Unknown tenant or invalid API key."""

    status_code = 401
    code = "tenant_not_found"
    default_message = "Unknown tenant or invalid API key."
