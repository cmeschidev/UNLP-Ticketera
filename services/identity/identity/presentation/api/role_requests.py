"""Solicitudes y bajas de roles.

- Los servicios (token de servicio con `identity:role_manager`) piden, cancelan, consultan y quitan
  los roles que tienen habilitados.
- Los administradores (token de usuario con `admin` o `identity:admin`) consultan y deciden.

Son dos grupos de endpoints porque la protección es por tipo de token y no solo por rol: un usuario
con `identity:role_manager` no crea solicitudes y un servicio con `identity:admin` no las decide.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, Query, Request, Response, status

from identity.application import solicitudes as sol
from identity.container import Container
from identity.domain.cliente_servicio import SUB_PREFIX
from identity.domain.permisos import ADMINISTRADORES, Actor
from identity.domain.solicitud_rol import EstadoSolicitud
from identity.presentation.api.schemas import (
    ErrorOut,
    PaginaSolicitudes,
    PaginaSolicitudesAdmin,
    QuitarRolIn,
    RolQuitadoOut,
    SolicitudAdminOut,
    SolicitudIn,
    SolicitudOut,
    YaDecididaOut,
)
from identity.settings import ROLE_MANAGER
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles, require_service

servicios = APIRouter(prefix="/api/v1/role-requests", tags=["role-requests"])
bajas = APIRouter(prefix="/api/v1/role-revocations", tags=["role-requests"])
administracion = APIRouter(prefix="/api/v1/admin/role-requests", tags=["role-requests-admin"])

E403 = {403: {"model": ErrorOut, "description": "Sin permiso, o el rol no está habilitado para el servicio"}}
E403_ADMIN = {403: {"model": ErrorOut, "description": "Sin permiso, o el rol o la cuenta exigen ser admin"}}
E404 = {404: {"model": ErrorOut, "description": "No existe"}}
E409 = {409: {"model": ErrorOut, "description": "Cuenta inactiva, rol ya asignado o pendiente de otro servicio"}}
E409_DECIDIDA = {409: {"model": YaDecididaOut, "description": "La solicitud ya está decidida"}}

servicio = require_service(ROLE_MANAGER)
administrador = require_roles(*ADMINISTRADORES)

Pagina = Annotated[int, Query(ge=1)]
Tamanio = Annotated[int, Query(ge=1, le=100)]
Rol = Annotated[str | None, Query(max_length=64)]


def _c(request: Request) -> Container:
    return request.app.state.container


def _client_id(principal: Principal) -> str:
    return principal.user_id.removeprefix(SUB_PREFIX)


def _actor(principal: Principal) -> Actor:
    return Actor.de(principal.user_id, principal.roles)


# --- Servicios -----------------------------------------------------------------------------------


@servicios.post(
    "",
    summary="Pedir la aprobación de un rol",
    status_code=status.HTTP_201_CREATED,
    response_model=SolicitudOut,
    responses={
        200: {"model": SolicitudOut, "description": "Reenvío: se actualizó la pendiente"},
        **AUTH_RESPONSES,
        **E403,
        **E404,
        **E409,
    },
)
def solicitar(
    cuerpo: SolicitudIn, request: Request, response: Response, principal: Principal = Depends(servicio)
) -> SolicitudOut:
    creada = _c(request).caso(sol.SolicitarRol)(
        servicio=_client_id(principal),
        usuario_id=cuerpo.user_id,
        rol=cuerpo.rol,
        resumen=cuerpo.resumen,
        link=cuerpo.link,
        referencia=cuerpo.referencia,
    )
    if not creada.nueva:
        response.status_code = status.HTTP_200_OK
    return SolicitudOut.de(creada.solicitud)


@servicios.get("", summary="Listar las solicitudes propias", response_model=PaginaSolicitudes, responses=AUTH_RESPONSES)
def listar_propias(
    request: Request,
    estado: EstadoSolicitud | None = None,
    rol: Rol = None,
    user_id: Annotated[str | None, Query(max_length=36)] = None,
    page: Pagina = 1,
    size: Tamanio = 20,
    principal: Principal = Depends(servicio),
) -> PaginaSolicitudes:
    return PaginaSolicitudes.de(
        _c(request).caso(sol.ListarSolicitudesPropias)(
            servicio=_client_id(principal), estado=estado, rol=rol, usuario_id=user_id, page=page, size=size
        )
    )


@servicios.get(
    "/{solicitud_id}",
    summary="Ver una solicitud propia",
    response_model=SolicitudOut,
    responses={**AUTH_RESPONSES, **E404},
)
def ver_propia(solicitud_id: str, request: Request, principal: Principal = Depends(servicio)) -> SolicitudOut:
    caso = _c(request).caso(sol.ConsultarSolicitudPropia)
    return SolicitudOut.de(caso(servicio=_client_id(principal), solicitud_id=solicitud_id))


@servicios.post(
    "/{solicitud_id}/cancel",
    summary="Cancelar una solicitud propia",
    response_model=SolicitudOut,
    responses={**AUTH_RESPONSES, **E404, **E409_DECIDIDA},
)
def cancelar(solicitud_id: str, request: Request, principal: Principal = Depends(servicio)) -> SolicitudOut:
    caso = _c(request).caso(sol.CancelarSolicitud)
    return SolicitudOut.de(caso(servicio=_client_id(principal), solicitud_id=solicitud_id))


@bajas.post(
    "",
    summary="Quitar un rol a un usuario",
    response_model=RolQuitadoOut,
    responses={**AUTH_RESPONSES, **E403, **E404},
)
def quitar_rol(cuerpo: QuitarRolIn, request: Request, principal: Principal = Depends(servicio)) -> RolQuitadoOut:
    quitado = _c(request).caso(sol.QuitarRolPorServicio)(
        servicio=_client_id(principal), actor_id=principal.user_id, usuario_id=cuerpo.user_id, rol=cuerpo.rol
    )
    return RolQuitadoOut(**quitado.__dict__)


# --- Administradores -----------------------------------------------------------------------------


@administracion.get("", summary="Listar solicitudes", response_model=PaginaSolicitudesAdmin, responses=AUTH_RESPONSES)
def listar(
    request: Request,
    estado: EstadoSolicitud | None = None,
    rol: Rol = None,
    page: Pagina = 1,
    size: Tamanio = 20,
    principal: Principal = Depends(administrador),
) -> PaginaSolicitudesAdmin:
    return PaginaSolicitudesAdmin.de(
        _c(request).caso(sol.ListarSolicitudes)(actor=_actor(principal), estado=estado, rol=rol, page=page, size=size)
    )


@administracion.get(
    "/{solicitud_id}",
    summary="Ver una solicitud",
    response_model=SolicitudAdminOut,
    responses={**AUTH_RESPONSES, **E404},
)
def ver(solicitud_id: str, request: Request, principal: Principal = Depends(administrador)) -> SolicitudAdminOut:
    caso = _c(request).caso(sol.ConsultarSolicitud)
    return SolicitudAdminOut.de(caso(actor=_actor(principal), solicitud_id=solicitud_id))


@administracion.post(
    "/{solicitud_id}/approve",
    summary="Aprobar una solicitud",
    response_model=SolicitudAdminOut,
    responses={**AUTH_RESPONSES, **E403_ADMIN, **E404, **E409_DECIDIDA},
)
def aprobar(solicitud_id: str, request: Request, principal: Principal = Depends(administrador)) -> SolicitudAdminOut:
    caso = _c(request).caso(sol.AprobarSolicitud)
    return SolicitudAdminOut.de(caso(actor=_actor(principal), solicitud_id=solicitud_id))


@administracion.post(
    "/{solicitud_id}/reject",
    summary="Rechazar una solicitud",
    response_model=SolicitudAdminOut,
    responses={**AUTH_RESPONSES, **E403_ADMIN, **E404, **E409_DECIDIDA},
)
def rechazar(solicitud_id: str, request: Request, principal: Principal = Depends(administrador)) -> SolicitudAdminOut:
    caso = _c(request).caso(sol.RechazarSolicitud)
    return SolicitudAdminOut.de(caso(actor=_actor(principal), solicitud_id=solicitud_id))
