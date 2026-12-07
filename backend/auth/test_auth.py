"""Unit tests for the Phase 7 authentication module."""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi import HTTPException
from fastapi.security import HTTPAuthorizationCredentials

from auth.dependencies import get_current_user
from auth.models import User
from auth.router import (
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    login,
    refresh,
    register,
)
from auth.security import (
    ACCESS_TOKEN_TYPE,
    REFRESH_TOKEN_TYPE,
    create_access_token,
    create_refresh_token,
    decode_token,
    hash_password,
    verify_password,
)


def _make_user(username: str = "alice", password: str = "password123") -> User:
    return User(
        id=uuid.uuid4(),
        email=f"{username}@example.com",
        username=username,
        hashed_password=hash_password(password),
        is_active=True,
        is_superuser=False,
        created_at=datetime.now(timezone.utc),
    )


def _db_returning(value) -> MagicMock:
    """A fake AsyncSession whose execute() yields *value* from scalar_one_or_none."""
    db = MagicMock()
    result = MagicMock()
    result.scalar_one_or_none.return_value = value
    db.execute = AsyncMock(return_value=result)
    db.get = AsyncMock(return_value=value)
    db.add = MagicMock()
    db.flush = AsyncMock()
    db.commit = AsyncMock()
    return db


# ---------------------------------------------------------------------------
# Password hashing
# ---------------------------------------------------------------------------


def test_password_hash_roundtrip():
    hashed = hash_password("correct horse battery staple")
    assert hashed != "correct horse battery staple"
    assert verify_password("correct horse battery staple", hashed)
    assert not verify_password("wrong password", hashed)


def test_verify_password_rejects_garbage_hash():
    assert not verify_password("anything", "not-a-bcrypt-hash")


# ---------------------------------------------------------------------------
# Tokens
# ---------------------------------------------------------------------------


def test_access_token_roundtrip():
    token = create_access_token("user-123")
    claims = decode_token(token, expected_type=ACCESS_TOKEN_TYPE)
    assert claims["sub"] == "user-123"


def test_refresh_token_cannot_be_used_as_access_token():
    token = create_refresh_token("user-123")
    with pytest.raises(ValueError):
        decode_token(token, expected_type=ACCESS_TOKEN_TYPE)


def test_tampered_token_is_rejected():
    token = create_access_token("user-123")[:-2] + "xx"
    with pytest.raises(ValueError):
        decode_token(token, expected_type=ACCESS_TOKEN_TYPE)
    assert REFRESH_TOKEN_TYPE  # keep the import meaningful


# ---------------------------------------------------------------------------
# Endpoints
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_register_creates_user_and_returns_tokens():
    db = _db_returning(None)

    response = await register(
        RegisterRequest(
            email="new@example.com", username="newuser", password="password123"
        ),
        db=db,
    )

    db.add.assert_called_once()
    db.commit.assert_awaited_once()
    assert response.access_token
    assert response.refresh_token
    assert response.user.username == "newuser"
    assert decode_token(response.access_token, expected_type=ACCESS_TOKEN_TYPE)


@pytest.mark.asyncio
async def test_register_duplicate_email_conflicts():
    existing = _make_user()
    db = _db_returning(existing)

    with pytest.raises(HTTPException) as exc:
        await register(
            RegisterRequest(
                email=existing.email, username="other", password="password123"
            ),
            db=db,
        )
    assert exc.value.status_code == 409


@pytest.mark.asyncio
async def test_login_success_returns_tokens():
    user = _make_user(password="password123")
    db = _db_returning(user)

    response = await login(
        LoginRequest(username="alice", password="password123"), db=db
    )
    assert response.user.user_id == str(user.id)
    assert response.access_token


@pytest.mark.asyncio
async def test_login_wrong_password_is_401():
    user = _make_user(password="password123")
    db = _db_returning(user)

    with pytest.raises(HTTPException) as exc:
        await login(LoginRequest(username="alice", password="nope"), db=db)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_login_unknown_user_is_401():
    db = _db_returning(None)
    with pytest.raises(HTTPException) as exc:
        await login(LoginRequest(username="ghost", password="whatever"), db=db)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_refresh_issues_new_tokens():
    user = _make_user()
    db = _db_returning(user)
    refresh_token = create_refresh_token(str(user.id))

    response = await refresh(RefreshRequest(refresh_token=refresh_token), db=db)
    assert response.access_token
    assert response.user.user_id == str(user.id)


@pytest.mark.asyncio
async def test_refresh_rejects_access_token():
    user = _make_user()
    db = _db_returning(user)
    access = create_access_token(str(user.id))

    with pytest.raises(HTTPException) as exc:
        await refresh(RefreshRequest(refresh_token=access), db=db)
    assert exc.value.status_code == 401


@pytest.mark.asyncio
async def test_get_current_user_with_valid_token():
    user = _make_user()
    db = _db_returning(user)
    token = create_access_token(str(user.id))
    credentials = HTTPAuthorizationCredentials(scheme="Bearer", credentials=token)

    current = await get_current_user(credentials=credentials, db=db)
    assert current.id == user.id


@pytest.mark.asyncio
async def test_get_current_user_without_token_is_401():
    db = _db_returning(None)
    with pytest.raises(HTTPException) as exc:
        await get_current_user(credentials=None, db=db)
    assert exc.value.status_code == 401
