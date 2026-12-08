"""
Celery application instance for the THETA platform.

All long-running background work (SEC ingestion, AI debate pipeline,
thesis monitoring, historical replay) is dispatched through this single
Celery app so that tasks share a consistent configuration, broker, and
result backend.

Usage
-----
Start a worker from the ``backend/`` directory::

    celery -A celery_app worker --loglevel=info

Start the beat scheduler (for periodic tasks such as monitoring)::

    celery -A celery_app beat --loglevel=info

Configuration notes
-------------------
- Broker and result backend are both Redis (``settings.REDIS_URL``).
- JSON is used for task serialisation to keep payloads human-readable and
  safe (no pickle).
- ``task_acks_late=True`` combined with ``worker_prefetch_multiplier=1``
  ensures a task is only acknowledged after it completes, so a worker crash
  does not silently discard a task.
- ``task_track_started=True`` lets callers poll the STARTED state before
  the task finishes, which is useful for the research pipeline's SSE stream.
"""

from celery import Celery

from config import settings

# ---------------------------------------------------------------------------
# App instance
# ---------------------------------------------------------------------------

celery_app = Celery(
    "theta",
    broker=settings.REDIS_URL,
    backend=settings.REDIS_URL,
)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

celery_app.conf.update(
    # Serialisation — use JSON only; never accept pickle.
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    # Reliability settings.
    task_track_started=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    # Timezone
    timezone="UTC",
    enable_utc=True,
    # Interactive work (debates, ingestion, monitoring) goes on a separate
    # queue that the worker reads first, so it is never stuck behind a long
    # backlog of filing-parse tasks.
    task_default_queue="celery",
    task_routes={
        "run_debate": {"queue": "priority"},
        "sec_ingestion.tasks.ingest_company": {"queue": "priority"},
        "check_watched_filings": {"queue": "priority"},
        "reap_stale_analyses": {"queue": "priority"},
    },
    broker_transport_options={"queue_order_strategy": "priority"},
    # Periodic work.  ``celery beat`` (started by start.sh alongside the
    # worker) sweeps watched companies for new SEC filings every hour.
    beat_schedule={
        "check-watched-filings-hourly": {
            "task": "check_watched_filings",
            "schedule": 3600.0,
        },
        "reap-stale-analyses": {
            "task": "reap_stale_analyses",
            "schedule": 600.0,
        },
    },
)

# ---------------------------------------------------------------------------
# Task autodiscovery
# ---------------------------------------------------------------------------
# Celery will scan each listed package for modules named ``tasks.py`` and
# automatically register any decorated task functions found there.

celery_app.autodiscover_tasks(
    packages=[
        "sec_ingestion",
        "debate",
        "monitoring",
    ],
)


def celery_worker_count(timeout: float = 1.0) -> int:
    """Return how many Celery workers answered the broker broadcast.

    Free hosting tiers do not guarantee a worker, and a reachable broker is
    not proof that one is consuming.  API endpoints use this probe to decide
    between queueing work and running it inline.
    """
    try:
        return len(celery_app.control.ping(timeout=timeout) or [])
    except Exception:  # noqa: BLE001 - diagnostics must never raise
        return 0


__all__ = ["celery_app", "celery_worker_count"]
