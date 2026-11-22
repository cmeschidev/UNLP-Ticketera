"""`/api/v1/users`: la propia cuenta y la administración de usuarios (rol `admin`)."""

from fastapi import APIRouter, Depends, Query, Request

from identity.application import use_cases as uc
from identity.container import Container
from identity.presentation.api.schemas import ErrorOut, PaginaUsuarios, UsuarioOut
from ticketera_auth import AUTH_RESPONSES, Principal, current_user, require_roles

router = APIRouter(prefix="/api/v1/users", tags=["users"])

E404 = {404: {"model": ErrorOut, "description": "No existe el usuario"}}
E409 = {409: {"model": ErrorOut, "description": "Un admin no puede quitarse su rol admin ni desactivarse"}}
admin = require_roles("admin")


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
    _: Principal = Depends(admin),
) -> PaginaUsuarios:
    pagina = _c(request).caso(uc.ListarUsuarios)(email=email, rol=role, page=page, size=size)
    return PaginaUsuarios.de(pagina)


@router.get("/{usuario_id}", summary="Ver un usuario", response_model=UsuarioOut, responses={**AUTH_RESPONSES, **E404})
def ver(usuario_id: str, request: Request, _: Principal = Depends(admin)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.ConsultarCuenta)(usuario_id))


@router.put(
    "/{usuario_id}/roles/{rol}",
    summary="Asignar un rol",
    response_model=UsuarioOut,
    responses={**AUTH_RESPONSES, **E404},
)
def asignar_rol(usuario_id: str, rol: str, request: Request, actor: Principal = Depends(admin)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.AsignarRol)(actor_id=actor.user_id, usuario_id=usuario_id, rol=rol))


@router.delete(
    "/{usuario_id}/roles/{rol}",
    summary="Revocar un rol",
    response_model=UsuarioOut,
    responses={**AUTH_RESPONSES, **E404, **E409},
)
def revocar_rol(usuario_id: str, rol: str, request: Request, actor: Principal = Depends(admin)) -> UsuarioOut:
    return UsuarioOut.de(_c(request).caso(uc.RevocarRol)(actor_id=actor.user_id, usuario_id=usuario_id, rol=rol))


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
