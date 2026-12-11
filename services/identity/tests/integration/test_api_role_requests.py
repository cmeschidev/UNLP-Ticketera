"""Solicitudes y bajas de roles: API de servicios, de administración, permisos, eventos y concurrencia."""

import asyncio

import jwt
import pytest
from sqlalchemy import select, text

from identity.infrastructure.models import OutboxRow
from identity.infrastructure.outbox import OutboxRelay
from identity.infrastructure.ratelimit import crear_cliente_redis
from identity.infrastructure.sql import STREAM_SOLICITUD_ROL
from identity.settings import ConfigClienteServicio

pytestmark = pytest.mark.integration

SOLICITUDES = "/api/v1/role-requests"
BAJAS = "/api/v1/role-revocations"
ADMIN_SOLICITUDES = "/api/v1/admin/role-requests"
SECRETO = "secreto-de-prueba-123"
GESTOR = frozenset({"identity:role_manager"})
CLIENTES = (
    ConfigClienteServicio("catalog", SECRETO, GESTOR, frozenset({"event_owner"})),
    ConfigClienteServicio("payments", SECRETO, GESTOR, frozenset({"payments:operador", "payments:admin"})),
    ConfigClienteServicio("otro", SECRETO, GESTOR, frozenset({"event_owner"})),
    ConfigClienteServicio("sales", SECRETO, frozenset({"payments:client"})),
    # Un servicio con roles de usuario administrador: no tiene que poder decidir.
    ConfigClienteServicio("raro", SECRETO, frozenset({"identity:admin"})),
)
REPETICIONES = 6  # cada carrera se repite: un orden solo no la prueba


@pytest.fixture
def container(make_container):
    c = make_container(service_clients=CLIENTES)
    c.bootstrap()
    return c


async def de_servicio(client, client_id):
    datos = {"grant_type": "client_credentials", "client_id": client_id, "client_secret": SECRETO}
    r = await client.post("/api/v1/oauth/token", data=datos)
    assert r.status_code == 200, r.text
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


async def de_usuario(client, email, password="demo1234"):
    r = await client.post("/api/v1/auth/login", json={"email": email, "password": password})
    assert r.status_code == 200, r.text
    client.cookies.clear()
    return {"Authorization": f"Bearer {r.json()['access_token']}"}


@pytest.fixture
async def catalog(client):
    return await de_servicio(client, "catalog")


@pytest.fixture
async def payments(client):
    return await de_servicio(client, "payments")


@pytest.fixture
async def admin(client):
    return await de_usuario(client, "admin@ticketera.local", "admin1234")


def sub(headers):
    return jwt.decode(headers["Authorization"].split()[1], options={"verify_signature": False})["sub"]


async def registrar(client, email="ana@example.com", password="demo1234"):
    r = await client.post("/api/v1/auth/register", json={"email": email, "nombre": "Ana Privada", "password": password})
    assert r.status_code == 201, r.text
    return r.json()["id"]


@pytest.fixture
async def ana(client):
    return await registrar(client)


@pytest.fixture
async def identity_admin(client, admin):
    uid = await registrar(client, "ia@example.com")
    assert (await client.put(f"/api/v1/users/{uid}/roles/identity:admin", headers=admin)).status_code == 200
    return await de_usuario(client, "ia@example.com")


def cuerpo(user_id, **cambios):
    base = {
        "user_id": user_id,
        "rol": "event_owner",
        "resumen": "Resumen privado",
        "link": "http://localhost:3002/admin/owners/7",
        "referencia": "tramite-7",
    }
    return {k: v for k, v in {**base, **cambios}.items() if v is not None}


async def pedir(client, headers, user_id, **cambios):
    return await client.post(SOLICITUDES, json=cuerpo(user_id, **cambios), headers=headers)


async def pedida(client, headers, user_id, **cambios) -> str:
    r = await pedir(client, headers, user_id, **cambios)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def decidir(client, headers, solicitud_id, accion="approve"):
    return await client.post(f"{ADMIN_SOLICITUDES}/{solicitud_id}/{accion}", headers=headers)


async def quitar(client, headers, user_id, rol="event_owner"):
    return await client.post(BAJAS, json={"user_id": user_id, "rol": rol}, headers=headers)


async def roles(client, admin, user_id):
    return (await client.get(f"/api/v1/users/{user_id}", headers=admin)).json()["roles"]


async def estado(client, admin, solicitud_id):
    return (await client.get(f"{ADMIN_SOLICITUDES}/{solicitud_id}", headers=admin)).json()["estado"]


def eventos(db, *tipos):
    with db.connect() as conn:
        filas = conn.execute(select(OutboxRow.event_type, OutboxRow.payload).order_by(OutboxRow.id)).all()
    return [p for t, p in filas if t in tipos]


# --- Crear ---------------------------------------------------------------------------------------


async def test_solicitar(client, catalog, ana, db):
    r = await client.post(SOLICITUDES, json=cuerpo(ana), headers={**catalog, "X-Request-ID": "rid-sol"})

    assert r.status_code == 201
    s = r.json()
    assert s["estado"] == "pendiente" and s["servicio"] == "catalog" and s["user_id"] == ana
    assert s["decidida_en"] is None and not {"email", "nombre", "decidida_por"} & set(s)
    [evento] = eventos(db, "SolicitudRolCreada")
    assert evento["version"] == 1 and evento["request_id"] == "rid-sol"
    assert evento["data"] == {
        "solicitud_id": s["id"],
        "user_id": ana,
        "rol": "event_owner",
        "servicio": "catalog",
        "referencia": "tramite-7",
    }


async def test_sin_referencia(client, catalog, ana):
    r = await pedir(client, catalog, ana, referencia=None)
    assert r.status_code == 201 and r.json()["referencia"] is None


ENDPOINTS_DE_SERVICIO = [
    ("POST", SOLICITUDES),
    ("GET", SOLICITUDES),
    ("GET", f"{SOLICITUDES}/x"),
    ("POST", f"{SOLICITUDES}/x/cancel"),
    ("POST", BAJAS),
]


@pytest.mark.parametrize(("metodo", "ruta"), ENDPOINTS_DE_SERVICIO)
async def test_endpoints_de_servicio_solo_con_token_de_servicio_y_el_rol(client, admin, ana, metodo, ruta):
    # Un usuario con todos los roles, incluido el de servicio, no puede usarlos.
    for rol in ("identity:role_manager", "identity:admin"):
        await client.put(f"/api/v1/users/{sub(admin)}/roles/{rol}", headers=admin)
    usuario = await de_usuario(client, "admin@ticketera.local", "admin1234")
    datos = {"json": cuerpo(ana) if ruta == SOLICITUDES else {"user_id": ana, "rol": "event_owner"}}

    async def llamar(headers=None):
        return (await client.request(metodo, ruta, headers=headers, **(datos if metodo == "POST" else {}))).status_code

    assert await llamar() == 401
    assert await llamar(usuario) == 403
    assert await llamar(await de_servicio(client, "sales")) == 403
    assert await llamar(await de_servicio(client, "raro")) == 403


async def test_token_de_servicio_en_la_cookie_no_vale(client, catalog, ana):
    client.cookies.set("access_token", catalog["Authorization"].split()[1])
    r = await client.post(SOLICITUDES, json=cuerpo(ana))
    client.cookies.clear()
    assert r.status_code == 401


@pytest.mark.parametrize("rol", ["payments:operador", "admin", "customer", "identity:admin"])
async def test_rol_no_habilitado(client, catalog, admin, ana, rol):
    assert (await pedir(client, catalog, ana, rol=rol)).status_code == 403
    assert (await client.get(ADMIN_SOLICITUDES, headers=admin)).json()["total"] == 0


async def test_rol_nuevo_por_configuracion(client, payments, ana):
    assert (await pedir(client, payments, ana, rol="payments:operador")).status_code == 201


async def test_usuario_inexistente_inactivo_o_con_el_rol(client, catalog, admin, ana):
    assert (await pedir(client, catalog, "no-existe")).status_code == 404

    await client.post(f"/api/v1/users/{ana}/deactivate", headers=admin)
    assert (await pedir(client, catalog, ana)).status_code == 409

    await client.post(f"/api/v1/users/{ana}/activate", headers=admin)
    await client.put(f"/api/v1/users/{ana}/roles/event_owner", headers=admin)
    assert (await pedir(client, catalog, ana)).status_code == 409


@pytest.mark.parametrize(
    "cambios",
    [
        {"resumen": ""},
        {"resumen": "   "},
        {"resumen": "x" * 501},
        {"referencia": ""},
        {"referencia": "x" * 101},
        {"link": "https://evil.example/detalle"},
        {"link": "javascript:alert(1)"},
        {"link": "/relativo"},
        {"link": "http://localhost:3002@evil.example/"},
        {"rol": "superuser"},
        {"rol": "a:" + "b" * 70},
        {"cuit": "20-12345678-9"},
        {"servicio": "payments"},
    ],
)
async def test_datos_invalidos(client, catalog, admin, ana, cambios):
    assert (await pedir(client, catalog, ana, **cambios)).status_code == 422
    assert (await client.get(ADMIN_SOLICITUDES, headers=admin)).json()["total"] == 0


async def test_reenvio(client, catalog, ana, db):
    primera = (await pedir(client, catalog, ana)).json()

    r = await pedir(client, catalog, ana, resumen="Corregido", referencia="tramite-8")

    assert r.status_code == 200 and r.json()["id"] == primera["id"]
    assert r.json()["resumen"] == "Corregido" and r.json()["referencia"] == "tramite-8"
    assert len(eventos(db, "SolicitudRolCreada")) == 1


async def test_pendiente_de_otro_servicio(client, catalog, ana):
    sid = await pedida(client, catalog, ana)
    otro = await de_servicio(client, "otro")

    assert (await pedir(client, otro, ana, resumen="Pisado")).status_code == 409
    assert (await client.get(f"{SOLICITUDES}/{sid}", headers=catalog)).json()["resumen"] == "Resumen privado"


@pytest.mark.parametrize("final", ["reject", "cancel"])
async def test_nueva_despues_de_un_estado_final(client, catalog, admin, ana, final):
    sid = await pedida(client, catalog, ana)
    if final == "reject":
        await decidir(client, admin, sid, "reject")
    else:
        await client.post(f"{SOLICITUDES}/{sid}/cancel", headers=catalog)

    nueva = await pedida(client, catalog, ana)

    assert nueva != sid
    assert (await client.get(SOLICITUDES, headers=catalog)).json()["total"] == 2


# --- Cancelar y consultar como servicio ----------------------------------------------------------


async def test_cancelar_y_repetir(client, catalog, ana, db):
    sid = await pedida(client, catalog, ana)

    respuestas = [await client.post(f"{SOLICITUDES}/{sid}/cancel", headers=catalog) for _ in range(2)]

    assert [(r.status_code, r.json()["estado"]) for r in respuestas] == [(200, "cancelada")] * 2
    [evento] = eventos(db, "SolicitudRolCancelada")
    assert "decidida_por" not in evento["data"]


async def test_solicitud_ajena(client, catalog, payments, ana):
    sid = await pedida(client, catalog, ana)

    assert (await client.get(f"{SOLICITUDES}/{sid}", headers=payments)).status_code == 404
    assert (await client.post(f"{SOLICITUDES}/{sid}/cancel", headers=payments)).status_code == 404
    assert (await client.get(f"{SOLICITUDES}/{sid}", headers=catalog)).json()["estado"] == "pendiente"
    assert (await client.get(f"{SOLICITUDES}/no-existe", headers=catalog)).status_code == 404
    assert (await client.post(f"{SOLICITUDES}/no-existe/cancel", headers=catalog)).status_code == 404


@pytest.mark.parametrize(("accion", "final"), [("approve", "aprobada"), ("reject", "rechazada")])
async def test_cancelar_una_decidida(client, catalog, admin, ana, accion, final):
    sid = await pedida(client, catalog, ana)
    await decidir(client, admin, sid, accion)

    r = await client.post(f"{SOLICITUDES}/{sid}/cancel", headers=catalog)

    assert r.status_code == 409 and r.json()["estado"] == final
    assert await estado(client, admin, sid) == final


async def test_listado_propio(client, catalog, payments, admin, ana):
    beto = await registrar(client, "beto@example.com")
    de_ana, de_beto = await pedida(client, catalog, ana), await pedida(client, catalog, beto)
    await pedida(client, payments, ana, rol="payments:operador")
    await decidir(client, admin, de_beto, "reject")

    async def ids(**params):
        r = await client.get(SOLICITUDES, params=params, headers=catalog)
        assert r.status_code == 200
        return [s["id"] for s in r.json()["items"]]

    assert await ids() == [de_beto, de_ana]
    assert await ids(estado="pendiente") == [de_ana]
    assert await ids(user_id=beto) == [de_beto]
    assert await ids(rol="payments:operador") == []
    assert await ids(page=2, size=1) == [de_ana]
    for params in ({"estado": "otro"}, {"page": 0}, {"size": 101}):
        assert (await client.get(SOLICITUDES, params=params, headers=catalog)).status_code == 422


# --- Baja por el servicio ------------------------------------------------------------------------


@pytest.mark.parametrize("con_solicitud", [True, False])
async def test_quitar_un_rol(client, catalog, admin, ana, db, con_solicitud):
    if con_solicitud:
        sid = await pedida(client, catalog, ana)
        await decidir(client, admin, sid)
    else:
        await client.put(f"/api/v1/users/{ana}/roles/event_owner", headers=admin)

    r = await quitar(client, catalog, ana)

    assert r.status_code == 200 and r.json() == {"user_id": ana, "rol": "event_owner", "revocado": True}
    assert await roles(client, admin, ana) == ["customer"]  # vuelve a ser cliente
    [evento] = [e for e in eventos(db, "RolRevocado") if e["data"]["rol"] == "event_owner"]
    assert evento["data"] == {"user_id": ana, "rol": "event_owner", "revocado_por": "svc:catalog"}
    repetida = await quitar(client, catalog, ana)
    assert repetida.status_code == 200 and repetida.json()["revocado"] is False
    assert len([e for e in eventos(db, "RolRevocado") if e["data"]["rol"] == "event_owner"]) == 1
    if con_solicitud:
        assert await estado(client, admin, sid) == "aprobada"
        await pedida(client, catalog, ana)  # se puede volver a pedir


@pytest.mark.parametrize("rol", ["admin", "customer", "payments:operador"])
async def test_quitar_un_rol_no_habilitado(client, catalog, admin, ana, rol):
    await client.put(f"/api/v1/users/{ana}/roles/{rol}", headers=admin)

    assert (await quitar(client, catalog, ana, rol)).status_code == 403
    assert rol in await roles(client, admin, ana)


async def test_quitar_errores(client, catalog, ana):
    assert (await quitar(client, catalog, "no-existe")).status_code == 404
    assert (await quitar(client, catalog, ana, "superuser")).status_code == 422
    r = await client.post(BAJAS, json={"user_id": ana, "rol": "event_owner", "motivo": "x"}, headers=catalog)
    assert r.status_code == 422


async def test_quitar_a_una_cuenta_inactiva(client, catalog, admin, ana):
    await client.put(f"/api/v1/users/{ana}/roles/event_owner", headers=admin)
    await client.post(f"/api/v1/users/{ana}/deactivate", headers=admin)

    assert (await quitar(client, catalog, ana)).json()["revocado"] is True


async def roles_al_renovar(client, refresh):
    r = await client.post("/api/v1/auth/refresh", cookies={"refresh_token": refresh})
    nuevo = client.cookies.get("refresh_token") or refresh
    client.cookies.clear()
    return jwt.decode(r.json()["access_token"], options={"verify_signature": False})["roles"], nuevo


async def test_la_sesion_renovada_refleja_la_aprobacion_y_la_baja(client, catalog, admin, ana):
    await client.post("/api/v1/auth/login", json={"email": "ana@example.com", "password": "demo1234"})
    refresh = client.cookies.get("refresh_token")
    client.cookies.clear()
    await decidir(client, admin, await pedida(client, catalog, ana))

    con_rol, refresh = await roles_al_renovar(client, refresh)
    await quitar(client, catalog, ana)
    sin_rol, _ = await roles_al_renovar(client, refresh)

    assert con_rol == ["event_owner"] and sin_rol == ["customer"]


# --- Administración ------------------------------------------------------------------------------


async def test_listado_de_administracion(client, catalog, payments, admin, identity_admin, ana):
    beto = await registrar(client, "beto@example.com")
    primera, segunda = await pedida(client, catalog, ana), await pedida(client, catalog, beto)
    reservada = await pedida(client, payments, ana, rol="payments:admin")
    rechazada = await pedida(client, payments, beto, rol="payments:operador")
    await decidir(client, admin, rechazada, "reject")

    async def listar(headers=admin, **params):
        r = await client.get(ADMIN_SOLICITUDES, params=params, headers=headers)
        assert r.status_code == 200
        return r.json()

    pendientes = await listar(estado="pendiente")
    assert [s["id"] for s in pendientes["items"]] == [primera, segunda, reservada] and pendientes["total"] == 3
    una = pendientes["items"][0]
    assert una["email"] == "ana@example.com" and una["nombre"] == "Ana Privada" and una["servicio"] == "catalog"
    assert una["puede_decidir"] is True and una["decidida_por"] is None
    [r] = (await listar(estado="rechazada"))["items"]
    assert r["id"] == rechazada and r["decidida_por"] == sub(admin) and r["decidida_en"]
    assert [s["id"] for s in (await listar(rol="payments:admin"))["items"]] == [reservada]
    assert len((await listar(page=2, size=3))["items"]) == 1

    vistas = {s["id"]: s["puede_decidir"] for s in (await listar(identity_admin, estado="pendiente"))["items"]}
    assert vistas == {primera: True, segunda: True, reservada: False}
    for params in ({"estado": "otro"}, {"page": 0}, {"size": 101}):
        assert (await client.get(ADMIN_SOLICITUDES, params=params, headers=admin)).status_code == 422


ENDPOINTS_DE_ADMIN = [
    ("GET", ADMIN_SOLICITUDES),
    ("GET", f"{ADMIN_SOLICITUDES}/x"),
    ("POST", f"{ADMIN_SOLICITUDES}/x/approve"),
    ("POST", f"{ADMIN_SOLICITUDES}/x/reject"),
]


@pytest.mark.parametrize(("metodo", "ruta"), ENDPOINTS_DE_ADMIN)
async def test_endpoints_de_administracion_solo_para_administradores(client, admin, metodo, ruta):
    async def llamar(headers=None):
        return (await client.request(metodo, ruta, headers=headers)).status_code

    assert await llamar() == 401
    assert await llamar(await de_usuario(client, "owner@ticketera.local")) == 403
    assert await llamar(await de_servicio(client, "raro")) == 403  # servicio con identity:admin
    assert await llamar(await de_servicio(client, "catalog")) == 403
    assert await llamar(admin) == (200 if ruta == ADMIN_SOLICITUDES else 404)


async def test_aprobar(client, catalog, admin, ana, db):
    sid = await pedida(client, catalog, ana)

    r = await decidir(client, admin, sid)

    assert r.status_code == 200 and r.json()["estado"] == "aprobada" and r.json()["decidida_por"] == sub(admin)
    assert await roles(client, admin, ana) == ["event_owner"]
    [aprobada] = eventos(db, "SolicitudRolAprobada")
    assert aprobada["data"]["decidida_por"] == sub(admin) and aprobada["data"]["referencia"] == "tramite-7"
    [asignado] = [e for e in eventos(db, "RolAsignado") if e["data"]["user_id"] == ana]
    assert asignado["data"]["asignado_por"] == sub(admin)
    propia = (await client.get(f"{SOLICITUDES}/{sid}", headers=catalog)).json()
    assert propia["estado"] == "aprobada" and "decidida_por" not in propia


async def test_rechazar(client, catalog, admin, ana, db):
    sid = await pedida(client, catalog, ana)

    r = await decidir(client, admin, sid, "reject")

    assert r.status_code == 200 and r.json()["estado"] == "rechazada"
    assert await roles(client, admin, ana) == ["customer"]
    assert len(eventos(db, "SolicitudRolRechazada")) == 1 and not eventos(db, "SolicitudRolAprobada")


@pytest.mark.parametrize("primera", ["approve", "reject", "cancel"])
@pytest.mark.parametrize("segunda", ["approve", "reject"])
async def test_decidir_una_ya_decidida(client, catalog, admin, ana, db, primera, segunda):
    sid = await pedida(client, catalog, ana)
    if primera == "cancel":
        await client.post(f"{SOLICITUDES}/{sid}/cancel", headers=catalog)
    else:
        await decidir(client, admin, sid, primera)
    final, antes = await estado(client, admin, sid), await roles(client, admin, ana)

    r = await decidir(client, admin, sid, segunda)

    assert r.status_code == 409 and r.json()["estado"] == final and r.json()["detail"]
    assert await estado(client, admin, sid) == final and await roles(client, admin, ana) == antes
    assert len(eventos(db, "SolicitudRolAprobada", "SolicitudRolRechazada", "SolicitudRolCancelada")) == 1


async def test_si_falla_al_confirmar_no_cambia_nada(client, catalog, admin, ana, db):
    sid = await pedida(client, catalog, ana)
    with db.begin() as conn:  # la inserción del rol falla al final de la transacción
        conn.execute(
            text(
                "CREATE FUNCTION falla() RETURNS trigger AS $$ BEGIN RAISE EXCEPTION 'falla'; END $$ LANGUAGE plpgsql;"
                "CREATE CONSTRAINT TRIGGER t_falla AFTER INSERT ON usuario_rol"
                " DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION falla()"
            )
        )
    try:
        with pytest.raises(Exception, match="falla"):
            await decidir(client, admin, sid)
    finally:
        with db.begin() as conn:
            conn.execute(text("DROP TRIGGER t_falla ON usuario_rol; DROP FUNCTION falla()"))

    assert await estado(client, admin, sid) == "pendiente" and await roles(client, admin, ana) == ["customer"]
    assert not eventos(db, "SolicitudRolAprobada")


async def test_decidir_con_cookie_desde_otro_origen(client, catalog, admin, ana):
    sid = await pedida(client, catalog, ana)
    await client.post("/api/v1/auth/login", json={"email": "admin@ticketera.local", "password": "admin1234"})

    r = await client.post(f"{ADMIN_SOLICITUDES}/{sid}/approve", headers={"Origin": "https://evil.example"})
    client.cookies.clear()

    assert r.status_code == 403 and await estado(client, admin, sid) == "pendiente"


async def test_eventos_en_su_stream_sin_datos_personales_y_con_redis_caido(
    client, catalog, admin, ana, db, redis_client
):
    caido = crear_cliente_redis("redis://127.0.0.1:1/0")
    relay = OutboxRelay(db, caido)
    sid = await pedida(client, catalog, ana)
    assert (await decidir(client, admin, sid)).status_code == 200
    with pytest.raises(Exception):  # noqa: B017 - cualquier error de conexión
        relay.publicar_pendientes()

    relay.client = redis_client
    while relay.publicar_pendientes():
        pass

    mensajes = redis_client.xrange(STREAM_SOLICITUD_ROL)
    assert [m["event_type"] for _, m in mensajes] == ["SolicitudRolCreada", "SolicitudRolAprobada"]
    crudo = repr(mensajes)
    for privado in ("Resumen privado", "localhost:3002", "ana@example.com", "Ana Privada"):
        assert privado not in crudo


# --- Límites de identity:admin -------------------------------------------------------------------


async def test_identity_admin_decide_una_comun(client, catalog, admin, identity_admin, ana):
    assert (await decidir(client, identity_admin, await pedida(client, catalog, ana))).status_code == 200
    assert "event_owner" in await roles(client, admin, ana)


@pytest.mark.parametrize("accion", ["approve", "reject"])
async def test_identity_admin_no_decide_roles_de_administracion(client, payments, admin, identity_admin, ana, accion):
    sid = await pedida(client, payments, ana, rol="payments:admin")

    assert (await decidir(client, identity_admin, sid, accion)).status_code == 403
    assert await estado(client, admin, sid) == "pendiente"
    assert (await decidir(client, admin, sid, accion)).status_code == 200


@pytest.mark.parametrize("rol", ["admin", "identity:admin"])
async def test_identity_admin_no_decide_sobre_administradores(client, catalog, admin, identity_admin, ana, rol):
    await client.put(f"/api/v1/users/{ana}/roles/{rol}", headers=admin)
    sid = await pedida(client, catalog, ana)

    assert (await decidir(client, identity_admin, sid)).status_code == 403
    assert "event_owner" not in await roles(client, admin, ana)


@pytest.mark.parametrize(
    ("cuenta", "rol", "codigo"),
    [
        ("comun", "event_owner", 200),
        ("comun", "catalog:moderator", 200),
        ("comun", "admin", 403),
        ("comun", "identity:admin", 403),
        ("comun", "payments:admin", 403),
        ("propia", "event_owner", 200),
        ("propia", "admin", 403),
        ("propia", "payments:admin", 403),
        ("admin", "event_owner", 403),
        ("identity:admin", "event_owner", 403),
    ],
)
@pytest.mark.parametrize("metodo", ["PUT", "DELETE"])
async def test_identity_admin_sobre_los_roles(client, admin, identity_admin, ana, cuenta, rol, codigo, metodo):
    usuario_id = sub(identity_admin) if cuenta == "propia" else ana
    if cuenta in ("admin", "identity:admin"):
        await client.put(f"/api/v1/users/{ana}/roles/{cuenta}", headers=admin)
    if metodo == "DELETE":
        await client.put(f"/api/v1/users/{usuario_id}/roles/{rol}", headers=admin)
    antes = await roles(client, admin, usuario_id)

    r = await client.request(metodo, f"/api/v1/users/{usuario_id}/roles/{rol}", headers=identity_admin)

    assert r.status_code == codigo
    despues = await roles(client, admin, usuario_id)
    assert despues == antes if codigo == 403 else (rol in despues) is (metodo == "PUT")


async def test_identity_admin_consulta_pero_no_activa_ni_desactiva(client, admin, identity_admin, ana):
    assert (await client.get("/api/v1/users", headers=identity_admin)).status_code == 200
    assert (await client.get(f"/api/v1/users/{ana}", headers=identity_admin)).status_code == 200
    for accion in ("deactivate", "activate"):
        assert (await client.post(f"/api/v1/users/{ana}/{accion}", headers=identity_admin)).status_code == 403
    assert (await client.get(f"/api/v1/users/{ana}", headers=admin)).json()["activo"] is True


async def test_administrador_de_otro_servicio(client, admin, ana):
    uid = await registrar(client, "pa@example.com")
    await client.put(f"/api/v1/users/{uid}/roles/payments:admin", headers=admin)
    pa = await de_usuario(client, "pa@example.com")

    assert (await client.put(f"/api/v1/users/{ana}/roles/event_owner", headers=pa)).status_code == 403
    assert (await client.get(ADMIN_SOLICITUDES, headers=pa)).status_code == 403


async def test_admin_con_los_dos_roles(client, admin, ana):
    await client.put(f"/api/v1/users/{sub(admin)}/roles/identity:admin", headers=admin)
    ambos = await de_usuario(client, "admin@ticketera.local", "admin1234")

    assert (await client.put(f"/api/v1/users/{ana}/roles/payments:admin", headers=ambos)).status_code == 200


async def test_rol_demasiado_largo(client, admin, ana):
    r = await client.put(f"/api/v1/users/{ana}/roles/a:{'b' * 80}", headers=admin)
    assert r.status_code == 422


# --- Cruces --------------------------------------------------------------------------------------


async def test_asignar_cierra_la_pendiente(client, catalog, admin, ana, db):
    sid = await pedida(client, catalog, ana)

    assert (await client.put(f"/api/v1/users/{ana}/roles/event_owner", headers=admin)).status_code == 200

    assert await estado(client, admin, sid) == "aprobada"
    assert len(eventos(db, "SolicitudRolAprobada")) == 1


async def test_desactivar_rechaza_y_reactivar_no_recupera(client, catalog, admin, ana, db):
    sid = await pedida(client, catalog, ana)

    await client.post(f"/api/v1/users/{ana}/deactivate", headers=admin)
    await client.post(f"/api/v1/users/{ana}/activate", headers=admin)

    assert await estado(client, admin, sid) == "rechazada"
    [evento] = eventos(db, "SolicitudRolRechazada")
    assert evento["data"]["decidida_por"] == sub(admin)


async def test_el_usuario_comun_no_ve_sus_solicitudes(client, catalog, ana):
    await pedida(client, catalog, ana)
    usuario = await de_usuario(client, "ana@example.com")

    me = (await client.get("/api/v1/users/me", headers=usuario)).json()

    assert set(me) == {"id", "email", "nombre", "roles", "activo", "creado_en"}
    assert (await client.get(SOLICITUDES, headers=usuario)).status_code == 403


# --- Concurrencia --------------------------------------------------------------------------------


async def a_la_vez(*llamadas):
    """Los endpoints son sincrónicos y corren en el threadpool: compiten de verdad en la base."""
    return await asyncio.wait_for(asyncio.gather(*llamadas), timeout=30)


async def cuentas(client, n=REPETICIONES):
    return [await registrar(client, f"c{i}@example.com") for i in range(n)]


def de(db, user_id, *tipos):
    return [e["event_type"] for e in eventos(db, *tipos) if e["data"]["user_id"] == user_id]


async def test_dos_creaciones(client, catalog, admin, db):
    for uid in await cuentas(client):
        r = await a_la_vez(*(pedir(client, catalog, uid) for _ in range(3)))

        assert sorted(x.status_code for x in r) == [200, 200, 201]
        assert len({x.json()["id"] for x in r}) == 1
        assert de(db, uid, "SolicitudRolCreada") == ["SolicitudRolCreada"]


async def test_creaciones_de_dos_servicios(client, catalog, db):
    otro = await de_servicio(client, "otro")
    for uid in await cuentas(client):
        r = await a_la_vez(pedir(client, catalog, uid), pedir(client, otro, uid))

        assert sorted(x.status_code for x in r) == [201, 409]
        assert len(de(db, uid, "SolicitudRolCreada")) == 1


async def test_dos_decisiones_opuestas(client, catalog, admin, db):
    for uid in await cuentas(client):
        sid = await pedida(client, catalog, uid)

        aprobar, rechazar = await a_la_vez(decidir(client, admin, sid), decidir(client, admin, sid, "reject"))

        assert sorted([aprobar.status_code, rechazar.status_code]) == [200, 409]
        gano_aprobar = aprobar.status_code == 200
        assert await estado(client, admin, sid) == ("aprobada" if gano_aprobar else "rechazada")
        assert ("event_owner" in await roles(client, admin, uid)) is gano_aprobar
        esperado = ["SolicitudRolAprobada"] if gano_aprobar else ["SolicitudRolRechazada"]
        assert de(db, uid, "SolicitudRolAprobada", "SolicitudRolRechazada") == esperado
        assert len(de(db, uid, "RolAsignado")) == gano_aprobar


async def test_dos_aprobaciones(client, catalog, admin, db):
    for uid in await cuentas(client):
        sid = await pedida(client, catalog, uid)

        r = await a_la_vez(decidir(client, admin, sid), decidir(client, admin, sid))

        assert sorted(x.status_code for x in r) == [200, 409]
        assert len(de(db, uid, "SolicitudRolAprobada")) == len(de(db, uid, "RolAsignado")) == 1


async def test_aprobacion_y_cancelacion(client, catalog, admin, db):
    for uid in await cuentas(client):
        sid = await pedida(client, catalog, uid)

        aprobar, cancelar = await a_la_vez(
            decidir(client, admin, sid), client.post(f"{SOLICITUDES}/{sid}/cancel", headers=catalog)
        )

        assert sorted([aprobar.status_code, cancelar.status_code]) == [200, 409]
        assert ("event_owner" in await roles(client, admin, uid)) is (aprobar.status_code == 200)
        assert len(de(db, uid, "SolicitudRolAprobada", "SolicitudRolCancelada")) == 1


async def test_aprobacion_y_asignacion_directa(client, catalog, admin, db):
    for uid in await cuentas(client):
        sid = await pedida(client, catalog, uid)

        aprobar, asignar = await a_la_vez(
            decidir(client, admin, sid), client.put(f"/api/v1/users/{uid}/roles/event_owner", headers=admin)
        )

        assert asignar.status_code == 200 and aprobar.status_code in (200, 409)
        assert await estado(client, admin, sid) == "aprobada"
        assert (await roles(client, admin, uid)).count("event_owner") == 1
        assert len(de(db, uid, "RolAsignado")) == len(de(db, uid, "SolicitudRolAprobada")) == 1


async def test_creacion_y_asignacion_directa(client, catalog, admin, db):
    for uid in await cuentas(client):
        crear, asignar = await a_la_vez(
            pedir(client, catalog, uid), client.put(f"/api/v1/users/{uid}/roles/event_owner", headers=admin)
        )

        assert asignar.status_code == 200 and crear.status_code in (201, 409)
        pendientes = await client.get(SOLICITUDES, params={"user_id": uid, "estado": "pendiente"}, headers=catalog)
        assert pendientes.json()["total"] == 0  # nunca queda pidiendo un rol que ya tiene
        assert len(de(db, uid, "RolAsignado")) == 1


async def test_aprobacion_y_desactivacion(client, catalog, admin, db):
    for uid in await cuentas(client):
        sid = await pedida(client, catalog, uid)

        aprobar, desactivar = await a_la_vez(
            decidir(client, admin, sid), client.post(f"/api/v1/users/{uid}/deactivate", headers=admin)
        )

        assert desactivar.status_code == 200 and aprobar.status_code in (200, 409)
        assert await estado(client, admin, sid) == ("aprobada" if aprobar.status_code == 200 else "rechazada")
        assert len(de(db, uid, "SolicitudRolAprobada", "SolicitudRolRechazada")) == 1


async def test_creacion_y_desactivacion(client, catalog, admin, db):
    for uid in await cuentas(client):
        crear, desactivar = await a_la_vez(
            pedir(client, catalog, uid), client.post(f"/api/v1/users/{uid}/deactivate", headers=admin)
        )

        assert desactivar.status_code == 200 and crear.status_code in (201, 409)
        pendientes = await client.get(SOLICITUDES, params={"user_id": uid, "estado": "pendiente"}, headers=catalog)
        assert pendientes.json()["total"] == 0  # nunca queda una pendiente de una cuenta inactiva


def de_rol(db, user_id, tipo, rol):
    """Eventos de un tipo y un rol: la exclusión de roles suma eventos de `customer`."""
    return [e for e in eventos(db, tipo) if e["data"]["user_id"] == user_id and e["data"]["rol"] == rol]


async def test_dos_bajas(client, catalog, admin, db):
    for uid in await cuentas(client):
        await client.put(f"/api/v1/users/{uid}/roles/event_owner", headers=admin)

        r = await a_la_vez(quitar(client, catalog, uid), quitar(client, catalog, uid))

        assert [x.status_code for x in r] == [200, 200]
        assert sorted(x.json()["revocado"] for x in r) == [False, True]
        assert len(de_rol(db, uid, "RolRevocado", "event_owner")) == 1


async def test_baja_y_aprobacion(client, catalog, admin, db):
    for uid in await cuentas(client):
        sid = await pedida(client, catalog, uid)

        baja, aprobar = await a_la_vez(quitar(client, catalog, uid), decidir(client, admin, sid))

        assert baja.status_code == aprobar.status_code == 200
        assert await estado(client, admin, sid) == "aprobada"
        # Si la baja se confirmó después quitó el rol; si se confirmó antes no tenía qué quitar.
        assert ("event_owner" in await roles(client, admin, uid)) is (not baja.json()["revocado"])
        assert len(de_rol(db, uid, "RolRevocado", "event_owner")) == baja.json()["revocado"]


async def test_baja_y_asignacion_directa(client, catalog, admin, db):
    for uid in await cuentas(client):
        baja, asignar = await a_la_vez(
            quitar(client, catalog, uid), client.put(f"/api/v1/users/{uid}/roles/event_owner", headers=admin)
        )

        assert baja.status_code == asignar.status_code == 200
        assert ("event_owner" in await roles(client, admin, uid)) is (not baja.json()["revocado"])
        assert len(de_rol(db, uid, "RolAsignado", "event_owner")) == 1
