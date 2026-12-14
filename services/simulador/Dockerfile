# Imagen del simulador de carga (Locust, interfaz web en :8089).
# Se construye desde la raíz del repositorio: necesita uv.lock y los paquetes del workspace
# (ticketera-eventos-ar aporta los términos de búsqueda).
FROM python:3.12-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.5 /uv /uvx /bin/

ENV UV_COMPILE_BYTECODE=0 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never \
    PATH="/app/.venv/bin:$PATH"

WORKDIR /app

COPY pyproject.toml uv.lock .python-version ./
COPY packages/ packages/
COPY services/ services/

RUN uv sync --locked --package simulador --no-dev

COPY services/simulador/entrypoint.sh /entrypoint.sh
RUN sed -i 's/\r$//' /entrypoint.sh && chmod +x /entrypoint.sh

EXPOSE 8089
ENTRYPOINT ["/entrypoint.sh"]
