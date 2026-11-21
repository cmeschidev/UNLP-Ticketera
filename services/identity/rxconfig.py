"""Configuración de Reflex del servicio identity (N = 1: interfaz :3001, API :8001)."""

import os
from pathlib import Path

import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin

from ticketera_assets import sync_shared_assets

# Logo, favicon y estilos comunes: assets/ de la raíz -> assets/shared/ (servidos en /shared/...).
sync_shared_assets(Path(__file__).parent)

config = rx.Config(
    app_name="identity",
    frontend_port=3001,
    backend_port=8001,
    # URL de la API vista desde el navegador (websocket de Reflex y formularios nativos).
    api_url=os.environ.get("IDENTITY_API_URL", "http://localhost:8001"),
    deploy_url=os.environ.get("IDENTITY_UI_URL", "http://localhost:3001"),
    db_url=os.environ.get("DATABASE_URL", "postgresql+psycopg://identity:identity@localhost:5432/ticketera"),
    telemetry_enabled=False,
    show_built_with_reflex=False,
    plugins=[rx.plugins.RadixThemesPlugin()],
    disable_plugins=[SitemapPlugin],
)
