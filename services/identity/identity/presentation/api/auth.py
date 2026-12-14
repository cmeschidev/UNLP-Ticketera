"""`/api/v1/auth`: registro, login (JSON y formulario), renovación, logout, JWKS y recuperación de
contraseña."""

from fastapi import APIRouter, Form, Request, Response, status
from fastapi.responses import JSONResponse, RedirectResponse

from identity.application import use_cases as uc
from identity.application.errors import CredencialesInvalidas, LimiteExcedido, SesionInvalida
from identity.application.recuperacion import RestablecerContrasena, SolicitarRecuperacion
from identity.container import Container
from identity.presentation.api import web
from identity.presentation.api.schemas import (
    ErrorOut,
    JwksOut,
    LoginIn,
    RecuperacionIn,
    RecuperacionOut,
    RegistroIn,
    RestablecimientoIn,
    TokenOut,
    UsuarioOut,
)

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])

E401 = {401: {"model": ErrorOut, "description": "Credenciales o refresh token inválidos"}}
E403 = {403: {"model": ErrorOut, "description": "Origen no permitido"}}
E409 = {409: {"model": ErrorOut, "description": "Ya existe una cuenta con ese email"}}
E429 = {429: {"model": ErrorOut, "description": "Demasiados intentos de login (ver Retry-After)"}}
E429_RECUPERACION = {429: {"model": ErrorOut, "description": "Demasiados pedidos desde esta IP (ver Retry-After)"}}
MENSAJE_RECUPERACION = "Si el email corresponde a una cuenta, te mandamos un link para restablecer la contraseña."
MENSAJE_LIMITE_RECUPERACION = "Demasiados pedidos. Esperá unos minutos y volvé a intentar."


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


# --- recuperación de contraseña -------------------------------------------------------------------


def _limite_recuperacion(exc: LimiteExcedido) -> JSONResponse:
    return JSONResponse(
        {"detail": MENSAJE_LIMITE_RECUPERACION},
        status.HTTP_429_TOO_MANY_REQUESTS,
        headers={"Retry-After": str(exc.retry_after)},
    )


@router.post(
    "/password-reset",
    summary="Pedir el link para restablecer la contraseña",
    description=(
        "Responde siempre 202 con el mismo mensaje, exista o no la cuenta. Si la cuenta existe y está activa,"
        " notificaciones le manda por email un link de un solo uso que vence a los 30 minutos. Límites: 10"
        " pedidos por minuto por IP (429) y, por email, un envío por minuto y cinco por hora (202 sin envío)."
    ),
    status_code=status.HTTP_202_ACCEPTED,
    response_model=RecuperacionOut,
    responses=E429_RECUPERACION,
)
def password_reset(body: RecuperacionIn, request: Request) -> RecuperacionOut | JSONResponse:
    try:
        _c(request).caso(SolicitarRecuperacion)(email=body.email, ip=web.client_ip(request))
    except LimiteExcedido as exc:
        return _limite_recuperacion(exc)
    return RecuperacionOut(detail=MENSAJE_RECUPERACION)


@router.post(
    "/password-reset/form",
    summary="Pedir el link desde el formulario de la interfaz",
    status_code=status.HTTP_303_SEE_OTHER,
    response_class=RedirectResponse,
    responses={303: {"description": "A `/recuperar` con `enviado=1`, o con `error=limite`"}, **E403},
)
def password_reset_form(request: Request, email: str = Form(default="", max_length=254)) -> RedirectResponse:
    c = _c(request)
    web.verificar_origen(request, c)
    try:
        c.caso(SolicitarRecuperacion)(email=email, ip=web.client_ip(request))
    except LimiteExcedido:
        return RedirectResponse(f"{c.auth_config.identity_ui_url}/recuperar?error=limite", status.HTTP_303_SEE_OTHER)
    return RedirectResponse(f"{c.auth_config.identity_ui_url}/recuperar?enviado=1", status.HTTP_303_SEE_OTHER)


@router.post(
    "/password-reset/confirm",
    summary="Restablecer la contraseña con el link",
    description=(
        "Cambia la contraseña, cierra todas las sesiones de la cuenta y publica `ContrasenaRestablecida`. El"
        " token sirve una sola vez. Un token inexistente, usado o vencido responde 400 con un único mensaje; una"
        " contraseña inválida responde 422 sin consumir el token."
    ),
    status_code=status.HTTP_204_NO_CONTENT,
    response_class=Response,
    responses={
        400: {"model": ErrorOut, "description": "El link no es válido o venció"},
        422: {"description": "La contraseña no cumple la política"},
    },
)
def password_reset_confirm(body: RestablecimientoIn, request: Request) -> Response:
    _c(request).caso(RestablecerContrasena)(token=body.token, password=body.password)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
