#!/usr/bin/env bash
#
# Production start script for the THETA API.
#
# Used by Render (see render.yaml).  Render's free tier provides only web
# services, so the Celery worker runs as a background process inside the same
# instance.  Set DISABLE_CELERY_WORKER=1 to disable it.
#
# The script intentionally runs migrations before starting the server so a
# fresh Render Postgres instance is provisioned automatically on first boot.
set -euo pipefail

# Marker read by /api/v1/system/health to confirm this script is the live
# start command rather than a bare uvicorn invocation.
export THETA_START_SCRIPT=1

# The Celery console script does not add the current directory to sys.path on
# Render, so local packages (sec_ingestion, debate, monitoring) would fail to
# import.  Run Celery as a module and make the backend directory explicit.
export PYTHONPATH="${PYTHONPATH:-}:."

echo "==> Applying database migrations (alembic upgrade head)"
alembic upgrade head

if [ "${DISABLE_CELERY_WORKER:-0}" != "1" ]; then
  echo "==> Starting Celery worker in the background"
  # Keep the worker alive across crashes; the free tier kills and restarts
  # containers aggressively, and a dead worker would silently strand queued
  # ingestion, debate, and monitoring jobs.  Startup output is teed to a log
  # that the health endpoint can summarise when no worker answers.
  (
    while true; do
      python -m celery -A celery_app worker \
        --loglevel=info \
        --pool=solo \
        --concurrency=1 \
        -Q priority,celery 2>&1 | tee -a /tmp/theta-worker.log || true
      echo "==> Celery worker exited; restarting in 5s" | tee -a /tmp/theta-worker.log
      sleep 5
    done
  ) &
  if [ "${DISABLE_CELERY_BEAT:-0}" != "1" ]; then
    echo "==> Starting Celery beat (hourly filing monitor)"
    (
      while true; do
        python -m celery -A celery_app beat \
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
