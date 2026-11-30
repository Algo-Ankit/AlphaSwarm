#!/bin/sh
set -e

echo "Running Alembic migrations..."
alembic upgrade head

# Single-container hosts (Render free tier) have no separate worker service.
# EMBEDDED_WORKER=1 runs one Celery worker with an embedded beat scheduler in
# the background of this container. Threads pool keeps memory inside 512 MB.
# Never set it where docker-compose already runs the worker and beat services,
# or every periodic task fires twice.
if [ "${EMBEDDED_WORKER:-0}" = "1" ]; then
  echo "Starting embedded Celery worker + beat..."
  celery -A app.core.celery_app.celery_app worker -B \
    -Q trading_tasks,beat_tasks \
    -P threads -c "${WORKER_CONCURRENCY:-2}" \
    --schedule /tmp/celerybeat-schedule \
    --loglevel=info &
fi

echo "Starting API server..."
exec uvicorn app.main:app \
  --host 0.0.0.0 \
  --port "${PORT:-8000}" \
  --loop uvloop \
  --no-access-log
