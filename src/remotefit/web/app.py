"""P0 health endpoint. Public application routes arrive after security in P2."""

from fastapi import FastAPI

from remotefit.settings import Settings


def create_app() -> FastAPI:
    settings = Settings()
    app = FastAPI(title="Actually Remote", docs_url=None, redoc_url=None, openapi_url=None)
    app.state.settings = settings

    @app.get("/healthz", include_in_schema=False)
    def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
