"""Configuración de sales por variables de entorno (valores por defecto para el compose local).

Un valor inválido hace fallar el arranque con un `SettingsError` que nombra la variable. Las
credenciales del cliente de servicio (`SERVICE_CLIENT_ID`, `SERVICE_CLIENT_SECRET`,
`AUTH_TOKEN_URL`) las lee `ticketera_auth.load_service_client_config`.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass

from sales.domain.codigo_compra import CLAVE_DESARROLLO


class SettingsError(ValueError):
    """Una variable tiene un valor inválido. El mensaje nombra la variable."""


def _str(env: Mapping[str, str], name: str, default: str) -> str:
    raw = (env.get(name) or "").strip()
    return raw or default


def _url(env: Mapping[str, str], name: str, default: str) -> str:
    raw = _str(env, name, default)
    if not raw.startswith(("http://", "https://")):
        raise SettingsError(f"{name} debe ser una URL http:// o https:// (valor recibido: {raw!r})")
    return raw.rstrip("/")


def _positivo(env: Mapping[str, str], name: str, default: float) -> float:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = float(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un número mayor que 0 (valor recibido: {raw!r})") from None
    if not value > 0 or value == float("inf"):
        raise SettingsError(f"{name} debe ser un número mayor que 0 (valor recibido: {raw!r})")
    return value


def _owner(env: Mapping[str, str], name: str, default: str) -> str:
    raw = _str(env, name, default)
    if len(raw) > 64:
        raise SettingsError(f"{name} debe tener de 1 a 64 caracteres (valor recibido: {raw!r})")
    return raw


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "si", "sí"):
        return True
    if raw in ("0", "false", "no"):
        return False
    raise SettingsError(f"{name} debe ser true o false (valor recibido: {raw!r})")


def _entero_positivo(env: Mapping[str, str], name: str, default: int) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un entero mayor que 0 (valor recibido: {raw!r})") from None
    if value <= 0:
        raise SettingsError(f"{name} debe ser un entero mayor que 0 (valor recibido: {raw!r})")
    return value


# Owner de los eventos del listado de catalog hasta que catalog lo exponga (design D7 de
# etapa1-sales-eventos-catalog). Es el que usaba el evento demo.
OWNER_PROVISORIO_ID = "00000000-0000-4000-8000-000000000001"

# Clave de desarrollo del hash del código de verificación (design D3 de etapa2-sales-checkout-invitado).
# En producción no se acepta.
VERIFICACION_SECRET_DESARROLLO = "sales-verificacion-solo-desarrollo"
COMPRA_SECRET_DESARROLLO = CLAVE_DESARROLLO
COMPRA_SECRET_MINIMO = 32
ENTORNOS = ("desarrollo", "produccion")


def _entorno(env: Mapping[str, str], name: str, default: str) -> str:
    raw = _str(env, name, default).lower()
    if raw not in ENTORNOS:
        raise SettingsError(f"{name} debe ser desarrollo o produccion (valor recibido: {raw!r})")
    return raw


@dataclass(frozen=True)
class SalesSettings:
    database_url: str = "postgresql+psycopg://sales:sales@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"
    catalog_api_url: str = "http://catalog:8002"
    catalog_timeout_seconds: float = 5.0
    catalog_ui_url: str = "http://localhost:3002"
    # Sincronización desde el listado de catalog y datos provisorios (etapa1-sales-eventos-catalog).
    catalog_sync_intervalo_segundos: int = 60
    duracion_evento_horas: int = 3
    owner_provisorio_id: str = OWNER_PROVISORIO_ID
    # Reservas (design D3, D5, D6 y D11).
    reserva_ttl_minutos: int = 10
    reserva_job_intervalo_segundos: int = 5
    reserva_max_entradas: int = 10
    reserva_lock_espera_ms: int = 1000
    # Checkout y pagos (design D4, D9 y D16 de etapa1-sales-checkout).
    payments_api_url: str = "http://payments:8004"
    payments_timeout_seconds: float = 5.0
    sales_ui_url: str = "http://localhost:3003"
    pagos_consulta_intervalo_segundos: int = 15
    # Comprador invitado (design D2, D5 y D8 de etapa2-sales-reserva-invitado).
    invitado_token_ttl_horas: int = 24
    invitado_max_reservas_activas: int = 2
    invitado_reservas_por_ip: int = 10
    invitado_reservas_ventana_minutos: int = 10
    invitado_tokens_por_ip: int = 5
    invitado_tokens_ventana_minutos: int = 60
    # Atributos de la cookie del invitado, con los mismos nombres que identity.
    cookie_secure: bool = False
    cookie_domain: str | None = None
    # Compra de invitados (design D5 y D6 de etapa2-sales-checkout-invitado).
    entorno: str = "desarrollo"
    verificacion_email: bool = True
    verificacion_secret: str = VERIFICACION_SECRET_DESARROLLO
    notifications_api_url: str = "http://notifications:8005"
    notifications_timeout_seconds: float = 3.0
    # Compra confirmada y "Ver mi compra" (design D10 de etapa2-sales-compra-confirmada).
    compra_secret: str = COMPRA_SECRET_DESARROLLO
    confirmaciones_intervalo_segundos: int = 5
    mi_compra_intentos: int = 5
    mi_compra_ventana_minutos: int = 15
    identity_api_url: str = "http://identity:8001"
    # Caché de la disponibilidad en Redis (ADR-0003, etapa2-sales-cache-disponibilidad).
    cache_habilitada: bool = True
    cache_timeout_segundos: float = 0.5


def load_settings(env: Mapping[str, str] | None = None) -> SalesSettings:
    env = os.environ if env is None else env
    d = SalesSettings()
    s = SalesSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        catalog_api_url=_url(env, "CATALOG_API_URL", d.catalog_api_url),
        catalog_timeout_seconds=_positivo(env, "CATALOG_TIMEOUT_SECONDS", d.catalog_timeout_seconds),
        catalog_ui_url=_url(env, "CATALOG_UI_URL", d.catalog_ui_url),
        catalog_sync_intervalo_segundos=_entero_positivo(
            env, "CATALOG_SYNC_INTERVALO_SEGUNDOS", d.catalog_sync_intervalo_segundos
        ),
        duracion_evento_horas=_entero_positivo(env, "SALES_DURACION_EVENTO_HORAS", d.duracion_evento_horas),
        owner_provisorio_id=_owner(env, "SALES_OWNER_PROVISORIO_ID", d.owner_provisorio_id),
        reserva_ttl_minutos=_entero_positivo(env, "RESERVA_TTL_MINUTOS", d.reserva_ttl_minutos),
        reserva_job_intervalo_segundos=_entero_positivo(
            env, "RESERVA_JOB_INTERVALO_SEGUNDOS", d.reserva_job_intervalo_segundos
        ),
        reserva_max_entradas=_entero_positivo(env, "RESERVA_MAX_ENTRADAS", d.reserva_max_entradas),
        reserva_lock_espera_ms=_entero_positivo(env, "RESERVA_LOCK_ESPERA_MS", d.reserva_lock_espera_ms),
        payments_api_url=_url(env, "PAYMENTS_API_URL", d.payments_api_url),
        payments_timeout_seconds=_positivo(env, "PAYMENTS_TIMEOUT_SECONDS", d.payments_timeout_seconds),
        sales_ui_url=_url(env, "SALES_UI_URL", d.sales_ui_url),
        pagos_consulta_intervalo_segundos=_entero_positivo(
            env, "PAGOS_CONSULTA_INTERVALO_SEGUNDOS", d.pagos_consulta_intervalo_segundos
        ),
        invitado_token_ttl_horas=_entero_positivo(env, "INVITADO_TOKEN_TTL_HORAS", d.invitado_token_ttl_horas),
        invitado_max_reservas_activas=_entero_positivo(
            env, "INVITADO_MAX_RESERVAS_ACTIVAS", d.invitado_max_reservas_activas
        ),
        invitado_reservas_por_ip=_entero_positivo(env, "INVITADO_RESERVAS_POR_IP", d.invitado_reservas_por_ip),
        invitado_reservas_ventana_minutos=_entero_positivo(
            env, "INVITADO_RESERVAS_VENTANA_MINUTOS", d.invitado_reservas_ventana_minutos
        ),
        invitado_tokens_por_ip=_entero_positivo(env, "INVITADO_TOKENS_POR_IP", d.invitado_tokens_por_ip),
        invitado_tokens_ventana_minutos=_entero_positivo(
            env, "INVITADO_TOKENS_VENTANA_MINUTOS", d.invitado_tokens_ventana_minutos
        ),
        cookie_secure=_bool(env, "COOKIE_SECURE", d.cookie_secure),
        cookie_domain=(env.get("COOKIE_DOMAIN") or "").strip() or None,
        entorno=_entorno(env, "SALES_ENTORNO", d.entorno),
        verificacion_email=_bool(env, "SALES_VERIFICACION_EMAIL", d.verificacion_email),
        verificacion_secret=(env.get("SALES_VERIFICACION_SECRET") or "").strip() or d.verificacion_secret,
        notifications_api_url=_url(env, "NOTIFICATIONS_API_URL", d.notifications_api_url),
        notifications_timeout_seconds=_positivo(env, "NOTIFICATIONS_TIMEOUT_SECONDS", d.notifications_timeout_seconds),
        compra_secret=(env.get("SALES_COMPRA_SECRET") or "").strip() or d.compra_secret,
        confirmaciones_intervalo_segundos=_entero_positivo(
            env, "SALES_CONFIRMACIONES_INTERVALO_SEGUNDOS", d.confirmaciones_intervalo_segundos
        ),
        mi_compra_intentos=_entero_positivo(env, "SALES_MI_COMPRA_INTENTOS", d.mi_compra_intentos),
        mi_compra_ventana_minutos=_entero_positivo(env, "SALES_MI_COMPRA_VENTANA_MINUTOS", d.mi_compra_ventana_minutos),
        identity_api_url=_url(env, "IDENTITY_API_URL", d.identity_api_url),
        cache_habilitada=_bool(env, "SALES_CACHE_HABILITADA", d.cache_habilitada),
        cache_timeout_segundos=_positivo(env, "CACHE_TIMEOUT_SEGUNDOS", d.cache_timeout_segundos),
    )
    if s.entorno == "produccion":
        if not s.verificacion_email:
            raise SettingsError("SALES_VERIFICACION_EMAIL=false no se acepta con SALES_ENTORNO=produccion")
        if s.verificacion_secret == VERIFICACION_SECRET_DESARROLLO:
            raise SettingsError("SALES_VERIFICACION_SECRET debe definirse con SALES_ENTORNO=produccion")
        if s.compra_secret == COMPRA_SECRET_DESARROLLO:
            raise SettingsError("SALES_COMPRA_SECRET debe definirse con SALES_ENTORNO=produccion")
        if len(s.compra_secret) < COMPRA_SECRET_MINIMO:
            raise SettingsError(
                f"SALES_COMPRA_SECRET debe tener al menos {COMPRA_SECRET_MINIMO} caracteres en produccion"
            )
    return s
