from __future__ import annotations

import asyncio
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from . import models  # noqa: F401  (register tables)
from .config import get_settings
from .db import Base, engine
from .maintenance import maintenance_loop
from .middleware import BodyLimitMiddleware, RateLimitMiddleware, SecurityHeadersMiddleware
from .routers import admin, auth, legal, me, scans

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
log = logging.getLogger("clarity")


@asynccontextmanager
async def lifespan(_: FastAPI):
    Base.metadata.create_all(engine)  # use Alembic migrations once you move to PostgreSQL
    task = asyncio.create_task(maintenance_loop())
    try:
        yield
    finally:
        task.cancel()


def create_app() -> FastAPI:
    s = get_settings()  # fails fast on weak production secrets
    docs = None if s.is_prod else "/docs"
    app = FastAPI(title="Clarity API", version="1.0.0", lifespan=lifespan, docs_url=docs,
                  redoc_url=None, openapi_url=None if s.is_prod else "/openapi.json")

    # last added = outermost: headers -> rate limit -> body limit -> (cors) -> app
    if s.cors_origins:
        app.add_middleware(CORSMiddleware, allow_origins=list(s.cors_origins), allow_methods=["GET", "POST", "DELETE"],
                           allow_headers=["Authorization", "Content-Type"], max_age=600)
    app.add_middleware(BodyLimitMiddleware)
    app.add_middleware(RateLimitMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        # never echo submitted values back (they may contain tokens)
        return JSONResponse(status_code=422, content={"detail": [
            {"loc": [str(p) for p in e["loc"]], "msg": e["msg"]} for e in exc.errors()]})

    @app.exception_handler(Exception)
    async def _unhandled(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        rid = request.scope.get("state", {}).get("request_id")
        return JSONResponse(status_code=500, content={"detail": "Internal server error", "request_id": rid})

    @app.get("/api/v1/health", include_in_schema=False)
    def health():
        return {"status": "ok"}

    for r in (legal.router, auth.router, me.router, scans.router, admin.router):
        app.include_router(r, prefix="/api/v1")
    return app


app = create_app()
