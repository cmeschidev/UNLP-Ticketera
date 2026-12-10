"""Renderizado seguro de plantillas con Jinja2 (servicio de dominio).

- Sandbox inmutable (`ImmutableSandboxedEnvironment`): una plantilla no puede llamar métodos que
  modifiquen datos ni acceder a atributos internos de Python. Además, al guardar se rechaza cualquier
  acceso a nombres que empiezan con `_` (`analizar`).
- `StrictUndefined`: una variable sin valor es un error, no un texto vacío silencioso. Las opcionales
  ausentes se pasan como `""`.
- Autoescape solo en el HTML del email. El asunto, el texto y el SMS van sin escapar.
- Layout: el HTML de cada mail va dentro del layout de tiketeAR, con el logo como imagen en línea
  (`cid:logo-tiketear`, la adjunta el canal SMTP). Los SMS empiezan con `tiketeAR: `.
"""

from typing import TYPE_CHECKING, Any

from jinja2 import StrictUndefined, TemplateError, TemplateSyntaxError, meta, nodes
from jinja2.sandbox import ImmutableSandboxedEnvironment

from notifications.domain.canales import Canal
from notifications.domain.errores import ErrorDeCampo, PlantillaInvalida

if TYPE_CHECKING:
    from notifications.domain.plantillas import MensajeRenderizado, Plantilla

LOGO_CID = "logo-tiketear"
PREFIJO_SMS = "tiketeAR: "

_TEXTO = ImmutableSandboxedEnvironment(undefined=StrictUndefined, autoescape=False, keep_trailing_newline=True)
_HTML = ImmutableSandboxedEnvironment(undefined=StrictUndefined, autoescape=True)

_LAYOUT = _HTML.from_string(
    """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>{{ asunto }}</title></head>
<body style="margin:0;background:#0f1115;font-family:Arial,Helvetica,sans-serif;color:#e8e8ea">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="background:#181b22;border-radius:12px">
<tr><td style="padding:18px 28px;border-bottom:1px solid #2a2f3a">
<img src="cid:{{ logo_cid }}" alt="tiketeAR" width="180" style="display:block;border:0;width:180px;max-width:100%;height:auto;font-size:22px;font-weight:bold;color:#ffffff">
</td></tr>
<tr><td style="padding:24px 28px;font-size:15px;line-height:1.5">{{ cuerpo | safe }}</td></tr>
<tr><td style="padding:16px 28px;border-top:1px solid #2a2f3a;font-size:12px;color:#9a9aa5">
Este mail lo envió tiketeAR. Si no esperabas recibirlo, podés ignorarlo.</td></tr>
</table></td></tr></table></body></html>"""
)


def _entorno(campo: str) -> ImmutableSandboxedEnvironment:
    return _HTML if campo.endswith(".html") else _TEXTO


def _accesos_internos(arbol: nodes.Template) -> list[str]:
    """Nombres de atributos o claves que empiezan con `_` (`x.__class__`, `x['_y']`)."""
    nombres = [n.attr for n in arbol.find_all(nodes.Getattr) if n.attr.startswith("_")]
    for n in arbol.find_all(nodes.Getitem):
        if isinstance(n.arg, nodes.Const) and isinstance(n.arg.value, str) and n.arg.value.startswith("_"):
            nombres.append(n.arg.value)
    nombres += [n.name for n in arbol.find_all(nodes.Name) if n.name.startswith("_")]
    return nombres


def analizar(campo: str, fuente: str, declaradas: set[str]) -> list[ErrorDeCampo]:
    """Los errores de un campo: sintaxis, variables no declaradas y accesos internos."""
    try:
        arbol = _entorno(campo).parse(fuente or "")
    except TemplateSyntaxError as exc:
        return [ErrorDeCampo(campo, f"Error de sintaxis en la línea {exc.lineno}: {exc.message}")]
    errores: list[ErrorDeCampo] = []
    internos = _accesos_internos(arbol)
    if internos:
        errores.append(ErrorDeCampo(campo, f"Expresión no permitida: {', '.join(sorted(set(internos)))}"))
    no_declaradas = sorted(meta.find_undeclared_variables(arbol) - declaradas - {"loop"})
    if no_declaradas:
        errores.append(ErrorDeCampo(campo, f"Usa variables no declaradas: {', '.join(no_declaradas)}"))
    return errores


def _render(campo: str, fuente: str, contexto: dict[str, Any]) -> str:
    try:
        return _entorno(campo).from_string(fuente).render(contexto)
    except TemplateError as exc:  # incluye UndefinedError y SecurityError del sandbox
        raise PlantillaInvalida(
            f"No se pudo renderizar {campo}: {exc}", [ErrorDeCampo(campo, f"No se pudo renderizar: {exc}")]
        ) from None


def renderizar(plantilla: "Plantilla", canal: Canal, parametros: dict[str, Any]) -> "MensajeRenderizado":
    """El mensaje del canal con los parámetros. Lanza `PlantillaInvalida` si la plantilla está inactiva,
    no tiene variante para el canal, los parámetros no sirven o el SMS supera los 480 caracteres."""
    from notifications.domain.plantillas import MAX_SMS, MensajeRenderizado

    if not plantilla.activa:
        raise PlantillaInvalida(f"La plantilla '{plantilla.nombre}' está inactiva")
    if not plantilla.tiene_canal(canal):
        raise PlantillaInvalida(
            f"La plantilla '{plantilla.nombre}' no tiene variante para el canal {canal.value}",
            [ErrorDeCampo("canal", f"La plantilla no tiene variante {canal.value}")],
        )
    plantilla.validar_parametros(parametros)
    contexto = {n: "" for n in plantilla.nombres} | dict(parametros)
    if canal is Canal.EMAIL:
        v = plantilla.email
        asunto = " ".join(_render("variantes.email.asunto", v.asunto, contexto).split())
        cuerpo = _render("variantes.email.html", v.html, contexto)
        return MensajeRenderizado(
            canal=canal,
            asunto=asunto,
            texto=_render("variantes.email.texto", v.texto, contexto),
            html=_LAYOUT.render(asunto=asunto, cuerpo=cuerpo, logo_cid=LOGO_CID),
        )
    texto = PREFIJO_SMS + _render("variantes.sms.texto", plantilla.sms.texto, contexto).strip()
    if len(texto) > MAX_SMS:
        raise PlantillaInvalida(
            f"El SMS renderizado tiene {len(texto)} caracteres (máximo {MAX_SMS})",
            [
                ErrorDeCampo(
                    "variantes.sms.texto", f"El SMS renderizado tiene {len(texto)} caracteres (máximo {MAX_SMS})"
                )
            ],
        )
    return MensajeRenderizado(canal=canal, texto=texto)


def html_para_vista_previa(html: str, logo_data_uri: str) -> str:
    """El HTML con el logo como `data:` URI, para mostrarlo en el navegador (vista previa)."""
    return html.replace(f"cid:{LOGO_CID}", logo_data_uri)
