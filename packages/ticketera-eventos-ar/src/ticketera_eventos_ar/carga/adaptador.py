"""Convierte un evento del dataset al cuerpo de `POST /api/v1/owner/events` (`EventoGestionIn` de catalog)."""

from __future__ import annotations

from ticketera_eventos_ar.modelo import DIRECCION_MAX, LUGAR_MAX, ZONA, Evento


def direccion(evento: Evento) -> str:
    """'dirección, ciudad, provincia', sin repetir la ciudad si coincide con la provincia; hasta 200."""
    lu = evento.lugar
    partes = [lu.direccion, lu.ciudad] + ([lu.provincia] if lu.provincia != lu.ciudad else [])
    return ", ".join(p.strip() for p in partes if p.strip())[:DIRECCION_MAX].rstrip(" ,")


def adaptar(evento: Evento) -> dict:
    """Cuerpo JSON listo para catalog. `asientos_por_fila` va solo en los sectores numerados."""
    sectores = []
    for s in evento.sectores:
        sector = {"nombre": s.nombre, "es_numerado": s.es_numerado, "capacidad": s.capacidad, "precio": str(s.precio)}
        if s.es_numerado:
            sector["asientos_por_fila"] = s.asientos_por_fila
        sectores.append(sector)
    return {
        "nombre": evento.titulo,
        "descripcion": evento.descripcion,
        "lugar": evento.lugar.nombre[:LUGAR_MAX],
        "direccion": direccion(evento),
        "ciudad": evento.lugar.ciudad,
        "provincia": evento.lugar.provincia,
        "fecha_inicio": evento.fecha.isoformat(),
        "hora_inicio": evento.hora.strftime("%H:%M:%S"),
        "inicio_venta": evento.inicio_venta.astimezone(ZONA).isoformat(),
        "tipo": evento.genero.tipo_catalog,
        "sectores": sectores,
    }
