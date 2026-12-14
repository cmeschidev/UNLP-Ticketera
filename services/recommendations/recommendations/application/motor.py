"""Caso de uso del motor: reúne candidatos, ventas, perfil y contexto, y delega en el dominio.

- Catalog manda: si no responde (y no hay fallback reciente), `CatalogoNoDisponible` (503).
  Una pasada paginada por pedido (`ProveedorDeCandidatos`), reutilizada por las tres
  estrategias y por el perfil. La ventana hacia atrás llega hasta la compra más antigua del
  historial (acotada por `ventana_perfil_max_dias`): resolver la afinidad de compras viejas
  cuesta **una** pasada más grande, no una consulta por evento comprado.
- Sales degrada: si falla, se sigue sin historial ni popularidad y se avisa
  `sales_no_disponible`. Con usuario anónimo no se pide historial (no hay de quién).
- La zona explícita de la consulta manda sobre la guardada y acota la pasada de candidatos;
  la identidad sale del token.
- Caché de resultados por (usuario, zona efectiva, tipos guardados, contexto, estrategia,
  límite) con TTL corto. Solo se guardan respuestas completas: una degradada o parcial
  nunca se almacena como si fuera normal (se recalcula en el pedido siguiente).
"""

from __future__ import annotations

import asyncio
import hashlib
from dataclasses import dataclass
from datetime import timedelta

from recommendations.application.casos import VENTANA_ACTIVIDAD
from recommendations.domain.errores import VentasNoDisponibles
from recommendations.domain.eventos import CompraHistorial, EventoCandidato, ResultadoCandidatos
from recommendations.domain.motor import Pesos, ResultadoMotor, recomendar
from recommendations.domain.preferencias import Preferencia
from recommendations.domain.puertos import CacheDeDatos, ClienteVentas, ProveedorDeCandidatos, Reloj
from recommendations.infrastructure.serializacion import recomendaciones_a_json, recomendaciones_desde_json
from recommendations.infrastructure.sql import UnidadDeTrabajoFactory
from ticketera_logging import get_logger

log = get_logger("recommendations.motor")

AVISO_SALES = "sales_no_disponible"
AVISO_CATALOGO_PARCIAL = "catalogo_parcial"
AVISO_DESDE_CACHE = "candidatos_de_cache"
ESTRATEGIAS = ("populares_en_tu_zona", "recomendados_para_vos", "porque_viste")


@dataclass(frozen=True)
class DependenciasMotor:
    uow: UnidadDeTrabajoFactory
    reloj: Reloj
    proveedor: ProveedorDeCandidatos
    ventas: ClienteVentas
    pesos: Pesos = Pesos()
    ventana_perfil_dias: int = 90
    ventana_perfil_max_dias: int = 365
    maximo_candidatos: int = 500
    cache: CacheDeDatos | None = None
    cache_ttl_segundos: int = 60


def _clave_resultado(
    usuario_id: str | None,
    zona: tuple[str | None, str | None],
    tipos_guardados: tuple[str, ...],
    contexto_id: str | None,
    estrategia: str,
    limite: int,
) -> str:
    tipos_hash = hashlib.sha1(",".join(sorted(tipos_guardados)).encode()).hexdigest()[:8]
    zona_key = f"{(zona[0] or '-').casefold()}|{(zona[1] or '-').casefold()}"
    return (
        f"recommendations:cache:resultado:{usuario_id or 'anon'}:{zona_key}:{tipos_hash}:"
        f"{contexto_id or '-'}:{estrategia}:{limite}"
    )


class ObtenerRecomendaciones:
    def __init__(self, deps: DependenciasMotor) -> None:
        self.deps = deps

    async def _cache(self, fn, *args):
        if self.deps.cache is None:
            return None
        return await asyncio.to_thread(fn, *args)

    async def _leer_resultados_cacheados(self, claves: dict[str, str]) -> ResultadoMotor | None:
        if self.deps.cache is None:
            return None
        bloques = {}
        for estrategia, clave in claves.items():
            crudo = await self._cache(self.deps.cache.obtener, clave, "resultados")
            if crudo is None:
                return None
            try:
                bloques[estrategia] = recomendaciones_desde_json(crudo)
            except Exception:  # noqa: BLE001 - copia corrupta: se recalcula
                log.warning("cache_de_resultados_corrupta", estrategia=estrategia)
                return None
        return ResultadoMotor(
            populares=bloques["populares_en_tu_zona"],
            recomendados=bloques["recomendados_para_vos"],
            porque_viste=bloques["porque_viste"],
            avisos=(),
        )

    async def _guardar_resultados(self, claves: dict[str, str], resultado: ResultadoMotor) -> None:
        if self.deps.cache is None or resultado.avisos:
            return  # degradada o parcial: nunca se guarda como normal
        for estrategia, clave in claves.items():
            items = {
                "populares_en_tu_zona": resultado.populares,
                "recomendados_para_vos": resultado.recomendados,
                "porque_viste": resultado.porque_viste,
            }[estrategia]
            await self._cache(
                self.deps.cache.guardar, clave, recomendaciones_a_json(items), self.deps.cache_ttl_segundos
            )

    async def ejecutar(
        self,
        *,
        usuario_id: str | None,
        limite: int,
        provincia: str | None = None,
        ciudad: str | None = None,
        evento_contexto_id: str | None = None,
    ):
        deps = self.deps
        ahora = deps.reloj.ahora()

        preferencias: Preferencia | None = None
        vistas_resumen = []
        if usuario_id is not None:
            with deps.uow() as uow:
                preferencias = uow.preferencias.por_usuario(usuario_id)
                vistas_resumen = uow.vistas.recientes(usuario_id, ahora - VENTANA_ACTIVIDAD)

        zona_explicita = (provincia, ciudad) if (provincia or ciudad) else None
        if zona_explicita is not None:
            zona_fetch: tuple[str | None, str | None] = zona_explicita
        elif preferencias is not None:
            zona_fetch = (preferencias.provincia, preferencias.ciudad)
        else:
            zona_fetch = (None, None)

        tipos_guardados = tuple(preferencias.tipos) if preferencias else ()
        claves = {
            e: _clave_resultado(usuario_id, zona_fetch, tipos_guardados, evento_contexto_id, e, limite)
            for e in ESTRATEGIAS
        }
        cacheado = await self._leer_resultados_cacheados(claves)
        if cacheado is not None:
            log.info("recomendaciones_desde_cache", usuario_id=usuario_id)
            return cacheado

        # Historial primero: su compra más antigua estira la ventana de candidatos (una sola
        # pasada más grande), para resolver afinidad sin consultas por evento comprado.
        historial: list[CompraHistorial] | None = None
        vendidos: dict[str, int] | None = None
        avisos: list[str] = []
        sales_fallo = False
        try:
            if usuario_id is not None:
                historial = await deps.ventas.historial(usuario_id)
            vendidos = await deps.ventas.vendidos_por_evento()
        except VentasNoDisponibles:
            log.warning("sales_no_disponible", usuario_id=usuario_id)
            avisos.append(AVISO_SALES)
            sales_fallo = True
            historial, vendidos = None, None

        hoy = ahora.date()
        desde = hoy - timedelta(days=deps.ventana_perfil_dias)
        if historial:
            compra_antigua = min(c.ultima_compra.date() for c in historial) - timedelta(days=1)
            desde = max(min(desde, compra_antigua), hoy - timedelta(days=deps.ventana_perfil_max_dias))
        # Bucket semanal (lunes): sin esto, cada antigüedad de compra distinta fragmenta la
        # clave de candidatos en una entrada casi por usuario. El bucket solo adelanta el
        # inicio unos días (trae de más, nunca de menos).
        desde = desde - timedelta(days=desde.weekday())

        prov_fetch, ciudad_fetch = zona_fetch
        por_id: dict[str, EventoCandidato] = {}
        avisos_candidatos: list[str] = []

        async def traer(desde_, prov, ciudad) -> ResultadoCandidatos:
            r = await deps.proveedor.obtener_eventos(
                desde_, deps.maximo_candidatos, desde_futuro=hoy, provincia=prov, ciudad=ciudad
            )
            if r.parcial and not r.desde_cache:
                avisos_candidatos.append(AVISO_CATALOGO_PARCIAL)
            if r.desde_cache:
                avisos_candidatos.append(AVISO_DESDE_CACHE)
            for e in r.eventos:
                por_id.setdefault(e.id, e)
            return r

        await traer(desde, prov_fetch, ciudad_fetch)
        # Segunda pasada global (también cacheada) cuando la acotada por zona no alcanza:
        # - el contexto puede quedar fuera por el filtro de zona, o
        # - la zona no devuelve elegibles (p. ej. la ciudad guardada difiere en tildes de la
        #   del catálogo, o su venta aún no abrió): sin esto, las tres estrategias quedaban
        #   vacías en vez de degradar a la lista global que el motor ya contempla.
        hay_elegibles = any(e.inicio_venta <= ahora < e.inicio - timedelta(hours=1) for e in por_id.values())
        if (evento_contexto_id and evento_contexto_id not in por_id) or (
            not hay_elegibles and (prov_fetch or ciudad_fetch)
        ):
            await traer(desde, None, None)

        candidatos = list(por_id.values())
        vistos = [(por_id[v.evento_id], v.vista_en) for v in vistas_resumen if v.evento_id in por_id]
        contexto = por_id.get(evento_contexto_id) if evento_contexto_id else None

        resultado = recomendar(
            candidatos=candidatos,
            vendidos=vendidos,
            historial=historial,
            preferencias=preferencias,
            zona_explicita=zona_explicita,
            vistos=vistos,
            contexto=contexto,
            ahora=ahora,
            limite=limite,
            pesos=deps.pesos,
            avisos=tuple(avisos + avisos_candidatos),
        )
        await self._guardar_resultados(claves, resultado)
        log.info(
            "recomendaciones_calculadas",
            usuario_id=usuario_id,
            candidas=len(candidatos),
            populares=len(resultado.populares),
            recomendados=len(resultado.recomendados),
            porque_viste=len(resultado.porque_viste),
            avisos=list(resultado.avisos),
            sales_fallo=sales_fallo,
        )
        return resultado
