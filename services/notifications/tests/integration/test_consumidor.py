"""Consumidor de Redis Streams y entrega con Redis y PostgreSQL reales (canal e identity simulados)."""

import asyncio
import json

import pytest
import redis
from fakes import AvisoFake, CifradorFake, DirectorioFake, RelojFijo, canales_fake
from testcontainers.community.redis import RedisContainer

from notifications.application import casos as uc
from notifications.domain.canales import Canal
from notifications.domain.eventos import ContextoReglas
from notifications.domain.notificacion import EstadoNotificacion
from notifications.domain.puertos import FallaTransitoria, FiltroEnvios
from notifications.infrastructure.consumidor import GRUPO, ConsumidorDeEventos
from notifications.infrastructure.redis_client import crear_cliente_redis
from notifications.infrastructure.sql import SqlUnitOfWork

pytestmark = pytest.mark.integration

STREAM = "sales.cortesia"
DATA = {
    "entrada_id": "en-1",
    "evento_id": "ev-1",
    "evento_nombre": "Recital X",
    "inicio_evento": "2026-12-01T21:00:00-03:00",
    "user_id": "u-1",
    "owner_id": "u-owner",
}


def publicar(client: redis.Redis, eid: str, **cambios) -> str:
    campos = {
        "event_id": eid,
        "event_type": "sales.cortesia.emitida",
        "version": "1",
        "occurred_at": "2026-11-22T12:00:00+00:00",
        "request_id": "",
        "data": json.dumps(DATA),
        **cambios,
    }
    return client.xadd(STREAM, {k: v for k, v in campos.items() if v is not None})


@pytest.fixture
def deps(db):
    return uc.Dependencias(
        uow=lambda: SqlUnitOfWork(db),
        canales=canales_fake(),
        directorio=DirectorioFake({"u-1": "invitado@x.com"}),
        reloj=RelojFijo(),
        contexto_reglas=ContextoReglas("http://localhost:3001"),
        cifrador=CifradorFake(),
        aviso=AvisoFake(),
        backoff_segundos=1,
        max_intentos=3,
    )


def consumidor(redis_url, deps, nombre="c-1", **kw) -> ConsumidorDeEventos:
    return ConsumidorDeEventos(
        crear_cliente_redis(redis_url, timeout_seconds=5),
        uc.RegistrarNotificacionDeEvento(deps),
        [STREAM],
        consumidor=nombre,
        bloqueo_ms=200,
        **kw,
    )


def notificaciones(db) -> list:
    with SqlUnitOfWork(db) as uow:
        return uow.notificaciones.listar(FiltroEnvios(limite=100))[0]


def pendientes_del_grupo(client) -> int:
    return client.xpending(STREAM, GRUPO)["pending"]


def test_crea_el_grupo_aunque_no_exista_el_stream(redis_url, redis_client, deps):
    c = consumidor(redis_url, deps)
    c.asegurar_grupos()
    c.asegurar_grupos()  # idempotente (BUSYGROUP)
    assert redis_client.xinfo_groups(STREAM)[0]["name"] == GRUPO


def test_borra_los_consumidores_viejos_sin_pendientes(redis_url, redis_client, deps):
    viejo = consumidor(redis_url, deps, nombre="host-1")
    viejo.asegurar_grupos()
    publicar(redis_client, "e-1")
    redis_client.xreadgroup(GRUPO, "host-2", {STREAM: ">"})  # host-2 queda con un pendiente
    viejo.procesar_lote()  # host-1 existe y no tiene pendientes

    consumidor(redis_url, deps, nombre="host-3", reclamo_ms=0).asegurar_grupos()

    nombres = {c["name"] for c in redis_client.xinfo_consumers(STREAM, GRUPO)}
    assert nombres == {"host-2"}  # host-1 borrado; host-2 conserva su pendiente para XAUTOCLAIM


def test_no_borra_consumidores_recientes(redis_url, redis_client, deps):
    consumidor(redis_url, deps, nombre="host-1").asegurar_grupos()
    redis_client.xreadgroup(GRUPO, "host-1", {STREAM: ">"})

    consumidor(redis_url, deps, nombre="host-2").asegurar_grupos()  # reclamo_ms de 60 s

    assert {c["name"] for c in redis_client.xinfo_consumers(STREAM, GRUPO)} == {"host-1"}


async def test_sin_streams_espera_sin_tocar_redis(redis_url, redis_client, deps):
    c = ConsumidorDeEventos(
        crear_cliente_redis(redis_url, timeout_seconds=5), uc.RegistrarNotificacionDeEvento(deps), []
    )
    stop = asyncio.Event()
    tarea = asyncio.create_task(c.run(stop))
    await asyncio.sleep(0.3)
    assert not tarea.done()
    stop.set()
    await asyncio.wait_for(tarea, 1)
    assert not redis_client.exists(STREAM)


def test_evento_con_regla_se_registra_y_confirma(redis_url, redis_client, deps, db):
    c = consumidor(redis_url, deps)
    c.asegurar_grupos()
    publicar(redis_client, "e-1")
    assert c.procesar_lote() == 1
    [n] = notificaciones(db)
    assert n.event_id == "e-1" and n.estado is EstadoNotificacion.PENDIENTE
    assert pendientes_del_grupo(redis_client) == 0


def test_mensaje_duplicado_genera_una_sola_notificacion(redis_url, redis_client, deps, db):
    c = consumidor(redis_url, deps)
    c.asegurar_grupos()
    publicar(redis_client, "e-1")
    publicar(redis_client, "e-1")
    assert c.procesar_lote() == 2
    assert len(notificaciones(db)) == 1
    assert pendientes_del_grupo(redis_client) == 0


def test_dos_consumidores_con_el_mismo_evento(redis_url, redis_client, deps, db):
    a, b = consumidor(redis_url, deps, "c-a"), consumidor(redis_url, deps, "c-b")
    a.asegurar_grupos()
    for _ in range(3):
        publicar(redis_client, "e-1")
    a.lote = b.lote = 1

    async def correr():
        await asyncio.gather(*(asyncio.to_thread(x.procesar_lote) for x in (a, b, a, b)))

    asyncio.run(correr())
    assert len(notificaciones(db)) == 1
    uc.EntregarPendientes(deps)()
    assert len(deps.canales[Canal.EMAIL].enviados) == 1


def test_caida_antes_de_confirmar_y_reclamo(redis_url, redis_client, deps, db):
    caido = consumidor(redis_url, deps, "c-caido")
    caido.asegurar_grupos()
    publicar(redis_client, "e-1")
    # el consumidor lee y registra, pero se cae antes del XACK
    [(_, [(message_id, campos)])] = caido.client.xreadgroup(GRUPO, "c-caido", {STREAM: ">"}, count=1)
    uc.RegistrarNotificacionDeEvento(deps)(STREAM, campos)
    assert pendientes_del_grupo(redis_client) == 1
    otro = consumidor(redis_url, deps, "c-otro", reclamo_ms=0)
    assert otro.reclamar() == 1
    assert len(notificaciones(db)) == 1 and pendientes_del_grupo(redis_client) == 0


def test_mensajes_invalidos_se_confirman_sin_notificacion(redis_url, redis_client, deps, db):
    c = consumidor(redis_url, deps)
    c.asegurar_grupos()
    publicar(redis_client, "e-1", event_id=None)
    publicar(redis_client, "e-2", version="2")
    publicar(redis_client, "e-3", event_type="sales.otra.cosa")
    assert c.procesar_lote() == 3
    assert notificaciones(db) == [] and pendientes_del_grupo(redis_client) == 0


def test_base_caida_no_confirma(redis_url, redis_client, deps, db):
    c = consumidor(redis_url, deps)
    c.asegurar_grupos()
    publicar(redis_client, "e-1")

    def uow_rota():
        raise RuntimeError("base caída")

    deps.uow = uow_rota
    with pytest.raises(RuntimeError):
        c.procesar_lote()
    assert pendientes_del_grupo(redis_client) == 1


def test_redis_detenido_y_vuelto(deps, db):
    contenedor = RedisContainer("redis:7-alpine").start()
    try:
        url = f"redis://{contenedor.get_container_host_ip()}:{contenedor.get_exposed_port(6379)}/0"
        c = ConsumidorDeEventos(
            crear_cliente_redis(url, timeout_seconds=1),
            uc.RegistrarNotificacionDeEvento(deps),
            [STREAM],
            consumidor="c-1",
            bloqueo_ms=100,
            max_backoff=1,
        )
        docker = contenedor.get_wrapped_container()

        async def escenario():
            stop = asyncio.Event()
            tarea = asyncio.create_task(c.run(stop))
            await asyncio.sleep(1)
            docker.pause()  # Redis deja de responder
            await asyncio.sleep(2.5)
            assert not tarea.done()  # el consumidor sigue vivo, esperando con backoff
            docker.unpause()
            publicar(redis.Redis.from_url(url, decode_responses=True), "e-1")
            for _ in range(40):
                if notificaciones(db):
                    break
                await asyncio.sleep(0.25)
            stop.set()
            await asyncio.wait_for(tarea, 10)

        asyncio.run(escenario())
        assert [n.event_id for n in notificaciones(db)] == ["e-1"]
    finally:
        contenedor.stop()


# --- streams de identity -----------------------------------------------------------------------------

SOLICITUD = {"solicitud_id": "s-1", "user_id": "u-ana", "rol": "event_owner", "servicio": "catalog", "referencia": None}


def publicar_identity(client: redis.Redis, stream: str, eid: str, event_type: str, **data) -> str:
    return client.xadd(
        stream,
        {
            "event_id": eid,
            "event_type": event_type,
            "version": "1",
            "occurred_at": "2026-12-13T12:00:00+00:00",
            "request_id": "",
            "data": json.dumps(data),
        },
    )


@pytest.fixture
def deps_identity(deps):
    deps.directorio = DirectorioFake(
        {"u-ana": "ana@example.com", "u-a1": "admin1@x.com", "u-a2": "admin2@x.com"},
        nombres={"u-ana": "Ana"},
        admins=["u-a1", "u-a2"],
    )
    deps.contexto_reglas = ContextoReglas("http://localhost:3001", catalog_ui_url="http://localhost:3002")
    return deps


def consumidor_identity(redis_url, deps, nombre="c-id", **kw) -> ConsumidorDeEventos:
    return ConsumidorDeEventos(
        crear_cliente_redis(redis_url, timeout_seconds=5),
        uc.RegistrarNotificacionDeEvento(deps),
        ["identity.solicitud_rol", "identity.usuario"],
        consumidor=nombre,
        bloqueo_ms=200,
        **kw,
    )


@pytest.fixture
def streams_identity_limpios(redis_client):
    redis_client.delete("identity.usuario", "identity.solicitud_rol")
    yield
    redis_client.delete("identity.usuario", "identity.solicitud_rol")


def test_grupo_desde_el_final_sin_avisos_por_eventos_viejos(
    redis_url, redis_client, deps_identity, db, streams_identity_limpios
):
    publicar_identity(
        redis_client,
        "identity.usuario",
        "e-viejo",
        "UsuarioRegistrado",
        user_id="u-ana",
        nombre="Ana",
        origen="registro",
    )
    c = consumidor_identity(redis_url, deps_identity)
    c.asegurar_grupos()
    assert c.procesar_lote() == 0
    publicar_identity(
        redis_client,
        "identity.usuario",
        "e-nuevo",
        "UsuarioRegistrado",
        user_id="u-ana",
        nombre="Ana",
        origen="registro",
    )
    assert c.procesar_lote() == 1
    [n] = notificaciones(db)
    assert (n.event_id, n.plantilla, n.stream) == ("e-nuevo", "bienvenida", "identity.usuario")
    assert uc.EntregarPendientes(deps_identity)() == 1
    [e] = deps_identity.canales[Canal.EMAIL].enviados
    assert e.destino == "ana@example.com" and "http://localhost:3002/events" in e.mensaje.texto


def test_solicitud_nueva_avisa_a_cada_admin(redis_url, redis_client, deps_identity, db, streams_identity_limpios):
    c = consumidor_identity(redis_url, deps_identity)
    c.asegurar_grupos()
    publicar_identity(redis_client, "identity.solicitud_rol", "e-sol", "SolicitudRolCreada", **SOLICITUD)
    publicar_identity(redis_client, "identity.solicitud_rol", "e-sol", "SolicitudRolCreada", **SOLICITUD)  # repetido
    assert c.procesar_lote() == 2
    ns = notificaciones(db)
    assert sorted(n.user_id for n in ns) == ["u-a1", "u-a2"] and {n.event_id for n in ns} == {"e-sol"}
    assert redis_client.xpending("identity.solicitud_rol", GRUPO)["pending"] == 0


def test_identity_caido_deja_el_mensaje_pendiente_y_se_reclama(
    redis_url, redis_client, deps_identity, db, streams_identity_limpios
):
    c = consumidor_identity(redis_url, deps_identity, reclamo_ms=0)
    c.asegurar_grupos()
    publicar_identity(redis_client, "identity.solicitud_rol", "e-sol", "SolicitudRolCreada", **SOLICITUD)
    deps_identity.directorio.caido = True
    with pytest.raises(FallaTransitoria):
        c.procesar_lote()
    assert notificaciones(db) == [] and redis_client.xpending("identity.solicitud_rol", GRUPO)["pending"] == 1
    deps_identity.directorio.caido = False
    assert c.reclamar() == 1
    assert len(notificaciones(db)) == 2 and redis_client.xpending("identity.solicitud_rol", GRUPO)["pending"] == 0


def test_eventos_sin_aviso_se_confirman(redis_url, redis_client, deps_identity, db, streams_identity_limpios):
    c = consumidor_identity(redis_url, deps_identity)
    c.asegurar_grupos()
    publicar_identity(
        redis_client, "identity.usuario", "e-1", "UsuarioRegistrado", user_id="u-ana", nombre="Admin", origen="sistema"
    )
    publicar_identity(redis_client, "identity.usuario", "e-2", "RolRevocado", user_id="u-ana", rol="customer")
    publicar_identity(redis_client, "identity.solicitud_rol", "e-3", "SolicitudRolCancelada", **SOLICITUD)
    assert c.procesar_lote() == 3
    assert notificaciones(db) == []
    for stream in ("identity.usuario", "identity.solicitud_rol"):
        assert redis_client.xpending(stream, GRUPO)["pending"] == 0
