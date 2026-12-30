"""What one answer took: its time, and the AI requests and tokens behind it.

    with measure() as meter:
        reply = await service.answer_for(...)
    meter.ms, meter.input_tokens, meter.cost

The Groq client reports to the meter that is open, if any, so services don't
have to pass numbers around.
"""

import time
from collections.abc import Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

from app.core.config import get_settings


@dataclass
class Meter:
    ms: int = 0        # everything: search and AI
    ai_ms: int = 0
    requests: int = 0  # more than 1 when the model had to try again
    input_tokens: int = 0
    output_tokens: int = 0

    @property
    def cost(self) -> float:
        """In US dollars, at the paid plan's prices. The free plan costs nothing."""
        s = get_settings()
        return (self.input_tokens * s.price_input_per_million
                + self.output_tokens * s.price_output_per_million) / 1_000_000


_open: ContextVar[Meter | None] = ContextVar("meter", default=None)


@contextmanager
def measure() -> Iterator[Meter]:
    meter = Meter()
    token = _open.set(meter)
    start = time.perf_counter()
    try:
        yield meter
    finally:
        meter.ms = round((time.perf_counter() - start) * 1000)
        _open.reset(token)


def record_ai(seconds: float, input_tokens: int = 0, output_tokens: int = 0) -> None:
    meter = _open.get()
    if meter is None:
        return
    meter.ai_ms += round(seconds * 1000)
    meter.requests += 1
    meter.input_tokens += input_tokens
    meter.output_tokens += output_tokens
