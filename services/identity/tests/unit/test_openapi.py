"""5.5: `/openapi.json` documenta todos los endpoints de la tabla del design."""

import pytest
from fastapi.testclient import TestClient

from identity.container import Container
from identity.presentation.api.app import create_app
from identity.settings import IdentitySettings
from ticketera_auth import load_config

# (método, path, tag, modelo de respuesta OK o None, códigos de error documentados)
ENDPOINTS = [
    ("post", "/api/v1/auth/register", "auth", "UsuarioOut", {"409", "422"}),
    ("post", "/api/v1/auth/login", "auth", "TokenOut", {"401", "422", "429"}),
    ("post", "/api/v1/auth/login/form", "auth", None, {"303", "403"}),
    ("get", "/api/v1/auth/refresh", "auth", None, {"302"}),
    ("post", "/api/v1/auth/refresh", "auth", "TokenOut", {"401"}),
    ("post", "/api/v1/auth/logout", "auth", None, {"303", "403"}),
    ("get", "/api/v1/auth/jwks", "auth", "JwksOut", set()),
    ("post", "/api/v1/auth/password-reset", "auth", "RecuperacionOut", {"422", "429"}),
    ("post", "/api/v1/auth/password-reset/form", "auth", None, {"303", "403"}),
    ("post", "/api/v1/auth/password-reset/confirm", "auth", None, {"204", "400", "422"}),
    ("get", "/api/v1/users/contacts", "users", None, {"401", "403", "422"}),
    ("get", "/api/v1/users/{usuario_id}/contact", "users", "ContactoOut", {"401", "403", "404"}),
    ("get", "/api/v1/users/me", "users", "UsuarioOut", {"401"}),
    ("get", "/api/v1/users", "users", "PaginaUsuarios", {"401", "403", "422"}),
    ("get", "/api/v1/users/{usuario_id}", "users", "UsuarioOut", {"401", "403", "404"}),
    ("put", "/api/v1/users/{usuario_id}/roles/{rol}", "users", "UsuarioOut", {"401", "403", "404", "422"}),
    ("delete", "/api/v1/users/{usuario_id}/roles/{rol}", "users", "UsuarioOut", {"401", "403", "404", "409", "422"}),
    ("post", "/api/v1/users/{usuario_id}/deactivate", "users", "UsuarioOut", {"401", "403", "404", "409"}),
    ("post", "/api/v1/users/{usuario_id}/activate", "users", "UsuarioOut", {"401", "403", "404"}),
    ("post", "/api/v1/oauth/token", "oauth", "TokenServicioOut", {"400", "401", "429"}),
    ("post", "/api/v1/role-requests", "role-requests", "SolicitudOut", {"200", "401", "403", "404", "409", "422"}),
    ("get", "/api/v1/role-requests", "role-requests", "PaginaSolicitudes", {"401", "403", "422"}),
    ("get", "/api/v1/role-requests/{solicitud_id}", "role-requests", "SolicitudOut", {"401", "403", "404"}),
    (
        "post",
        "/api/v1/role-requests/{solicitud_id}/cancel",
        "role-requests",
        "SolicitudOut",
        {"401", "403", "404", "409"},
    ),
    ("post", "/api/v1/role-revocations", "role-requests", "RolQuitadoOut", {"401", "403", "404", "422"}),
    ("get", "/api/v1/admin/role-requests", "role-requests-admin", "PaginaSolicitudesAdmin", {"401", "403", "422"}),
    (
        "get",
        "/api/v1/admin/role-requests/{solicitud_id}",
        "role-requests-admin",
        "SolicitudAdminOut",
        {"401", "403", "404"},
    ),
    (
        "post",
        "/api/v1/admin/role-requests/{solicitud_id}/approve",
        "role-requests-admin",
        "SolicitudAdminOut",
        {"401", "403", "404", "409"},
    ),
    (
        "post",
        "/api/v1/admin/role-requests/{solicitud_id}/reject",
        "role-requests-admin",
        "SolicitudAdminOut",
        {"401", "403", "404", "409"},
    ),
    ("get", "/api/v1/estadisticas", "estadisticas", "EstadoServicio", {"401", "403"}),
    ("get", "/health", "health", "HealthOut", set()),
    ("get", "/health/ready", "health", "ReadyOut", {"503"}),
]


@pytest.fixture(scope="module")
def spec():
    app = create_app(Container(IdentitySettings(), load_config({})), run_lifespan=False)
    client = TestClient(app)  # sin `with`: no corre el lifespan (no hace falta base ni Redis)
    response = client.get("/openapi.json")
    assert response.status_code == 200 and client.get("/docs").status_code == 200
    return response.json()


@pytest.mark.parametrize(("method", "path", "tag", "model", "errors"), ENDPOINTS, ids=lambda v: str(v))
def test_endpoint_documentado(spec, method, path, tag, model, errors):
    operation = spec["paths"][path][method]

    assert operation["tags"] == [tag]
    assert operation.get("summary")
    assert errors <= set(operation["responses"])
    if model:
        ok = next(code for code in operation["responses"] if code.startswith("2"))
        schema = operation["responses"][ok]["content"]["application/json"]["schema"]
        assert schema["$ref"].endswith(f"/{model}")


def test_no_hay_endpoints_sin_documentar(spec):
    documentados = {(m, p) for m, p, *_ in ENDPOINTS}
    publicados = {(m, p) for p, ops in spec["paths"].items() for m in ops}
    assert publicados == documentados


def test_contactos_de_admins_es_una_lista_de_contactos(spec):
    respuesta = spec["paths"]["/api/v1/users/contacts"]["get"]["responses"]["200"]
    schema = respuesta["content"]["application/json"]["schema"]
    assert schema["type"] == "array" and schema["items"]["$ref"].endswith("/ContactoOut")
    assert set(spec["components"]["schemas"]["ContactoOut"]["properties"]) == {
        "user_id",
        "email",
        "nombre",
        "registro_pendiente",
    }


def test_esquemas_sin_contrasenias(spec):
    usuario = spec["components"]["schemas"]["UsuarioOut"]["properties"]
    assert set(usuario) == {"id", "email", "nombre", "roles", "activo", "creado_en"}


def test_el_servicio_no_recibe_datos_del_usuario(spec):
    esquemas = spec["components"]["schemas"]
    assert not {"email", "nombre", "decidida_por"} & set(esquemas["SolicitudOut"]["properties"])
    assert {"email", "nombre", "decidida_por", "puede_decidir"} <= set(esquemas["SolicitudAdminOut"]["properties"])
    assert set(esquemas["SolicitudIn"]["properties"]) == {"user_id", "rol", "resumen", "link", "referencia"}
    assert esquemas["SolicitudIn"]["additionalProperties"] is False
    assert "estado" in esquemas["YaDecididaOut"]["properties"]


@pytest.mark.parametrize(
    "path", ["/api/v1/admin/role-requests/{solicitud_id}/approve", "/api/v1/admin/role-requests/{solicitud_id}/reject"]
)
def test_decidir_no_pide_un_cuerpo(spec, path):
    assert "requestBody" not in spec["paths"][path]["post"]


def test_revocar_documenta_que_customer_no_se_revoca(spec):
    operation = spec["paths"]["/api/v1/users/{usuario_id}/roles/{rol}"]["delete"]

    assert "`customer` no se revoca" in operation["description"]
    assert "customer solo se quita" in operation["responses"]["409"]["description"]
