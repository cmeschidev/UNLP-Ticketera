"""Configuración del menú de usuario: URLs de cada interfaz y páginas disponibles."""

import os
from collections.abc import Mapping
from dataclasses import dataclass

from ticketera_auth import AuthConfig, load_config

# Número de orden de cada servicio con interfaz: su UI escucha en el puerto 300N.
SERVICIOS = ("identity", "catalog", "sales", "payments", "notifications", "dashboard")
ORDEN = {nombre: n for n, nombre in enumerate(SERVICIOS, start=1)}

VERDADEROS = frozenset({"1", "true", "yes", "si", "sí", "on"})
FALSOS = frozenset({"", "0", "false", "no", "off"})


class MenuConfigError(ValueError):
    """Una variable del menú tiene un valor inválido."""


def variable_url(servicio: str) -> str:
    return f"TICKETERA_{servicio.upper()}_UI_URL"


def _url(env: Mapping[str, str], nombre: str, defecto: str) -> str:
    valor = (env.get(nombre) or "").strip()
    return (valor or defecto).rstrip("/")


def _marca(env: Mapping[str, str], nombre: str) -> bool:
    valor = (env.get(nombre) or "").strip().lower()
    if valor in VERDADEROS:
        return True
    if valor in FALSOS:
        return False
    raise MenuConfigError(f"{nombre} debe ser true o false")


@dataclass(frozen=True)
class MenuConfig:
    """URLs base (sin barra final) de las interfaces y marcas de las páginas que ya existen."""

    ui_urls: Mapping[str, str]
    identity_api_url: str
    dashboard_disponible: bool = False
    mis_eventos_disponible: bool = False

    def ui(self, servicio: str) -> str:
        return self.ui_urls[servicio]

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None, auth: AuthConfig | None = None) -> "MenuConfig":
        env = os.environ if env is None else env
        auth = auth or load_config(env)
        urls = {}
        for servicio, n in ORDEN.items():
            defecto = auth.identity_ui_url if servicio == "identity" else f"http://localhost:300{n}"
            urls[servicio] = _url(env, variable_url(servicio), defecto)
        return cls(
            ui_urls=urls,
            identity_api_url=auth.identity_public_url.rstrip("/"),
            dashboard_disponible=_marca(env, "TICKETERA_MENU_DASHBOARD"),
            mis_eventos_disponible=_marca(env, "TICKETERA_MENU_MIS_EVENTOS"),
        )
