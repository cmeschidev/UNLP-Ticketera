"""4.2 y 4.3: repositorios SQL, outbox transaccional y concurrencia sobre PostgreSQL."""

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import func, select, text
from sqlalchemy.exc import DBAPIError

from identity.application.errors import Conflicto, SesionInvalida
from identity.application.ports import AccessToken
from identity.application.use_cases import (
    AsignarRol,
    Dependencias,
    DesactivarUsuario,
    IniciarSesion,
    ListarUsuarios,
    RegistrarCliente,
    RenovarSesion,
)
from identity.domain.events import rol_asignado
from identity.domain.permisos import Actor
from identity.infrastructure.models import OutboxRow, RefreshTokenRow, SesionRefreshRow, UsuarioRow
from identity.infrastructure.sql import SqlUnitOfWork

pytestmark = pytest.mark.integration


class Clock:
    def __init__(self) -> None:
        self.now = datetime.now(UTC)

    def ahora(self):
        return self.now


class Hasher:
    def hash(self, password):
        return "h$" + password[::-1]

    def verify(self, password_hash, password):
        return password_hash == self.hash(password)


class Tokens:
    def emitir(self, usuario_id, roles):
        return AccessToken(f"{usuario_id}:{','.join(sorted(roles))}", 900)

    def emitir_servicio(self, sub, roles):
        return AccessToken(f"{sub}:{','.join(sorted(roles))}", 300)


class Limiter:
    def registrar_intento(self, ip, email):
        return None

    def registrar_fallo(self, email):
        return None

    def registrar_intento_cliente(self, ip, client_id):
        return None

    def registrar_fallo_cliente(self, ip, client_id):
        return None

    def registrar_pedido_recuperacion(self, ip):
        return None

    def reservar_envio_recuperacion(self, email):
        return True

    def liberar_envio_recuperacion(self, email):
        return None


@pytest.fixture
def deps(db):
    return Dependencias(
        uow=lambda: SqlUnitOfWork(db), hasher=Hasher(), tokens=Tokens(), limiter=Limiter(), clock=Clock()
    )


def count(engine, stmt):
    with engine.connect() as conn:
        return conn.execute(stmt).scalar_one()


def outbox_types(engine):
    with engine.connect() as conn:
        return [r[0] for r in conn.execute(select(OutboxRow.event_type).order_by(OutboxRow.id))]


def registrar(deps, email="ana@example.com"):
    return RegistrarCliente(deps)(email=email, nombre="Ana", password="secreta123")


def test_registro_persiste_usuario_roles_y_evento(deps, db):
    usuario = registrar(deps)

    with SqlUnitOfWork(db) as uow:
        guardado = uow.usuarios.por_id(usuario.id)
    assert guardado.email.valor == "ana@example.com" and guardado.roles == {"customer"}
    assert guardado.password_hash == "h$" + "secreta123"[::-1]
    with db.connect() as conn:
        payload = conn.execute(select(OutboxRow.payload)).scalar_one()
    assert payload["event_type"] == "UsuarioRegistrado" and payload["version"] == 1
    assert payload["data"] == {"user_id": usuario.id, "nombre": "Ana", "roles": ["customer"], "origen": "registro"}
    assert "ana@example.com" not in str(payload)


def test_10_registros_concurrentes_con_el_mismo_email(deps, db):
    barrier = threading.Barrier(10)

    def intento(_):
        barrier.wait()
        try:
            registrar(deps, email="bob@example.com")
            return 201
        except Conflicto:
            return 409

    with ThreadPoolExecutor(10) as pool:
        resultados = list(pool.map(intento, range(10)))

    assert sorted(resultados) == [201] + [409] * 9
    assert count(db, select(func.count()).select_from(UsuarioRow)) == 1
    assert outbox_types(db) == ["UsuarioRegistrado"]


def test_dos_asignaciones_concurrentes_un_solo_evento(deps, db):
    usuario = registrar(deps)
    barrier = threading.Barrier(2)

    def asignar(_):
        barrier.wait()
        return AsignarRol(deps)(actor=Actor.de("admin", {"admin"}), usuario_id=usuario.id, rol="event_owner")

    with ThreadPoolExecutor(2) as pool:
        resultados = list(pool.map(asignar, range(2)))

    assert all(r.roles == ["event_owner"] for r in resultados)
    assert outbox_types(db).count("RolAsignado") == 1 and outbox_types(db).count("RolRevocado") == 1
    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.por_id(usuario.id).roles == {"event_owner"}


def test_transaccion_fallida_no_deja_eventos(deps, db):
    usuario = registrar(deps)

    class Falla(Exception):
        pass

    with pytest.raises(Falla), SqlUnitOfWork(db) as uow:
        assert uow.usuarios.agregar_rol(usuario.id, "event_owner")
        uow.outbox.registrar(rol_asignado(usuario.id, "event_owner", "admin", datetime.now(UTC)))
        raise Falla()  # antes del commit

    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.por_id(usuario.id).roles == {"customer"}
    assert outbox_types(db) == ["UsuarioRegistrado"]


def test_commit_que_falla_no_deja_el_rol_ni_el_evento(deps, db, monkeypatch):
    usuario = registrar(deps)

    def commit_roto(self):
        self.session.execute(text("SELECT 1/0"))  # error de la base al confirmar

    monkeypatch.setattr(SqlUnitOfWork, "commit", commit_roto)
    with pytest.raises(DBAPIError):
        AsignarRol(deps)(actor=Actor.de("admin", {"admin"}), usuario_id=usuario.id, rol="event_owner")
    monkeypatch.undo()

    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.por_id(usuario.id).roles == {"customer"}
    assert outbox_types(db) == ["UsuarioRegistrado"]


def test_listado_filtrado_y_paginado(deps, db):
    deps.clock.now -= timedelta(minutes=10)
    ana = registrar(deps, email="ana@example.com")
    for i in range(3):
        deps.clock.now += timedelta(seconds=1)
        registrar(deps, email=f"x{i}_%@otro.com")
    AsignarRol(deps)(actor=Actor.de("admin", {"admin"}), usuario_id=ana.id, rol="event_owner")
    listar = ListarUsuarios(deps)

    por_rol = listar(rol="event_owner")
    assert [u.id for u in por_rol.items] == [ana.id] and por_rol.total == 1
    pagina = listar(email="_%@OTRO", page=2, size=2)
    assert pagina.total == 3 and [u.email for u in pagina.items] == ["x2_%@otro.com"]
    assert listar(email="x_").total == 0  # los comodines se buscan literalmente


# --- 4.3: sesiones ------------------------------------------------------------------------------


def test_dos_renovaciones_concurrentes_con_el_mismo_token(deps, db):
    registrar(deps)
    sesion = IniciarSesion(deps)(email="ana@example.com", password="secreta123", ip="1.1.1.1")
    barrier = threading.Barrier(2)

    def renovar(_):
        barrier.wait()
        return RenovarSesion(deps)(sesion.refresh)

    with ThreadPoolExecutor(2) as pool:
        resultados = list(pool.map(renovar, range(2)))

    assert all(r.access.token for r in resultados)
    assert sum(r.refresh is not None for r in resultados) == 1  # un solo refresh nuevo
    assert count(db, select(func.count()).select_from(RefreshTokenRow)) == 2
    assert (
        count(db, select(func.count()).select_from(SesionRefreshRow).where(SesionRefreshRow.revocada_en.isnot(None)))
        == 0
    )


def test_desactivar_revoca_todas_las_sesiones(deps, db):
    usuario = registrar(deps)
    sesiones = [IniciarSesion(deps)(email="ana@example.com", password="secreta123", ip="1.1.1.1") for _ in range(3)]

    DesactivarUsuario(deps)(actor_id="admin", usuario_id=usuario.id)

    assert (
        count(db, select(func.count()).select_from(SesionRefreshRow).where(SesionRefreshRow.revocada_en.is_(None))) == 0
    )
    for s in sesiones:
        with pytest.raises(SesionInvalida):
            RenovarSesion(deps)(s.refresh)
    assert outbox_types(db)[-1] == "UsuarioDesactivado"


def test_refresh_guardado_como_hash(deps, db):
    registrar(deps)
    sesion = IniciarSesion(deps)(email="ana@example.com", password="secreta123", ip="1.1.1.1")

    with db.connect() as conn:
        dump = str(conn.execute(text("SELECT * FROM refresh_token")).all())
    assert sesion.refresh not in dump


def test_borrar_vencidos(deps, db):
    registrar(deps)
    IniciarSesion(deps)(email="ana@example.com", password="secreta123", ip="1.1.1.1")

    with SqlUnitOfWork(db) as uow:
        assert uow.sesiones.borrar_vencidos(datetime.now(UTC)) == 0
        assert uow.sesiones.borrar_vencidos(datetime.now(UTC) + timedelta(days=8)) == 1
        uow.commit()
    assert count(db, select(func.count()).select_from(SesionRefreshRow)) == 0


# --- 4.2: clientes de servicio ------------------------------------------------------------------

from identity.application.use_cases import EmitirTokenDeServicio, SincronizarClientesDeServicio  # noqa: E402
from identity.infrastructure.models import ClienteServicioRolRow, ClienteServicioRow  # noqa: E402
from identity.settings import ConfigClienteServicio  # noqa: E402

SALES = ConfigClienteServicio("sales", "secreto-de-sales-123", frozenset({"payments:client", "catalog:reader"}))


def test_cliente_de_servicio_se_guarda_y_se_lee(deps, db):
    SincronizarClientesDeServicio(deps)([SALES])

    with SqlUnitOfWork(db) as uow:
        cliente = uow.clientes.por_id("sales")
        todos = uow.clientes.todos()
    assert cliente.roles == {"payments:client", "catalog:reader"} and cliente.activo
    assert cliente.secret_hash == Hasher().hash("secreto-de-sales-123")
    assert [c.client_id for c in todos] == ["sales"]
    access = EmitirTokenDeServicio(deps)(client_id="sales", client_secret="secreto-de-sales-123", ip="1.1.1.1")
    assert access.token == "svc:sales:catalog:reader,payments:client"


def test_guardar_actualiza_datos_y_roles(deps, db):
    SincronizarClientesDeServicio(deps)([SALES])

    SincronizarClientesDeServicio(deps)(
        [ConfigClienteServicio("sales", "otro-secreto-123456", frozenset({"payments:client"}))]
    )

    assert count(db, select(func.count()).select_from(ClienteServicioRow)) == 1
    with SqlUnitOfWork(db) as uow:
        cliente = uow.clientes.por_id("sales")
    assert cliente.roles == {"payments:client"}
    assert cliente.secret_hash == Hasher().hash("otro-secreto-123456")


def test_dos_sincronizaciones_simultaneas_dejan_un_solo_cliente(deps, db):
    barrera = threading.Barrier(4)

    def sincronizar():
        barrera.wait()
        return SincronizarClientesDeServicio(deps)([SALES])

    with ThreadPoolExecutor(4) as pool:
        resumenes = list(pool.map(lambda _: sincronizar(), range(4)))

    assert sum(r["creados"] for r in resumenes) == 1
    assert count(db, select(func.count()).select_from(ClienteServicioRow)) == 1
    assert count(db, select(func.count()).select_from(ClienteServicioRolRow)) == 2


def test_el_secreto_no_se_guarda_en_claro(db, database_url):
    from identity.infrastructure.security import Argon2Hasher

    real = Dependencias(
        uow=lambda: SqlUnitOfWork(db), hasher=Argon2Hasher(), tokens=Tokens(), limiter=Limiter(), clock=Clock()
    )
    SincronizarClientesDeServicio(real)([SALES])

    with db.connect() as conn:
        fila = conn.execute(text("SELECT * FROM cliente_servicio")).mappings().one()
    assert "secreto-de-sales-123" not in str(dict(fila))
    assert fila["secret_hash"].startswith("$argon2id$")


# --- Recuperación de contraseña y contactos ------------------------------------------------------


def _token(usuario_id, ahora, hash_="a" * 64):
    from identity.domain.recuperacion import VIGENCIA, TokenRecuperacion

    return TokenRecuperacion(usuario_id, hash_, ahora, ahora + VIGENCIA)


def test_token_de_recuperacion_uno_por_cuenta_y_consumo_unico(deps, db):
    from identity.domain.recuperacion import TokenRecuperacion

    usuario = registrar(deps)
    ahora = datetime.now(UTC)
    primero, valor1 = TokenRecuperacion.emitir(usuario.id, ahora=ahora)
    segundo, valor2 = TokenRecuperacion.emitir(usuario.id, ahora=ahora)
    with SqlUnitOfWork(db) as uow:
        uow.recuperaciones.guardar(primero)
        uow.recuperaciones.guardar(segundo)  # reemplaza al primero
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        assert uow.recuperaciones.consumir(primero.token_hash, ahora) is None
        assert uow.recuperaciones.consumir(segundo.token_hash, ahora) == usuario.id
        assert uow.recuperaciones.consumir(segundo.token_hash, ahora) is None
        uow.commit()
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM token_recuperacion")).scalar() == 1


def test_token_de_recuperacion_vencido_y_anulado(deps, db):
    usuario = registrar(deps)
    ahora = datetime.now(UTC)
    with SqlUnitOfWork(db) as uow:
        uow.recuperaciones.guardar(_token(usuario.id, ahora))
        uow.commit()

    with SqlUnitOfWork(db) as uow:
        assert uow.recuperaciones.consumir("a" * 64, ahora + timedelta(minutes=30)) is None
        assert uow.recuperaciones.anular(usuario.id, "b" * 64) is False
        assert uow.recuperaciones.anular(usuario.id, "a" * 64) is True
        uow.commit()


def test_dos_consumos_concurrentes_del_mismo_token(deps, db):
    usuario = registrar(deps)
    ahora = datetime.now(UTC)
    with SqlUnitOfWork(db) as uow:
        uow.recuperaciones.guardar(_token(usuario.id, ahora))
        uow.commit()
    barrier = threading.Barrier(2)

    def consumir(_):
        with SqlUnitOfWork(db) as uow:
            barrier.wait()
            resultado = uow.recuperaciones.consumir("a" * 64, ahora)
            uow.commit()
            return resultado

    with ThreadPoolExecutor(2) as pool:
        resultados = list(pool.map(consumir, range(2)))

    assert resultados.count(None) == 1 and resultados.count(usuario.id) == 1


def test_restablecer_concurrente_publica_un_solo_evento(deps, db):
    from identity.application.errors import TokenRecuperacionInvalido
    from identity.application.recuperacion import RestablecerContrasena
    from identity.domain.recuperacion import TokenRecuperacion

    usuario = registrar(deps)
    token, valor = TokenRecuperacion.emitir(usuario.id, ahora=deps.clock.ahora())
    with SqlUnitOfWork(db) as uow:
        uow.recuperaciones.guardar(token)
        uow.commit()
    barrier = threading.Barrier(2)

    def confirmar(_):
        barrier.wait()
        try:
            RestablecerContrasena(deps)(token=valor, password="nueva-clave-1")
            return 204
        except TokenRecuperacionInvalido:
            return 400

    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(confirmar, range(2))) == [204, 400]
    assert outbox_types(db).count("ContrasenaRestablecida") == 1
    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.por_id(usuario.id).password_hash == "h$" + "nueva-clave-1"[::-1]


def test_borrar_tokens_de_recuperacion_viejos(deps, db):
    usuario = registrar(deps)
    otro = registrar(deps, "otro@example.com")
    ahora = datetime.now(UTC)
    with SqlUnitOfWork(db) as uow:
        uow.recuperaciones.guardar(_token(usuario.id, ahora - timedelta(days=40)))
        uow.recuperaciones.guardar(_token(otro.id, ahora, "c" * 64))
        assert uow.recuperaciones.borrar_viejos(ahora - timedelta(days=30)) == 1
        uow.commit()


def test_contactos_admin(deps, db):
    a = registrar(deps, "b-admin@example.com")
    b = registrar(deps, "a-ia@example.com")
    c = registrar(deps, "c-inactivo@example.com")
    d = registrar(deps, "d-dos@example.com")
    registrar(deps, "cliente@example.com")
    actor = Actor.de("admin-id", {"admin"})
    for usuario, rol in ((a, "admin"), (b, "identity:admin"), (c, "admin"), (d, "admin"), (d, "identity:admin")):
        AsignarRol(deps)(actor=actor, usuario_id=usuario.id, rol=rol)
    DesactivarUsuario(deps)(actor_id="admin-id", usuario_id=c.id)

    with SqlUnitOfWork(db) as uow:
        emails = [u.email.valor for u in uow.usuarios.contactos_admin()]
    assert emails == ["a-ia@example.com", "b-admin@example.com", "d-dos@example.com"]


# --- estadísticas -------------------------------------------------------------------------------


def test_contar_cuentas_por_estado_y_por_rol(deps, db):
    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.contar_por_estado() == (0, 0)
        assert uow.usuarios.contar_activos_por_rol() == []
    ana = registrar(deps, email="ana@example.com")
    registrar(deps, email="beto@example.com")
    caro = registrar(deps, email="caro@example.com")
    AsignarRol(deps)(actor=Actor.de("admin", {"admin"}), usuario_id=ana.id, rol="event_owner")
    AsignarRol(deps)(actor=Actor.de("admin", {"admin"}), usuario_id=caro.id, rol="payments:operador")
    DesactivarUsuario(deps)(actor_id="admin", usuario_id=caro.id)

    with SqlUnitOfWork(db) as uow:
        assert uow.usuarios.contar_por_estado() == (2, 1)
        # solo cuentas activas, ordenadas por rol; el rol de la cuenta desactivada no aparece
        assert uow.usuarios.contar_activos_por_rol() == [("customer", 1), ("event_owner", 1)]


def test_contar_eventos_sin_publicar(deps, db):
    registrar(deps, email="ana@example.com")
    registrar(deps, email="beto@example.com")
    with db.begin() as conn:
        primero = conn.execute(select(func.min(OutboxRow.id))).scalar_one()
        conn.execute(OutboxRow.__table__.update().where(OutboxRow.id == primero).values(published_at=datetime.now(UTC)))

    with SqlUnitOfWork(db) as uow:
        assert uow.outbox.contar_sin_publicar() == 1
