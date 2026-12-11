"""`resolve_page_session`: renovación de sesión, sin bucle de renovación y páginas con rol."""

import httpx
import pytest

from ticketera_auth import (
    Allow,
    Forbidden,
    JwksKeyProvider,
    Redirect,
    StaticKeyProvider,
    TokenValidator,
    Unavailable,
    load_config,
    resolve_page_session,
)
from ticketera_auth.testing import issue_token

PAGE = "http://localhost:3002/mis-eventos"
REFRESH = "http://localhost:8001/api/v1/auth/refresh?next="
LOGIN = "http://localhost:3001/login?next="


@pytest.fixture
def validator(keypair):
    return TokenValidator(StaticKeyProvider(keypair.jwks), issuer="identity")


@pytest.fixture
def resolve(validator):
    async def _resolve(cookie_header, page_url=PAGE, required_roles=()):
        return await resolve_page_session(
            cookie_header, page_url, required_roles, config=load_config({}), validator=validator
        )

    return _resolve


# --- Renovación de sesión en las interfaces -------------------------------------------------------


async def test_access_token_vencido_redirige_al_refresh(resolve, keypair):
    session = await resolve(f"access_token={issue_token(keypair, ttl_seconds=-120)}")

    assert session == Redirect(f"{REFRESH}http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos")
    assert (
        session.redirect_to
        == "http://localhost:8001/api/v1/auth/refresh?next=http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos"
    )
    assert not session.forbidden and not session.unavailable


@pytest.mark.parametrize("cookie_header", [None, "", "theme=dark", "access_token="])
async def test_sin_cookie_redirige_al_refresh(resolve, cookie_header):
    session = await resolve(cookie_header)

    assert isinstance(session, Redirect)
    assert session.redirect_to.startswith(REFRESH)


async def test_token_invalido_redirige_al_refresh(resolve, other_keypair):
    session = await resolve(f"access_token={issue_token(other_keypair)}")

    assert isinstance(session, Redirect) and session.redirect_to.startswith(REFRESH)


async def test_next_codifica_la_url_completa(resolve):
    session = await resolve(None, page_url="http://localhost:3002/eventos/42?tab=precios&x=a b")

    assert session.redirect_to == (f"{REFRESH}http%3A%2F%2Flocalhost%3A3002%2Feventos%2F42%3Ftab%3Dprecios%26x%3Da%20b")


async def test_pagina_protegida_con_token_valido(resolve, keypair):
    session = await resolve(f"theme=dark; access_token={issue_token(keypair, sub='u-5', roles=['event_owner'])}")

    assert isinstance(session, Allow)
    assert session.principal.user_id == "u-5"
    assert session.principal.roles == {"event_owner"}
    assert session.redirect_to is None and not session.forbidden


async def test_usa_la_config_del_proceso_por_defecto(monkeypatch, validator):
    monkeypatch.setenv("AUTH_IDENTITY_PUBLIC_URL", "https://id.example")

    session = await resolve_page_session(None, PAGE, validator=validator)

    assert session.redirect_to.startswith("https://id.example/api/v1/auth/refresh?next=")


# --- Sin bucle de renovación ----------------------------------------------------------------------


async def test_renovacion_sin_token_valido_redirige_al_login(resolve):
    session = await resolve(None, page_url=f"{PAGE}?auth_refreshed=1")

    assert session == Redirect(f"{LOGIN}http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos&sesion=requerida")


async def test_login_conserva_los_otros_parametros(resolve, keypair):
    token = issue_token(keypair, ttl_seconds=-120)

    session = await resolve(f"access_token={token}", page_url=f"{PAGE}?tab=1&auth_refreshed=1&orden=fecha")

    destino = "http%3A%2F%2Flocalhost%3A3002%2Fmis-eventos%3Ftab%3D1%26orden%3Dfecha"
    assert session.redirect_to == f"{LOGIN}{destino}&sesion=requerida"
    assert "auth_refreshed" not in session.redirect_to


async def test_sesion_que_el_servicio_no_acepta_exige_ingresar(resolve, other_keypair):
    """Un token vigente para identity que este servicio rechaza: renueva una vez y después pide el login."""
    cookie = f"access_token={issue_token(other_keypair)}"

    primero = await resolve(cookie)
    despues = await resolve(cookie, page_url=f"{PAGE}?auth_refreshed=1")

    assert primero.redirect_to.startswith(REFRESH) and "sesion=" not in primero.redirect_to
    assert despues.redirect_to.startswith(LOGIN) and despues.redirect_to.endswith("&sesion=requerida")


async def test_renovacion_con_token_valido_permite(resolve, keypair):
    session = await resolve(f"access_token={issue_token(keypair)}", page_url=f"{PAGE}?auth_refreshed=1")

    assert isinstance(session, Allow)


async def test_auth_refreshed_distinto_de_1_no_cuenta(resolve):
    session = await resolve(None, page_url=f"{PAGE}?auth_refreshed=0")

    assert session.redirect_to.startswith(REFRESH)


# --- Página que exige un rol ------------------------------------------------------------------------


async def test_cliente_en_pagina_de_admin(resolve, keypair):
    session = await resolve(f"access_token={issue_token(keypair, roles=['customer'])}", required_roles=("admin",))

    assert session == Forbidden()
    assert session.forbidden and session.redirect_to is None and session.principal is None


async def test_usuario_con_alguno_de_los_roles(resolve, keypair):
    session = await resolve(
        f"access_token={issue_token(keypair, roles=['event_owner'])}", required_roles=("admin", "event_owner")
    )

    assert isinstance(session, Allow)


async def test_anonimo_en_pagina_con_rol_redirige(resolve):
    assert isinstance(await resolve(None, required_roles=("admin",)), Redirect)


# --- Sin claves de identity -----------------------------------------------------------------------


async def test_sin_claves_no_redirige(keypair):
    def down(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("identity caído", request=request)

    async def no_sleep(_):
        return None

    provider = JwksKeyProvider(
        "http://identity:8001/api/v1/auth/jwks", transport=httpx.MockTransport(down), sleep=no_sleep
    )
    validator = TokenValidator(provider, issuer="identity")

    session = await resolve_page_session(
        f"access_token={issue_token(keypair)}", PAGE, config=load_config({}), validator=validator
    )

    assert session == Unavailable()
    assert session.unavailable and session.redirect_to is None


async def test_pagina_con_cookie_de_servicio_es_sesion_invalida(resolve, keypair):
    token = issue_token(keypair, sub="svc:sales", roles=["admin"], token_use="service")

    result = await resolve(f"access_token={token}")

    assert isinstance(result, Redirect) and result.redirect_to.startswith(REFRESH)
