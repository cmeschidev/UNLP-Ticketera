"""`/api/v1/users`: la propia cuenta y la administración de usuarios (`admin` o, con límites,
`identity:admin`)."""

from typing import Literal

from fastapi import APIRouter, Depends, Query, Request

from identity.application import use_cases as uc
from identity.application.contactos import ConsultarContacto, ListarContactosAdmin
from identity.container import Container
from identity.domain.permisos import ADMINISTRADORES, Actor
from identity.presentation.api.schemas import ContactoOut, ErrorOut, PaginaUsuarios, UsuarioOut
from ticketera_auth import AUTH_RESPONSES, Principal, current_user, require_roles, require_service

router = APIRouter(prefix="/api/v1/users", tags=["users"])

E404 = {404: {"model": ErrorOut, "description": "No existe el usuario"}}
E409 = {409: {"model": ErrorOut, "description": "Un admin no puede quitarse su rol admin ni desactivarse"}}
E409_REVOCAR = {
    409: {
        "model": ErrorOut,
        "description": "Un admin no puede quitarse su rol admin, y customer solo se quita al asignar admin o event_owner",
    }
}
E403_ROL = {403: {"model": ErrorOut, "description": "Sin permiso, o el rol o la cuenta exigen ser admin"}}
admin = require_roles("admin")
administrador = require_roles(*ADMINISTRADORES)
lector_de_contactos = require_service("identity:contact_reader")
E403_SERVICIO = {403: {"model": ErrorOut, "description": "Token de usuario, o de servicio sin identity:contact_reader"}}


def _actor(principal: Principal) -> Actor:
    return Actor.de(principal.user_id, principal.roles)


def _c(request: Request) -> Container:
    return request.app.state.container


@router.get("/me", summary="Mi cuenta", response_model=UsuarioOut, responses={**AUTH_RESPONSES, **E404})
def me(request: Request, user: Principal = Depends(current_user)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.ConsultarCuenta)(user.user_id))


@router.get("", summary="Listar usuarios", response_model=PaginaUsuarios, responses=AUTH_RESPONSES)
def listar(
    request: Request,
    email: str | None = Query(default=None, max_length=254, description="Coincidencia parcial"),
    role: str | None = Query(default=None, max_length=64),
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    _: Principal = Depends(administrador),
) -> PaginaUsuarios:
    pagina = _c(request).caso(uc.ListarUsuarios)(email=email, rol=role, page=page, size=size)
    return PaginaUsuarios.de(pagina)


@router.get(
    "/contacts",
    summary="Contactos de los administradores (servicios)",
    description=(
        "Cuentas activas con `admin` o `identity:admin`, una vez cada una y ordenadas por email. Solo para"
        " tokens de servicio con `identity:contact_reader`. Por ahora `role` solo admite `admin`."
    ),
    response_model=list[ContactoOut],
    responses={**AUTH_RESPONSES, **E403_SERVICIO},
)
def contactos(
    request: Request,
    role: Literal["admin"] = Query(description="Rol de las cuentas: solo `admin`"),
    _: Principal = Depends(lector_de_contactos),
) -> list[ContactoOut]:
    return [ContactoOut.de(c) for c in _c(request).caso(ListarContactosAdmin)()]


@router.get(
    "/{usuario_id}/contact",
    summary="Contacto de un usuario (servicios)",
    description=(
        "Email y nombre de cualquier cuenta que exista, activa o desactivada. Solo para tokens de servicio con"
        " `identity:contact_reader`: el email no viaja en los eventos."
    ),
    response_model=ContactoOut,
    responses={**AUTH_RESPONSES, **E403_SERVICIO, **E404},
)
def contacto(usuario_id: str, request: Request, _: Principal = Depends(lector_de_contactos)) -> ContactoOut:
    return ContactoOut.de(_c(request).caso(ConsultarContacto)(usuario_id))


@router.get("/{usuario_id}", summary="Ver un usuario", response_model=UsuarioOut, responses={**AUTH_RESPONSES, **E404})
def ver(usuario_id: str, request: Request, _: Principal = Depends(administrador)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.ConsultarCuenta)(usuario_id))


@router.put(
    "/{usuario_id}/roles/{rol}",
    summary="Asignar un rol",
    description=(
        "Agrega el rol a la cuenta. Asignar `admin` o `event_owner` le quita `customer` en la misma operación"
        " (roles de negocio excluyentes). Asignar `customer` a una cuenta con `admin` o `event_owner` responde"
        " 409. Los roles `<servicio>:<permiso>` no cuentan para esa regla."
    ),
    response_model=UsuarioOut,
    responses={**AUTH_RESPONSES, **E403_ROL, **E404, **E409},
)
def asignar_rol(usuario_id: str, rol: str, request: Request, actor: Principal = Depends(administrador)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.AsignarRol)(actor=_actor(actor), usuario_id=usuario_id, rol=rol))


@router.delete(
    "/{usuario_id}/roles/{rol}",
    summary="Revocar un rol",
    description=(
        "Quita el rol. Si era el último de `admin` y `event_owner`, la cuenta vuelve a tener `customer`."
        " Un admin no puede quitarse su propio `admin` (409). `customer` no se revoca: toda cuenta tiene un rol"
        " de negocio, y `customer` solo se quita al asignar `admin` o `event_owner` (409). Revocar un rol que la"
        " cuenta no tiene responde 200 sin cambios."
    ),
    response_model=UsuarioOut,
    responses={**AUTH_RESPONSES, **E403_ROL, **E404, **E409_REVOCAR},
)
def revocar_rol(usuario_id: str, rol: str, request: Request, actor: Principal = Depends(administrador)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.RevocarRol)(actor=_actor(actor), usuario_id=usuario_id, rol=rol))


@router.post(
    "/{usuario_id}/deactivate",
    summary="Desactivar un usuario",
    response_model=UsuarioOut,
    responses={**AUTH_RESPONSES, **E404, **E409},
)
def desactivar(usuario_id: str, request: Request, actor: Principal = Depends(admin)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.DesactivarUsuario)(actor_id=actor.user_id, usuario_id=usuario_id))


@router.post(
    "/{usuario_id}/activate",
    summary="Reactivar un usuario",
    response_model=UsuarioOut,
    responses={**AUTH_RESPONSES, **E404},
)
def activar(usuario_id: str, request: Request, actor: Principal = Depends(admin)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.ReactivarUsuario)(actor_id=actor.user_id, usuario_id=usuario_id))
