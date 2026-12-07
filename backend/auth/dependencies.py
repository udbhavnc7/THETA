"""FastAPI dependencies for authenticated endpoints."""

from __future__ import annotations

import uuid
from typing import Optional

from fastapi import Depends, HTTPException, Security, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from auth.models import User
from auth.security import ACCESS_TOKEN_TYPE, decode_token
from database import get_db

bearer_scheme = HTTPBearer(auto_error=False)

_UNAUTHORIZED = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="Could not validate credentials",
    headers={"WWW-Authenticate": "Bearer"},
)


async def _user_from_credentials(
    credentials: Optional[HTTPAuthorizationCredentials],
    db: AsyncSession,
) -> Optional[User]:
    if credentials is None or not credentials.credentials:
        return None
    try:
        payload = decode_token(credentials.credentials, expected_type=ACCESS_TOKEN_TYPE)
        user_id = uuid.UUID(str(payload["sub"]))
    except (ValueError, TypeError):
        raise _UNAUTHORIZED

    user = await db.get(User, user_id)
    if user is None or not user.is_active:
        raise _UNAUTHORIZED
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> User:
    """Require a valid access token and return the corresponding user."""
    user = await _user_from_credentials(credentials, db)
    if user is None:
        raise _UNAUTHORIZED
    return user


async def get_optional_user(
    credentials: HTTPAuthorizationCredentials | None = Security(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> Optional[User]:
    """Return the authenticated user when a token is supplied, else None."""
    return await _user_from_credentials(credentials, db)


__all__ = ["bearer_scheme", "get_current_user", "get_optional_user"]
