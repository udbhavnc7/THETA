"""Monitoring API router.

Phase 5 — Continuous Monitoring endpoints:

GET  /api/v1/monitoring/watchlists          — list user watchlists
POST /api/v1/monitoring/watchlists         — create a new watchlist
POST /api/v1/monitoring/watchlists/{id}/companies  — add company to watchlist
GET  /api/v1/monitoring/alerts              — fetch pending alerts
POST /api/v1/monitoring/alerts/{id}/acknowledge  — acknowledge an alert
"""

from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func, and_, or_, insert, update

from database import get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/monitoring", tags=["monitoring"])


# ---------------------------------------------------------------------------
# Helper: get user watchlists query
# ---------------------------------------------------------------------------

async def get_user_watchlists_query(db: AsyncSession, user_id: str) -> select:
    """Build a query to fetch all watchlists for a given user."""
    from uuid import UUID
    try:
        uuid_user = UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user_id format")
    return select("watchlists").where("watchlists.c.user_id" == str(uuid_user))


# ---------------------------------------------------------------------------
# Helper: get watchlist items query
# ---------------------------------------------------------------------------

async def get_watchlist_items_query(db: AsyncSession, watchlist_id: str) -> select:
    """Build a query to fetch all companies in a watchlist."""
    from uuid import UUID
    try:
        uuid_wl = UUID(watchlist_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid watchlist_id format")
    return select("watchlist_items").where("watchlist_items.c.watchlist_id" == str(uuid_wl))


# ---------------------------------------------------------------------------
# Helper: get user unread alerts query
# ---------------------------------------------------------------------------

async def get_user_unread_alerts_query(db: AsyncSession, user_id: str) -> select:
    """Build a query to fetch unread alerts for a user."""
    from uuid import UUID
    try:
        uuid_user = UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user_id format")
    return select("user_alerts").where(
        and_(
            "user_alerts.c.user_id" == str(uuid_user),
            "user_alerts.c.is_read" == False,  # noqa: E712
        )
    )


# ---------------------------------------------------------------------------
# 5.1 GET /api/v1/monitoring/watchlists
# ---------------------------------------------------------------------------

@router.get(
    "/watchlists",
    summary="List user watchlists",
    description=(
        "Returns all watchlists for the authenticated user.  Each entry "
        "includes the watchlist name, description, and the companies "
        "currently tracked in the list."
    ),
)
async def list_watchlists(
    db: AsyncSession = Depends(get_db),
    user_id: str = "00000000-0000-0000-0000-000000000000",  # placeholder; real auth injects the real user UUID
) -> dict:
    """List watchlists for a user."""
    query = await get_user_watchlists_query(db, user_id)
    result = await db.execute(query)
    watchlists = result.fetchall()

    watchlist_list = []
    for w in watchlists:
        w_dict = dict(w._mapping) if hasattr(w, "_mapping") else dict(w)

        # Fetch items for this watchlist
        items_query = await get_watchlist_items_query(db, str(w_dict["id"]))
        items_result = await db.execute(items_query)
        items = items_result.fetchall()

        item_list = []
        for item in items:
            item_dict = dict(item._mapping) if hasattr(item, "_mapping") else dict(item)
            # Fetch company profile
            from companies.models import Company
            from database import AsyncSessionLocal
            # We'll just include the company_id; full profile can be fetched separately
            item_list.append(
                {
                    "company_id": str(item_dict.get("company_id")),
                    "added_at": str(item_dict.get("added_at")),
                }
            )

        watchlist_list.append(
            {
                "id": str(w_dict.get("id")),
                "name": w_dict.get("name"),
                "description": w_dict.get("description"),
                "company_count": len(item_list),
                "companies": item_list,
                "created_at": str(w_dict.get("created_at")),
                "updated_at": str(w_dict.get("updated_at")),
            }
        )

    return {
        "watchlists": watchlist_list,
        "total": len(watchlist_list),
    }


# ---------------------------------------------------------------------------
# 5.2 POST /api/v1/monitoring/watchlists
# ---------------------------------------------------------------------------

@router.post(
    "/watchlists",
    summary="Create a new watchlist",
    description=(
        "Create a new user watchlist for tracking companies.  The watchlist "
        "can later have companies added via the /companies sub-endpoint."
    ),
)
async def create_watchlist(
    *,
    db: AsyncSession = Depends(get_db),
    name: str,
    user_id: str = "00000000-0000-0000-0000-000000000000",  # placeholder; real auth injects the real user UUID
    description: str | None = None,
) -> dict:
    """Create a new watchlist."""
    from uuid import UUID

    try:
        uuid_user = UUID(user_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid user_id format")

    watchlist_id = str(UUID(int=0))  # placeholder; will be generated by DB

    # Insert the watchlist record
    await db.execute(
        """
        INSERT INTO watchlists (id, name, description, user_id, created_at, updated_at)
        VALUES (:id, :name, :description, :user_id, now(), now())
        """,
        {
            "id": watchlist_id,
            "name": name,
            "description": description,
            "user_id": str(uuid_user),
        },
    )

    await db.commit()

    return {
        "id": watchlist_id,
        "name": name,
        "description": description,
        "user_id": user_id,
        "message": "Watchlist created successfully.",
    }


# ---------------------------------------------------------------------------
# 5.3 POST /api/v1/monitoring/watchlists/{id}/companies
# ---------------------------------------------------------------------------

@router.post(
    "/watchlists/{watchlist_id}/companies",
    summary="Add company to watchlist",
    description=(
        "Add a company to a user's watchlist.  If the company is already "
        "present in the watchlist, the request is idempotent (unique constraint "
        "prevents duplicates)."
    ),
)
async def add_company_to_watchlist(
    *,
    db: AsyncSession = Depends(get_db),
    watchlist_id: str,
    company_id: str,
    user_id: str = "00000000-0000-0000-0000-000000000000",  # placeholder
) -> dict:
    """Add a company to a watchlist."""
    from uuid import UUID

    try:
        uuid_wl = UUID(watchlist_id)
        uuid_company = UUID(company_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid UUID format")

    # Verify watchlist exists and belongs to user (simplified check)
    wl_query = select("watchlists").where(
        and_("watchlists.c.id" == str(uuid_wl), "watchlists.c.user_id" == user_id)
    )
    wl_result = await db.execute(wl_query)
    watchlist = wl_result.fetchone()
    if watchlist is None:
        raise HTTPException(status_code=404, detail=f"Watchlist {watchlist_id} not found")

    # Insert watchlist item (idempotent due to unique constraint)
    await db.execute(
        """
        INSERT INTO watchlist_items (id, watchlist_id, company_id, added_at)
        VALUES (:id, :watchlist_id, :company_id, now())
        ON CONFLICT (watchlist_id, company_id) DO NOTHING
        """,
        {
            "id": str(UUID(int=1)),
            "watchlist_id": watchlist_id,
            "company_id": company_id,
        },
    )

    await db.commit()

    return {
        "watchlist_id": watchlist_id,
        "company_id": company_id,
        "message": "Company added to watchlist successfully.",
    }


# ---------------------------------------------------------------------------
# 5.4 GET /api/v1/monitoring/alerts
# ---------------------------------------------------------------------------

@router.get(
    "/alerts",
    summary="Fetch pending alerts",
    description=(
        "Returns all unread alerts for the authenticated user.  Alert types "
        "include: new_filing (a new SEC filing was detected for a watched "
        "company), restatement (a previously reported metric was restated), "
        "and status_change (thesis status changed)."
    ),
)
async def list_alerts(
    db: AsyncSession = Depends(get_db),
    user_id: str = "00000000-0000-0000-0000-000000000000",  # placeholder; real auth injects the real user UUID
) -> dict:
    """List pending (unread) alerts for a user."""
    query = await get_user_unread_alerts_query(db, user_id)
    result = await db.execute(query)
    alerts = result.fetchall()

    alert_list = []
    for a in alerts:
        a_dict = dict(a._mapping) if hasattr(a, "_mapping") else dict(a)
        alert_list.append(
            {
                "id": str(a_dict.get("id")),
                "type": a_dict.get("type"),
                "title": a_dict.get("title"),
                "message": a_dict.get("message"),
                "related_id": str(a_dict.get("related_id")) if a_dict.get("related_id") else None,
                "related_type": a_dict.get("related_type"),
                "created_at": str(a_dict.get("created_at")),
            }
        )

    return {
        "alerts": alert_list,
        "total": len(alert_list),
    }


# ---------------------------------------------------------------------------
# 5.5 POST /api/v1/monitoring/alerts/{id}/acknowledge
# ---------------------------------------------------------------------------

@router.post(
    "/alerts/{alert_id}/acknowledge",
    summary="Acknowledge an alert",
    description=(
        "Mark a specific alert as read.  After acknowledgment, the alert "
        "will no longer appear in the unread alerts list."
    ),
)
async def acknowledge_alert(
    *,
    db: AsyncSession = Depends(get_db),
    alert_id: str,
    user_id: str = "00000000-0000-0000-0000-000000000000",  # placeholder
) -> dict:
    """Acknowledge (mark as read) a specific alert."""
    from uuid import UUID

    try:
        uuid_alert = UUID(alert_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid alert_id format")

    # Update the alert to mark it as read
    await db.execute(
        """
        UPDATE user_alerts
        SET is_read = true, read_at = now()
        WHERE id = :alert_id
        """,
        {"alert_id": str(uuid_alert)},
    )

    await db.commit()

    return {
        "alert_id": alert_id,
        "message": "Alert acknowledged successfully.",
    }