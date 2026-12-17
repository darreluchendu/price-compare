"""FastAPI app factory. /health is the liveness page; real routes land in ticket 10."""

from __future__ import annotations

from fastapi import FastAPI
from fastapi.responses import HTMLResponse, JSONResponse

from . import __version__
from .config import Settings

HEALTH_HTML = """<!doctype html>
<html lang="en">
<head><meta charset="utf-8"><title>price-compare</title></head>
<body>
<h1>price-compare</h1>
<p>Status: <strong>ok</strong> — version {version}</p>
<p>Database: <code>{db_url}</code></p>
</body>
</html>
"""


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings if settings is not None else Settings()
    app = FastAPI(title="price-compare", version=__version__)

    @app.get("/health", response_class=HTMLResponse)
    def health() -> HTMLResponse:
        return HTMLResponse(HEALTH_HTML.format(version=__version__, db_url=settings.db_url))

    @app.get("/health.json")
    def health_json() -> JSONResponse:
        return JSONResponse({"status": "ok", "version": __version__})

    return app
