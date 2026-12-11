# Imagen de las herramientas de plataforma (contenedor db-init): ticketera-db provision-all al arrancar
# y, a demanda, cargar-eventos (dataset de ticketera-eventos-ar) con `docker compose run --rm db-init`.
# Se construye desde la raíz del repositorio: el lock y los pyproject.toml del workspace son
# necesarios para instalar exactamente las versiones de uv.lock.
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
COPY packages/ packages/
COPY services/ services/

RUN uv sync --locked --package ticketera-dbtools --package ticketera-eventos-ar --no-dev

CMD ["ticketera-db", "--help"]
