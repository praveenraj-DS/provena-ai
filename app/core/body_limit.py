"""Refuse oversized request bodies before they are read.

FastAPI reads the whole body before it runs route dependencies, so without
this anyone could fill the server's memory or disk without an admin key.
"""

from starlette.exceptions import HTTPException
from starlette.responses import JSONResponse

from app.core.errors import PayloadTooLarge

UPLOAD_PATH = "/api/v1/sources/upload"
MAX_JSON_BYTES = 64 * 1024
# Hundreds of web addresses, which are long in some languages.
URLS_PATH = "/api/v1/sources/urls"
MAX_URLS_BYTES = 512 * 1024
# The 10 MB file limit plus room for the multipart wrapping around it.
MAX_UPLOAD_BYTES = 11 * 1024 * 1024


class BodyLimitMiddleware:
    def __init__(self, app) -> None:
        self.app = app

    async def __call__(self, scope, receive, send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit = {UPLOAD_PATH: MAX_UPLOAD_BYTES, URLS_PATH: MAX_URLS_BYTES}.get(
            scope["path"], MAX_JSON_BYTES)

        declared = dict(scope["headers"]).get(b"content-length", b"")
        if declared.isdigit() and int(declared) > limit:
            err = PayloadTooLarge()
            await JSONResponse(err.to_dict(), status_code=err.status_code)(scope, receive, send)
            return

        seen = 0

        async def counted():
            # Chunked bodies declare no length, so count them as they arrive.
            nonlocal seen
            message = await receive()
            seen += len(message.get("body", b""))
            if seen > limit:
                # FastAPI passes HTTPException through while parsing a body;
                # anything else would become a 400.
                raise HTTPException(PayloadTooLarge.status_code, PayloadTooLarge.default_message)
            return message

        await self.app(scope, counted, send)
