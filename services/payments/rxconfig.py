"""Configuración de Reflex del servicio payments (N = 4: interfaz :3004, API :8004)."""

import os
from pathlib import Path

import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin

from ticketera_assets import sync_shared_assets

# Logo, favicon y estilos comunes: assets/ de la raíz -> assets/shared/ (servidos en /shared/...).
sync_shared_assets(Path(__file__).parent)

config = rx.Config(
    app_name="payments",
    frontend_port=3004,
    backend_port=8004,
    # URL de la API vista desde el navegador (websocket de Reflex).
    api_url=os.environ.get("PAYMENTS_API_URL", "http://localhost:8004"),
    deploy_url=os.environ.get("PAYMENTS_UI_URL", "http://localhost:3004"),
    db_url=os.environ.get("DATABASE_URL", "postgresql+psycopg://payments:payments@localhost:5432/ticketera"),
    telemetry_enabled=False,
    show_built_with_reflex=False,
    plugins=[rx.plugins.RadixThemesPlugin()],
    disable_plugins=[SitemapPlugin],
)
