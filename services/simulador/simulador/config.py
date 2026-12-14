"""Configuración del simulador, leída de variables de entorno.

Las URLs de las APIs no tienen valor por defecto: una corrida nunca apunta por accidente al entorno de
trabajo. El resto tiene valores por defecto y se valida al arrancar, nombrando la variable inválida.
"""

from __future__ import annotations

import os
import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass

URLS = ("SIM_IDENTITY_API", "SIM_CATALOG_API", "SIM_SALES_API")
# El id de la corrida va en los emails: solo minúsculas, dígitos y guiones.
_CORRIDA = re.compile(r"^[a-z0-9][a-z0-9-]{0,19}$")


class ConfigError(ValueError):
    """Una variable de entorno falta o tiene un valor inválido."""


@dataclass(frozen=True)
class Config:
    identity_api: str
    catalog_api: str
    sales_api: str
    corrida: str
    p95_ms: float = 1000.0
    max_errores: float = 0.01
    busquedas_sin_resultado: float = 0.1
    timeout_s: float = 10.0
    peso_visitante: int = 9
    peso_cliente: int = 1


def _url(env: Mapping[str, str], nombre: str) -> str:
    valor = (env.get(nombre) or "").strip()
    if not valor:
        raise ConfigError(f"falta la variable {nombre}: la URL de la API, sin valor por defecto")
    if not valor.startswith(("http://", "https://")):
        raise ConfigError(f"{nombre} debe ser una URL http:// o https://, no {valor!r}")
    return valor.rstrip("/")


def _numero(env: Mapping[str, str], nombre: str, defecto: float, *, maximo: float | None = None) -> float:
    crudo = env.get(nombre)
    if crudo is None or crudo.strip() == "":
        return defecto
    try:
        valor = float(crudo.replace(",", "."))
    except ValueError:
        raise ConfigError(f"{nombre} debe ser un número, no {crudo!r}") from None
    if valor < 0 or (maximo is not None and valor > maximo):
        rango = f"entre 0 y {maximo:g}" if maximo is not None else "mayor o igual a 0"
        raise ConfigError(f"{nombre} debe ser un número {rango}, no {crudo!r}")
    return valor


def _positivo(env: Mapping[str, str], nombre: str, defecto: float) -> float:
    valor = _numero(env, nombre, defecto)
    if valor == 0:
        raise ConfigError(f"{nombre} debe ser mayor que 0")
    return valor


def _peso(env: Mapping[str, str], nombre: str, defecto: int) -> int:
    crudo = env.get(nombre)
    if crudo is None or crudo.strip() == "":
        return defecto
    try:
        valor = int(crudo)
    except ValueError:
        raise ConfigError(f"{nombre} debe ser un entero mayor o igual a 0, no {crudo!r}") from None
    if valor < 0:
        raise ConfigError(f"{nombre} debe ser un entero mayor o igual a 0, no {crudo!r}")
    return valor


def _corrida(env: Mapping[str, str]) -> str:
    valor = (env.get("SIM_CORRIDA") or "").strip()
    if not valor:
        return uuid.uuid4().hex[:8]
    if not _CORRIDA.match(valor):
        raise ConfigError(
            f"SIM_CORRIDA debe tener hasta 20 minúsculas, dígitos o guiones y empezar con letra o dígito, no {valor!r}"
        )
    return valor


def leer(env: Mapping[str, str] | None = None) -> Config:
    """Lee y valida la configuración. Lanza `ConfigError` con el nombre de la variable que falla."""
    env = os.environ if env is None else env
    identity, catalog, sales = (_url(env, nombre) for nombre in URLS)
    peso_visitante = _peso(env, "SIM_PESO_VISITANTE", 9)
    peso_cliente = _peso(env, "SIM_PESO_CLIENTE", 1)
    if peso_visitante == 0 and peso_cliente == 0:
        raise ConfigError("SIM_PESO_VISITANTE y SIM_PESO_CLIENTE no pueden ser 0 los dos")
    return Config(
        identity_api=identity,
        catalog_api=catalog,
        sales_api=sales,
        corrida=_corrida(env),
        p95_ms=_positivo(env, "SIM_P95_MS", 1000.0),
        max_errores=_numero(env, "SIM_MAX_ERRORES", 0.01, maximo=1),
        busquedas_sin_resultado=_numero(env, "SIM_BUSQUEDAS_SIN_RESULTADO", 0.1, maximo=1),
        timeout_s=_positivo(env, "SIM_TIMEOUT_S", 10.0),
        peso_visitante=peso_visitante,
        peso_cliente=peso_cliente,
    )
