"""Configuración de Reflex del servicio recommendations (N = 6: interfaz :3006, API :8006)."""

import os
from pathlib import Path

import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin

from ticketera_assets import sync_shared_assets

# Logo, favicon y estilos comunes: assets/ de la raíz -> assets/shared/ (servidos en /shared/...).
sync_shared_assets(Path(__file__).parent)

config = rx.Config(
    app_name="recommendations",
    frontend_port=3006,
    backend_port=8006,
    # URL de la API vista desde el navegador (websocket de Reflex).
    api_url=os.environ.get("RECOMMENDATIONS_API_URL", "http://localhost:8006"),
    deploy_url=os.environ.get("RECOMMENDATIONS_UI_URL", "http://localhost:3006"),
    db_url=os.environ.get(
        "DATABASE_URL", "postgresql+psycopg://recommendations:recommendations@localhost:5432/ticketera"
    ),
    telemetry_enabled=False,
    show_built_with_reflex=False,
    plugins=[rx.plugins.RadixThemesPlugin()],
    disable_plugins=[SitemapPlugin],
)
