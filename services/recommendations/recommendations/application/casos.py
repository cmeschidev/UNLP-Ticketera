"""Casos de uso de recommendations: preferencias del usuario y registro de visualizaciones.

El `usuario_id` siempre llega del token (lo pasa la presentación desde el `Principal` de
identity): ningún caso de uso acepta un usuario desde el cuerpo de la solicitud.
"""

from dataclasses import dataclass
from datetime import timedelta

from recommendations.application.errores import DatosInvalidos
from recommendations.domain.errores import ErrorDeCampo, PreferenciaInvalida, VistaInvalida
from recommendations.domain.preferencias import DatosPreferencia, Preferencia, Vista
from recommendations.domain.puertos import CacheDeDatos, Reloj
from recommendations.infrastructure.sql import UnidadDeTrabajoFactory
from ticketera_logging import get_logger

log = get_logger("recommendations.casos")

VENTANA_ACTIVIDAD = timedelta(hours=24)


@dataclass(frozen=True)
class Dependencias:
    uow: UnidadDeTrabajoFactory
    reloj: Reloj
    retencion_vistas_dias: int = 30
    # Caché de resultados del motor (opcional): guardar preferencias o registrar una vista
    # nueva invalida los resultados del usuario; un fallo de caché ahí se ignora (manda el TTL).
    cache: CacheDeDatos | None = None


def _invalidar_resultados(cache: CacheDeDatos | None, usuario_id: str) -> None:
    if cache is None:
        return
    try:
        cache.borrar_con_patron(f"recommendations:cache:resultado:{usuario_id}:*")
    except Exception:  # noqa: BLE001 - la invalidación nunca rompe el pedido (ADR-0003)
        log.warning("invalidacion_de_cache_fallida", usuario_id=usuario_id)


class ObtenerPreferencias:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def ejecutar(self, usuario_id: str) -> Preferencia:
        with self.deps.uow() as uow:
            return uow.preferencias.por_usuario(usuario_id) or Preferencia.vacia(usuario_id)


class GuardarPreferencias:
    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def ejecutar(self, usuario_id: str, datos: DatosPreferencia) -> Preferencia:
        try:
            preferencia = Preferencia.nueva(usuario_id, datos)
        except PreferenciaInvalida as exc:
            raise DatosInvalidos("Preferencia inválida", exc.errores) from exc
        ahora = self.deps.reloj.ahora()
        with self.deps.uow() as uow:
            guardada = uow.preferencias.guardar(preferencia, ahora)
        _invalidar_resultados(self.deps.cache, usuario_id)
        return guardada


class RegistrarVista:
    """Registra la visualización deduplicando por (usuario, evento, minuto).

    Antes de insertar purga las vistas vencidas según la retención, así la tabla no crece
    sin una tarea aparte: cada `POST /vistas` paga un `DELETE` indexado y acotado.
    """

    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def ejecutar(self, usuario_id: str, evento_id: str) -> Vista:
        ahora = self.deps.reloj.ahora()
        try:
            vista = Vista.nueva(usuario_id, evento_id, ahora)
        except VistaInvalida as exc:
            raise DatosInvalidos(exc.mensaje, [ErrorDeCampo(exc.campo, exc.mensaje)]) from exc
        corte = ahora - timedelta(days=self.deps.retencion_vistas_dias)
        with self.deps.uow() as uow:
            uow.vistas.purgar_anteriores_a(corte)
            creada = uow.vistas.registrar(vista)
        if creada:
            # Una vista nueva cambia «porque viste» y la señal de vistas: invalidar.
            _invalidar_resultados(self.deps.cache, usuario_id)
        return vista


class VistasRecientes:
    """Actividad de las últimas 24 h del usuario (la consume el motor, en incrementos siguientes)."""

    def __init__(self, deps: Dependencias) -> None:
        self.deps = deps

    def ejecutar(self, usuario_id: str) -> list[Vista]:
        desde = self.deps.reloj.ahora() - VENTANA_ACTIVIDAD
        with self.deps.uow() as uow:
            return uow.vistas.recientes(usuario_id, desde)
