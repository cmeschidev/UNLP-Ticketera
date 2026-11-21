#!/usr/bin/env bash
# Arranque del contenedor catalog: migraciones, interfaz (:3002) y API (:8002).
set -euo pipefail

cd /app/services/catalog

echo "catalog: aplicando migraciones"
reflex db migrate

# Interfaz: el frontend compilado en el build, servido como archivos estáticos.
granian --interface asgi --factory --host 0.0.0.0 --port 3002 --log-level warning \
    catalog.frontend_server:create_app &
FRONTEND_PID=$!

# API y backend de Reflex (websocket de estado).
reflex run --env prod --backend-only --backend-host 0.0.0.0 --backend-port 8002 &
BACKEND_PID=$!

trap 'kill -TERM "$FRONTEND_PID" "$BACKEND_PID" 2>/dev/null || true' TERM INT

# Si cualquiera de los dos procesos termina, el contenedor termina (y el compose lo informa).
wait -n "$FRONTEND_PID" "$BACKEND_PID"
STATUS=$?
kill -TERM "$FRONTEND_PID" "$BACKEND_PID" 2>/dev/null || true
wait || true
exit "$STATUS"
