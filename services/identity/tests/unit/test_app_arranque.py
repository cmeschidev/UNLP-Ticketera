"""Admin inicial y usuarios demo, idempotentes."""

from fakes import crear_entorno

from identity.application.use_cases import (
    CLIENTE_DEMO_ID,
    OWNER_DEMO_ID,
    AsegurarAdminInicial,
    AsegurarUsuariosDemo,
    IniciarSesion,
    RevocarRol,
)
from identity.domain import events
from identity.domain.permisos import Actor
from identity.domain.values import Email

ADMIN = {"email": "admin@ticketera.local", "password": "admin1234", "nombre": "Administrador"}


def roles_de(env, email):
    return next(u.roles for u in env.store.usuarios.values() if u.email == Email(email))


def test_primer_arranque_crea_el_admin():
    env = crear_entorno()

    assert AsegurarAdminInicial(env.deps)(**ADMIN) is True

    assert roles_de(env, "admin@ticketera.local") == {"admin"}
    sesion = IniciarSesion(env.deps)(email="admin@ticketera.local", password="admin1234", ip="1.1.1.1")
    assert "admin" in sesion.access.token
    assert [e.event_type for e in env.eventos()] == [events.USUARIO_REGISTRADO]
    assert env.eventos()[0].data["origen"] == events.ORIGEN_SISTEMA


def test_arranques_siguientes_no_cambian_la_contrasenia():
    env = crear_entorno()
    AsegurarAdminInicial(env.deps)(**ADMIN)
    [usuario] = env.store.usuarios.values()
    usuario.password_hash = env.hasher.hash("cambiada-123")

    assert AsegurarAdminInicial(env.deps)(**{**ADMIN, "password": "otra-clave-1"}) is False

    assert len(env.store.usuarios) == 1
    assert env.store.usuarios[usuario.id].password_hash == env.hasher.hash("cambiada-123")
    assert len(env.eventos()) == 1


def test_arranque_agrega_admin_si_falta():
    env = crear_entorno()
    AsegurarAdminInicial(env.deps)(**ADMIN)
    [usuario] = env.store.usuarios.values()
    env.store.usuarios[usuario.id].roles.discard("admin")

    AsegurarAdminInicial(env.deps)(**ADMIN)

    assert roles_de(env, "admin@ticketera.local") == {"admin"}
    [evento] = env.eventos(events.ROL_ASIGNADO)
    assert evento.data == {"user_id": usuario.id, "rol": "admin", "asignado_por": "sistema"}


def test_arranque_le_quita_customer_a_un_admin_anterior():
    """Una cuenta de admin creada antes de los roles excluyentes queda sin `customer`."""
    env = crear_entorno()
    AsegurarAdminInicial(env.deps)(**ADMIN)
    [usuario] = env.store.usuarios.values()
    env.store.usuarios[usuario.id].roles.add("customer")

    AsegurarAdminInicial(env.deps)(**ADMIN)

    assert roles_de(env, "admin@ticketera.local") == {"admin"}
    [evento] = env.eventos(events.ROL_REVOCADO)
    assert evento.data == {"user_id": usuario.id, "rol": "customer", "revocado_por": "sistema"}


def test_usuarios_demo():
    env = crear_entorno()

    assert AsegurarUsuariosDemo(env.deps)(activado=True) == 2
    assert AsegurarUsuariosDemo(env.deps)(activado=True) == 0

    assert roles_de(env, "owner@ticketera.local") == {"event_owner"}
    assert roles_de(env, "cliente@ticketera.local") == {"customer"}
    assert {e.data["origen"] for e in env.eventos(events.USUARIO_REGISTRADO)} == {events.ORIGEN_SISTEMA}
    ids = {u.email.valor: u.id for u in env.store.usuarios.values()}
    assert ids == {"owner@ticketera.local": OWNER_DEMO_ID, "cliente@ticketera.local": CLIENTE_DEMO_ID}
    for email in ("owner@ticketera.local", "cliente@ticketera.local"):
        assert IniciarSesion(env.deps)(email=email, password="demo1234", ip="1.1.1.1").refresh


def test_demo_no_restaura_roles_cambiados():
    env = crear_entorno()
    AsegurarUsuariosDemo(env.deps)(activado=True)
    owner = next(u for u in env.store.usuarios.values() if u.email == Email("owner@ticketera.local"))
    RevocarRol(env.deps)(actor=Actor.de("admin", {"admin"}), usuario_id=owner.id, rol="event_owner")

    AsegurarUsuariosDemo(env.deps)(activado=True)

    assert roles_de(env, "owner@ticketera.local") == {"customer"}


def test_demo_desactivado():
    env = crear_entorno()
    AsegurarAdminInicial(env.deps)(**ADMIN)

    assert AsegurarUsuariosDemo(env.deps)(activado=False) == 0

    assert [u.email.valor for u in env.store.usuarios.values()] == ["admin@ticketera.local"]


# --- 3.4: clientes de servicio en el arranque ---------------------------------------------------


def test_bootstrap_sincroniza_los_clientes_de_servicio(tmp_path):
    from identity.container import Container
    from identity.settings import ConfigClienteServicio, IdentitySettings
    from ticketera_auth import load_config

    env = crear_entorno()
    sales = ConfigClienteServicio("sales", "secreto-de-sales-123", frozenset({"payments:client"}))
    settings = IdentitySettings(signing_key_path=str(tmp_path / "signing.pem"), service_clients=(sales,))
    container = Container(settings, load_config({}))
    container.__dict__["deps"] = env.deps  # casos de uso sobre los fakes en memoria

    container.bootstrap()
    container.bootstrap()

    assert list(env.store.clientes) == ["sales"]
    assert env.store.clientes["sales"].roles == {"payments:client"}
    assert any(u.email == Email("admin@ticketera.local") for u in env.store.usuarios.values())


def test_demo_existente_con_otro_id_se_conserva():
    """Una base anterior a los ids fijos: el owner demo sigue con su id y queda un aviso en el log."""
    from identity.domain.usuario import Usuario

    env = crear_entorno()
    viejo, _ = Usuario.registrar(
        email=Email.crear("owner@ticketera.local"),
        nombre="Organizador Demo",
        password_hash=env.deps.hasher.hash("demo1234"),
        ahora=env.deps.clock.ahora(),
        roles=("event_owner",),
        id="id-anterior",
    )
    env.store.usuarios[viejo.id] = viejo

    assert AsegurarUsuariosDemo(env.deps)(activado=True) == 1

    ids = {u.email.valor: u.id for u in env.store.usuarios.values()}
    assert ids["owner@ticketera.local"] == "id-anterior"
    assert ids["cliente@ticketera.local"] == CLIENTE_DEMO_ID
