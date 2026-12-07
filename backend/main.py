"""
THETA API — FastAPI application factory.

Responsibilities of this module:
- Create and configure the FastAPI application instance.
- Register CORSMiddleware with allowed origins from settings.
- Expose GET /health for infrastructure health checks.
- Mount the versioned API router at /api/v1.
- Provide lifespan hooks for startup and shutdown resource management.
- Configure structured logging so every request is observable.
"""

import logging
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config import settings
from companies.router import router as companies_router
from monitoring.router import router as monitoring_router
from evaluation.router import router as evaluation_router
from auth.router import router as auth_router
from research.router import router as research_router
from theses.router import router as theses_router
from system.router import router as system_router

# ---------------------------------------------------------------------------
# Logging
# ---------------------------------------------------------------------------
# Use Python's standard library logging with a structured format so that log
# aggregators (e.g. CloudWatch, Datadog) can parse fields easily.  A later
# task (7.12) will swap this for OpenTelemetry-backed structlog.
logging.basicConfig(
    level=logging.DEBUG if settings.DEBUG else logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger("theta.api")


# ---------------------------------------------------------------------------
# Lifespan — startup / shutdown hooks
# ---------------------------------------------------------------------------
@asynccontextmanager
async def lifespan(app: FastAPI):
    """
    Manage application-level resources.

    Startup and shutdown logic (database connection pools, Redis clients,
    Celery connections) will be added here in later tasks (1.4, 1.9, 7.3).
    """
    logger.info(
        "THETA API starting",
        extra={"environment": settings.ENVIRONMENT, "debug": settings.DEBUG},
    )
    yield
    logger.info("THETA API shutting down")


# ---------------------------------------------------------------------------
# Application factory
# ---------------------------------------------------------------------------
app = FastAPI(
    title="THETA API",
    version="1.0.0",
    description=(
        "Evidence-first financial research intelligence platform. "
        "Adversarial AI debate, SEC EDGAR ingestion, and investment thesis management."
    ),
    docs_url="/docs" if (settings.DEBUG or settings.ENABLE_DOCS) else None,
    redoc_url="/redoc" if (settings.DEBUG or settings.ENABLE_DOCS) else None,
    lifespan=lifespan,
)

# ---------------------------------------------------------------------------
# Middleware
# ---------------------------------------------------------------------------
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=settings.CORS_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# ---------------------------------------------------------------------------
# Health check
# ---------------------------------------------------------------------------
@app.get("/health", tags=["ops"], summary="Health check")
async def health_check() -> dict:
    """
    Returns the running status, API version, and deployment environment.

    Used by load balancers and container orchestrators to determine readiness.
    """
    return {
        "status": "ok",
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
    }


# ---------------------------------------------------------------------------
# Versioned API router
# ---------------------------------------------------------------------------
# A single top-level router is mounted here.  Feature sub-routers (companies,
# research, theses, auth, …) are included into `api_router` as they are
# implemented in later tasks.
api_router = APIRouter(prefix="/api/v1")


@api_router.get("/ping", tags=["ops"], summary="API v1 liveness check")
async def ping() -> dict:
    """Minimal liveness probe for the /api/v1 namespace."""
    return {"ping": "pong"}


# ── Feature routers ──────────────────────────────────────────────────────────
# Routers are included here as they are implemented.  The prefix on each
# sub-router is relative to /api/v1 (e.g. /companies/search).
api_router.include_router(companies_router)
api_router.include_router(monitoring_router)
api_router.include_router(evaluation_router)
api_router.include_router(auth_router)
api_router.include_router(research_router)
api_router.include_router(theses_router)
api_router.include_router(system_router)

app.include_router(api_router)

# ---------------------------------------------------------------------------
# Frontend (Next.js static export)
# ---------------------------------------------------------------------------
# The monochrome UI is exported by `npm run build` in frontend/ and copied to
# backend/static.  Mounting it last at "/" means every API route, /health and
# /docs keep precedence, while the UI is served at the root URL.
_static_dir = Path(__file__).resolve().parent / "static"
if _static_dir.is_dir():
    app.mount("/", StaticFiles(directory=_static_dir, html=True), name="frontend")
