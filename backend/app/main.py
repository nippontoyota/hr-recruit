import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send
from app.api.v1.router import api_router
from app.api.v1.auth import warm_login_cache
from app.core.config import settings
from app.core.database import SessionLocal, engine
from app.middleware.rate_limit import RateLimitMiddleware
from app.middleware.security_headers import SecurityHeadersMiddleware
from app.middleware.server_timing import ServerTimingMiddleware


@asynccontextmanager
async def lifespan(_app: FastAPI):
    # Load the small user table once so the first login does not pay the
    # remote Supabase connection/DNS handshake.
    try:
        db = SessionLocal()
        try:
            warm_login_cache(db)
        finally:
            db.close()
    except Exception:
        # Keep the API bootable when the database is temporarily unavailable;
        # the normal request path will retry through the pool.
        pass
    yield
    engine.dispose()


logger = logging.getLogger(__name__)


class ExceptionShieldMiddleware:
    """Catch unhandled exceptions *inside* CORSMiddleware so browsers still receive CORS headers on 500s."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        response_started = False

        async def tracked_send(message: Message) -> None:
            nonlocal response_started
            if message["type"] == "http.response.start":
                response_started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception as exc:
            logger.exception("Unhandled exception on %s %s: %s", scope.get("method"), scope.get("path"), exc)
            if response_started:
                raise
            response = JSONResponse(
                status_code=500,
                content={"detail": "A temporary server error occurred. Please try again."},
            )
            await response(scope, receive, send)


app = FastAPI(
    title="Nippon Toyota Recruitment Portal",
    docs_url=None if settings.is_production else "/docs",
    redoc_url=None if settings.is_production else "/redoc",
    openapi_url=None if settings.is_production else "/openapi.json",
    lifespan=lifespan,
)
app.add_middleware(GZipMiddleware, minimum_size=1000)
app.add_middleware(SecurityHeadersMiddleware)
app.add_middleware(ServerTimingMiddleware)
app.add_middleware(
    RateLimitMiddleware,
    limit=settings.rate_limit_per_minute,
    window_seconds=60,
)
app.add_middleware(ExceptionShieldMiddleware)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origin_list,
    allow_origin_regex=settings.cors_origin_regex or None,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type"],
    max_age=86400,
)
app.include_router(api_router, prefix="/api/v1")


@app.get("/health")
def health():
    return {"status": "ok"}

