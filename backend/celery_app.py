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
    # Periodic work.  ``celery beat`` (started by start.sh alongside the
    # worker) sweeps watched companies for new SEC filings every hour.
    beat_schedule={
        "check-watched-filings-hourly": {
            "task": "check_watched_filings",
            "schedule": 3600.0,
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
        "historical_lab",
    ],
)

__all__ = ["celery_app"]
