"""Configuración de Reflex del servicio catalog (N = 2: interfaz :3002, API :8002)."""

import os
from pathlib import Path

import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin

from ticketera_assets import sync_shared_assets

# Logo, favicon y estilos comunes: assets/ de la raíz -> assets/shared/ (servidos en /shared/...).
sync_shared_assets(Path(__file__).parent)

config = rx.Config(
    app_name="catalog",
    frontend_port=3002,
    backend_port=8002,
    # URL de la API vista desde el navegador (websocket de Reflex).
    api_url=os.environ.get("CATALOG_API_URL", "http://localhost:8002"),
    deploy_url=os.environ.get("CATALOG_UI_URL", "http://localhost:3002"),
    db_url=os.environ.get("DATABASE_URL", "postgresql+psycopg://catalog:catalog@localhost:5432/ticketera"),
    telemetry_enabled=False,
    show_built_with_reflex=False,
    plugins=[rx.plugins.RadixThemesPlugin()],
    disable_plugins=[SitemapPlugin],
)
