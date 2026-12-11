#!/bin/sh
# Start the CarFlow web app (used by docker-compose.yml).
set -e

# The SQLite database lives in ./data on the host (shared with the worker).
# Stop instead of silently creating an empty database when it is missing;
# set ALLOW_NEW_DB=1 once for a fresh install.
DB_ENGINE="${DB_ENGINE:-django.db.backends.sqlite3}"
DB_NAME="${DB_NAME:-/app/data/db.sqlite3}"
if [ "$DB_ENGINE" = "django.db.backends.sqlite3" ] && [ ! -f "$DB_NAME" ] && [ "${ALLOW_NEW_DB:-0}" != "1" ]; then
  echo "ERROR: $DB_NAME not found. Move db.sqlite3 into ./data/ on the host (or set ALLOW_NEW_DB=1 for a fresh install)." >&2
  exit 1
fi

python manage.py migrate --noinput
python manage.py collectstatic --noinput
exec gunicorn project.wsgi:application --bind 0.0.0.0:8002 --workers 3 --timeout 120
