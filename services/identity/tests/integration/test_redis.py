"""4.5 (rate limit en Redis, fail-open) y 4.6 (relay del outbox y limpieza)."""

import json
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
import redis
from sqlalchemy import func, select
from structlog.contextvars import bind_contextvars
from testcontainers.community.redis import RedisContainer

from identity.application.errors import CredencialesInvalidas, LimiteExcedido
from identity.application.ports import AccessToken
from identity.application.use_cases import AsignarRol, Dependencias, IniciarSesion, RegistrarCliente
from identity.domain.permisos import Actor
from identity.infrastructure.models import OutboxRow
from identity.infrastructure.outbox import OutboxRelay
from identity.infrastructure.ratelimit import RedisRateLimiter, crear_cliente_redis
from identity.infrastructure.security import Argon2Hasher
from identity.infrastructure.sql import STREAM_USUARIO, SqlUnitOfWork
from ticketera_logging import configure_logging

pytestmark = pytest.mark.integration


class Clock:
    def ahora(self):
        return datetime.now(UTC)


class Tokens:
    def emitir(self, usuario_id, roles):
        return AccessToken("t", 900)


def make_deps(db, limiter):
    return Dependencias(
        uow=lambda: SqlUnitOfWork(db), hasher=Argon2Hasher(), tokens=Tokens(), limiter=limiter, clock=Clock()
    )


@pytest.fixture
def registrado(db):
    deps = make_deps(db, None)  # el limitador no se usa al registrar
    return RegistrarCliente(deps)(email="ana@example.com", nombre="Ana", password="secreta123")


def login(deps, password="secreta123", ip="10.0.0.1", email="ana@example.com"):
    return IniciarSesion(deps)(email=email, password=password, ip=ip)


# --- 4.5 ----------------------------------------------------------------------------------------


def test_limite_por_email_solo_cuenta_fallos_y_vence(db, redis_client, registrado):
    limiter = RedisRateLimiter(redis_client, email_limit=5, email_window_seconds=2)
    deps = make_deps(db, limiter)
    for _ in range(3):
        login(deps)  # los exitosos no cuentan
    for _ in range(5):
        with pytest.raises(CredencialesInvalidas):
            login(deps, password="mal")

    with pytest.raises(LimiteExcedido) as exc:
        login(deps)
    assert 1 <= exc.value.retry_after <= 2

    claves = redis_client.keys("identity:ratelimit:login:email:*")
    assert len(claves) == 1 and "ana" not in claves[0]  # el email se guarda hasheado

    time.sleep(2.2)
    assert login(deps).refresh  # venció la ventana


def test_limite_por_ip(db, redis_client, registrado):
    limiter = RedisRateLimiter(redis_client, ip_limit=30, ip_window_seconds=2)
    deps = make_deps(db, limiter)
    for i in range(30):
        limiter.registrar_intento("10.0.0.9", f"x{i}@example.com")

    with pytest.raises(LimiteExcedido) as exc:
        login(deps, ip="10.0.0.9")
    assert 1 <= exc.value.retry_after <= 2
    assert login(deps, ip="10.0.0.10").refresh

    time.sleep(2.2)
    assert login(deps, ip="10.0.0.9").refresh


# --- límite configurable (etapa2-identity-limite-login-configurable) ----------------------------


def test_limite_por_ip_configurado_mas_bajo(redis_client):
    limiter = RedisRateLimiter(redis_client, ip_limit=3, ip_window_seconds=60)
    for i in range(3):
        assert limiter.registrar_intento("10.0.0.20", f"x{i}@example.com") is None

    retry_after = limiter.registrar_intento("10.0.0.20", "otro@example.com")

    assert retry_after is not None and 1 <= retry_after <= 60


def test_limite_por_ip_con_intentos_simultaneos(redis_client):
    limiter = RedisRateLimiter(redis_client, ip_limit=100, ip_window_seconds=60)

    # 150 intentos repartidos en 30 hilos a la vez (más hilos agotan el pool del cliente del test)
    with ThreadPoolExecutor(max_workers=30) as pool:
        resultados = list(pool.map(lambda i: limiter.registrar_intento("10.0.0.30", f"u{i}@example.com"), range(150)))

    assert resultados.count(None) == 100
    assert len([r for r in resultados if r is not None]) == 50


def test_limite_por_email_configurado(db, redis_client, registrado):
    limiter = RedisRateLimiter(redis_client, email_limit=2, email_window_seconds=300)
    deps = make_deps(db, limiter)
    for _ in range(2):
        with pytest.raises(CredencialesInvalidas):
            login(deps, password="mal")

    with pytest.raises(LimiteExcedido) as exc:
        login(deps)  # aun con la contraseña correcta
    assert 1 <= exc.value.retry_after <= 300


def test_redis_detenido_el_login_sigue(db, registrado, capsys):
    configure_logging("identity")
    container = RedisContainer("redis:7-alpine").start()
    client = crear_cliente_redis(f"redis://{container.get_container_host_ip()}:{container.get_exposed_port(6379)}/0")
    deps = make_deps(db, RedisRateLimiter(client))
    assert login(deps).refresh
    container.stop()
    capsys.readouterr()

    inicio = time.monotonic()
    assert login(deps).refresh

    assert time.monotonic() - inicio < 3
    eventos = [json.loads(line) for line in capsys.readouterr().out.splitlines() if line.startswith("{")]
    avisos = [e for e in eventos if e["event"] == "rate_limit_no_aplicado"]
    assert avisos and avisos[0]["level"] == "warning"


# --- 4.6 ----------------------------------------------------------------------------------------


def pendientes(db):
    with db.connect() as conn:
        return conn.execute(
            select(func.count()).select_from(OutboxRow).where(OutboxRow.published_at.is_(None))
        ).scalar_one()


def test_el_evento_llega_al_stream_con_el_contrato(db, redis_client, registrado):
    bind_contextvars(request_id="rid-777")
    AsignarRol(make_deps(db, None))(actor=Actor.de("admin-1", {"admin"}), usuario_id=registrado.id, rol="event_owner")

    # UsuarioRegistrado, RolAsignado de event_owner y RolRevocado de customer
    assert OutboxRelay(db, redis_client).publicar_pendientes() == 3

    mensajes = redis_client.xrange(STREAM_USUARIO)
    assert [m[1]["event_type"] for m in mensajes] == ["UsuarioRegistrado", "RolAsignado", "RolRevocado"]
    rol = mensajes[1][1]
    assert set(rol) == {"event_id", "event_type", "version", "occurred_at", "request_id", "data"}
    assert rol["version"] == "1" and rol["request_id"] == "rid-777"
    assert json.loads(rol["data"]) == {"user_id": registrado.id, "rol": "event_owner", "asignado_por": "admin-1"}
    datetime.fromisoformat(rol["occurred_at"])
    registro = json.loads(mensajes[0][1]["data"])
    assert registro == {"user_id": registrado.id, "nombre": "Ana", "roles": ["customer"], "origen": "registro"}
    assert "ana@example.com" not in str(mensajes)
    assert pendientes(db) == 0
    assert OutboxRelay(db, redis_client).publicar_pendientes() == 0


def test_el_relay_publica_con_tope_en_el_stream_con_punto(db, redis_client, registrado):
    from identity.infrastructure.outbox import MAXLEN_STREAM

    llamadas = []

    class Espia:
        def xadd(self, stream, campos, **kwargs):
            llamadas.append((stream, kwargs))
            return redis_client.xadd(stream, campos, **kwargs)

    assert OutboxRelay(db, Espia()).publicar_pendientes() == 1

    assert STREAM_USUARIO == "identity.usuario" and MAXLEN_STREAM == 10_000
    assert llamadas == [("identity.usuario", {"maxlen": MAXLEN_STREAM, "approximate": True})]
    assert not redis_client.exists("identity:events:usuario")


def test_evento_con_redis_caido_se_publica_cuando_vuelve(db, redis_client, registrado):
    caido = crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.3)
    relay = OutboxRelay(db, caido)

    with pytest.raises(redis.RedisError):
        relay.publicar_pendientes()
    assert pendientes(db) == 1

    relay.client = redis_client
    assert relay.publicar_pendientes() == 1
    assert redis_client.xlen(STREAM_USUARIO) == 1


async def test_loop_del_relay_con_backoff(db, redis_client, registrado, capsys):
    import asyncio

    configure_logging("identity")
    caido = crear_cliente_redis("redis://127.0.0.1:1/0", timeout_seconds=0.2)
    relay = OutboxRelay(db, caido, interval_seconds=0.05, max_backoff_seconds=0.2)
    stop = asyncio.Event()
    task = asyncio.create_task(relay.run(stop))
    await asyncio.sleep(1)
    assert pendientes(db) == 1

    relay.client = redis_client
    for _ in range(150):
        if pendientes(db) == 0:
            break
        await asyncio.sleep(0.1)
    stop.set()
    await asyncio.wait_for(task, 5)

    assert pendientes(db) == 0
    avisos = [
        json.loads(linea) for linea in capsys.readouterr().out.splitlines() if "outbox_redis_no_disponible" in linea
    ]
    assert avisos and avisos[0]["level"] == "warning"


def test_dos_relays_concurrentes_no_duplican(db, redis_client, redis_url, registrado):
    deps = make_deps(db, None)
    for i in range(60):
        rol = f"svc{i}:r"
        AsignarRol(deps)(actor=Actor.de("admin", {"admin"}), usuario_id=registrado.id, rol=rol)
    total = 61
    barrier = threading.Barrier(2)
    publicados = []

    def correr():
        relay = OutboxRelay(db, redis.Redis.from_url(redis_url))
        barrier.wait()
        n = 0
        while (lote := relay.publicar_pendientes()) > 0:
            n += lote
        publicados.append(n)

    threads = [threading.Thread(target=correr) for _ in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    assert sum(publicados) == total
    ids = [m[1]["event_id"] for m in redis_client.xrange(STREAM_USUARIO)]
    assert len(ids) == total and len(set(ids)) == total


def test_limpieza_de_tokens_vencidos(db, redis_client, registrado):
    deps = make_deps(db, RedisRateLimiter(redis_client))
    login(deps)
    ahora = datetime.now(UTC)

    relay = OutboxRelay(db, redis_client, now=lambda: ahora + timedelta(days=7 + 31))
    assert relay._cleanup_due()
    assert relay.limpiar_vencidos() == 1
    assert not relay._cleanup_due()


# --- clientes de servicio (etapa1-identity-service-clients, 4.3) -------------------------------


def test_limite_de_fallos_de_un_cliente_de_servicio(redis_client):
    limiter = RedisRateLimiter(redis_client, client_limit=10, client_window_seconds=2)
    for _ in range(10):
        assert limiter.registrar_intento_cliente("10.0.0.1", "sales") is None
        limiter.registrar_fallo_cliente("10.0.0.1", "sales")

    assert 1 <= limiter.registrar_intento_cliente("10.0.0.1", "sales") <= 2
    assert limiter.registrar_intento_cliente("10.0.0.1", "payments-simulador") is None  # otro cliente
    assert limiter.registrar_intento_cliente("10.0.0.2", "sales") is None  # otra IP

    claves = redis_client.keys("identity:ratelimit:oauth:client:*")
    assert len(claves) == 1 and "sales" not in claves[0]  # el client_id va hasheado
    assert redis_client.ttl(claves[0]) <= 2

    time.sleep(2.2)
    assert limiter.registrar_intento_cliente("10.0.0.1", "sales") is None


def test_limite_por_ip_de_pedidos_de_token(redis_client):
    limiter = RedisRateLimiter(redis_client, oauth_ip_limit=30, oauth_ip_window_seconds=60)
    for _ in range(30):
        assert limiter.registrar_intento_cliente("10.0.0.7", "sales") is None

    assert limiter.registrar_intento_cliente("10.0.0.7", "sales") is not None
    assert limiter.registrar_intento_cliente("10.0.0.8", "sales") is None


def test_limitador_de_clientes_con_redis_caido():
    from identity.application.ports import LimitadorNoDisponible

    limiter = RedisRateLimiter(crear_cliente_redis("redis://localhost:1/0", timeout_seconds=0.2))
    with pytest.raises(LimitadorNoDisponible):
        limiter.registrar_intento_cliente("10.0.0.1", "sales")
    with pytest.raises(LimitadorNoDisponible):
        limiter.registrar_fallo_cliente("10.0.0.1", "sales")


# --- recuperación de contraseña --------------------------------------------------------------------


def test_limite_por_ip_de_pedidos_de_recuperacion(redis_client):
    limiter = RedisRateLimiter(redis_client)
    for _ in range(10):
        assert limiter.registrar_pedido_recuperacion("10.0.0.9") is None

    assert 1 <= limiter.registrar_pedido_recuperacion("10.0.0.9") <= 60
    assert limiter.registrar_pedido_recuperacion("10.0.0.10") is None


def test_reserva_de_envio_un_minuto_y_cinco_por_hora(redis_client):
    limiter = RedisRateLimiter(redis_client, reset_email_gap_seconds=1)

    assert limiter.reservar_envio_recuperacion("ana@example.com") is True
    assert limiter.reservar_envio_recuperacion("ana@example.com") is False  # dentro del minuto
    assert limiter.reservar_envio_recuperacion("bob@example.com") is True
    claves = redis_client.keys("identity:ratelimit:password-reset:email:*")
    assert claves and all("ana" not in c for c in claves)  # el email va hasheado

    for _ in range(4):
        time.sleep(1.1)
        assert limiter.reservar_envio_recuperacion("ana@example.com") is True
    time.sleep(1.1)
    assert limiter.reservar_envio_recuperacion("ana@example.com") is False  # sexto en la hora
    [hora] = [c for c in redis_client.keys("*:hora") if c != limiter._reset_email_keys("bob@example.com")[1]]
    assert redis_client.get(hora) == "5"


def test_liberar_un_envio_que_no_salio(redis_client):
    limiter = RedisRateLimiter(redis_client)
    assert limiter.reservar_envio_recuperacion("ana@example.com") is True

    limiter.liberar_envio_recuperacion("ana@example.com")

    assert limiter.reservar_envio_recuperacion("ana@example.com") is True
    assert redis_client.get(limiter._reset_email_keys("ana@example.com")[1]) == "1"


def test_dos_reservas_concurrentes_del_mismo_email(redis_client):
    limiter = RedisRateLimiter(redis_client)
    barrier = threading.Barrier(5)
    resultados = []

    def reservar():
        barrier.wait()
        resultados.append(limiter.reservar_envio_recuperacion("ana@example.com"))

    hilos = [threading.Thread(target=reservar) for _ in range(5)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    assert sorted(resultados) == [False] * 4 + [True]


def test_limitador_de_recuperacion_con_redis_caido():
    from identity.application.ports import LimitadorNoDisponible

    limiter = RedisRateLimiter(crear_cliente_redis("redis://localhost:1/0", timeout_seconds=0.2))
    for llamada in (
        lambda: limiter.registrar_pedido_recuperacion("10.0.0.1"),
        lambda: limiter.reservar_envio_recuperacion("ana@example.com"),
        lambda: limiter.liberar_envio_recuperacion("ana@example.com"),
    ):
        with pytest.raises(LimitadorNoDisponible):
            llamada()
