#!/bin/sh
# Migrate, then serve. A failing migration stops the start, so the host keeps the previous version.
# A database that is switched off (free hours used up) does not: the API starts and migrates once it is back.
# Otherwise the host would go on running the old version.
if python -m app.reachable || { sleep 5; python -m app.reachable; }; then
  alembic upgrade head || exit 1
else
  (until python -m app.reachable; do sleep "${DB_RETRY_SECONDS:-60}"; done; alembic upgrade head) &
fi
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-10000}" --proxy-headers --forwarded-allow-ips='*'
