"""Logging setup and one log line per request."""

import logging
import time

from fastapi import Request

log = logging.getLogger("provena.request")


def setup_logging(level: int = logging.INFO) -> None:
    logging.basicConfig(
        level=level,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )


async def log_requests(request: Request, call_next):
    """Middleware: log method, path, status and duration for every request."""
    start = time.perf_counter()
    status = 500  # stays 500 if the handler raises before returning
    try:
        response = await call_next(request)
        status = response.status_code
        return response
    finally:
        ms = (time.perf_counter() - start) * 1000
        log.info("method=%s path=%s status=%s duration_ms=%.1f",
                 request.method, request.url.path, status, ms)
