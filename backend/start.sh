#!/usr/bin/env bash
#
# Production start script for the THETA API.
#
# Used by Render (see render.yaml).  Render's free tier provides only web
# services, so the Celery worker runs as a background process inside the same
# instance.  Set RUN_CELERY_WORKER=0 to disable it.
#
# The script intentionally runs migrations before starting the server so a
# fresh Render Postgres instance is provisioned automatically on first boot.
set -euo pipefail

echo "==> Applying database migrations (alembic upgrade head)"
alembic upgrade head

if [ "${RUN_CELERY_WORKER:-1}" != "0" ]; then
  echo "==> Starting Celery worker in the background"
  # Keep the worker alive across crashes; the free tier kills and restarts
  # containers aggressively, and a dead worker would silently strand queued
  # ingestion, debate, and monitoring jobs.
  (
    while true; do
      celery -A celery_app worker \
        --loglevel=info \
        --pool=solo \
        --concurrency=1 || true
      echo "==> Celery worker exited; restarting in 5s"
      sleep 5
    done
  ) &
  if [ "${RUN_CELERY_BEAT:-1}" = "1" ]; then
    echo "==> Starting Celery beat (hourly filing monitor)"
    (
      while true; do
        celery -A celery_app beat \
          --loglevel=info \
          --schedule /tmp/celerybeat-schedule || true
        echo "==> Celery beat exited; restarting in 5s"
        sleep 5
      done
    ) &
  fi
fi

echo "==> Starting THETA API on port ${PORT:-8000}"
exec uvicorn main:app --host 0.0.0.0 --port "${PORT:-8000}" --workers 1
