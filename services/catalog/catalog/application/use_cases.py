"""Casos de uso de `catalog`: orquestan el dominio a través de los puertos.

La autorización se repite aquí, además de en la API y en las páginas: cualquier llamada interna
(tareas o componentes Reflex) pasa por el `Principal` autenticado. El
alcance `None` solo se construye desde un `admin` verificado; el propietario nunca proviene del
request. Las excepciones de dominio y `CatalogoNoDisponible` se propagan sin envolver para que la
presentación elija el código HTTP.

`page` y `size` se normalizan como protección para llamadas internas; la API hará validación
estricta con FastAPI en su bloque.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace
from datetime import date, datetime

from catalog.application.alcance_owner import (
    alcance_para_gestion,
    es_event_owner,
    owner_id_para_alta,
    owner_id_para_listado,
)
from catalog.application.errors import FiltroInvalido, SinPermiso
from catalog.domain.errors import EventoNoEncontrado, EventoYaPublicado
from catalog.domain.evento import ZONA_REFERENCIA, DatosEdicionEvento, Evento
from catalog.domain.repositories import FiltroEventos, RepositorioEventos, ResultadoPublicacion
from catalog.domain.sector import DatosSector
from ticketera_auth import Principal

PAGINA_POR_DEFECTO = 1
TAMANIO_POR_DEFECTO = 20
TAMANIO_MAXIMO_PAGINA = 100
TEXTO_BUSQUEDA_MAX = 100


@dataclass(frozen=True)
class ResultadoListado:
    """Página de entidades del dominio con la paginación ya normalizada.

    No es un DTO: la presentación construirá su esquema directamente desde estos `Evento`.
    """

    eventos: Sequence[Evento]
    page: int
    size: int
    total: int


def _normalizar_paginacion(page: int, size: int) -> tuple[int, int]:
    return max(1, page), min(max(1, size), TAMANIO_MAXIMO_PAGINA)


def _puede_gestionar_sectores(principal: Principal, evento: Evento) -> bool:
    """Solo el dueño `event_owner` del evento gestiona sectores; un admin ajeno recibe 403."""
    return es_event_owner(principal) and evento.owner_id == principal.user_id


def _datos_guardados(evento: Evento) -> DatosEdicionEvento:
    """Copia los campos ya validados y normalizados por el agregado, no los del request."""
    return DatosEdicionEvento(
        nombre=evento.nombre,
        descripcion=evento.descripcion,
        lugar=evento.lugar,
        direccion=evento.direccion,
        fecha_inicio=evento.fecha_inicio,
        hora_inicio=evento.hora_inicio,
        inicio_venta=evento.inicio_venta,
        tipo=evento.tipo,
        fecha_fin=evento.fecha_fin,
        hora_fin=evento.hora_fin,
    )


def filtro_de_busqueda(texto: str | None, desde: date | None, hasta: date | None) -> FiltroEventos | None:
    """Valida la búsqueda del listado público; `None` si no hay nada que filtrar."""
    texto = texto.strip() if isinstance(texto, str) else None
    if texto and len(texto) > TEXTO_BUSQUEDA_MAX:
        raise FiltroInvalido("q", f"La búsqueda no puede superar {TEXTO_BUSQUEDA_MAX} caracteres")
    if desde is not None and hasta is not None and desde > hasta:
        raise FiltroInvalido("desde", "La fecha desde no puede ser posterior a la fecha hasta")
    if not texto and desde is None and hasta is None:
        return None
    return FiltroEventos(texto=texto or None, desde=desde, hasta=hasta)


class ListarEventos:
    """Devuelve una página de eventos publicados que cumplen la búsqueda, y su total."""

    def __init__(self, repositorio: RepositorioEventos) -> None:
        self.repositorio = repositorio

    def __call__(
        self,
        *,
        page: int = PAGINA_POR_DEFECTO,
        size: int = TAMANIO_POR_DEFECTO,
        texto: str | None = None,
        desde: date | None = None,
        hasta: date | None = None,
    ) -> ResultadoListado:
        page, size = _normalizar_paginacion(page, size)
        filtro = filtro_de_busqueda(texto, desde, hasta)
        if filtro is None:
            eventos, total = self.repositorio.listar_publicados(page, size)
        else:
            eventos, total = self.repositorio.listar_publicados(page, size, filtro)
        return ResultadoListado(eventos=eventos, page=page, size=size, total=total)


class CrearEvento:
    """Crea un borrador completo propiedad del `event_owner` autenticado."""

    def __init__(self, repositorio: RepositorioEventos) -> None:
        self.repositorio = repositorio

    def __call__(
        self,
        principal: Principal,
        datos: DatosEdicionEvento,
        sectores: Sequence[DatosSector] | None = None,
    ) -> Evento:
        evento = Evento.crear_borrador(
            nombre=datos.nombre,
            descripcion=datos.descripcion,
            lugar=datos.lugar,
            direccion=datos.direccion,
            fecha_inicio=datos.fecha_inicio,
            hora_inicio=datos.hora_inicio,
            inicio_venta=datos.inicio_venta,
            owner_id=owner_id_para_alta(principal),
            tipo=datos.tipo,
            sectores=sectores,
            fecha_fin=datos.fecha_fin,
            hora_fin=datos.hora_fin,
        )
        self.repositorio.agregar(evento)
        return evento


class ListarEventosPropios:
    """Devuelve borradores y publicados de un único `event_owner`, nunca un listado global."""

    def __init__(self, repositorio: RepositorioEventos) -> None:
        self.repositorio = repositorio

    def __call__(
        self,
        principal: Principal,
        *,
        page: int = PAGINA_POR_DEFECTO,
        size: int = TAMANIO_POR_DEFECTO,
    ) -> ResultadoListado:
        owner_id = owner_id_para_listado(principal)
        page, size = _normalizar_paginacion(page, size)
        eventos, total = self.repositorio.listar_por_owner(owner_id, page, size)
        return ResultadoListado(eventos=eventos, page=page, size=size, total=total)


class ObtenerEvento:
    """Detalle de un evento visible para el principal: propio, o cualquiera si es `admin`."""

    def __init__(self, repositorio: RepositorioEventos) -> None:
        self.repositorio = repositorio

    def __call__(self, principal: Principal, evento_id: str) -> Evento:
        evento = self.repositorio.obtener_por_id(evento_id, alcance_para_gestion(principal))
        if evento is None:
            raise EventoNoEncontrado()
        return evento


class ObtenerEventoPublicado:
    """Consulta entre servicios de un evento publicado por id (`GET /api/v1/events/{evento_id}`).

    No recibe `Principal` de gestión: la autorización (`catalog:reader` de servicio o `admin`
    usuario) ya se exigió en la presentación, y acá no hay alcance de propietario que aplicar.
    El repositorio solo devuelve publicados, así un borrador responde igual que un inexistente.
    """

    def __init__(self, repositorio: RepositorioEventos) -> None:
        self.repositorio = repositorio

    def __call__(self, evento_id: str) -> Evento:
        evento = self.repositorio.obtener_publicado_por_id(evento_id)
        if evento is None:
            raise EventoNoEncontrado()
        return evento


class EditarEvento:
    """Edita solo borradores, sin tocar `id`, `owner_id` ni estado."""

    def __init__(self, repositorio: RepositorioEventos) -> None:
        self.repositorio = repositorio

    def __call__(
        self,
        principal: Principal,
        evento_id: str,
        datos: DatosEdicionEvento,
        sectores: Sequence[DatosSector] | None = None,
        *,
        conservar_fin: bool = False,
    ) -> Evento:
        alcance = alcance_para_gestion(principal)
        evento = self.repositorio.obtener_por_id(evento_id, alcance)
        if evento is None:
            raise EventoNoEncontrado()
        if sectores is not None and not _puede_gestionar_sectores(principal, evento):
            raise SinPermiso()
        if conservar_fin:
            # Un cliente anterior a `fecha_fin`/`hora_fin` no los envía: se conserva el fin
            # guardado, validado contra el inicio nuevo por el agregado. Enviar ambos en
            # `null` explícito sí lo quita.
            datos = replace(datos, fecha_fin=evento.fecha_fin, hora_fin=evento.hora_fin)

        # El agregado valida y normaliza primero; la UPDATE recibe esos valores, no los crudos.
        evento.editar_basico(datos)
        nuevos_sectores = None
        if sectores is not None:
            evento.reemplazar_sectores(sectores)
            nuevos_sectores = evento.sectores
        if not self.repositorio.editar(
            evento_id,
            alcance,
            _datos_guardados(evento),
            sectores=nuevos_sectores,
        ):
            raise EventoYaPublicado()

        guardado = self.repositorio.obtener_por_id(evento_id, alcance)
        if guardado is None:
            raise EventoNoEncontrado()
        return guardado


class PublicarEvento:
    """Publica un borrador con validación y escritura en la misma transacción.

    El repositorio bloquea la fila, ejecuta `validar` dentro del lock y confirma con una UPDATE
    condicional. El reloj se inyecta para hacer deterministas las pruebas de límites horarios.
    """

    def __init__(
        self,
        repositorio: RepositorioEventos,
        *,
        reloj: Callable[[], datetime] | None = None,
    ) -> None:
        self.repositorio = repositorio
        self.reloj = reloj or (lambda: datetime.now(ZONA_REFERENCIA))

    def __call__(self, principal: Principal, evento_id: str) -> Evento:
        alcance = alcance_para_gestion(principal)
        ahora = self.reloj()

        def validar(evento: Evento) -> None:
            evento.validar_publicacion(ahora=ahora)

        resultado = self.repositorio.publicar_atomico(evento_id, alcance, validar=validar)
        if resultado is ResultadoPublicacion.NO_ENCONTRADO:
            raise EventoNoEncontrado()
        if resultado is ResultadoPublicacion.YA_PUBLICADO:
            raise EventoYaPublicado()

        publicado = self.repositorio.obtener_por_id(evento_id, alcance)
        if publicado is None:
            raise EventoNoEncontrado()
        return publicado
