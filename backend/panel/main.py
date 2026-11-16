"""FastAPI application entry point."""

from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import __version__
from .api.router import api_router
from .config import settings
from .db import SessionLocal, init_db
from .deps import authenticate_request, verify_csrf
from .services import monitoring
from .services.scheduler import scheduler

SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
CSRF_EXEMPT = {"/api/auth/login", "/api/setup"}


def _configure_logging() -> None:
    log_file = settings.logs_dir / "panel.log"
    handlers: list[logging.Handler] = [logging.StreamHandler()]
    try:
        handlers.append(logging.FileHandler(log_file, encoding="utf-8"))
    except OSError:  # pragma: no cover
        pass
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
        handlers=handlers,
        force=True,
    )


@asynccontextmanager
async def lifespan(app: FastAPI):
    _configure_logging()
    init_db()
    monitoring.sampler.start()
    scheduler.start()
    logging.getLogger("panel").info("VPS Panel %s started", __version__)
    try:
        yield
    finally:
        scheduler.stop()
        monitoring.sampler.stop()


app = FastAPI(
    title="VPS Panel API",
    version=__version__,
    description="Self-hosted Linux hosting control panel API. Authenticate with a session cookie (plus X-CSRF-Token) or a bearer API token.",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
)

if settings.cors_origins:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )


@app.middleware("http")
async def security_middleware(request: Request, call_next):
    path = request.url.path
    if request.method not in SAFE_METHODS and path.startswith("/api/") and path not in CSRF_EXEMPT:
        db = SessionLocal()
        try:
            try:
                ctx = authenticate_request(request, db)
            except HTTPException as exc:
                return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
            if ctx.session is not None:
                try:
                    verify_csrf(request, ctx)
                except HTTPException as exc:
                    return JSONResponse(status_code=exc.status_code, content={"detail": exc.detail})
            if ctx.token is not None and "write" not in ctx.scopes:
                return JSONResponse(status_code=403, content={"detail": "This API token is read-only"})
        finally:
            # The context is bound to this middleware session; the endpoint must
            # re-authenticate with its own session or its writes would be lost.
            request.state.auth = None
            request.state.auth_method = None
            db.close()
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
    response.headers["Permissions-Policy"] = "camera=(), microphone=(), geolocation=()"
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; "
        "script-src 'self'; connect-src 'self' ws: wss:; frame-ancestors 'none'; base-uri 'self'"
    )
    if path.startswith("/api/"):
        response.headers["Cache-Control"] = "no-store"
    if not settings.is_development:
        response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
    return response


app.include_router(api_router)


@app.get("/api/health")
def health():
    from sqlalchemy import text

    from .db import engine

    database_ok = True
    detail = "ok"
    try:
        with engine.connect() as connection:
            connection.execute(text("SELECT 1"))
    except Exception as exc:  # pragma: no cover - depends on DB state
        database_ok = False
        detail = str(exc)
    return {
        "status": "ok" if database_ok else "degraded",
        "version": __version__,
        "database": detail,
        "platform": monitoring.overview()["os"]["name"],
    }


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
if FRONTEND_DIST.is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    def spa(full_path: str):
        if full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not found")
        candidate = (FRONTEND_DIST / full_path).resolve()
        if full_path and candidate.is_file() and candidate.is_relative_to(FRONTEND_DIST):
            return FileResponse(candidate)
        return FileResponse(FRONTEND_DIST / "index.html")
