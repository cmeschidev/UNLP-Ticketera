"""Configuración de Reflex del servicio dashboard (N = 7: interfaz :3007, API :8007)."""

import os
from pathlib import Path

import reflex as rx
from reflex.plugins.sitemap import SitemapPlugin

from ticketera_assets import sync_shared_assets

# Logo, favicon y estilos comunes: assets/ de la raíz -> assets/shared/ (servidos en /shared/...).
sync_shared_assets(Path(__file__).parent)

config = rx.Config(
    app_name="dashboard",
    frontend_port=3007,
    backend_port=8007,
    # URL de la API vista desde el navegador (websocket de Reflex).
    api_url=os.environ.get("DASHBOARD_API_URL", "http://localhost:8007"),
    deploy_url=os.environ.get("DASHBOARD_UI_URL", "http://localhost:3007"),
    telemetry_enabled=False,
    show_built_with_reflex=False,
    plugins=[rx.plugins.RadixThemesPlugin()],
    disable_plugins=[SitemapPlugin],
)
