import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pymongo.errors import PyMongoError

from app.api.v1 import health
from app.api.v1.router import api_router
from app.clients import mongo, neo4j
from app.core.body_limit import BodyLimitMiddleware
from app.core.config import get_settings
from app.core import rate_limit
from app.core.errors import DependencyUnavailable, ProvenaError, RateLimited
from app.core.headers import security_headers
from app.core.logging import log_requests, setup_logging
from app.repositories.source_repo import SourceRepository

log = logging.getLogger("provena")

# Output of `npm run build` in frontend/.
UI_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    mongo.connect(settings)
    try:
        await mongo.ensure_indexes()
        # Ingestion runs in this process, so a restart loses unfinished work.
        interrupted = await SourceRepository(mongo.get_db()).fail_interrupted()
        if interrupted:
            log.warning("marked %d interrupted source(s) as failed", interrupted)
    except PyMongoError as exc:
        # Start anyway: /health reports mongo "down" and DB routes return 503.
        log.warning("MongoDB not reachable at startup: %s", exc.__class__.__name__)
    yield
    await mongo.close()
    await neo4j.close()


async def handle_provena_error(request: Request, exc: ProvenaError) -> JSONResponse:
    headers = None
    if isinstance(exc, RateLimited) and "retry_after" in exc.details:
        headers = {"Retry-After": str(exc.details["retry_after"])}
    return JSONResponse(status_code=exc.status_code, content=exc.to_dict(), headers=headers)


async def handle_mongo_error(request: Request, exc: PyMongoError) -> JSONResponse:
    # Database down, unreachable or rejecting credentials: the client can retry.
    log.error("MongoDB error on %s %s: %s", request.method, request.url.path,
              exc.__class__.__name__)
    err = DependencyUnavailable("The database is not reachable. Please retry.",
                                service="mongodb")
    return JSONResponse(status_code=err.status_code, content=err.to_dict())


async def handle_unexpected_error(request: Request, exc: Exception) -> JSONResponse:
    # Log the real error; never send internals to the client.
    log.exception("Unhandled error on %s %s", request.method, request.url.path)
    return JSONResponse(status_code=500, content=ProvenaError().to_dict())


class UiFiles(StaticFiles):
    """Static files that never leave a browser on an old build after a deploy."""

    async def get_response(self, path: str, scope):
        response = await super().get_response(path, scope)
        # Files in assets/ have a content hash in their name; the rest
        # (index.html, widget.js) keep their name, so browsers must re-check.
        hashed = path.replace("\\", "/").startswith("assets/") and response.status_code < 400
        response.headers["Cache-Control"] = (
            "public, max-age=31536000, immutable" if hashed else "no-cache")
        return response


def mount_ui(app: FastAPI, directory: Path) -> bool:
    """Serve the built console at "/" and the visitor widget at "/widget.js".

    Mounted last, so API routes always win. Skipped (with a log line) when the
    frontend has not been built, so the API still runs on its own.
    """
    if not (directory / "index.html").is_file():
        log.info("UI not built (%s missing); serving the API only", directory / "index.html")
        return False
    app.mount("/", UiFiles(directory=directory, html=True), name="ui")
    return True


def create_app(ui_dir: Path = UI_DIR) -> FastAPI:
    setup_logging()
    settings = get_settings()

    # No public API docs in production.
    docs = {} if settings.app_env != "production" else {
        "docs_url": None, "redoc_url": None, "openapi_url": None}
    app = FastAPI(title=settings.app_name, lifespan=lifespan, **docs)
    rate_limit.install(app, settings)

    # The last one added runs first: CORS wraps the size check, so its errors
    # are readable from other sites too.
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_methods=["GET", "POST", "DELETE"],
        allow_headers=["Content-Type", "X-Admin-Key"],
    )
    app.middleware("http")(security_headers)
    app.middleware("http")(log_requests)

    app.add_exception_handler(ProvenaError, handle_provena_error)
    app.add_exception_handler(PyMongoError, handle_mongo_error)
    app.add_exception_handler(Exception, handle_unexpected_error)

    app.include_router(health.public_router)
    app.include_router(api_router)
    mount_ui(app, ui_dir)
    return app


app = create_app()
