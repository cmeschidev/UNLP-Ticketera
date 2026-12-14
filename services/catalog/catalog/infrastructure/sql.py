"""Repositorio SQL de eventos del catálogo (PostgreSQL, schema `catalog`).

La consulta de publicados es de solo lectura y usa `COUNT` más un `SELECT` con `LIMIT/OFFSET`
enlazados, orden por `fecha_inicio` e `id`, y una segunda consulta para los sectores de la página.
Los sectores se agrupan en memoria porque el agregado `Evento` los expone como entidades locales.

La gestión agrega lectura por id, listado por propietario e inserción, más dos UPDATE condicionales
que solo afectan borradores. Todas las sentencias usan parámetros enlazados, incluido el filtro
`(:owner_id IS NULL OR owner_id = :owner_id)`. El repositorio recibe ese filtro ya decidido: no
interpreta roles. `publicar_atomico` bloquea la fila, ejecuta la validación del dominio dentro de la
misma transacción y confirma con la UPDATE condicional, cerrando la ventana entre validar y escribir.

El listado público acepta un `FiltroEventos`: el texto va como patrón `ILIKE` enlazado, con sus
comodines escapados, sobre el nombre o el lugar, y el rango de fechas es inclusivo.

Los fallos identificables de conexión/timeout se traducen a `CatalogoNoDisponible`; cualquier otro
error se propaga para que se trate como fallo inesperado.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence

from sqlalchemy import (
    ColumnElement,
    Engine,
    String,
    and_,
    bindparam,
    delete,
    false,
    func,
    insert,
    or_,
    select,
    true,
    update,
)
from sqlalchemy.exc import InterfaceError, OperationalError, TimeoutError
from sqlalchemy.orm import Session
from sqlalchemy.sql import Select, Update

from catalog.application.errors import CatalogoNoDisponible
from catalog.domain.errors import SectorDuplicado, SectorNoPertenece
from catalog.domain.evento import DatosEdicionEvento, Evento
from catalog.domain.repositories import FiltroEventos, ResultadoPublicacion
from catalog.domain.sector import Sector
from catalog.infrastructure.models import AsientoRow, EventoRow, SectorRow

FALLOS_CONEXION = (InterfaceError, OperationalError, TimeoutError)


def escapar_comodines(texto: str) -> str:
    r"""Escapa `\`, `%` y `_` para que la búsqueda trate el texto como literal en `ILIKE`."""
    return texto.replace("\\", "\\\\").replace("%", r"\%").replace("_", r"\_")


class RepositorioEventosSQL:
    """Implementación SQL del puerto `RepositorioEventos`."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine

    @staticmethod
    def _filtro_owner(owner_id: str | None) -> ColumnElement[bool]:
        """Filtro parametrizado: `None` habilita el alcance global autorizado por el caso de uso."""
        propietario = bindparam("owner_id", value=owner_id, type_=String(64))
        return or_(propietario.is_(None), EventoRow.owner_id == propietario)

    @staticmethod
    def _filtro_publicados(filtro: FiltroEventos | None) -> ColumnElement[bool]:
        """Publicados y, si hay filtro, texto en nombre o lugar y rango de fechas, todo enlazado."""
        condiciones: list[ColumnElement[bool]] = [EventoRow.publicado == true()]
        if filtro is not None and filtro.texto:
            patron = "%" + escapar_comodines(filtro.texto) + "%"
            condiciones.append(
                or_(
                    EventoRow.nombre.ilike(patron, escape="\\"),
                    EventoRow.lugar.ilike(patron, escape="\\"),
                )
            )
        if filtro is not None and filtro.desde is not None:
            condiciones.append(EventoRow.fecha_inicio >= filtro.desde)
        if filtro is not None and filtro.hasta is not None:
            condiciones.append(EventoRow.fecha_inicio <= filtro.hasta)
        if filtro is not None and filtro.provincia:
            condiciones.append(func.lower(func.trim(EventoRow.provincia)) == filtro.provincia.lower())
        if filtro is not None and filtro.ciudad:
            condiciones.append(func.lower(func.trim(EventoRow.ciudad)) == filtro.ciudad.lower())
        if filtro is not None and filtro.tipo:
            condiciones.append(EventoRow.tipo == filtro.tipo)
        return and_(*condiciones)

    @staticmethod
    def _consulta_total(filtro: FiltroEventos | None = None) -> Select:
        return select(func.count()).select_from(EventoRow).where(RepositorioEventosSQL._filtro_publicados(filtro))

    @staticmethod
    def _consulta_pagina(size: int, offset: int, filtro: FiltroEventos | None = None) -> Select:
        return (
            select(EventoRow)
            .where(RepositorioEventosSQL._filtro_publicados(filtro))
            .order_by(EventoRow.fecha_inicio, EventoRow.id)
            .limit(size)
            .offset(offset)
        )

    @staticmethod
    def _consulta_total_owner(owner_id: str | None) -> Select:
        return select(func.count()).select_from(EventoRow).where(RepositorioEventosSQL._filtro_owner(owner_id))

    @staticmethod
    def _consulta_pagina_owner(owner_id: str | None, size: int, offset: int) -> Select:
        return (
            select(EventoRow)
            .where(RepositorioEventosSQL._filtro_owner(owner_id))
            .order_by(EventoRow.publicado.asc(), EventoRow.fecha_inicio, EventoRow.id)
            .limit(size)
            .offset(offset)
        )

    @staticmethod
    def _consulta_por_id(evento_id: str, owner_id: str | None) -> Select:
        return select(EventoRow).where(EventoRow.id == evento_id, RepositorioEventosSQL._filtro_owner(owner_id))

    @staticmethod
    def _consulta_publicado_por_id(evento_id: str) -> Select:
        return select(EventoRow).where(EventoRow.id == evento_id, EventoRow.publicado == true())

    @staticmethod
    def _valores_evento(evento: Evento) -> dict[str, object]:
        return {
            "id": evento.id,
            "nombre": evento.nombre,
            "descripcion": evento.descripcion,
            "fecha_inicio": evento.fecha_inicio,
            "hora_inicio": evento.hora_inicio,
            "fecha_fin": evento.fecha_fin,
            "hora_fin": evento.hora_fin,
            "lugar": evento.lugar,
            "direccion": evento.direccion,
            "ciudad": evento.ciudad,
            "provincia": evento.provincia,
            "inicio_venta": evento.inicio_venta,
            "owner_id": evento.owner_id,
            "publicado": evento.publicado,
            "tipo": None if evento.tipo is None else evento.tipo.value,
            "imagen_hero": evento.imagen_hero,
            "imagen_tile": evento.imagen_tile,
        }

    @staticmethod
    def _sentencia_edicion(evento_id: str, owner_id: str | None, datos: DatosEdicionEvento) -> Update:
        return (
            update(EventoRow)
            .where(
                EventoRow.id == evento_id,
                EventoRow.publicado == false(),
                RepositorioEventosSQL._filtro_owner(owner_id),
            )
            .values(
                nombre=datos.nombre,
                descripcion=datos.descripcion,
                fecha_inicio=datos.fecha_inicio,
                hora_inicio=datos.hora_inicio,
                fecha_fin=datos.fecha_fin,
                hora_fin=datos.hora_fin,
                lugar=datos.lugar,
                direccion=datos.direccion,
                ciudad=datos.ciudad,
                provincia=datos.provincia,
                inicio_venta=datos.inicio_venta,
                tipo=None if datos.tipo is None else str(datos.tipo),
            )
        )

    @staticmethod
    def _sentencia_publicacion(evento_id: str, owner_id: str | None) -> Update:
        return (
            update(EventoRow)
            .where(
                EventoRow.id == evento_id,
                EventoRow.publicado == false(),
                RepositorioEventosSQL._filtro_owner(owner_id),
            )
            .values(publicado=true())
        )

    @staticmethod
    def _valores_sector(sector: Sector, evento_id: str, orden: int) -> dict[str, object]:
        return {
            "id": sector.id,
            "evento_id": evento_id,
            "nombre": sector.nombre,
            "es_numerado": sector.es_numerado,
            "capacidad": sector.capacidad,
            "precio": sector.precio,
            "asientos_por_fila": sector.asientos_por_fila,
            "orden": orden,
        }

    @staticmethod
    def _insertar_sectores(session: Session, evento: Evento) -> None:
        """Inserta los sectores del evento y los asientos generados para los numerados."""
        if not evento.sectores:
            return
        session.execute(
            insert(SectorRow),
            [
                RepositorioEventosSQL._valores_sector(sector, evento.id, orden)
                for orden, sector in enumerate(evento.sectores)
            ],
        )
        asientos = [
            {"id": asiento.id, "sector_id": sector.id, "fila": asiento.fila, "numero": asiento.numero}
            for sector in evento.sectores
            for asiento in sector.generar_asientos()
        ]
        if asientos:
            session.execute(insert(AsientoRow), asientos)

    @staticmethod
    def _reemplazar_sectores(session: Session, evento_id: str, sectores: Sequence[Sector]) -> None:
        """Reemplaza todos los sectores del evento y regenera sus asientos en la misma transacción.

        Bajo el lock del evento se rechazan ids repetidos o que no pertenezcan al evento; así una
        petición directa no puede apropiarse de un sector ajeno ni moverlo de evento.
        """
        ids = [sector.id for sector in sectores]
        if len(ids) != len(set(ids)):
            raise SectorDuplicado()
        # Un id nuevo (UUID4 generado por el dominio) es válido; uno ya existente solo si pertenece
        # al evento. Así una petición directa no puede apropiarse del sector de otro evento.
        ajenos = set(
            session.execute(select(SectorRow.id).where(SectorRow.id.in_(ids), SectorRow.evento_id != evento_id))
            .scalars()
            .all()
        )
        if ajenos:
            raise SectorNoPertenece()

        session.execute(
            delete(AsientoRow).where(
                AsientoRow.sector_id.in_(select(SectorRow.id).where(SectorRow.evento_id == evento_id))
            )
        )
        session.execute(delete(SectorRow).where(SectorRow.evento_id == evento_id))
        if sectores:
            session.execute(
                insert(SectorRow),
                [
                    RepositorioEventosSQL._valores_sector(sector, evento_id, orden)
                    for orden, sector in enumerate(sectores)
                ],
            )
            asientos = [
                {"id": asiento.id, "sector_id": sector.id, "fila": asiento.fila, "numero": asiento.numero}
                for sector in sectores
                for asiento in sector.generar_asientos()
            ]
            if asientos:
                session.execute(insert(AsientoRow), asientos)

    def listar_publicados(
        self, page: int, size: int, filtro: FiltroEventos | None = None
    ) -> tuple[Sequence[Evento], int]:
        offset = (page - 1) * size
        try:
            with Session(self.engine) as session:
                total = session.execute(self._consulta_total(filtro)).scalar_one()
                filas = session.execute(self._consulta_pagina(size, offset, filtro)).scalars().all()
                sectores = self._sectores_por_evento(session, [fila.id for fila in filas])
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return [self._a_evento(fila, sectores.get(fila.id, ())) for fila in filas], total

    def localidades(self) -> dict[str, list[str]]:
        try:
            with Session(self.engine) as session:
                filas = session.execute(
                    select(EventoRow.provincia, EventoRow.ciudad)
                    .where(EventoRow.publicado.is_(True), EventoRow.provincia.is_not(None))
                    .distinct()
                    .order_by(EventoRow.provincia, EventoRow.ciudad)
                ).all()
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc
        mapa: dict[str, set[str]] = {}
        for provincia, ciudad in filas:
            if provincia:
                mapa.setdefault(provincia.strip(), set())
                if ciudad and ciudad.strip():
                    mapa[provincia.strip()].add(ciudad.strip())
        return {p: sorted(cs) for p, cs in sorted(mapa.items())}

    def obtener_por_id(self, evento_id: str, owner_id: str | None) -> Evento | None:
        try:
            with Session(self.engine) as session:
                fila = session.execute(self._consulta_por_id(evento_id, owner_id)).scalars().first()
                if fila is None:
                    return None
                sectores = self._sectores_por_evento(session, [fila.id])
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return self._a_evento(fila, sectores.get(fila.id, ()))

    def obtener_publicado_por_id(self, evento_id: str) -> Evento | None:
        try:
            with Session(self.engine) as session:
                fila = session.execute(self._consulta_publicado_por_id(evento_id)).scalars().first()
                if fila is None:
                    return None
                sectores = self._sectores_por_evento(session, [fila.id])
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return self._a_evento(fila, sectores.get(fila.id, ()))

    def listar_por_owner(self, owner_id: str, page: int, size: int) -> tuple[Sequence[Evento], int]:
        if not isinstance(owner_id, str) or not owner_id.strip():
            raise ValueError("owner_id es obligatorio para el listado propio")
        offset = (page - 1) * size
        try:
            with Session(self.engine) as session:
                total = session.execute(self._consulta_total_owner(owner_id)).scalar_one()
                filas = session.execute(self._consulta_pagina_owner(owner_id, size, offset)).scalars().all()
                sectores = self._sectores_por_evento(session, [fila.id for fila in filas])
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return [self._a_evento(fila, sectores.get(fila.id, ())) for fila in filas], total

    def agregar(self, evento: Evento) -> None:
        try:
            with Session(self.engine) as session, session.begin():
                session.execute(insert(EventoRow).values(**self._valores_evento(evento)))
                self._insertar_sectores(session, evento)
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

    def editar(
        self,
        evento_id: str,
        owner_id: str | None,
        datos: DatosEdicionEvento,
        sectores: Sequence[Sector] | None = None,
    ) -> bool:
        try:
            with Session(self.engine) as session, session.begin():
                consulta = self._consulta_por_id(evento_id, owner_id).with_for_update()
                fila = session.execute(consulta).scalars().first()
                if fila is None or fila.publicado:
                    return False

                resultado = session.execute(self._sentencia_edicion(evento_id, owner_id, datos))
                if resultado.rowcount != 1:
                    return False
                if sectores is not None:
                    self._reemplazar_sectores(session, evento_id, sectores)
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return True

    def publicar(self, evento_id: str, owner_id: str | None) -> bool:
        try:
            with Session(self.engine) as session:
                resultado = session.execute(self._sentencia_publicacion(evento_id, owner_id))
                filas = resultado.rowcount
                session.commit()
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return filas == 1

    def publicar_atomico(
        self,
        evento_id: str,
        owner_id: str | None,
        *,
        validar: Callable[[Evento], None],
    ) -> ResultadoPublicacion:
        """Bloquea la fila, valida dentro del lock y aplica la transición condicional."""
        try:
            with Session(self.engine) as session, session.begin():
                consulta = self._consulta_por_id(evento_id, owner_id).with_for_update()
                fila = session.execute(consulta).scalars().first()
                if fila is None:
                    return ResultadoPublicacion.NO_ENCONTRADO
                if fila.publicado:
                    return ResultadoPublicacion.YA_PUBLICADO

                sectores = self._sectores_por_evento(session, [fila.id])
                validar(self._a_evento(fila, sectores.get(fila.id, ())))

                resultado = session.execute(self._sentencia_publicacion(evento_id, owner_id))
                if resultado.rowcount != 1:
                    return ResultadoPublicacion.YA_PUBLICADO
        except FALLOS_CONEXION as exc:
            raise CatalogoNoDisponible() from exc

        return ResultadoPublicacion.PUBLICADO

    @staticmethod
    def _sectores_por_evento(session: Session, evento_ids: Sequence[str]) -> dict[str, list[Sector]]:
        if not evento_ids:
            return {}
        filas = (
            session.execute(
                select(SectorRow).where(SectorRow.evento_id.in_(evento_ids)).order_by(SectorRow.orden, SectorRow.id)
            )
            .scalars()
            .all()
        )
        agrupados: dict[str, list[Sector]] = {id_: [] for id_ in evento_ids}
        for fila in filas:
            sector = Sector(
                id=fila.id,
                nombre=fila.nombre,
                es_numerado=fila.es_numerado,
                capacidad=fila.capacidad,
                precio=fila.precio,
                asientos_por_fila=fila.asientos_por_fila,
            )
            agrupados.setdefault(fila.evento_id, []).append(sector)
        return agrupados

    @staticmethod
    def _a_evento(fila: EventoRow, sectores: Sequence[Sector]) -> Evento:
        return Evento(
            id=fila.id,
            nombre=fila.nombre,
            descripcion=fila.descripcion,
            fecha_inicio=fila.fecha_inicio,
            hora_inicio=fila.hora_inicio,
            fecha_fin=fila.fecha_fin,
            hora_fin=fila.hora_fin,
            lugar=fila.lugar,
            direccion=fila.direccion,
            ciudad=fila.ciudad,
            provincia=fila.provincia,
            inicio_venta=fila.inicio_venta,
            owner_id=fila.owner_id,
            publicado=fila.publicado,
            sectores=list(sectores),
            tipo=fila.tipo,
            imagen_hero=fila.imagen_hero,
            imagen_tile=fila.imagen_tile,
        )
