"""`/api/v1/plantillas`: administración de plantillas (solo `admin`).

Los errores de validación responden 422 con un error por campo (`loc` = `["body", "variantes", "sms",
"texto"]`), para mostrarlos junto al campo en el editor.
"""

import asyncio

from fastapi import APIRouter, Depends, Query, Request, Response, status

from notifications.application import plantillas as up
from notifications.domain.canales import Canal
from notifications.domain.plantillas import MensajeRenderizado, Plantilla, Variable, VarianteEmail, VarianteSms
from notifications.domain.puertos import FiltroPlantillas
from notifications.domain.renderizado import html_para_vista_previa
from notifications.infrastructure.email_smtp import logo_data_uri
from notifications.presentation.api.schemas import (
    ErrorOut,
    PlantillaCambioIn,
    PlantillaIn,
    PlantillaOut,
    PlantillaResumenOut,
    PlantillasOut,
    VariableIn,
    VarianteEmailIn,
    VariantesIn,
    VarianteSmsIn,
    VistaPreviaIn,
    VistaPreviaOut,
)
from ticketera_auth import AUTH_RESPONSES, Principal, require_roles

router = APIRouter(prefix="/api/v1/plantillas", tags=["plantillas"])
admin = require_roles("admin")

E_404 = {404: {"model": ErrorOut, "description": "No existe la plantilla"}}
E_422 = {422: {"description": "Plantilla inválida: un error por campo (sintaxis, variables, variantes)"}}


def _c(request: Request):
    return request.app.state.container


def resumen(p: Plantilla) -> PlantillaResumenOut:
    return PlantillaResumenOut(
        nombre=p.nombre,
        descripcion=p.descripcion,
        canales=[c.value for c in p.canales],
        activa=p.activa,
        sistema=p.sistema,
        version=p.version,
    )


def completa(p: Plantilla) -> PlantillaOut:
    return PlantillaOut(
        **resumen(p).model_dump(),
        variables=[VariableIn(**vars(v)) for v in p.variables],
        variantes=VariantesIn(
            email=VarianteEmailIn(**vars(p.email)) if p.email else None,
            sms=VarianteSmsIn(**vars(p.sms)) if p.sms else None,
        ),
        actualizada_en=p.actualizada_en,
        actualizada_por=p.actualizada_por,
    )


def borrador(
    descripcion: str, variables: list[VariableIn], variantes: VariantesIn, activa: bool = True
) -> up.BorradorPlantilla:
    return up.BorradorPlantilla(
        descripcion=descripcion,
        variables=tuple(Variable(**v.model_dump()) for v in variables),
        email=VarianteEmail(**variantes.email.model_dump()) if variantes.email else None,
        sms=VarianteSms(**variantes.sms.model_dump()) if variantes.sms else None,
        activa=activa,
    )


def vista_previa(m: MensajeRenderizado) -> VistaPreviaOut:
    html = html_para_vista_previa(m.html, logo_data_uri()) if m.html else None
    return VistaPreviaOut(canal=m.canal.value, asunto=m.asunto, html=html, texto=m.texto)


@router.get("", summary="Plantillas (admin)", response_model=PlantillasOut, responses=AUTH_RESPONSES)
async def listar(
    request: Request,
    _: Principal = Depends(admin),
    activa: bool | None = Query(default=None),
    canal: Canal | None = Query(default=None),
) -> PlantillasOut:
    items = await asyncio.to_thread(_c(request).caso(up.ListarPlantillas), FiltroPlantillas(activa, canal))
    return PlantillasOut(items=[resumen(p) for p in items])


@router.get(
    "/{nombre}",
    summary="Detalle de una plantilla (admin)",
    response_model=PlantillaOut,
    responses={**AUTH_RESPONSES, **E_404},
)
async def ver(nombre: str, request: Request, _: Principal = Depends(admin)) -> PlantillaOut:
    return completa(await asyncio.to_thread(_c(request).caso(up.VerPlantilla), nombre))


@router.post(
    "",
    status_code=status.HTTP_201_CREATED,
    summary="Crear una plantilla (admin)",
    description="Nombre en kebab-case, al menos una variante (email: asunto, HTML y texto; sms: texto) y solo "
    "variables declaradas. Sintaxis Jinja2 (`{{ variable }}`, `{% if %}`, `{% for %}`); el HTML se escapa.",
    response_model=PlantillaOut,
    responses={**AUTH_RESPONSES, 409: {"model": ErrorOut, "description": "Ya existe ese nombre"}, **E_422},
)
async def crear(cuerpo: PlantillaIn, request: Request, principal: Principal = Depends(admin)) -> PlantillaOut:
    b = borrador(cuerpo.descripcion, cuerpo.variables, cuerpo.variantes)
    p = await asyncio.to_thread(_c(request).caso(up.CrearPlantilla), cuerpo.nombre, b, principal.user_id)
    return completa(p)


@router.put(
    "/{nombre}",
    summary="Modificar una plantilla (admin)",
    description="Reemplaza la plantilla si `version` sigue siendo la vigente (si no, 409). En las del sistema "
    "no se pueden quitar las variantes ni las variables que usan las reglas de eventos (409).",
    response_model=PlantillaOut,
    responses={
        **AUTH_RESPONSES,
        **E_404,
        409: {"model": ErrorOut, "description": "Cambió la versión o se quita algo que usa una regla"},
        **E_422,
    },
)
async def modificar(
    nombre: str, cuerpo: PlantillaCambioIn, request: Request, principal: Principal = Depends(admin)
) -> PlantillaOut:
    b = borrador(cuerpo.descripcion, cuerpo.variables, cuerpo.variantes, cuerpo.activa)
    p = await asyncio.to_thread(_c(request).caso(up.ModificarPlantilla), nombre, cuerpo.version, b, principal.user_id)
    return completa(p)


@router.delete(
    "/{nombre}",
    status_code=status.HTTP_204_NO_CONTENT,
    summary="Desactivar una plantilla (admin)",
    description="Baja lógica: los envíos con una plantilla inactiva responden 422. Se reactiva con `PUT`.",
    responses={**AUTH_RESPONSES, **E_404, 409: {"model": ErrorOut, "description": "Es una plantilla del sistema"}},
)
async def desactivar(nombre: str, request: Request, principal: Principal = Depends(admin)) -> Response:
    await asyncio.to_thread(_c(request).caso(up.DesactivarPlantilla), nombre, principal.user_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/{nombre}/vista-previa",
    summary="Vista previa de una plantilla guardada (admin)",
    description="Renderiza con parámetros de ejemplo, sin encolar ni enviar (también si está inactiva). "
    "El HTML trae el logo como `data:` URI.",
    response_model=VistaPreviaOut,
    responses={**AUTH_RESPONSES, **E_404, **E_422},
)
async def previsualizar(
    nombre: str, cuerpo: VistaPreviaIn, request: Request, _: Principal = Depends(admin)
) -> VistaPreviaOut:
    m = await asyncio.to_thread(_c(request).caso(up.VistaPrevia), nombre, Canal(cuerpo.canal), cuerpo.parametros)
    return vista_previa(m)
