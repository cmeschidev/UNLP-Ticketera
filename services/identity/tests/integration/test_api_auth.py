"""5.2 y 5.3: registro, login, cookies, renovación, logout, JWKS y login por formulario."""

import asyncio
import json
import time

import jwt
import pytest
from sqlalchemy import func, select, text

from identity.infrastructure.models import RefreshTokenRow, SesionRefreshRow
from ticketera_auth import JwtAuthenticator, Principal, StaticKeyProvider, TokenValidator, load_config
from ticketera_ui import MenuConfig

pytestmark = pytest.mark.integration

UI = "http://localhost:3001"
NEXT = "http://localhost:3002/mis-eventos"
ENTRADA = "http://localhost:3002/events"
MIS_ENTRADAS = "http://localhost:3003/mis-entradas"


def cookies_de(response) -> dict[str, str]:
    """`{nombre: header Set-Cookie completo}`."""
    return {h.split("=", 1)[0]: h for h in response.headers.get_list("set-cookie")}


def attrs(header: str) -> set[str]:
    return {p.strip().lower() for p in header.split(";")[1:]}


async def registrar(client, email="ana@example.com", password="secreta123", nombre="Ana"):
    return await client.post("/api/v1/auth/register", json={"email": email, "nombre": nombre, "password": password})


async def login(client, email="ana@example.com", password="secreta123"):
    return await client.post("/api/v1/auth/login", json={"email": email, "password": password})


# --- Registro ------------------------------------------------------------------------------------


async def test_registro_exitoso(client):
    response = await registrar(client)

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "email", "nombre", "roles", "activo", "creado_en"}
    assert body["email"] == "ana@example.com" and body["nombre"] == "Ana" and body["roles"] == ["customer"]


@pytest.mark.parametrize(
    "payload",
    [
        {"email": "mal", "nombre": "Ana", "password": "secreta123"},
        {"email": "ana@example.com", "password": "secreta123"},
        {"email": "ana@example.com", "nombre": "", "password": "secreta123"},
        {"email": "ana@example.com", "nombre": "Ana", "password": "1234567"},
    ],
)
async def test_registro_con_datos_invalidos(client, db, payload):
    response = await client.post("/api/v1/auth/register", json=payload)

    assert response.status_code == 422
    assert isinstance(response.json()["detail"], list)
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM usuario WHERE email = 'ana@example.com'")).scalar() == 0


async def test_email_repetido_con_otras_mayusculas(client):
    await registrar(client)
    response = await registrar(client, email="Ana@Example.COM")
    assert response.status_code == 409


async def test_registro_repetido(client):
    first = await registrar(client, email="carla@example.com", nombre="Carla")
    second = await registrar(client, email="carla@example.com", nombre="Carla")
    assert (first.status_code, second.status_code) == (201, 409)


async def test_registros_concurrentes_por_http(client, db):
    responses = await asyncio.gather(*(registrar(client, email="bob@example.com") for _ in range(10)))

    assert sorted(r.status_code for r in responses) == [201] + [409] * 9
    with db.connect() as conn:
        assert conn.execute(text("SELECT count(*) FROM usuario WHERE email='bob@example.com'")).scalar() == 1


async def test_contrasenia_guardada_como_hash_y_fuera_de_los_logs(client, db, stdout_events):
    await registrar(client, password="secreta123")
    await login(client, password="secreta123")
    await login(client, password="otra-clave-mala")

    with db.connect() as conn:
        guardado = conn.execute(text("SELECT password_hash FROM usuario WHERE email='ana@example.com'")).scalar()
    assert guardado.startswith("$argon2id$") and "secreta123" not in guardado
    salida = json.dumps(stdout_events())
    assert "secreta123" not in salida and "otra-clave-mala" not in salida


# --- Login por API -------------------------------------------------------------------------------


async def test_login_con_cookies_y_atributos(client):
    await registrar(client)

    response = await login(client, email="ANA@example.com")

    assert response.status_code == 200
    body = response.json()
    assert body["token_type"] == "Bearer" and body["expires_in"] == 900 and body["access_token"]
    cookies = cookies_de(response)
    assert attrs(cookies["access_token"]) >= {"httponly", "samesite=lax", "path=/", "max-age=900"}
    assert attrs(cookies["refresh_token"]) >= {"httponly", "samesite=lax", "path=/api/v1/auth", "max-age=604800"}
    assert not any("secure" in attrs(c) for c in cookies.values())


async def test_cookies_secure_si_esta_configurado(make_container, make_client):
    container = make_container(cookie_secure=True)
    async with make_client(container) as client:
        await registrar(client)
        response = await login(client)
    assert all("secure" in attrs(c) for c in cookies_de(response).values())


async def test_limite_de_login_por_ip_por_defecto(client):
    await registrar(client)
    for _ in range(30):
        assert (await login(client)).status_code == 200

    response = await login(client)

    assert response.status_code == 429 and 1 <= int(response.headers["Retry-After"]) <= 60


async def test_limite_de_login_por_ip_configurado_mas_alto(make_container, make_client):
    container = make_container(login_intentos_por_ip=60)
    container.bootstrap()
    async with make_client(container) as client:
        await registrar(client)
        codigos = [(await login(client)).status_code for _ in range(45)]
    assert codigos == [200] * 45  # más de los 30 de siempre, desde la misma IP


async def test_token_con_los_roles_de_la_cuenta(client):
    await client.post("/api/v1/auth/register", json={"email": "x@example.com", "nombre": "X", "password": "secreta123"})
    response = await login(client, email="owner@ticketera.local", password="demo1234")

    claims = jwt.decode(response.json()["access_token"], options={"verify_signature": False})
    assert claims["roles"] == ["event_owner"] and claims["iss"] == "identity"
    assert claims["exp"] - claims["iat"] == 900 and claims["sub"] and claims["jti"]


async def test_error_de_login_indistinguible(client, container):
    await registrar(client)
    await registrar(client, email="inactivo@example.com")
    admin = (await login(client, email="admin@ticketera.local", password="admin1234")).json()["access_token"]
    inactivo = (
        await client.get("/api/v1/users", params={"email": "inactivo"}, headers={"Authorization": f"Bearer {admin}"})
    ).json()["items"][0]
    await client.post(f"/api/v1/users/{inactivo['id']}/deactivate", headers={"Authorization": f"Bearer {admin}"})
    client.cookies.clear()

    respuestas = [
        await login(client, password="incorrecta1"),
        await login(client, email="nadie@example.com"),
        await login(client, email="inactivo@example.com"),
    ]

    assert [r.status_code for r in respuestas] == [401, 401, 401]
    assert all(r.json() == {"detail": "Email o contraseña incorrectos"} for r in respuestas)
    assert all("set-cookie" not in r.headers for r in respuestas)


async def test_limite_por_email_responde_429_con_retry_after(client):
    await registrar(client)
    for _ in range(5):
        assert (await login(client, password="mala-clave")).status_code == 401

    response = await login(client)

    assert response.status_code == 429
    assert 0 < int(response.headers["Retry-After"]) <= 900


# --- Renovación ----------------------------------------------------------------------------------


async def test_renovacion_exitosa(client, db):
    await registrar(client)
    anterior = cookies_de(await login(client))["refresh_token"]

    response = await client.get("/api/v1/auth/refresh", params={"next": NEXT})

    assert response.status_code == 302
    assert response.headers["location"] == f"{NEXT}?auth_refreshed=1"
    nuevas = cookies_de(response)
    assert {"access_token", "refresh_token"} <= set(nuevas) and nuevas["refresh_token"] != anterior
    with db.connect() as conn:
        assert (
            conn.execute(
                select(func.count()).select_from(RefreshTokenRow).where(RefreshTokenRow.rotado_en.isnot(None))
            ).scalar()
            == 1
        )


async def test_roles_actualizados_al_renovar(client):
    await registrar(client)
    cliente = await login(client)
    usuario_id = jwt.decode(cliente.json()["access_token"], options={"verify_signature": False})["sub"]
    refresh = client.cookies.get("refresh_token")
    admin = (await login(client, email="admin@ticketera.local", password="admin1234")).json()["access_token"]
    await client.put(f"/api/v1/users/{usuario_id}/roles/event_owner", headers={"Authorization": f"Bearer {admin}"})
    client.cookies.clear()

    response = await client.post("/api/v1/auth/refresh", cookies={"refresh_token": refresh})

    claims = jwt.decode(response.json()["access_token"], options={"verify_signature": False})
    assert "event_owner" in claims["roles"]


async def test_sin_refresh_token(client):
    response = await client.get("/api/v1/auth/refresh", params={"next": "http://localhost:3002/x"})

    assert response.status_code == 302
    assert response.headers["location"] == f"{UI}/login?next=http%3A%2F%2Flocalhost%3A3002%2Fx&sesion=requerida"


@pytest.mark.parametrize("params", [{}, {"next": "https://evil.example"}, {"next": "javascript:alert(1)"}])
async def test_sin_refresh_token_ni_destino_permitido(client, params):
    response = await client.get("/api/v1/auth/refresh", params=params)

    assert response.status_code == 302 and response.headers["location"] == f"{UI}/login?sesion=requerida"


@pytest.mark.parametrize("caso", ["revocado", "vencido", "inactivo"])
async def test_refresh_invalido_redirige_y_borra_la_cookie(client, db, caso):
    await registrar(client)
    respuesta_login = await login(client)
    if caso == "revocado":
        await client.post("/api/v1/auth/logout")
        client.cookies.set(
            "refresh_token",
            cookies_de(respuesta_login)["refresh_token"].split(";")[0].split("=", 1)[1],
            path="/api/v1/auth",
        )
    elif caso == "vencido":
        with db.begin() as conn:
            conn.execute(text("UPDATE refresh_token SET vence_en = now() - interval '1 second'"))
    else:
        with db.begin() as conn:
            conn.execute(text("UPDATE usuario SET activo = false WHERE email = 'ana@example.com'"))

    response = await client.get("/api/v1/auth/refresh", params={"next": NEXT})

    assert response.status_code == 302
    assert response.headers["location"] == (
        f"{UI}/login?next=http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos&sesion=requerida"
    )
    cookies = cookies_de(response)
    assert set(cookies) == {"refresh_token"} and "max-age=0" in attrs(cookies["refresh_token"])


@pytest.mark.parametrize(
    "destino", ["https://evil.example/robar", "javascript:alert(1)", "//evil.example", "/cuenta", None]
)
async def test_renovacion_sin_destino_permitido_va_a_la_url_de_inicio(client, destino):
    await registrar(client)
    await login(client)

    response = await client.get("/api/v1/auth/refresh", params={"next": destino} if destino else {})

    assert response.status_code == 302 and response.headers["location"] == f"{MIS_ENTRADAS}?auth_refreshed=1"
    assert {"access_token", "refresh_token"} <= set(cookies_de(response))


async def test_renovacion_usa_los_roles_actuales_para_el_destino(client, db):
    await registrar(client)
    await login(client)
    with db.begin() as conn:
        conn.execute(
            text("INSERT INTO usuario_rol (usuario_id, rol) SELECT id, 'admin' FROM usuario WHERE email = :e"),
            {"e": "ana@example.com"},
        )

    response = await client.get("/api/v1/auth/refresh")

    assert response.headers["location"] == f"{UI}/admin/usuarios?auth_refreshed=1"


async def test_renovacion_por_api(client):
    await registrar(client)
    await login(client)

    ok = await client.post("/api/v1/auth/refresh")
    client.cookies.clear()
    sin_cookie = await client.post("/api/v1/auth/refresh")

    assert ok.status_code == 200 and ok.json()["access_token"] and "refresh_token" in cookies_de(ok)
    assert sin_cookie.status_code == 401


async def test_reuso_revoca_la_familia(make_container, make_client, db, stdout_events):
    container = make_container(refresh_reuse_grace_seconds=1)
    async with make_client(container) as client:
        await registrar(client)
        await login(client)
        robado = client.cookies.get("refresh_token")
        await client.post("/api/v1/auth/refresh")  # el dueño rota
        time.sleep(1.2)

        reuso = await client.post("/api/v1/auth/refresh", cookies={"refresh_token": robado})
        vigente = await client.post("/api/v1/auth/refresh")

    assert reuso.status_code == 401 and vigente.status_code == 401
    with db.connect() as conn:
        assert (
            conn.execute(
                select(func.count()).select_from(SesionRefreshRow).where(SesionRefreshRow.revocada_en.is_(None))
            ).scalar()
            == 0
        )
    eventos = stdout_events()
    assert any(e["event"] == "refresh_reuse_detected" and e["level"] == "warning" for e in eventos)
    assert robado not in json.dumps(eventos)


async def test_dos_pestanias_renuevan_a_la_vez(client, db):
    await registrar(client)
    await login(client)
    refresh = client.cookies.get("refresh_token")
    client.cookies.clear()

    respuestas = await asyncio.gather(
        *(
            client.get("/api/v1/auth/refresh", params={"next": NEXT}, cookies={"refresh_token": refresh})
            for _ in range(2)
        )
    )

    assert all(r.status_code == 302 and r.headers["location"].endswith("auth_refreshed=1") for r in respuestas)
    assert all("access_token" in cookies_de(r) for r in respuestas)
    assert sum("refresh_token" in cookies_de(r) for r in respuestas) == 1
    with db.connect() as conn:
        assert conn.execute(select(func.count()).select_from(RefreshTokenRow)).scalar() == 2
        assert (
            conn.execute(
                select(func.count()).select_from(SesionRefreshRow).where(SesionRefreshRow.revocada_en.isnot(None))
            ).scalar()
            == 0
        )


# --- Logout --------------------------------------------------------------------------------------


async def test_logout_con_sesion(client):
    await registrar(client)
    await login(client)
    refresh = client.cookies.get("refresh_token")

    response = await client.post("/api/v1/auth/logout")

    assert response.status_code == 204
    cookies = cookies_de(response)
    assert "max-age=0" in attrs(cookies["access_token"]) and "max-age=0" in attrs(cookies["refresh_token"])
    assert (await client.post("/api/v1/auth/refresh", cookies={"refresh_token": refresh})).status_code == 401


async def test_logout_sin_sesion(client):
    assert (await client.post("/api/v1/auth/logout")).status_code == 204


async def test_logout_desde_la_interfaz(client):
    await registrar(client)
    await login(client)

    response = await client.post("/api/v1/auth/logout", params={"next": ENTRADA}, headers={"Origin": UI})
    repetido = await client.post("/api/v1/auth/logout", params={"next": ENTRADA}, headers={"Origin": UI})

    for r in (response, repetido):
        assert r.status_code == 303 and r.headers["location"] == ENTRADA
        assert {"access_token", "refresh_token"} <= set(cookies_de(r))


async def test_logout_vuelve_a_otro_destino_permitido(client):
    response = await client.post("/api/v1/auth/logout", params={"next": f"{UI}/login"})
    assert response.status_code == 303 and response.headers["location"] == f"{UI}/login"


@pytest.mark.parametrize("destino", ["https://evil.example", "javascript:alert(1)", "/cuenta"])
async def test_logout_con_un_destino_no_permitido_va_a_la_entrada(client, destino):
    await registrar(client)
    await login(client)

    response = await client.post("/api/v1/auth/logout", params={"next": destino})

    assert response.status_code == 303 and response.headers["location"] == ENTRADA
    assert {"access_token", "refresh_token"} <= set(cookies_de(response))


async def test_logout_desde_otro_origen(client):
    response = await client.post("/api/v1/auth/logout", headers={"Origin": "https://evil.example"})
    assert response.status_code == 403


# --- JWKS y clave ----------------------------------------------------------------------------


async def test_jwks(client):
    await registrar(client)
    token = (await login(client)).json()["access_token"]

    response = await client.get("/api/v1/auth/jwks")

    assert response.status_code == 200
    [jwk] = response.json()["keys"]
    assert jwk["kty"] == "RSA" and jwk["use"] == "sig" and jwk["alg"] == "RS256"
    assert not {"d", "p", "q"} & set(jwk)
    assert jwk["kid"] == jwt.get_unverified_header(token)["kid"]
    result = await TokenValidator(StaticKeyProvider(response.json()), issuer="identity").validate(token)
    assert isinstance(result, Principal) and result.roles == {"customer"}


async def test_reinicio_con_la_misma_clave(make_container, make_client):
    async with make_client(make_container()) as client:
        await registrar(client)
        token = (await login(client)).json()["access_token"]
        kid = (await client.get("/api/v1/auth/jwks")).json()["keys"][0]["kid"]

    async with make_client(make_container()) as reiniciado:  # otra instancia, mismo volumen de la clave
        assert (await reiniciado.get("/api/v1/auth/jwks")).json()["keys"][0]["kid"] == kid
        assert (
            await reiniciado.get("/api/v1/users/me", headers={"Authorization": f"Bearer {token}"})
        ).status_code == 200


async def test_ningun_log_contiene_tokens(client, stdout_events):
    await registrar(client)
    login_resp = await login(client)
    access = login_resp.json()["access_token"]
    refresh = client.cookies.get("refresh_token")
    renovado = await client.post("/api/v1/auth/refresh")
    await client.get("/api/v1/users/me", headers={"Authorization": f"Bearer {access}"})
    await client.post("/api/v1/auth/logout")

    salida = json.dumps(stdout_events())
    for valor in (access, refresh, renovado.json()["access_token"], *access.split(".")):
        assert valor not in salida


# --- 5.3: login por formulario ---------------------------------------------------------------


async def test_login_form_exitoso(client):
    await registrar(client)

    response = await client.post(
        "/api/v1/auth/login/form",
        data={"email": "ana@example.com", "password": "secreta123", "next": NEXT},
        headers={"Origin": UI},
    )

    assert response.status_code == 303 and response.headers["location"] == NEXT
    assert {"access_token", "refresh_token"} <= set(cookies_de(response))


async def test_login_form_fallido(client):
    await registrar(client)

    response = await client.post(
        "/api/v1/auth/login/form", data={"email": "ana@example.com", "password": "mala-clave", "next": NEXT}
    )

    assert response.status_code == 303
    assert (
        response.headers["location"]
        == f"{UI}/login?error=credenciales&next=http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos"
    )
    assert "set-cookie" not in response.headers


def ingresar(client, email="ana@example.com", password="secreta123", **datos):
    return client.post("/api/v1/auth/login/form", data={"email": email, "password": password, **datos})


@pytest.mark.parametrize(
    ("email", "password", "destino"),
    [
        ("admin@ticketera.local", "admin1234", f"{UI}/admin/usuarios"),
        ("cliente@ticketera.local", "demo1234", MIS_ENTRADAS),
        ("owner@ticketera.local", "demo1234", ENTRADA),
    ],
)
async def test_login_form_sin_next_va_a_la_url_de_inicio(client, email, password, destino):
    respuestas = [await ingresar(client, email, password) for _ in range(2)]  # enviado dos veces

    for r in respuestas:
        assert r.status_code == 303 and r.headers["location"] == destino
    assert len({cookies_de(r)["refresh_token"] for r in respuestas}) == 2


async def test_login_form_de_un_owner_con_su_pagina_disponible(make_container, make_client):
    container = make_container()
    container.menu_config = MenuConfig.from_env({"TICKETERA_MENU_MIS_EVENTOS": "true"})
    container.bootstrap()
    async with make_client(container) as client:
        response = await ingresar(client, "owner@ticketera.local", "demo1234")

    assert response.headers["location"] == "http://localhost:3002/owner/events"


async def test_login_form_de_una_cuenta_sin_destino_propio(client, db):
    await registrar(client)
    with db.begin() as conn:
        conn.execute(
            text("DELETE FROM usuario_rol WHERE usuario_id = (SELECT id FROM usuario WHERE email = 'ana@example.com')")
        )

    assert (await ingresar(client)).headers["location"] == ENTRADA


async def test_login_form_con_urls_configuradas(make_container, make_client):
    """La URL de inicio sale de la configuración propia: no pasa por los orígenes permitidos."""
    container = make_container()
    container.menu_config = MenuConfig.from_env({"TICKETERA_SALES_UI_URL": "https://ventas.ejemplo.test"})
    container.bootstrap()
    async with make_client(container) as client:
        await registrar(client)
        propia = await ingresar(client)
        ajena = await ingresar(client, next="https://ventas.ejemplo.test/eventos/e-1")

    for r in (propia, ajena):
        assert r.headers["location"] == "https://ventas.ejemplo.test/mis-entradas"


@pytest.mark.parametrize("destino", ["https://evil.example/robar", "javascript:alert(1)", "//evil.example"])
async def test_login_form_con_un_destino_no_permitido(client, destino):
    await registrar(client)

    response = await ingresar(client, next=destino)

    assert response.status_code == 303 and response.headers["location"] == MIS_ENTRADAS


async def test_login_form_por_limite(client):
    await registrar(client)
    for _ in range(5):
        await client.post("/api/v1/auth/login/form", data={"email": "ana@example.com", "password": "mala-clave"})

    response = await client.post(
        "/api/v1/auth/login/form", data={"email": "ana@example.com", "password": "secreta123", "next": NEXT}
    )

    assert response.status_code == 303
    assert response.headers["location"].startswith(f"{UI}/login?error=limite&next=")
    assert "set-cookie" not in response.headers


async def test_login_form_desde_otro_sitio(client):
    await registrar(client)

    response = await client.post(
        "/api/v1/auth/login/form",
        data={"email": "ana@example.com", "password": "secreta123"},
        headers={"Origin": "https://evil.example"},
    )

    assert response.status_code == 403 and "set-cookie" not in response.headers


async def test_autenticador_propio_valida_tokens_emitidos(container):
    token = container.issuer.emitir("u-1", {"customer"}).token
    result = await JwtAuthenticator(load_config({}), key_provider=StaticKeyProvider(container.issuer.jwks))(
        {"authorization": f"Bearer {token}"}
    )
    assert result.user_id == "u-1"
