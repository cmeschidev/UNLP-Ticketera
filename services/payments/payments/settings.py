"""Configuración de payments por variables de entorno (valores por defecto para el compose local).

Un valor inválido hace fallar el arranque con un `SettingsError` que nombra la variable.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation

GATEWAYS = ("mercadopago", "modo")
DEFAULT_ORIGINS = frozenset(f"http://localhost:{port}" for port in range(3001, 3010))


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


def _int(env: Mapping[str, str], name: str, default: int, *, minimo: int = 1) -> int:
    raw = (env.get(name) or "").strip()
    if not raw:
        return default
    try:
        value = int(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un entero mayor o igual que {minimo} (valor recibido: {raw!r})") from None
    if value < minimo:
        raise SettingsError(f"{name} debe ser un entero mayor o igual que {minimo} (valor recibido: {raw!r})")
    return value


def _decimal(env: Mapping[str, str], name: str, default: str, *, maximo: Decimal | None = None) -> Decimal:
    raw = (env.get(name) or "").strip() or default
    try:
        value = Decimal(raw)
    except InvalidOperation:
        raise SettingsError(f"{name} debe ser un número (valor recibido: {raw!r})") from None
    if not value.is_finite() or value < 0 or (maximo is not None and value > maximo):
        rango = f"entre 0 y {maximo}" if maximo is not None else "mayor o igual que 0"
        raise SettingsError(f"{name} debe ser un número {rango} (valor recibido: {raw!r})")
    if value.as_tuple().exponent < -2:
        raise SettingsError(f"{name} admite hasta 2 decimales (valor recibido: {raw!r})")
    return value


def _ratio(env: Mapping[str, str], name: str) -> float:
    raw = (env.get(name) or "").strip()
    if not raw:
        return 0.0
    try:
        value = float(raw)
    except ValueError:
        raise SettingsError(f"{name} debe ser un número entre 0 y 1 (valor recibido: {raw!r})") from None
    if not 0 <= value <= 1:
        raise SettingsError(f"{name} debe ser un número entre 0 y 1 (valor recibido: {raw!r})")
    return value


def _bool(env: Mapping[str, str], name: str, default: bool) -> bool:
    raw = (env.get(name) or "").strip().lower()
    if not raw:
        return default
    if raw in ("1", "true", "yes", "si", "sí"):
        return True
    if raw in ("0", "false", "no"):
        return False
    raise SettingsError(f"{name} debe ser true o false (valor recibido: {raw!r})")


def _origins(env: Mapping[str, str], name: str) -> frozenset[str]:
    raw = (env.get(name) or "").strip()
    if not raw:
        return DEFAULT_ORIGINS
    origins = frozenset(o.strip().rstrip("/") for o in raw.split(",") if o.strip())
    for origin in origins:
        if not origin.startswith(("http://", "https://")):
            raise SettingsError(
                f"{name} debe ser una lista de orígenes http(s) separados por comas (valor inválido: {origin!r})"
            )
    return origins


@dataclass(frozen=True)
class FallasGateway:
    """Fallas iniciales de un gateway simulado (luego se cambian en caliente desde el simulador)."""

    caido: bool = False
    latencia_ms: int = 0
    tasa_error: float = 0.0
    perder_webhooks: bool = False


DEFAULT_CHECKOUT_TOKEN_SECRET = "dev-checkout-token-secret-change-me-0123456789"
MIN_CHECKOUT_TOKEN_SECRET = 32


def _default_secrets() -> dict[str, str]:
    return {g: f"dev-{g}-webhook-secret-change-me" for g in GATEWAYS}


def _default_fallas() -> dict[str, FallasGateway]:
    return {g: FallasGateway() for g in GATEWAYS}


@dataclass(frozen=True)
class PaymentsSettings:
    database_url: str = "postgresql+psycopg://payments:payments@db:5432/ticketera"
    redis_url: str = "redis://redis:6379/0"
    comision_porcentaje: Decimal = Decimal("10")
    comision_fija: Decimal = Decimal("0")
    dias_retencion: int = 7
    vencimiento_minutos: int = 15
    return_url_origins: frozenset[str] = DEFAULT_ORIGINS
    public_ui_url: str = "http://localhost:3004"
    # La API de payments vista desde el propio contenedor (gateways simulados, webhooks y simulador).
    api_interna_url: str = "http://localhost:8004"
    webhook_secrets: dict[str, str] = field(default_factory=_default_secrets, repr=False)
    # Firma el token de checkout de los compradores invitados (HMAC). Cambiarlo corta los checkouts abiertos.
    checkout_token_secret: str = field(default=DEFAULT_CHECKOUT_TOKEN_SECRET, repr=False)
    fallas_iniciales: dict[str, FallasGateway] = field(default_factory=_default_fallas)
    simulador: bool = False
    intervalo_liberacion_segundos: int = 300
    intervalo_conciliacion_segundos: int = 60
    intervalo_vencimiento_segundos: int = 30


def load_settings(env: Mapping[str, str] | None = None) -> PaymentsSettings:
    env = os.environ if env is None else env
    d = PaymentsSettings()
    secrets = {}
    fallas = {}
    for g in GATEWAYS:
        p = f"FAKE_GW_{g.upper()}"
        secret = _str(env, f"{p}_WEBHOOK_SECRET", d.webhook_secrets[g])
        if len(secret) < 16:
            raise SettingsError(f"{p}_WEBHOOK_SECRET debe tener al menos 16 caracteres")
        secrets[g] = secret
        fallas[g] = FallasGateway(
            caido=_bool(env, f"{p}_CAIDO", False),
            latencia_ms=_int(env, f"{p}_LATENCIA_MS", 0, minimo=0),
            tasa_error=_ratio(env, f"{p}_TASA_ERROR"),
            perder_webhooks=_bool(env, f"{p}_PERDER_WEBHOOKS", False),
        )
    checkout_secret = _str(env, "PAYMENTS_CHECKOUT_TOKEN_SECRET", d.checkout_token_secret)
    if len(checkout_secret) < MIN_CHECKOUT_TOKEN_SECRET:
        raise SettingsError(
            f"PAYMENTS_CHECKOUT_TOKEN_SECRET debe tener al menos {MIN_CHECKOUT_TOKEN_SECRET} caracteres"
        )
    return PaymentsSettings(
        database_url=_str(env, "DATABASE_URL", d.database_url),
        redis_url=_str(env, "REDIS_URL", d.redis_url),
        comision_porcentaje=_decimal(env, "PAYMENTS_COMISION_PORCENTAJE", "10", maximo=Decimal("100")),
        comision_fija=_decimal(env, "PAYMENTS_COMISION_FIJA", "0"),
        dias_retencion=_int(env, "PAYMENTS_DIAS_RETENCION", d.dias_retencion, minimo=0),
        vencimiento_minutos=_int(env, "PAYMENTS_VENCIMIENTO_MINUTOS", d.vencimiento_minutos),
        return_url_origins=_origins(env, "PAYMENTS_RETURN_URL_ORIGINS"),
        public_ui_url=_url(env, "PAYMENTS_PUBLIC_UI_URL", d.public_ui_url),
        api_interna_url=_url(env, "PAYMENTS_API_INTERNA_URL", d.api_interna_url),
        webhook_secrets=secrets,
        checkout_token_secret=checkout_secret,
        fallas_iniciales=fallas,
        simulador=_bool(env, "PAYMENTS_SIMULADOR", d.simulador),
        intervalo_liberacion_segundos=_int(
            env, "PAYMENTS_INTERVALO_LIBERACION_SEGUNDOS", d.intervalo_liberacion_segundos
        ),
        intervalo_conciliacion_segundos=_int(
            env, "PAYMENTS_INTERVALO_CONCILIACION_SEGUNDOS", d.intervalo_conciliacion_segundos
        ),
        intervalo_vencimiento_segundos=_int(
            env, "PAYMENTS_INTERVALO_VENCIMIENTO_SEGUNDOS", d.intervalo_vencimiento_segundos
        ),
    )
