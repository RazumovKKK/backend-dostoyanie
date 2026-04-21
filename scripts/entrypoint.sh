#!/usr/bin/env bash
set -e

echo "Waiting for PostgreSQL at ${POSTGRES_HOST}:${POSTGRES_PORT}..."
until python -c "
import socket, sys, os
s = socket.socket()
s.settimeout(1.5)
try:
    s.connect((os.environ['POSTGRES_HOST'], int(os.environ['POSTGRES_PORT'])))
except Exception as e:
    sys.exit(1)
"; do
    sleep 1
done
echo "PostgreSQL is up."

echo "Running Alembic migrations..."
alembic upgrade head || {
    echo "Migration failed — the app will try create_all on startup as a fallback."
}

echo "Starting application..."
exec "$@"
