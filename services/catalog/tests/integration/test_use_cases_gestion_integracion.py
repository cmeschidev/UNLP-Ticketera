"""Casos de uso de gestión contra PostgreSQL real (autorización, propiedad y publicación)."""

from datetime import UTC, date, datetime, time
from decimal import Decimal

import pytest
import redis
from sqlalchemy import delete, insert, text

from catalog.application.errors import CatalogoNoDisponible, SinPermiso
from catalog.application.use_cases import (
    CrearEvento,
    EditarEvento,
    ListarEventosPropios,
    ObtenerEvento,
    PublicarEvento,
)
from catalog.domain.errors import EventoNoEncontrado
from catalog.domain.evento import ZONA_REFERENCIA, DatosEdicionEvento
from catalog.domain.sector import DatosSector
from catalog.infrastructure.models import EventoRow, SectorRow
from catalog.infrastructure.sql import RepositorioEventosSQL
from ticketera_auth import Principal, PrincipalKind, TokenSource

pytestmark = pytest.mark.integration

AHORA = datetime(2026, 12, 1, 12, 0, tzinfo=ZONA_REFERENCIA)


def principal(user_id, roles):
    return Principal(
        user_id=user_id,
        roles=frozenset(roles),
        jti="j-int",
        source=TokenSource.HEADER,
        kind=PrincipalKind.USUARIO,
    )


def datos(**kwargs):
    values = {
        "nombre": "Evento de integración",
        "descripcion": "Una noche de jazz",
        "lugar": "Sala de pruebas",
        "direccion": "Av. Colón 1234",
        "fecha_inicio": date(2026, 12, 17),
        "hora_inicio": time(20, 0),
        "inicio_venta": datetime(2026, 11, 1, tzinfo=UTC),
        "tipo": "concierto",
    }
    values.update(kwargs)
    return DatosEdicionEvento(**values)


def datos_sector(**kwargs):
    values = {
        "nombre": "Platea",
        "es_numerado": True,
        "capacidad": 25,
        "precio": Decimal("1500.00"),
        "asientos_por_fila": 10,
    }
    values.update(kwargs)
    return DatosSector(**values)


def insertar_evento(engine, evento_id, owner_id):
    with engine.begin() as conn:
        conn.execute(
            insert(EventoRow).values(
                id=evento_id,
                nombre=f"Evento {evento_id}",
                descripcion=None,
                fecha_inicio=date(2026, 12, 17),
                hora_inicio=time(20, 0),
                lugar="Sala de pruebas",
                direccion=None,
                inicio_venta=datetime(2026, 11, 1, tzinfo=UTC),
                owner_id=owner_id,
                publicado=False,
                tipo="concierto",
            )
        )
        conn.execute(
            insert(SectorRow).values(
                id=f"s-{evento_id}",
                evento_id=evento_id,
                nombre="Platea",
                es_numerado=True,
                capacidad=25,
                precio=Decimal("1500.00"),
                asientos_por_fila=10,
                orden=0,
            )
        )


def borrar_eventos(engine, eventos):
    with engine.begin() as conn:
        conn.execute(delete(EventoRow).where(EventoRow.id.in_(eventos)))


def ids(eventos):
    return [evento.id for evento in eventos]


def test_flujo_completo_del_owner_sobre_la_base(engine):
    repositorio = RepositorioEventosSQL(engine)
    owner = principal("o-int-owner", ("event_owner",))
    creado = CrearEvento(repositorio)(owner, datos(), [datos_sector()])
    try:
        propios = ListarEventosPropios(repositorio)(owner, page=1, size=20)
        editado = EditarEvento(repositorio)(owner, creado.id, datos(nombre="Nombre editado"))
        publicado = PublicarEvento(repositorio, reloj=lambda: AHORA)(owner, creado.id)
        visibles, _ = repositorio.listar_publicados(1, 100)
    finally:
        borrar_eventos(engine, [creado.id])

    assert ids(propios.eventos) == [creado.id] and propios.total == 1
    assert [sector.nombre for sector in propios.eventos[0].sectores] == ["Platea"]
    assert editado.nombre == "Nombre editado" and editado.publicado is False
    assert [sector.nombre for sector in editado.sectores] == ["Platea"]
    assert publicado.publicado is True and publicado.owner_id == "o-int-owner"
    assert creado.id in ids(visibles)


def test_admin_publica_ajeno_y_otro_owner_no_lo_ve(engine):
    repositorio = RepositorioEventosSQL(engine)
    admin = principal("u-int-admin", ("admin",))
    owner_ajeno = principal("o-int-otro", ("event_owner",))
    visible_id = "e-int-admin-publica"
    borrador_id = "e-int-admin-detalle"
    insertar_evento(engine, visible_id, "o-int-original")
    insertar_evento(engine, borrador_id, "o-int-original")
    try:
        detalle = ObtenerEvento(repositorio)(admin, visible_id)
        publicado = PublicarEvento(repositorio, reloj=lambda: AHORA)(admin, visible_id)
        with pytest.raises(EventoNoEncontrado):
            ObtenerEvento(repositorio)(owner_ajeno, borrador_id)
        with pytest.raises(EventoNoEncontrado):
            EditarEvento(repositorio)(owner_ajeno, borrador_id, datos())
        with pytest.raises(EventoNoEncontrado):
            PublicarEvento(repositorio, reloj=lambda: AHORA)(owner_ajeno, borrador_id)
    finally:
        borrar_eventos(engine, [visible_id, borrador_id])

    assert detalle.owner_id == "o-int-original"
    assert publicado.owner_id == "o-int-original" and publicado.publicado is True


def test_admin_sin_event_owner_no_puede_listar_propios(engine):
    repositorio = RepositorioEventosSQL(engine)
    admin = principal("u-int-admin", ("admin",))

    with pytest.raises(SinPermiso):
        ListarEventosPropios(repositorio)(admin)


def test_fallo_de_conexion_se_propaga_como_catalogo_no_disponible(motor_caido_api):
    repositorio = RepositorioEventosSQL(motor_caido_api)
    owner = principal("o-int-owner", ("event_owner",))

    with pytest.raises(CatalogoNoDisponible):
        ObtenerEvento(repositorio)(owner, "e-int-inexistente")


def test_una_publicacion_no_genera_mensajes_ni_outbox(engine, redis_url):
    repositorio = RepositorioEventosSQL(engine)
    owner = principal("o-int-owner", ("event_owner",))
    creado = CrearEvento(repositorio)(owner, datos(), [datos_sector()])
    try:
        PublicarEvento(repositorio, reloj=lambda: AHORA)(owner, creado.id)
        with engine.connect() as conn:
            outbox = conn.execute(text("SELECT to_regclass('catalog.outbox')")).scalar_one()

        cliente = redis.Redis.from_url(redis_url)
        assert cliente.xlen("catalog.evento") == 0
        assert outbox is None
    finally:
        borrar_eventos(engine, [creado.id])
