"""Plantillas de los mails: texto y HTML en español, con la marca tiketeAR.

Una plantilla declara sus parámetros requeridos y cuáles son secretos. Los secretos se usan para
renderizar el mail, pero se guardan como `[redactado]` en el registro de envíos.
"""

import html
from dataclasses import dataclass
from string import Template

from notifications.domain.errores import PlantillaInvalida

REDACTADO = "[redactado]"

_HTML = Template(
    """<!doctype html>
<html lang="es"><body style="margin:0;background:#0f1115;font-family:Arial,Helvetica,sans-serif;color:#e8e8ea">
<table role="presentation" width="100%" cellpadding="0" cellspacing="0"><tr><td align="center" style="padding:24px">
<table role="presentation" width="560" cellpadding="0" cellspacing="0" style="background:#181b22;border-radius:12px">
<tr><td style="padding:20px 28px;border-bottom:1px solid #2a2f3a;font-size:22px;font-weight:bold;color:#ffffff">
tikete<span style="color:#7c5cff">AR</span></td></tr>
<tr><td style="padding:24px 28px;font-size:15px;line-height:1.5">$cuerpo</td></tr>
<tr><td style="padding:16px 28px;border-top:1px solid #2a2f3a;font-size:12px;color:#9a9aa5">
Este mail lo envió tiketeAR. Si no esperabas recibirlo, podés ignorarlo.</td></tr>
</table></td></tr></table></body></html>"""
)


@dataclass(frozen=True)
class MailRenderizado:
    asunto: str
    texto: str
    html: str


@dataclass(frozen=True)
class Plantilla:
    nombre: str
    asunto: str
    texto: str
    html: str
    requeridos: frozenset[str]
    opcionales: frozenset[str] = frozenset()
    secretos: frozenset[str] = frozenset()
    envio_directo: bool = False

    def validar(self, parametros: dict[str, str]) -> None:
        faltan = sorted(p for p in self.requeridos if not (parametros.get(p) or "").strip())
        if faltan:
            raise PlantillaInvalida(f"Faltan parámetros para '{self.nombre}': {', '.join(faltan)}")
        desconocidos = sorted(set(parametros) - self.requeridos - self.opcionales)
        if desconocidos:
            raise PlantillaInvalida(f"Parámetros desconocidos para '{self.nombre}': {', '.join(desconocidos)}")

    def renderizar(self, parametros: dict[str, str]) -> MailRenderizado:
        self.validar(parametros)
        valores = {p: parametros.get(p, "") for p in self.requeridos | self.opcionales}
        escapados = {k: html.escape(v, quote=True) for k, v in valores.items()}
        return MailRenderizado(
            asunto=Template(self.asunto).safe_substitute(valores),
            texto=Template(self.texto).safe_substitute(valores),
            html=_HTML.substitute(cuerpo=Template(self.html).safe_substitute(escapados)),
        )

    def redactar(self, parametros: dict[str, str]) -> dict[str, str]:
        """Los parámetros para guardar: los secretos reemplazados por `[redactado]`."""
        return {k: (REDACTADO if k in self.secretos else v) for k, v in parametros.items()}


CORTESIA_EMITIDA = Plantilla(
    nombre="cortesia-emitida",
    asunto="Tenés una entrada de cortesía para $evento_nombre",
    texto=(
        "¡Hola!\n\n"
        "Te regalaron una entrada de cortesía para $evento_nombre ($inicio_evento).\n\n"
        "Para ver tu entrada, completá tu registro en tiketeAR con este mismo email:\n"
        "$link_registro\n\n"
        "Tu entrada vale para ingresar aunque todavía no completes el registro.\n\n"
        "tiketeAR"
    ),
    html=(
        "<p>¡Hola!</p>"
        "<p>Te regalaron una entrada de cortesía para <strong>$evento_nombre</strong> ($inicio_evento).</p>"
        "<p>Para ver tu entrada, completá tu registro en tiketeAR con este mismo email:</p>"
        '<p><a href="$link_registro" style="color:#7c5cff">Completar mi registro</a></p>'
        "<p>Tu entrada vale para ingresar aunque todavía no completes el registro.</p>"
    ),
    requeridos=frozenset({"evento_nombre", "inicio_evento", "link_registro"}),
)

COMPLETAR_REGISTRO = Plantilla(
    nombre="completar-registro",
    asunto="Completá tu registro en tiketeAR",
    texto=(
        "¡Hola $nombre!\n\n"
        "Pediste completar tu registro en tiketeAR. Usá este link (es de un solo uso y vence pronto):\n"
        "$link\n\n"
        "Si no lo pediste, ignorá este mail.\n\n"
        "tiketeAR"
    ),
    html=(
        "<p>¡Hola $nombre!</p>"
        "<p>Pediste completar tu registro en tiketeAR. Usá este link (es de un solo uso y vence pronto):</p>"
        '<p><a href="$link" style="color:#7c5cff">Completar mi registro</a></p>'
        "<p>Si no lo pediste, ignorá este mail.</p>"
    ),
    requeridos=frozenset({"link"}),
    opcionales=frozenset({"nombre"}),
    secretos=frozenset({"link"}),
    envio_directo=True,
)

PLANTILLAS: dict[str, Plantilla] = {p.nombre: p for p in (CORTESIA_EMITIDA, COMPLETAR_REGISTRO)}


def plantilla(nombre: str) -> Plantilla:
    try:
        return PLANTILLAS[nombre]
    except KeyError:
        raise PlantillaInvalida(f"La plantilla '{nombre}' no existe") from None


def plantilla_directa(nombre: str) -> Plantilla:
    p = plantilla(nombre)
    if not p.envio_directo:
        raise PlantillaInvalida(f"La plantilla '{nombre}' no admite envío directo")
    return p
