from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest

from . import __version__, db
from .api import router
from .config import Settings, get_settings, set_settings
from .metrics import REGISTRY, refresh_from_db
from .security import LoginLimiter
from .seed import seed_demo_app, seed_users


def create_app(settings: Settings | None = None) -> FastAPI:
    if settings is not None:
        set_settings(settings)
    s = get_settings()
    s.ensure_dirs()
    db.configure(s.database_url)
    with db.init_lock(), db.SessionLocal() as session:
        seed_users(session)
        if s.seed_demo:
            seed_demo_app(session)

    @asynccontextmanager
    async def lifespan(_):
        yield

    app = FastAPI(title="DR-Intelligence", version=__version__, lifespan=lifespan,
                  description="Dependency-aware, self-validating, cost-optimized multi-cloud DR framework (simulation-first MVP).")
    # failed-login counters live with this app instance (in memory, per process)
    app.state.login_limiter = LoginLimiter(s.login_max_failures, s.login_window_s)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    @app.exception_handler(ValueError)
    async def value_error(_, exc: ValueError):
        return JSONResponse(status_code=422, content={"detail": str(exc)})

    app.include_router(router)

    @app.get("/metrics", include_in_schema=False)
    def metrics():
        with db.SessionLocal() as session:
            refresh_from_db(session)
        return Response(generate_latest(REGISTRY), media_type=CONTENT_TYPE_LATEST)

    dist = s.frontend_dist
    if dist.is_dir() and (dist / "index.html").is_file():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{path:path}", include_in_schema=False)
        def spa(path: str):
            if path.startswith("api/"):
                return JSONResponse(status_code=404, content={"detail": "Not Found"})
            f = (dist / path).resolve()
            if path and f.is_file() and dist.resolve() in f.parents:
                return FileResponse(f)
            return FileResponse(dist / "index.html")
    else:
        @app.get("/", include_in_schema=False)
        def root():
            return {"name": "DR-Intelligence API", "docs": "/docs",
                    "note": "Frontend not built. Run: cd frontend; npm install; npm run build"}

    return app
