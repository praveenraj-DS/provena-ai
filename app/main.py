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
from app.clients import mongo
from app.core.config import get_settings
from app.core import rate_limit
from app.core.errors import DependencyUnavailable, ProvenaError, RateLimited
from app.core.headers import security_headers
from app.core.logging import log_requests, setup_logging

log = logging.getLogger("provena")

# Output of `npm run build` in frontend/.
UI_DIR = Path(__file__).resolve().parent.parent / "frontend" / "dist"


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    mongo.connect(settings)
    try:
        await mongo.ensure_indexes()
    except PyMongoError as exc:
        # Start anyway: /health reports mongo "down" and DB routes return 503.
        log.warning("MongoDB not reachable at startup: %s", exc.__class__.__name__)
    yield
    await mongo.close()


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


def mount_ui(app: FastAPI, directory: Path) -> bool:
    """Serve the built console at "/" and the visitor widget at "/widget.js".

    Mounted last, so API routes always win. Skipped (with a log line) when the
    frontend has not been built, so the API still runs on its own.
    """
    if not (directory / "index.html").is_file():
        log.info("UI not built (%s missing); serving the API only", directory / "index.html")
        return False
    app.mount("/", StaticFiles(directory=directory, html=True), name="ui")
    return True


def create_app(ui_dir: Path = UI_DIR) -> FastAPI:
    setup_logging()
    settings = get_settings()

    app = FastAPI(title=settings.app_name, lifespan=lifespan)
    rate_limit.install(app, settings)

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
