"""App factory with security enabled before any account or profile route."""

import asyncio
import logging
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import Depends, FastAPI
from fastapi.responses import JSONResponse
from itsdangerous import URLSafeTimedSerializer
from starlette.staticfiles import StaticFiles

from remotefit.auth.rate_limit import MemoryRateLimiter
from remotefit.auth.security import HealthTrustedHostMiddleware, SecurityMiddleware, check_csrf
from remotefit.career.store import CareerStore
from remotefit.documents.generation import Generation
from remotefit.documents.store import DocumentStore
from remotefit.documents.writing import ModelWriter
from remotefit.ops.logging import configure
from remotefit.ops.refresh import CatalogRefresh
from remotefit.services.catalog import CatalogService
from remotefit.services.eligibility_config import load_policy
from remotefit.services.health import HealthService
from remotefit.services.importing import ImportService
from remotefit.services.matching import JobMatchService
from remotefit.services.profiles import ProfileService
from remotefit.services.workspace import LocalWorkspace
from remotefit.settings import Settings
from remotefit.store.database import build_engine
from remotefit.store.matching import MatchStore
from remotefit.store.personal import PersonalStore
from remotefit.store.public_cache import PublicSearchCache
from remotefit.store.search import SQLiteSearchIndex
from remotefit.web.assets import ComponentAssets
from remotefit.web.render import Renderer
from remotefit.web.routes.browse import router as browse_router
from remotefit.web.routes.career import router as career_router
from remotefit.web.routes.documents import router as documents_router
from remotefit.web.routes.identity import router
from remotefit.web.routes.importing import router as import_router
from remotefit.web.routes.public import router as public_router


class NoAccessLog(logging.Filter):
    def filter(self, record):
        return False


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.documents.recover_runs()
    refresh = (
        asyncio.create_task(app.state.refresh.run()) if app.state.settings.auto_ingest else None
    )
    try:
        yield
    finally:
        if refresh is not None:
            refresh.cancel()
            try:
                with suppress(asyncio.CancelledError):
                    await refresh
            except Exception as exc:
                logging.getLogger("remotefit.refresh").error(
                    "catalog_refresh_task_failed", extra={"error_type": type(exc).__name__}
                )
        try:
            await app.state.refresh.close()
            await app.state.generation.close()
        finally:
            app.state.engine.dispose()


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()
    configure()
    app = FastAPI(
        title="Actually Remote",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
        dependencies=[Depends(check_csrf)],
        lifespan=lifespan,
    )
    app.state.settings = settings
    app.state.engine = build_engine(settings.database_url)
    app.state.refresh = CatalogRefresh(app.state.engine, settings)
    app.state.documents = DocumentStore(app.state.engine)
    app.state.career = CareerStore(app.state.engine)
    writer = ModelWriter(settings.lm_studio_base_url)
    app.state.matching = JobMatchService(MatchStore(app.state.engine), app.state.career, writer)
    app.state.generation = Generation(app.state.documents, app.state.career, writer)
    app.state.workspace = LocalWorkspace(app.state.engine)
    app.state.profiles = ProfileService(PersonalStore(app.state.engine))
    app.state.limiter = MemoryRateLimiter(settings.secret_key.get_secret_value())
    app.state.health = HealthService(app.state.engine)
    app.state.imports = ImportService(
        app.state.engine, app.state.limiter, f"ActuallyRemote/0.1 (+{settings.base_url}/contact)"
    )
    app.state.csrf_signer = URLSafeTimedSerializer(
        settings.secret_key.get_secret_value(), salt="anonymous-csrf-v1"
    )
    app.state.renderer = Renderer()
    app.state.catalog = CatalogService(
        PublicSearchCache(SQLiteSearchIndex(app.state.engine, load_policy()), app.state.engine),
        PersonalStore(app.state.engine),
        settings.secret_key.get_secret_value(),
        matching=app.state.matching,
    )
    # Uvicorn request-line logs include magic-link query tokens. Disable them
    # even when the app is launched outside the provided no-access-log CLI.
    logger = logging.getLogger("uvicorn.access")
    if not any(isinstance(f, NoAccessLog) for f in logger.filters):
        logger.addFilter(NoAccessLog())
    from urllib.parse import urlsplit

    hosts = [urlsplit(settings.base_url).hostname or "localhost"]
    if settings.environment == "dev":
        hosts += ["localhost", "127.0.0.1"]
    app.add_middleware(HealthTrustedHostMiddleware, allowed_hosts=hosts)
    app.add_middleware(SecurityMiddleware)
    app.include_router(router)
    app.include_router(browse_router)
    app.include_router(career_router)
    app.include_router(documents_router)
    app.include_router(import_router)
    app.include_router(public_router)
    app.mount("/static", StaticFiles(directory=Path(__file__).parent / "static"), name="static")
    app.mount(
        "/components",
        ComponentAssets(directory=Path(__file__).parent / "components"),
        name="components",
    )

    @app.get("/healthz", include_in_schema=False)
    def health():
        healthy = app.state.health.ready()
        return JSONResponse(
            {"status": "ok" if healthy else "unavailable"}, status_code=200 if healthy else 503
        )

    return app
