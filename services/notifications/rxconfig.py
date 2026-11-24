"""Configuración de Reflex del servicio notifications (N = 5: interfaz :3005, API :8005)."""

import os
from pathlib import Path

import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin

from ticketera_assets import sync_shared_assets

# Logo, favicon y estilos comunes: assets/ de la raíz -> assets/shared/ (servidos en /shared/...).
sync_shared_assets(Path(__file__).parent)

config = rx.Config(
    app_name="notifications",
    frontend_port=3005,
    backend_port=8005,
    # URL de la API vista desde el navegador (websocket de Reflex).
    api_url=os.environ.get("NOTIFICATIONS_API_URL", "http://localhost:8005"),
    deploy_url=os.environ.get("NOTIFICATIONS_UI_URL", "http://localhost:3005"),
    db_url=os.environ.get("DATABASE_URL", "postgresql+psycopg://notifications:notifications@localhost:5432/ticketera"),
    telemetry_enabled=False,
    show_built_with_reflex=False,
    plugins=[rx.plugins.RadixThemesPlugin()],
    disable_plugins=[SitemapPlugin],
)
