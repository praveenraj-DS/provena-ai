"""Groq chat client.

GroqLLM.complete_json sends messages and returns the model's raw JSON text.
The SDK retries rate limits and 5xx errors itself (MAX_RETRIES); anything
still failing becomes LLMError (HTTP 503).
"""

import time
from functools import lru_cache

import groq

from app.core.config import get_settings
from app.core.errors import LLMError
from app.core.meter import record_ai


@lru_cache
def get_groq() -> groq.AsyncGroq:
    s = get_settings()
    return groq.AsyncGroq(
        api_key=s.groq_api_key.get_secret_value(),
        timeout=s.request_timeout,
        max_retries=s.max_retries,
    )


def _is_invalid_json(exc: groq.BadRequestError) -> bool:
    """Groq answers 400 when the model's output is not valid JSON."""
    body = exc.body if isinstance(exc.body, dict) else {}
    error = body.get("error", body)
    return isinstance(error, dict) and error.get("code") == "json_validate_failed"


class GroqLLM:
    def __init__(self, client: groq.AsyncGroq | None = None) -> None:
        self._client = client
        s = get_settings()
        self.model = s.model_name
        self.temperature = s.temperature

    async def complete_json(self, messages: list[dict[str, str]], max_tokens: int = 2000) -> str:
        client = self._client or get_groq()
        start = time.perf_counter()
        try:
            resp = await client.chat.completions.create(
                model=self.model,
                messages=messages,
                temperature=self.temperature,
                response_format={"type": "json_object"},
                reasoning_effort="low",     # gpt-oss: short thinking, faster answers
                include_reasoning=False,
                max_completion_tokens=max_tokens,  # default: room for long answers in any language
            )
        except groq.BadRequestError as exc:
            if _is_invalid_json(exc):
                record_ai(time.perf_counter() - start)  # Groq does not say how many tokens
                return ""  # the model wrote broken JSON: the caller tries again
            raise LLMError(provider="groq", reason=exc.__class__.__name__) from exc
        except groq.APIError as exc:
            # Never pass the provider's message on: it can echo request data.
            raise LLMError(provider="groq", reason=exc.__class__.__name__) from exc
        used = resp.usage
        record_ai(time.perf_counter() - start, used.prompt_tokens if used else 0,
                  used.completion_tokens if used else 0)
        return resp.choices[0].message.content or ""
