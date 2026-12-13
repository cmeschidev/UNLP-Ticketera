"""Repositorio SQL del inventario y unidades de trabajo (PostgreSQL).

- Escrituras: una transacción por sincronización, serializada por evento con
  `pg_advisory_xact_lock(hashtextextended('sales:inventario:<evento_id>', 0))` (bloqueo pesimista).
  El lock se libera solo con `COMMIT` o `ROLLBACK`. `lock_timeout` acota la espera.
- El evento se inserta con `ON CONFLICT DO NOTHING`; un sector o asiento cuyo id de catalog ya usa
  otro evento choca con los unique y se informa como configuración inválida.
- Lectura de disponibilidad: `REPEATABLE READ` y solo lectura, así las consultas del evento, los
  sectores y los asientos ven la misma foto.
"""

from collections.abc import Iterator
from contextlib import contextmanager
from datetime import datetime

from sqlalchemy import Engine, insert, select, text, update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from sales.domain.configuracion import ConfiguracionDeVenta, DatosDescriptivos
from sales.domain.errores import CatalogoNoDisponible, ConfiguracionInvalida
from sales.domain.inventario import AsientoInventario, InventarioDeEvento, SectorInventario
from sales.domain.valores import EstadoAsiento, EstadoVenta, Precio, TipoSector, VentanaDeVentas
from sales.infrastructure.models import EstadoVentaEventoRow, InventarioAsientoRow, InventarioSectorRow

LOCK_PREFIX = "sales:inventario:"
LOCK_TIMEOUT_MS = 15_000


class SqlInventario:
    def __init__(self, s: Session, *, lock_timeout_ms: int = LOCK_TIMEOUT_MS) -> None:
        self.s = s
        self.lock_timeout_ms = lock_timeout_ms

    def bloquear_evento(self, evento_id: str) -> None:
        try:
            self.s.execute(text(f"SET LOCAL lock_timeout = {int(self.lock_timeout_ms)}"))
            self.s.execute(
                text("SELECT pg_advisory_xact_lock(hashtextextended(:k, 0))"), {"k": f"{LOCK_PREFIX}{evento_id}"}
            )
        except OperationalError as exc:  # lock_not_available
            raise CatalogoNoDisponible(f"otra sincronización del evento {evento_id} sigue en curso") from exc

    def obtener(self, evento_id: str) -> InventarioDeEvento | None:
        ev = self.s.get(EstadoVentaEventoRow, evento_id)
        if ev is None:
            return None
        sectores = (
            self.s.execute(
                select(InventarioSectorRow)
                .where(InventarioSectorRow.evento_id == evento_id)
                .order_by(InventarioSectorRow.id)
            )
            .scalars()
            .all()
        )
        asientos: dict[int, list[AsientoInventario]] = {s.id: [] for s in sectores}
        ids_numerados = [s.id for s in sectores if s.tipo_sector == TipoSector.NUMERADO]
        if ids_numerados:
            filas = self.s.execute(
                select(InventarioAsientoRow)
                .where(InventarioAsientoRow.inventario_sector_id.in_(ids_numerados))
                .order_by(InventarioAsientoRow.fila, InventarioAsientoRow.numero)
            ).scalars()
            for a in filas:
                asientos[a.inventario_sector_id].append(
                    AsientoInventario(a.asiento_evento_id, a.fila, a.numero, EstadoAsiento(a.estado))
                )
        return InventarioDeEvento(
            evento_id=ev.evento_id,
            nombre=ev.nombre,
            owner_id=ev.owner_id,
            estado=EstadoVenta(ev.estado),
            inicia_en=ev.inicia_en,
            finaliza_en=ev.finaliza_en,
            ventas=VentanaDeVentas(ev.ventas_desde, ev.ventas_hasta),
            descriptivos=DatosDescriptivos(ev.lugar, ev.imagen_hero, ev.imagen_tile),
            sectores=tuple(
                SectorInventario(
                    sector_evento_id=s.sector_evento_id,
                    nombre=s.nombre,
                    tipo=TipoSector(s.tipo_sector),
                    capacidad=s.capacidad,
                    precio=Precio.de(s.precio),
                    cantidad_reservada=s.cantidad_reservada,
                    cantidad_vendida=s.cantidad_vendida,
                    asientos=tuple(asientos[s.id]),
                )
                for s in sectores
            ),
        )

    def crear(self, config: ConfiguracionDeVenta, ahora: datetime) -> bool:
        creado = self.s.execute(
            pg_insert(EstadoVentaEventoRow)
            .values(**_datos_evento(config), creado_en=ahora, actualizado_en=ahora)
            .on_conflict_do_nothing(index_elements=["evento_id"])
            .returning(EstadoVentaEventoRow.evento_id)
        ).scalar()
        if creado is None:
            return False
        try:
            for sector in config.sectores:
                sector_id = self.s.execute(
                    insert(InventarioSectorRow)
                    .values(
                        evento_id=config.evento_id,
                        sector_evento_id=sector.sector_evento_id,
                        nombre=sector.nombre,
                        tipo_sector=sector.tipo.value,
                        capacidad=sector.capacidad,
                        cantidad_reservada=0,
                        cantidad_vendida=0,
                        precio=sector.precio.valor,
                        creado_en=ahora,
                        actualizado_en=ahora,
                    )
                    .returning(InventarioSectorRow.id)
                ).scalar_one()
                if sector.asientos:
                    self.s.execute(
                        insert(InventarioAsientoRow),
                        [
                            {
                                "inventario_sector_id": sector_id,
                                "asiento_evento_id": a.asiento_evento_id,
                                "fila": a.fila,
                                "numero": a.numero,
                                "estado": EstadoAsiento.DISPONIBLE.value,
                                "creado_en": ahora,
                                "actualizado_en": ahora,
                            }
                            for a in sector.asientos
                        ],
                    )
        except IntegrityError as exc:
            raise ConfiguracionInvalida(
                f"el evento {config.evento_id} usa ids de sectores o asientos que ya pertenecen a otro evento"
            ) from exc
        return True

    def actualizar(self, config: ConfiguracionDeVenta, ahora: datetime) -> None:
        self.s.execute(
            update(EstadoVentaEventoRow)
            .where(EstadoVentaEventoRow.evento_id == config.evento_id)
            .values(**_datos_evento(config), actualizado_en=ahora)
        )
        for sector in config.sectores:
            self.s.execute(
                update(InventarioSectorRow)
                .where(
                    InventarioSectorRow.sector_evento_id == sector.sector_evento_id,
                    InventarioSectorRow.nombre != sector.nombre,
                )
                .values(nombre=sector.nombre, actualizado_en=ahora)
            )

    def eventos_habilitados(self) -> list[str]:
        filas = self.s.execute(
            select(EstadoVentaEventoRow.evento_id).where(EstadoVentaEventoRow.estado == EstadoVenta.HABILITADO.value)
        )
        return list(filas.scalars())

    def suspender(self, evento_id: str, ahora: datetime) -> bool:
        """`HABILITADO` → `SUSPENDIDO` (etapa1-sales-eventos-catalog, design D5). La fila del evento
        queda bloqueada por el UPDATE: espera a las reservas que la tomaron `FOR SHARE`."""
        filas = self.s.execute(
            update(EstadoVentaEventoRow)
            .where(
                EstadoVentaEventoRow.evento_id == evento_id,
                EstadoVentaEventoRow.estado == EstadoVenta.HABILITADO.value,
            )
            .values(estado=EstadoVenta.SUSPENDIDO.value, actualizado_en=ahora)
        )
        return filas.rowcount == 1


def _datos_evento(config: ConfiguracionDeVenta) -> dict:
    datos = {
        "evento_id": config.evento_id,
        "nombre": config.nombre,
        "owner_id": config.owner_id,
        "estado": config.estado.value,
        "inicia_en": config.inicia_en,
        "finaliza_en": config.finaliza_en,
        "ventas_desde": config.ventas.desde,
        "ventas_hasta": config.ventas.hasta,
    }
    if config.descriptivos is not None:  # sin informar, se conservan los guardados
        datos["lugar"] = config.descriptivos.lugar
        datos["imagen_hero"] = config.descriptivos.imagen_hero
        datos["imagen_tile"] = config.descriptivos.imagen_tile
    return datos


class UnidadDeTrabajoSql:
    """Fábrica de transacciones de escritura (`with uow() as repo:`): COMMIT al salir bien,
    ROLLBACK ante una excepción."""

    def __init__(self, engine: Engine, *, lock_timeout_ms: int = LOCK_TIMEOUT_MS) -> None:
        self.engine = engine
        self.lock_timeout_ms = lock_timeout_ms

    @contextmanager
    def __call__(self) -> Iterator[SqlInventario]:
        with Session(self.engine, expire_on_commit=False) as s, s.begin():
            yield SqlInventario(s, lock_timeout_ms=self.lock_timeout_ms)


class LecturaSql:
    """Transacción de solo lectura en `REPEATABLE READ` para consultar la disponibilidad."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine.execution_options(isolation_level="REPEATABLE READ")

    @contextmanager
    def __call__(self) -> Iterator[SqlInventario]:
        with Session(self.engine) as s, s.begin():
            s.execute(text("SET TRANSACTION READ ONLY"))
            yield SqlInventario(s)
