"""Motor de recomendación híbrido y determinista (sin ML): tres estrategias puntuables.

Cada estrategia combina señales normalizadas a [0, 1]; una señal **ausente** (sin datos para
ese usuario o servicio caído) no vale 0: se excluye y las demás se renormalizan. Los pesos viven
acá, en un solo lugar (`Pesos`), para ajustarlos sin tocar la lógica.

Señales:
- popularidad: vendidos del evento sobre el máximo entre los candidatos.
- proximidad temporal: 1 / (1 + días hasta el evento).
- localidad: ciudad elegida = 1; provincia elegida = 1 (o 0,6 si también hay ciudad y solo
  coincide la provincia); sin coincidencia = 0; sin zona elegida = ausente.
- afinidad de historial: participación (en entradas) de los eventos comprados con el mismo
  tipo / organizador / zona que el candidato. Solo cuentan las compras cuyo evento está en la
  ventana de candidatos ya traída (ver aplicación): el resto solo excluye por id.
- preferencias explícitas: tipo guardado y zona guardada (la zona de la consulta manda).
- visualizaciones recientes: participación de las vistas de 24 h con el mismo tipo, con
  decaimiento temporal (vida media 12 h dentro de la ventana: lo visto hace 24 h pesa 1/4).

La venta cierra 1 hora antes del inicio (misma regla que la disponibilidad de sales): un
evento que empieza en menos de 1 h ya no es elegible, aunque sea hoy. Si hay zona elegida y
ningún elegible cae en ella, «populares» cae a la lista global **avisando**
(`populares_fallback_global`).

Desempate determinista en las tres: puntaje desc, inicio asc, nombre (casefold) asc, id asc.
Los motivos se generan desde las señales que efectivamente aportaron (puntaje > 0).
"""

from __future__ import annotations

import unicodedata
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from recommendations.domain.eventos import CompraHistorial, EventoCandidato
from recommendations.domain.preferencias import Preferencia

ZONA_CIUDAD = 1.0
ZONA_PROVINCIA_SIN_CIUDAD = 1.0
ZONA_PROVINCIA_CON_CIUDAD = 0.6
CIERRE_VENTA_ANTICIPACION = timedelta(hours=1)
VIDA_MEDIA_VISTA = timedelta(hours=12)
AVISO_FALLBACK_GLOBAL = "populares_fallback_global"


def factor_vista(vista_en: datetime, ahora: datetime) -> float:
    """Peso de una visualización según su edad dentro de la ventana de 24 h (vida media 12 h)."""
    edad = (ahora - vista_en).total_seconds()
    if edad <= 0:
        return 1.0
    return 0.5 ** (edad / VIDA_MEDIA_VISTA.total_seconds())


@dataclass(frozen=True)
class Pesos:
    # Populares en tu zona
    populares_popularidad: float = 0.70
    populares_localidad: float = 0.20
    populares_proximidad: float = 0.10
    # Recomendados para vos
    recomendado_historial_tipo: float = 0.25
    recomendado_historial_organizador: float = 0.10
    recomendado_historial_zona: float = 0.15
    recomendado_preferencias_tipo: float = 0.15
    recomendado_preferencias_zona: float = 0.10
    recomendado_popularidad: float = 0.15
    recomendado_vistas_tipo: float = 0.10
    # Porque viste (similitud con cada semilla)
    parecido_tipo: float = 0.40
    parecido_localidad: float = 0.25
    parecido_lugar: float = 0.20
    parecido_organizador: float = 0.15


@dataclass(frozen=True)
class Recomendacion:
    evento: EventoCandidato
    puntaje: float
    motivos: tuple[str, ...] = ()


@dataclass(frozen=True)
class ResultadoMotor:
    populares: list[Recomendacion]
    recomendados: list[Recomendacion]
    porque_viste: list[Recomendacion]
    avisos: tuple[str, ...] = field(default_factory=tuple)


@dataclass(frozen=True)
class _Senal:
    peso: float
    valor: float | None  # None = ausente (no participa ni baja el puntaje)
    motivo: str | None = None


def _norm(texto: str | None) -> str:
    """Comparación de textos: sin mayúsculas ni tildes, espacios recortados (para puntuar)."""
    if texto is None:
        return ""
    plano = unicodedata.normalize("NFKD", texto.strip().casefold())
    return "".join(c for c in plano if not unicodedata.combining(c))


def _localidad(
    cand_ciudad: str | None, cand_provincia: str | None, ciudad_obj: str | None, provincia_obj: str | None
) -> float | None:
    if not ciudad_obj and not provincia_obj:
        return None
    if ciudad_obj and _norm(cand_ciudad) == _norm(ciudad_obj):
        return ZONA_CIUDAD
    if provincia_obj and _norm(cand_provincia) == _norm(provincia_obj):
        return ZONA_PROVINCIA_CON_CIUDAD if ciudad_obj else ZONA_PROVINCIA_SIN_CIUDAD
    return 0.0


def _proximidad(cand: EventoCandidato, ahora: datetime) -> float:
    dias = max(0.0, (cand.inicio - ahora).total_seconds() / 86400.0)
    return 1.0 / (1.0 + dias)


def _puntuar(senales: list[_Senal]) -> tuple[float, tuple[str, ...]]:
    disponibles = [s for s in senales if s.valor is not None]
    total = sum(s.peso for s in disponibles)
    if total <= 0:
        return 0.0, ()
    puntaje = sum(s.peso * (s.valor or 0.0) for s in disponibles) / total
    motivos = sorted(
        ((s.peso * (s.valor or 0.0), s.motivo) for s in disponibles if s.motivo and (s.valor or 0.0) > 0),
        key=lambda par: (-par[0], par[1] or ""),
    )
    return puntaje, tuple(m for _, m in motivos[:3] if m)


def _ordenar(recomendaciones: list[Recomendacion]) -> list[Recomendacion]:
    return sorted(
        recomendaciones,
        key=lambda r: (-r.puntaje, r.evento.inicio, r.evento.nombre.casefold(), r.evento.id),
    )


def recomendar(
    *,
    candidatos: list[EventoCandidato],
    vendidos: dict[str, int] | None,
    historial: list[CompraHistorial] | None,
    preferencias: Preferencia | None,
    zona_explicita: tuple[str | None, str | None] | None,
    vistos: list[tuple[EventoCandidato, datetime]],
    contexto: EventoCandidato | None,
    ahora: datetime,
    limite: int,
    pesos: Pesos = Pesos(),
    avisos: tuple[str, ...] = (),
) -> ResultadoMotor:
    """Puntúa los elegibles con las tres estrategias. Puro y determinista."""
    por_id = {c.id: c for c in candidatos}
    comprados = {c.evento_id for c in historial or ()}

    def elegible(c: EventoCandidato) -> bool:
        # Venta abierta: desde `inicio_venta` y hasta 1 h antes del inicio (ADR-0003).
        return c.inicio_venta <= ahora < c.inicio - CIERRE_VENTA_ANTICIPACION and c.id not in comprados

    elegibles = [c for c in candidatos if elegible(c)]

    # Zona objetivo: la explícita (provincia, ciudad) manda sobre la guardada.
    if zona_explicita is not None:
        zona_provincia, zona_ciudad = zona_explicita
    elif preferencias is not None:
        zona_provincia, zona_ciudad = preferencias.provincia, preferencias.ciudad
    else:
        zona_provincia, zona_ciudad = None, None
    hay_zona = bool(zona_ciudad or zona_provincia)

    max_vendidos = max(vendidos.values(), default=0) if vendidos else 0

    def popularidad(c: EventoCandidato) -> float | None:
        if vendidos is None:
            return None
        if max_vendidos <= 0:
            return 0.0
        return vendidos.get(c.id, 0) / max_vendidos

    def motivo_popularidad(c: EventoCandidato) -> str | None:
        if vendidos is None or vendidos.get(c.id, 0) <= 0:
            return None
        return f"{vendidos[c.id]} entradas vendidas"

    # Afinidades desde compras cuyos eventos están en la ventana traída.
    compras_en_ventana = [
        (por_id[c.evento_id], c.tickets) for c in historial or () if c.evento_id in por_id and c.tickets > 0
    ]
    total_compras = sum(t for _, t in compras_en_ventana)

    def participacion(clave) -> Counter[str]:
        cont: Counter[str] = Counter()
        for evento, tickets in compras_en_ventana:
            valor = clave(evento)
            if valor:
                cont[valor] += tickets
        return cont

    tipo_hist = participacion(lambda e: _norm(e.tipo) or None)
    owner_hist = participacion(lambda e: e.owner_id)
    ciudad_hist = participacion(lambda e: _norm(e.ciudad) or None)
    provincia_hist = participacion(lambda e: _norm(e.provincia) or None)

    def afinidad_historial_zona(c: EventoCandidato) -> float | None:
        if total_compras <= 0:
            return None
        if c.ciudad and ciudad_hist.get(_norm(c.ciudad)):
            return ciudad_hist[_norm(c.ciudad)] / total_compras
        if c.provincia and provincia_hist.get(_norm(c.provincia)):
            return 0.6 * provincia_hist[_norm(c.provincia)] / total_compras
        return 0.0

    tipos_vistos: Counter[str] = Counter()
    for evento_visto, vista_en in vistos:
        if evento_visto.tipo:
            tipos_vistos[_norm(evento_visto.tipo)] += factor_vista(vista_en, ahora)
    total_vistos = sum(tipos_vistos.values())

    def motivo_localidad(c: EventoCandidato, valor: float | None) -> str | None:
        if valor is None or valor <= 0:
            return None
        if zona_ciudad and _norm(c.ciudad) == _norm(zona_ciudad):
            return f"En {c.ciudad}, tu ciudad"
        return f"En {c.provincia}, tu zona" if c.provincia else None

    # --- Populares en tu zona -------------------------------------------------
    avisos_motor = list(avisos)
    en_zona = elegibles
    if hay_zona:
        filtrados = [c for c in elegibles if (_localidad(c.ciudad, c.provincia, zona_ciudad, zona_provincia) or 0) > 0]
        if filtrados:
            en_zona = filtrados
        else:
            avisos_motor.append(AVISO_FALLBACK_GLOBAL)
    populares = _ordenar(
        [
            Recomendacion(
                c,
                *_puntuar(
                    [
                        _Senal(pesos.populares_popularidad, popularidad(c), motivo_popularidad(c)),
                        _Senal(
                            pesos.populares_localidad,
                            _localidad(c.ciudad, c.provincia, zona_ciudad, zona_provincia),
                            motivo_localidad(c, _localidad(c.ciudad, c.provincia, zona_ciudad, zona_provincia)),
                        ),
                        _Senal(pesos.populares_proximidad, _proximidad(c, ahora)),
                    ]
                ),
            )
            for c in en_zona
        ]
    )[:limite]

    # --- Recomendados para vos ------------------------------------------------
    def puntaje_recomendado(c: EventoCandidato) -> Recomendacion:
        zona_guardada = _localidad(
            c.ciudad,
            c.provincia,
            preferencias.ciudad if preferencias else None,
            preferencias.provincia if preferencias else None,
        )
        senales = [
            _Senal(
                pesos.recomendado_historial_tipo,
                (tipo_hist.get(_norm(c.tipo), 0) / total_compras)
                if total_compras > 0 and c.tipo
                else (0.0 if total_compras > 0 else None),
                f"Tipo que ya compraste: {c.tipo}"
                if total_compras > 0 and c.tipo and tipo_hist.get(_norm(c.tipo))
                else None,
            ),
            _Senal(
                pesos.recomendado_historial_organizador,
                (owner_hist.get(c.owner_id, 0) / total_compras)
                if total_compras > 0 and c.owner_id
                else (0.0 if total_compras > 0 else None),
                "De un organizador del que ya compraste"
                if total_compras > 0 and c.owner_id and owner_hist.get(c.owner_id)
                else None,
            ),
            _Senal(
                pesos.recomendado_historial_zona,
                afinidad_historial_zona(c),
                "En una zona donde ya compraste"
                if total_compras > 0 and afinidad_historial_zona(c) not in (None, 0.0)
                else None,
            ),
            _Senal(
                pesos.recomendado_preferencias_tipo,
                (1.0 if c.tipo in (preferencias.tipos if preferencias else ()) else 0.0)
                if preferencias and preferencias.tipos
                else None,
                f"Tipo que preferiste: {c.tipo}" if preferencias and c.tipo in preferencias.tipos else None,
            ),
            _Senal(
                pesos.recomendado_preferencias_zona,
                zona_guardada,
                motivo_localidad(c, zona_guardada) if zona_explicita is None else None,
            ),
            _Senal(pesos.recomendado_popularidad, popularidad(c), motivo_popularidad(c)),
            _Senal(
                pesos.recomendado_vistas_tipo,
                (tipos_vistos.get(_norm(c.tipo), 0) / total_vistos)
                if total_vistos > 0 and c.tipo
                else (0.0 if total_vistos > 0 else None),
                f"Tipo de lo que miraste hace poco: {c.tipo}"
                if total_vistos > 0 and c.tipo and tipos_vistos.get(_norm(c.tipo))
                else None,
            ),
        ]
        puntaje, motivos = _puntuar(senales)
        return Recomendacion(c, puntaje, motivos)

    recomendados = _ordenar([puntaje_recomendado(c) for c in elegibles])[:limite]

    # --- Porque viste ----------------------------------------------------------
    # Semillas: el contexto explícito (peso 1) o las vistas de 24 h (peso con decaimiento).
    semillas: list[tuple[EventoCandidato, float]] = (
        [(contexto, 1.0)] if contexto is not None else [(v, factor_vista(en, ahora)) for v, en in vistos]
    )
    porque: list[Recomendacion] = []
    if semillas:
        ids_semilla = {s.id for s, _ in semillas}
        factor_max = max(f for _, f in semillas) or 1.0

        def similitud(c: EventoCandidato) -> Recomendacion:
            mejor: tuple[float, tuple[str, ...], EventoCandidato] | None = None
            for sem, factor in semillas:
                loc_sem = _localidad(c.ciudad, c.provincia, sem.ciudad, sem.provincia)
                senales = [
                    _Senal(
                        pesos.parecido_tipo,
                        (1.0 if c.tipo and sem.tipo and _norm(c.tipo) == _norm(sem.tipo) else 0.0)
                        if c.tipo and sem.tipo
                        else None,
                    ),
                    _Senal(pesos.parecido_localidad, loc_sem),
                    _Senal(
                        pesos.parecido_lugar,
                        (1.0 if c.lugar and sem.lugar and _norm(c.lugar) == _norm(sem.lugar) else 0.0)
                        if c.lugar and sem.lugar
                        else None,
                    ),
                    _Senal(
                        pesos.parecido_organizador,
                        (1.0 if c.owner_id and sem.owner_id and c.owner_id == sem.owner_id else 0.0)
                        if c.owner_id and sem.owner_id
                        else None,
                    ),
                ]
                puntaje_bruto, _ = _puntuar(senales)
                puntaje = puntaje_bruto * factor / factor_max
                atributos: list[str] = []
                if sem.tipo and c.tipo and _norm(c.tipo) == _norm(sem.tipo):
                    atributos.append(f"mismo tipo ({c.tipo})")
                if loc_sem:
                    atributos.append("misma zona")
                if sem.lugar and c.lugar and _norm(c.lugar) == _norm(sem.lugar):
                    atributos.append("mismo lugar")
                if sem.owner_id and c.owner_id and sem.owner_id == c.owner_id:
                    atributos.append("mismo organizador")
                motivo = (f"Similar a «{sem.nombre}»: " + ", ".join(atributos),) if atributos else ()
                if mejor is None or puntaje > mejor[0]:
                    mejor = (puntaje, motivo, sem)
            assert mejor is not None
            return Recomendacion(c, mejor[0], mejor[1])

        porque = _ordenar([similitud(c) for c in elegibles if c.id not in ids_semilla])[:limite]

    return ResultadoMotor(
        populares=populares, recomendados=recomendados, porque_viste=porque, avisos=tuple(avisos_motor)
    )
