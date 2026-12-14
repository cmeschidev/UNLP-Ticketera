"""Configuración del dashboard por variables de entorno (valores por defecto para el compose local).

Un valor inválido hace fallar el arranque con un `SettingsError` que nombra la variable.
"""

import os
import re
from collections.abc import Mapping
from dataclasses import dataclass

_NOMBRE = re.compile(r"^[a-z0-9_]+$")

SERVICIOS_POR_DEFECTO = (
    "identity=http://identity:8001,catalog=http://catalog:8002,sales=http://sales:8003,"
    "payments=http://payments:8004,notifications=http://notifications:8005,"
    "recommendations=http://recommendations:8006"
)


class SettingsError(ValueError):
    """Una variable tiene un valor inválido. El mensaje nombra la variable."""


@dataclass(frozen=True)
class ServicioConfigurado:
    nombre: str
    url: str


@dataclass(frozen=True)
class DashboardSettings:
    servicios: tuple[ServicioConfigurado, ...]
    mailpit_url: str | None = "http://mailpit:8025"
    timeout_segundos: float = 6.0  # cubre los ~4 s del DNS de Docker con un contenedor detenido
    cache_segundos: float = 25.0
    token_timeout_segundos: float = 10.0  # plazo propio del token de servicio, aparte del de cada servicio


def _url_valida(valor: str) -> bool:
    return valor.startswith(("http://", "https://")) and len(valor) > len("http://")


def _servicios(env: Mapping[str, str]) -> tuple[ServicioConfigurado, ...]:
    nombre_var = "DASHBOARD_SERVICIOS"
    crudo = (env.get(nombre_var) or "").strip() or SERVICIOS_POR_DEFECTO
    servicios: list[ServicioConfigurado] = []
    for parte in (p.strip() for p in crudo.split(",")):
        nombre, sep, url = parte.partition("=")
        nombre, url = nombre.strip(), url.strip().rstrip("/")
        if not sep or not _NOMBRE.match(nombre) or not _url_valida(url):
            raise SettingsError(
                f"{nombre_var}: cada servicio va como nombre=url http(s), separados por coma ({parte!r})"
            )
        if any(s.nombre == nombre for s in servicios):
            raise SettingsError(f"{nombre_var}: el servicio {nombre!r} está repetido")
        servicios.append(ServicioConfigurado(nombre, url))
    return tuple(servicios)


def _positivo(env: Mapping[str, str], nombre: str, defecto: float) -> float:
    crudo = (env.get(nombre) or "").strip()
    if not crudo:
        return defecto
    try:
        valor = float(crudo)
    except ValueError:
        raise SettingsError(f"{nombre} debe ser un número mayor que 0 (valor recibido: {crudo!r})") from None
    if valor <= 0:
        raise SettingsError(f"{nombre} debe ser un número mayor que 0 (valor recibido: {crudo!r})")
    return valor


def _mailpit(env: Mapping[str, str]) -> str | None:
    nombre = "DASHBOARD_MAILPIT_URL"
    if nombre in env and not (env.get(nombre) or "").strip():
        return None  # vacía: sin chequeo del mail
    url = ((env.get(nombre) or "").strip() or "http://mailpit:8025").rstrip("/")
    if not _url_valida(url):
        raise SettingsError(f"{nombre} debe ser una URL http:// o https:// (valor recibido: {url!r})")
    return url


def load_settings(env: Mapping[str, str] | None = None) -> DashboardSettings:
    env = os.environ if env is None else env
    return DashboardSettings(
        servicios=_servicios(env),
        mailpit_url=_mailpit(env),
        timeout_segundos=_positivo(env, "DASHBOARD_TIMEOUT_SEGUNDOS", 6.0),
        cache_segundos=_positivo(env, "DASHBOARD_CACHE_SEGUNDOS", 25.0),
        token_timeout_segundos=_positivo(env, "DASHBOARD_TOKEN_TIMEOUT_SEGUNDOS", 10.0),
    )
