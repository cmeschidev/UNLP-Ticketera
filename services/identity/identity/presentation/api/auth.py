"""`/api/v1/auth`: registro, login (JSON y formulario), renovación, logout y JWKS."""

from fastapi import APIRouter, Form, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse

from identity.application import use_cases as uc
from identity.application.errors import CredencialesInvalidas, LimiteExcedido, SesionInvalida
from identity.container import Container
from identity.presentation.api import web
from identity.presentation.api.schemas import ErrorOut, JwksOut, LoginIn, RegistroIn, TokenOut, UsuarioOut

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

E401 = {401: {"model": ErrorOut, "description": "Credenciales o refresh token inválidos"}}
E403 = {403: {"model": ErrorOut, "description": "Origen no permitido"}}
E409 = {409: {"model": ErrorOut, "description": "Ya existe una cuenta con ese email"}}
E429 = {429: {"model": ErrorOut, "description": "Demasiados intentos de login (ver Retry-After)"}}


def _c(request: Request) -> Container:
    return request.app.state.container


def _token_out(sesion) -> TokenOut:
    return TokenOut(access_token=sesion.access.token, expires_in=sesion.access.expires_in)


@router.post(
    "/register",
    summary="Registrar un cliente",
    status_code=status.HTTP_201_CREATED,
    response_model=UsuarioOut,
    responses=E409,
)
def register(body: RegistroIn, request: Request) -> UsuarioOut:
    usuario = _c(request).caso(uc.RegistrarCliente)(email=body.email, nombre=body.nombre, password=body.password)
    return UsuarioOut.de(usuario)


@router.post("/login", summary="Iniciar sesión (API)", response_model=TokenOut, responses={**E401, **E429})
def login(body: LoginIn, request: Request, response: Response) -> TokenOut:
    c = _c(request)
    sesion = c.iniciar_sesion(email=body.email, password=body.password, ip=web.client_ip(request))
    web.set_session_cookies(response, sesion, c)
    return _token_out(sesion)


@router.post(
    "/login/form",
    summary="Iniciar sesión desde el formulario de la interfaz",
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    responses={
        303: {
            "description": "Con las cookies, a `next` si es un destino permitido o a la URL de inicio de los roles; "
            "si falla, al login con `error`"
        },
        **E403,
    },
)
def login_form(
    request: Request,
    email: str = Form(default="", max_length=254),
    password: str = Form(default="", max_length=1024),
    next: str = Form(default=""),
) -> RedirectResponse:
    c = _c(request)
    web.verificar_origen(request, c)
    siguiente = web.next_permitido(next, c)
    try:
        sesion = c.iniciar_sesion(email=email, password=password, ip=web.client_ip(request))
    except CredencialesInvalidas:
        return RedirectResponse(web.login_url(c, error="credenciales", next=siguiente or ""), status.HTTP_303_SEE_OTHER)
    except LimiteExcedido:
        return RedirectResponse(web.login_url(c, error="limite", next=siguiente or ""), status.HTTP_303_SEE_OTHER)
    response = RedirectResponse(web.destino_de_sesion(siguiente, sesion.roles, c), status.HTTP_303_SEE_OTHER)
    web.set_session_cookies(response, sesion, c)
    return response


@router.get(
    "/refresh",
    summary="Renovar la sesión por redirección",
    status_code=status.HTTP_302_FOUND,
    response_class=RedirectResponse,
    responses={
        302: {
            "description": "Con `auth_refreshed=1`, a `next` si es un destino permitido o a la URL de inicio de los "
            "roles; sin un refresh token válido, al login de la interfaz con `sesion=requerida`"
        }
    },
)
def refresh_redirect(request: Request, next: str | None = None) -> RedirectResponse:
    c = _c(request)
    try:
        sesion = c.caso(uc.RenovarSesion)(request.cookies.get(web.REFRESH_COOKIE))
    except SesionInvalida:
        response = RedirectResponse(web.login_requerido_url(next, c), status.HTTP_302_FOUND)
        web.clear_cookie(response, web.REFRESH_COOKIE, c)
        return response
    destino = web.destino_de_sesion(next, sesion.roles, c)
    response = RedirectResponse(web.con_auth_refreshed(destino), status.HTTP_302_FOUND)
    web.set_session_cookies(response, sesion, c)
    return response


@router.post("/refresh", summary="Renovar la sesión (API)", response_model=TokenOut, responses=E401)
def refresh_api(request: Request, response: Response) -> TokenOut | JSONResponse:
    c = _c(request)
    try:
        sesion = c.caso(uc.RenovarSesion)(request.cookies.get(web.REFRESH_COOKIE))
    except SesionInvalida:
        error = JSONResponse({"detail": "Refresh token inválido o vencido"}, status.HTTP_401_UNAUTHORIZED)
        web.clear_cookie(error, web.REFRESH_COOKIE, c)
        return error
    web.set_session_cookies(response, sesion, c)
    return _token_out(sesion)


@router.post(
    "/logout",
    summary="Cerrar sesión",
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={303: {"description": "Con `next`: redirige al destino si es permitido o, si no, a la entrada"}, **E403},
)
def logout(request: Request, next: str | None = None) -> Response:
    c = _c(request)
    web.verificar_origen(request, c)
    c.caso(uc.CerrarSesion)(request.cookies.get(web.REFRESH_COOKIE))
    if next:
        response: Response = RedirectResponse(web.destino_sin_sesion(next, c), status.HTTP_303_SEE_OTHER)
    else:
        response = Response(status_code=status.HTTP_204_NO_CONTENT)
    web.clear_cookie(response, web.ACCESS_COOKIE, c)
    web.clear_cookie(response, web.REFRESH_COOKIE, c)
    return response


@router.get("/jwks", summary="Clave pública de firma (JWKS)", response_model=JwksOut)
def jwks(request: Request) -> JwksOut:
    return JwksOut(**_c(request).issuer.jwks)
