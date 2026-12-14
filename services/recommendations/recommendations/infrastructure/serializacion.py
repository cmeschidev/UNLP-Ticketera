"""Serialización a JSON de lo que la caché guarda: candidatos y recomendaciones."""

from __future__ import annotations

import json
from datetime import datetime
from typing import Any

from recommendations.domain.eventos import EventoCandidato
from recommendations.domain.motor import Recomendacion


def _dt(valor: datetime) -> str:
    return valor.isoformat()


def _desde_dt(texto: str) -> datetime:
    return datetime.fromisoformat(texto)


def evento_a_dict(e: EventoCandidato) -> dict[str, Any]:
    return {
        "id": e.id,
        "nombre": e.nombre,
        "inicio": _dt(e.inicio),
        "inicio_venta": _dt(e.inicio_venta),
        "lugar": e.lugar,
        "ciudad": e.ciudad,
        "provincia": e.provincia,
        "tipo": e.tipo,
        "owner_id": e.owner_id,
        "precio_desde": e.precio_desde,
        "imagen_tile": e.imagen_tile,
    }


def evento_desde_dict(d: dict[str, Any]) -> EventoCandidato:
    return EventoCandidato(
        id=str(d["id"]),
        nombre=str(d["nombre"]),
        inicio=_desde_dt(str(d["inicio"])),
        inicio_venta=_desde_dt(str(d["inicio_venta"])),
        lugar=d.get("lugar"),
        ciudad=d.get("ciudad"),
        provincia=d.get("provincia"),
        tipo=d.get("tipo"),
        owner_id=d.get("owner_id"),
        precio_desde=d.get("precio_desde"),
        imagen_tile=d.get("imagen_tile"),
    )


def candidatos_a_json(eventos: list[EventoCandidato]) -> str:
    return json.dumps([evento_a_dict(e) for e in eventos], ensure_ascii=False)


def candidatos_desde_json(texto: str) -> list[EventoCandidato]:
    return [evento_desde_dict(d) for d in json.loads(texto)]


def recomendaciones_a_json(items: list[Recomendacion]) -> str:
    return json.dumps(
        [{"evento": evento_a_dict(r.evento), "puntaje": r.puntaje, "motivos": list(r.motivos)} for r in items],
        ensure_ascii=False,
    )


def recomendaciones_desde_json(texto: str) -> list[Recomendacion]:
    return [
        Recomendacion(
            evento=evento_desde_dict(d["evento"]),
            puntaje=float(d["puntaje"]),
            motivos=tuple(d.get("motivos") or ()),
        )
        for d in json.loads(texto)
    ]
