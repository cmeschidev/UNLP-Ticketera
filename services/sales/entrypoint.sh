#!/usr/bin/env bash
# Arranque del contenedor sales: migraciones, interfaz (:3003) y API (:8003).
set -euo pipefail

cd /app/services/sales

echo "sales: aplicando migraciones"
reflex db migrate

# Interfaz: el frontend compilado en el build, servido como archivos estáticos.
granian --interface asgi --factory --host 0.0.0.0 --port 3003 --log-level warning \
    sales.frontend_server:create_app &
FRONTEND_PID=$!

# API y backend de Reflex (websocket de estado).
reflex run --env prod --backend-only --backend-host 0.0.0.0 --backend-port 8003 &
BACKEND_PID=$!

trap 'kill -TERM "$FRONTEND_PID" "$BACKEND_PID" 2>/dev/null || true' TERM INT

# Si cualquiera de los dos procesos termina, el contenedor termina (y el compose lo informa).
wait -n "$FRONTEND_PID" "$BACKEND_PID"
STATUS=$?
kill -TERM "$FRONTEND_PID" "$BACKEND_PID" 2>/dev/null || true
wait || true
exit "$STATUS"
