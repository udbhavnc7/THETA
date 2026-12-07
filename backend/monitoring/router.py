"""Monitoring API router (Phase 5).

Endpoints
---------
GET  /api/v1/monitoring/watchlists                     list the user's watchlists
POST /api/v1/monitoring/watchlists                     create a watchlist
POST /api/v1/monitoring/watchlists/{id}/companies      add a company
GET  /api/v1/monitoring/alerts                         unread alerts
POST /api/v1/monitoring/alerts/{id}/acknowledge        mark an alert read

All endpoints require a Bearer access token.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from auth.dependencies import get_current_user
from auth.models import User
from companies.models import Company
from database import get_db
from monitoring.models import UserAlert, Watchlist, WatchlistItem
from monitoring.service import check_company_filings

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


# ---------------------------------------------------------------------------
# Schemas
# ---------------------------------------------------------------------------


class WatchlistCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=120)
    description: Optional[str] = None


class WatchlistCompanyAdd(BaseModel):
    company_id: uuid.UUID


class WatchlistItemResponse(BaseModel):
    company_id: str
    added_at: Optional[datetime]
    ticker: Optional[str] = None
    name: Optional[str] = None


class WatchlistResponse(BaseModel):
    id: str
    name: str
    description: Optional[str]
    company_count: int
    companies: list[WatchlistItemResponse]
    created_at: Optional[datetime]
    updated_at: Optional[datetime]


class AlertResponse(BaseModel):
    id: str
    type: str
    title: str
    message: str
    related_id: Optional[str]
    related_type: Optional[str]
    created_at: Optional[datetime]


# ---------------------------------------------------------------------------
# GET /api/v1/monitoring/watchlists
# ---------------------------------------------------------------------------


@router.get("/watchlists", summary="List the user's watchlists")
async def list_watchlists(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    watchlists = (
        await db.execute(
            select(Watchlist)
            .where(Watchlist.user_id == current_user.id)
            .options(selectinload(Watchlist.items))
            .order_by(Watchlist.created_at.desc())
        )
    ).scalars().all()

    payload = [
        WatchlistResponse(
            id=str(watchlist.id),
            name=watchlist.name,
            description=watchlist.description,
            company_count=len(watchlist.items),
            companies=[
                WatchlistItemResponse(
                    company_id=str(item.company_id),
                    added_at=item.added_at,
                )
                for item in watchlist.items
            ],
            created_at=watchlist.created_at,
            updated_at=watchlist.updated_at,
        )
        for watchlist in watchlists
    ]
    return {"watchlists": payload, "total": len(payload)}


# ---------------------------------------------------------------------------
# POST /api/v1/monitoring/watchlists
# ---------------------------------------------------------------------------


@router.post("/watchlists", status_code=201, summary="Create a watchlist")
async def create_watchlist(
    payload: WatchlistCreate,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    watchlist = Watchlist(
        id=uuid.uuid4(),
        name=payload.name.strip(),
        description=payload.description,
        user_id=current_user.id,
    )
    db.add(watchlist)
    await db.commit()

    return {
        "id": str(watchlist.id),
        "name": watchlist.name,
        "description": watchlist.description,
        "user_id": str(current_user.id),
        "message": "Watchlist created successfully.",
    }


# ---------------------------------------------------------------------------
# POST /api/v1/monitoring/watchlists/{id}/companies
# ---------------------------------------------------------------------------


@router.post(
    "/watchlists/{watchlist_id}/companies",
    summary="Add a company to a watchlist",
)
async def add_company_to_watchlist(
    watchlist_id: uuid.UUID,
    payload: WatchlistCompanyAdd,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    watchlist = (
        await db.execute(
            select(Watchlist).where(
                Watchlist.id == watchlist_id,
                Watchlist.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if watchlist is None:
        raise HTTPException(
            status_code=404, detail=f"Watchlist {watchlist_id} not found"
        )

    company = await db.get(Company, payload.company_id)
    if company is None:
        raise HTTPException(
            status_code=404, detail=f"Company {payload.company_id} not found"
        )

    existing = (
        await db.execute(
            select(WatchlistItem).where(
                WatchlistItem.watchlist_id == watchlist.id,
                WatchlistItem.company_id == company.id,
            )
        )
    ).scalar_one_or_none()

    created = existing is None
    if created:
        db.add(
            WatchlistItem(
                id=uuid.uuid4(),
                watchlist_id=watchlist.id,
                company_id=company.id,
            )
        )
        await db.commit()

    return {
        "watchlist_id": str(watchlist.id),
        "company_id": str(company.id),
        "created": created,
        "message": (
            "Company added to watchlist."
            if created
            else "Company is already on this watchlist."
        ),
    }


# ---------------------------------------------------------------------------
# POST /api/v1/monitoring/watchlists/{id}/check
# ---------------------------------------------------------------------------


@router.post(
    "/watchlists/{watchlist_id}/check",
    summary="Check watched companies for new filings",
)
async def check_watchlist(
    watchlist_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    """Poll EDGAR for each company on the watchlist and create alerts."""
    watchlist = (
        await db.execute(
            select(Watchlist)
            .where(
                Watchlist.id == watchlist_id,
                Watchlist.user_id == current_user.id,
            )
            .options(selectinload(Watchlist.items))
        )
    ).scalar_one_or_none()
    if watchlist is None:
        raise HTTPException(
            status_code=404, detail=f"Watchlist {watchlist_id} not found"
        )

    results = {}
    for item in watchlist.items:
        try:
            results[str(item.company_id)] = await check_company_filings(
                db, item.company_id
            )
        except Exception as exc:  # noqa: BLE001 - report per-company failures
            await db.rollback()
            results[str(item.company_id)] = {"status": f"error: {exc}"}

    return {
        "watchlist_id": str(watchlist.id),
        "checked": len(results),
        "results": results,
    }


# ---------------------------------------------------------------------------
# GET /api/v1/monitoring/alerts
# ---------------------------------------------------------------------------


@router.get("/alerts", summary="List unread alerts")
async def list_alerts(
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    alerts = (
        await db.execute(
            select(UserAlert)
            .where(UserAlert.user_id == current_user.id, UserAlert.is_read.is_(False))
            .order_by(UserAlert.created_at.desc())
            .limit(200)
        )
    ).scalars().all()

    payload = [
        AlertResponse(
            id=str(alert.id),
            type=alert.type,
            title=alert.title,
            message=alert.message,
            related_id=str(alert.related_id) if alert.related_id else None,
            related_type=alert.related_type,
            created_at=alert.created_at,
        )
        for alert in alerts
    ]
    return {"alerts": payload, "total": len(payload)}


# ---------------------------------------------------------------------------
# POST /api/v1/monitoring/alerts/{id}/acknowledge
# ---------------------------------------------------------------------------


@router.post("/alerts/{alert_id}/acknowledge", summary="Acknowledge an alert")
async def acknowledge_alert(
    alert_id: uuid.UUID,
    db: AsyncSession = Depends(get_db),
    current_user: User = Depends(get_current_user),
) -> dict:
    alert = (
        await db.execute(
            select(UserAlert).where(
                UserAlert.id == alert_id,
                UserAlert.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if alert is None:
        raise HTTPException(status_code=404, detail=f"Alert {alert_id} not found")

    alert.is_read = True
    await db.commit()
    return {"alert_id": str(alert.id), "message": "Alert acknowledged."}
