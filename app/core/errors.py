"""Custom exceptions for Provena AI.

All errors share one base class (ProvenaError), so the API can catch every
Provena error in one place. Each error knows its own HTTP status code, so one
handler in the API is enough:

    @app.exception_handler(ProvenaError)
    async def handle_provena_error(request, exc: ProvenaError):
        return JSONResponse(status_code=exc.status_code, content=exc.to_dict())
"""

from typing import Any


class ProvenaError(Exception):
    """Base class for all Provena errors. Catch this to handle any of them."""

    # Every error has these three values. Subclasses change them.
    status_code: int = 500                 # HTTP status sent to the client
    code: str = "internal_error"           # short fixed name the frontend can check
    default_message: str = "An internal error occurred."  # used when no message is given

    def __init__(self, message: str | None = None, **details: Any) -> None:
        # Use the message passed in, or fall back to the default.
        self.message = message or self.default_message

        # **details collects any extra keyword arguments as a dictionary.
        # Example: raise LLMError(provider="groq", attempt=3)
        #   -> self.details == {"provider": "groq", "attempt": 3}
        # This lets us attach useful context without making a new class for it.
        # Warning: details is sent to the client, so never put secrets in it.
        self.details = details

        # Pass the message to Python's Exception, so str(error) shows it.
        super().__init__(self.message)

    def to_dict(self) -> dict[str, Any]:
        """Turn the error into the JSON body the API sends back.

        Example result:
            {"error": "llm_unavailable",
             "message": "The language model is temporarily unavailable. Please retry.",
             "details": {"provider": "groq", "attempt": 3}}

        "details" is only included when some were given.
        """
        body: dict[str, Any] = {"error": self.code, "message": self.message}
        if self.details:
            body["details"] = self.details
        return body

    def __repr__(self) -> str:
        # What you see when debugging, e.g. in the console or logs.
        # Python's default would hide the details, so we show them here.
        return f"{type(self).__name__}(message={self.message!r}, details={self.details!r})"


class LLMError(ProvenaError):
    """LLM provider call failed (timeout, rate limit, 5xx)."""

    status_code = 503  # Service Unavailable: the client can retry
    code = "llm_unavailable"
    default_message = "The language model is temporarily unavailable. Please retry."


class RetrievalError(ProvenaError):
    """Vector search or reranking failed."""

    status_code = 503  # Service Unavailable: the client can retry
    code = "retrieval_failed"
    default_message = "Could not retrieve relevant documents. Please retry."


class IngestionError(ProvenaError):
    """A document, website or CSV could not be processed."""

    status_code = 422  # Unprocessable Content: the input itself is the problem
    code = "ingestion_failed"
    default_message = "The source could not be processed."


class ValidationFailed(ProvenaError):
    """LLM output still failed schema validation after retries."""

    status_code = 502  # Bad Gateway: the model gave a bad answer
    code = "llm_output_invalid"
    default_message = "The model returned an invalid response after retries."


class Unauthorized(ProvenaError):
    """Admin route called without the admin key, or with a wrong one."""

    status_code = 401  # Unauthorized
    code = "unauthorized"
    default_message = "Missing or invalid admin key."


class NoAccess(ProvenaError):
    """Signed in with Google, but the email is not on the approved list."""

    status_code = 403  # Forbidden
    code = "no_access"
    default_message = "This Google account does not have access to the console."


class NotFound(ProvenaError):
    """The requested record does not exist."""

    status_code = 404  # Not Found
    code = "not_found"
    default_message = "The requested item was not found."


class DependencyUnavailable(ProvenaError):
    """A service the app needs at startup (MongoDB, Pinecone) is not reachable."""

    status_code = 503  # Service Unavailable: the client can retry
    code = "dependency_unavailable"
    default_message = "A required service is not reachable. Please retry."


class PayloadTooLarge(ProvenaError):
    """The request body is bigger than any valid request."""

    status_code = 413  # Content Too Large
    code = "payload_too_large"
    default_message = "The request is too large. Files can be up to 10 MB."


class RateLimited(ProvenaError):
    """Too many requests from one client; details carry retry_after seconds."""

    status_code = 429  # Too Many Requests
    code = "rate_limited"
    default_message = "Too many requests. Please wait a moment and try again."
