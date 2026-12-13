"""Eventos de dominio de otros servicios y las reglas que los convierten en notificaciones.

Cada mensaje de un stream trae el envoltorio estándar del proyecto en campos planos: `event_id`,
`event_type`, `version`, `occurred_at`, `request_id` y `data` (JSON). Una `ReglaDeEvento` decide, para
un `(event_type, version)`, a quién se avisa, con qué plantilla y con qué parámetros. Sumar una
notificación nueva es agregar una regla (y su plantilla).

Cada regla declara qué usa de su plantilla (`UsoDePlantilla`: nombre, canal y variables). Así, la
modificación de una plantilla del sistema puede verificar que no rompe ninguna regla.
"""

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import datetime

from notifications.domain.canales import Canal
from notifications.domain.errores import EventoInvalido, VersionNoSoportada
from notifications.domain.plantillas import CORTESIA_EMITIDA


@dataclass(frozen=True)
class Envoltorio:
    event_id: str
    event_type: str
    version: int
    occurred_at: str
    request_id: str
    data: dict


def parsear_envoltorio(campos: Mapping[str, str]) -> Envoltorio:
    """Valida los campos del mensaje; lanza `EventoInvalido` con el motivo si no sirven."""
    faltan = [c for c in ("event_id", "event_type", "version", "data") if not (campos.get(c) or "").strip()]
    if faltan:
        raise EventoInvalido(f"faltan campos del envoltorio: {', '.join(faltan)}")
    try:
        version = int(campos["version"])
    except ValueError:
        raise EventoInvalido(f"version no es un entero: {campos['version']!r}") from None
    try:
        data = json.loads(campos["data"])
    except ValueError:
        raise EventoInvalido("data no es JSON válido") from None
    if not isinstance(data, dict):
        raise EventoInvalido("data no es un objeto JSON")
    return Envoltorio(
        event_id=campos["event_id"].strip(),
        event_type=campos["event_type"].strip(),
        version=version,
        occurred_at=campos.get("occurred_at") or "",
        request_id=campos.get("request_id") or "",
        data=data,
    )


@dataclass(frozen=True)
class AvisoAGenerar:
    user_id: str
    plantilla: str
    parametros: dict[str, str]
    canal: Canal = Canal.EMAIL


@dataclass(frozen=True)
class UsoDePlantilla:
    """Lo que una regla necesita de una plantilla: la variante de un canal y estas variables."""

    plantilla: str
    canal: Canal
    variables: frozenset[str]


@dataclass(frozen=True)
class ContextoReglas:
    """Datos del servicio que las reglas necesitan (por ejemplo, URLs de otras interfaces)."""

    identity_ui_url: str


Regla = Callable[[Envoltorio, ContextoReglas], AvisoAGenerar]


def _texto(data: dict, campo: str) -> str:
    valor = data.get(campo)
    if not isinstance(valor, str) or not valor.strip():
        raise EventoInvalido(f"falta {campo} en data")
    return valor.strip()


def formatear_inicio(iso: str) -> str:
    """`2026-12-01T21:00:00-03:00` → `01/12/2026 21:00`; si no es ISO 8601, lo deja como vino."""
    try:
        return datetime.fromisoformat(iso).strftime("%d/%m/%Y %H:%M")
    except ValueError:
        return iso


def regla_cortesia_emitida(evento: Envoltorio, contexto: ContextoReglas) -> AvisoAGenerar:
    """`sales.cortesia.emitida` v1 → aviso `cortesia-emitida` al invitado, sin secretos."""
    data = evento.data
    _texto(data, "entrada_id")
    _texto(data, "evento_id")
    return AvisoAGenerar(
        user_id=_texto(data, "user_id"),
        plantilla=CORTESIA_EMITIDA.nombre,
        parametros={
            "evento_nombre": _texto(data, "evento_nombre"),
            "inicio_evento": formatear_inicio(_texto(data, "inicio_evento")),
            "link_registro": f"{contexto.identity_ui_url.rstrip('/')}/completar-registro",
        },
    )


# (event_type, version) → regla; el stream de cada tipo de evento; y lo que cada regla usa de su plantilla.
REGLAS: dict[tuple[str, int], Regla] = {("sales.cortesia.emitida", 1): regla_cortesia_emitida}
STREAMS: dict[str, str] = {"sales.cortesia": "sales.cortesia.emitida"}
# Streams cuyo productor llega en la Etapa III: no se crean ni se leen hasta entonces (ADR-0004).
STREAMS_ETAPA_III: frozenset[str] = frozenset({"sales.cortesia"})
USOS: tuple[UsoDePlantilla, ...] = (
    UsoDePlantilla(
        CORTESIA_EMITIDA.nombre, Canal.EMAIL, frozenset({"evento_nombre", "inicio_evento", "link_registro"})
    ),
)


def usos_de(plantilla: str) -> list[UsoDePlantilla]:
    return [u for u in USOS if u.plantilla == plantilla]


def streams_con_regla(*, incluir_etapa_iii: bool = False) -> list[str]:
    """Los streams que el consumidor lee: los que tienen regla, sin los de la Etapa III salvo que se pidan."""
    return sorted(s for s in STREAMS if incluir_etapa_iii or s not in STREAMS_ETAPA_III)


def aplicar_regla(evento: Envoltorio, contexto: ContextoReglas) -> AvisoAGenerar | None:
    """La notificación a generar, o `None` si el tipo de evento no tiene regla.

    Lanza `VersionNoSoportada` si el tipo tiene regla pero no para esta versión, y `EventoInvalido`
    si los datos no alcanzan."""
    regla = REGLAS.get((evento.event_type, evento.version))
    if regla is not None:
        return regla(evento, contexto)
    if any(tipo == evento.event_type for tipo, _ in REGLAS):
        raise VersionNoSoportada(f"{evento.event_type} versión {evento.version} no soportada")
    return None
