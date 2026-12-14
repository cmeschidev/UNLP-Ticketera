# Imagen del servicio recommendations (interfaz Reflex en :3006 y API en :8006).
# Se construye desde la raíz del repositorio: necesita uv.lock y los paquetes del workspace.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /uvx /bin/
# bun fijado (la versión que pide Reflex 0.11): con bun en el PATH, Reflex no descarga su script
# de instalación.
COPY --from=oven/bun:1.4.4 /usr/local/bin/bun /usr/local/bin/bun

# curl: healthcheck. unzip: instalación de bun durante `reflex export`.
RUN apt-get update \
    && apt-get install -y --no-install-recommends curl unzip \
    && rm -rf /var/lib/apt/lists/*

# Sin precompilar el bytecode: con varias imágenes construyéndose a la vez (docker compose up
# --build), la compilación en paralelo de uv tira abajo BuildKit en máquinas con poca memoria.
# Python compila cada módulo la primera vez que lo importa.
ENV UV_COMPILE_BYTECODE=0 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH" \
    TELEMETRY_ENABLED=false

WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
# Assets compartidos (logo, favicon, estilos): rxconfig.py los copia a assets/shared/.
COPY assets/ assets/
COPY packages/ packages/
COPY services/ services/

RUN uv sync --locked --package recommendations --no-dev

WORKDIR /app/services/recommendations

# URLs vistas desde el navegador: quedan fijas en el frontend compilado (websocket de Reflex).
ARG RECOMMENDATIONS_API_URL=http://localhost:8006
ARG RECOMMENDATIONS_UI_URL=http://localhost:3006
ENV RECOMMENDATIONS_API_URL=${RECOMMENDATIONS_API_URL} \
    RECOMMENDATIONS_UI_URL=${RECOMMENDATIONS_UI_URL}

# URLs de identity que sigue el navegador (logout y "Mi cuenta"): también quedan fijas en el
# frontend compilado.
ARG AUTH_IDENTITY_PUBLIC_URL=http://localhost:8001
ARG AUTH_IDENTITY_UI_URL=http://localhost:3001
ENV AUTH_IDENTITY_PUBLIC_URL=${AUTH_IDENTITY_PUBLIC_URL} \
    AUTH_IDENTITY_UI_URL=${AUTH_IDENTITY_UI_URL}

# Compila el frontend una sola vez (descarga bun y los paquetes de reflex.lock).
RUN reflex export --frontend-only --no-zip --env prod \
    && test -d .web/build/client

COPY services/recommendations/entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

EXPOSE 3006 8006
ENTRYPOINT ["/entrypoint.sh"]
