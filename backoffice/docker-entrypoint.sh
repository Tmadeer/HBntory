#!/bin/sh
# Backoffice container start: migrate, seed an empty database, then serve with gunicorn.
set -e

echo "backoffice: applying database migrations"
flask --app wsgi db upgrade

echo "backoffice: seeding demo data if the database is empty"
flask --app wsgi seed --if-empty

echo "backoffice: starting gunicorn on :8000"
exec gunicorn --bind 0.0.0.0:8000 --workers "${GUNICORN_WORKERS:-2}" --timeout 60 \
     --access-logfile - --error-logfile - wsgi:app
