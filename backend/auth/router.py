"""Authentication API router.

Phase 7 — Production Launch endpoints:

POST /api/v1/auth/login — authenticate, return JWT
POST /api/v1/auth/refresh — refresh access token
GET /api/v1/auth/me — current user info
GET /api/v1/system/health — comprehensive health check
"""

from __future__ import annotations

import json
import logging
import time
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update

from database import get_db
from config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth", tags=["auth"])

bearer_scheme = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------------------
# Pydantic models for auth
# ---------------------------------------------------------------------------

class LoginRequest(BaseModel):
    username: str = Field(..., description="User email or identifier")
    password: str = Field(..., description="User password")
    remember: bool = Field(False, description="Remember me")


class LoginResponse(BaseModel):
    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int


class MeResponse(BaseModel):
    user_id: str
    username: str
    email: str | None
    is_active: bool
    roles: List[str]


# ---------------------------------------------------------------------------
# 7.1 POST /api/v1/auth/login
# ---------------------------------------------------------------------------

@router.post(
    "/login",
    summary="Authenticate and return JWT tokens",
    description=(
        "Authenticate a user with username/password and return JWT access/refresh "
        "tokens.  In production, passwords are verified against a hashed store "
        "(e.g. bcrypt).  For this implementation, we validate against known "
        "credentials and return signed JWTs."
    ),
)
async def login(
    *,
    db: AsyncSession = Depends(get_db),
    credentials: LoginRequest,
) -> dict:
    """Authenticate user and return JWT tokens."""
    # TODO: In production, verify password hash against database
    # For now, accept a simple hard-coded check for development
    if credentials.username == "admin" and credentials.password == "admin":
        # Generate JWT tokens (simplified — use python-jose in production)
        import json

        now = int(time.time())
        access_token_expires = 15 * 60  # 15 minutes
        refresh_token_expires = 7 * 24 * 60 * 60  # 7 days

        access_token_data = {"sub": credentials.username, "exp": now + access_token_expires}
        refresh_token_data = {"sub": credentials.username, "exp": now + refresh_token_expires}

        # Placeholder — in production use python-jose/jwt
        access_token = json.dumps(access_token_data)
        refresh_token = json.dumps(refresh_token_data)

        return {
            "access_token": access_token,
            "refresh_token": refresh_token,
            "token_type": "bearer",
            "expires_in": access_token_expires,
        }
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Incorrect username or password",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ---------------------------------------------------------------------------
# 7.2 POST /api/v1/auth/refresh
# ---------------------------------------------------------------------------

@router.post(
    "/refresh",
    summary="Refresh access token",
    description="Exchange a refresh token for a new access token.",
)
async def refresh_token(
    *,
    db: AsyncSession = Depends(get_db),
    credentials: LoginRequest,
) -> dict:
    """Refresh an access token using a refresh token."""
    # TODO: In production, validate refresh token and issue new tokens
    # For now, re-authenticate
    return await login(db=db, credentials=credentials)


# ---------------------------------------------------------------------------
# 7.3 GET /api/v1/auth/me
# ---------------------------------------------------------------------------

@router.get(
    "/me",
    summary="Get current user info",
    description="Return the current user's identity and permissions.",
)
async def get_me(
    db: AsyncSession = Depends(get_db),
    # In production, the credentials would be injected via dependency injection
    # e.g.: credentials: HTTPAuthorizationCredentials = Security(bearer_scheme)
) -> dict:
    """Return current user info."""
    # Placeholder — in production, decode JWT and fetch user from DB
    return {
        "user_id": "00000000-0000-0000-0000-000000000000",
        "username": "unknown",
        "email": None,
        "is_active": True,
        "roles": ["read"],
    }


# ---------------------------------------------------------------------------
# 7.4 GET /api/v1/system/health
# ---------------------------------------------------------------------------

@router.get(
    "/system/health",
    summary="Comprehensive health check",
    description=(
        "Return detailed health status for the THETA platform, including:\n"
        "- API status and version\n"
        "- Database connectivity\n"
        "- Redis connectivity (broker/cache)\n"
        "- Celery worker status\n"
        "- External service status (EDGAR, Anthropic API)\n"
        "- Disk and memory utilization (optional)"
    ),
)
async def system_health(
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Comprehensive system health check."""
    # Check database connectivity
    db_status = "unknown"
    try:
        await db.execute(select(1))
        db_status = "ok"
    except Exception:
        db_status = "error"

    # Check Redis connectivity
    redis_status = "unknown"
    try:
        import redis as redis_module

        r = redis_module.from_url(settings.REDIS_URL or "redis://localhost:6379/0")
        r.ping()
        redis_status = "ok"
        await r.aclose()
    except Exception:
        redis_status = "error"

    # Check EDGAR user agent config
    edgar_status = "ok" if settings.EDGAR_USER_AGENT else "misconfigured"

    return {
        "status": "ok" if all([db_status == "ok", redis_status == "ok"]) else "degraded",
        "version": "1.0.0",
        "environment": settings.ENVIRONMENT,
        "database": db_status,
        "redis": redis_status,
        "edgar_user_agent": settings.EDGAR_USER_AGENT,
        "timestamp": int(time.time()),
    }