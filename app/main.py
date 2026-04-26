import logging
import traceback
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, status
from sqlalchemy import text
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.core.config import settings
from app.core.cache import close_redis, get_redis
from app.core.db import close_db, engine
from app.routers import ai, analytics, auth, parser, profile, vacancies

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not settings.JWT_COOKIE_SECURE:
        logger.warning("JWT_COOKIE_SECURE=False — auth cookies sent over HTTP. Set JWT_COOKIE_SECURE=True in production.")
    yield
    await close_db()
    await close_redis()


app = FastAPI(
    title="Tech Job Market Analyzer",
    description="REST API for scraping IT vacancies from hh.kz, aggregating analytics, and serving AI-powered insights.",
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["GET", "POST"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(auth.router)
app.include_router(parser.router)
app.include_router(analytics.router)
app.include_router(ai.router)
app.include_router(vacancies.router)
app.include_router(profile.router)


@app.exception_handler(Exception)
async def global_exception_handler(request: Request, exc: Exception):
    logger.error("Unhandled exception: %s\n%s", exc, traceback.format_exc())
    return JSONResponse(status_code=500, content={"detail": "Internal server error"})


@app.get("/health")
async def health():
    checks: dict[str, str] = {}
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        checks["db"] = "ok"
    except Exception as e:
        logger.warning("Health check: DB unavailable: %s", e)
        checks["db"] = "error"
    try:
        await get_redis().ping()
        checks["redis"] = "ok"
    except Exception as e:
        logger.warning("Health check: Redis unavailable: %s", e)
        checks["redis"] = "error"

    overall = "ok" if all(v == "ok" for v in checks.values()) else "degraded"
    response_status = status.HTTP_200_OK if overall == "ok" else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(status_code=response_status, content={"status": overall, **checks})
