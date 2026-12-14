"""Agregado `Plantilla`: un mensaje con variables declaradas y una variante por canal.

- Variables: cada una requerida u opcional, y secreta o no. Los secretos se usan para renderizar, pero se
  guardan cifrados mientras el envío está pendiente y figuran como `[redactado]` en el registro.
- Variantes: `email` (asunto, HTML y texto) y `sms` (texto). Una plantilla activa se puede usar en
  cualquier canal para el que tenga variante.
- Invariantes (`validar`): nombre en kebab-case, al menos una variante, sintaxis correcta, solo variables
  declaradas y sin acceso a atributos internos. La sintaxis la analiza `renderizado`.
- Control de concurrencia: `version` se incrementa en cada modificación (locking optimista).
"""

import json
import re
from dataclasses import dataclass, field, replace
from datetime import datetime
from typing import Any

from notifications.domain.canales import Canal
from notifications.domain.errores import ErrorDeCampo, PlantillaInvalida

REDACTADO = "[redactado]"
NOMBRE_PLANTILLA = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
NOMBRE_VARIABLE = re.compile(r"^[a-z_][a-z0-9_]{0,63}$")
MAX_NOMBRE = 64
MAX_PARAMETROS_BYTES = 16 * 1024
MAX_SMS = 480


@dataclass(frozen=True)
class Variable:
    nombre: str
    requerida: bool = True
    secreta: bool = False
    descripcion: str = ""


@dataclass(frozen=True)
class VarianteEmail:
    asunto: str
    html: str
    texto: str


@dataclass(frozen=True)
class VarianteSms:
    texto: str


@dataclass(frozen=True)
class MensajeRenderizado:
    """Lo que se entrega por un canal: email con asunto, texto y HTML (con el layout); SMS con texto."""

    canal: Canal
    texto: str
    asunto: str | None = None
    html: str | None = None


@dataclass
class Plantilla:
    nombre: str
    descripcion: str = ""
    variables: tuple[Variable, ...] = ()
    email: VarianteEmail | None = None
    sms: VarianteSms | None = None
    activa: bool = True
    sistema: bool = False
    version: int = 1
    actualizada_en: datetime | None = None
    actualizada_por: str | None = None
    creada_en: datetime | None = field(default=None, compare=False)

    # --- consultas ---

    @property
    def canales(self) -> list[Canal]:
        return [c for c, v in ((Canal.EMAIL, self.email), (Canal.SMS, self.sms)) if v is not None]

    @property
    def nombres(self) -> set[str]:
        return {v.nombre for v in self.variables}

    @property
    def requeridas(self) -> set[str]:
        return {v.nombre for v in self.variables if v.requerida}

    @property
    def secretas(self) -> set[str]:
        return {v.nombre for v in self.variables if v.secreta}

    def tiene_canal(self, canal: Canal) -> bool:
        return canal in self.canales

    # --- invariantes ---

    def validar(self) -> None:
        """Lanza `PlantillaInvalida` con un error por campo si la plantilla no cumple sus invariantes."""
        from notifications.domain import renderizado

        errores: list[ErrorDeCampo] = []
        if not NOMBRE_PLANTILLA.match(self.nombre or "") or len(self.nombre) > MAX_NOMBRE:
            errores.append(
                ErrorDeCampo(
                    "nombre", "El nombre va en kebab-case (minúsculas, números y guiones), hasta 64 caracteres"
                )
            )
        vistos: set[str] = set()
        for i, v in enumerate(self.variables):
            if not NOMBRE_VARIABLE.match(v.nombre or ""):
                errores.append(ErrorDeCampo(f"variables[{i}].nombre", f"Nombre de variable inválido: {v.nombre!r}"))
            elif v.nombre in vistos:
                errores.append(ErrorDeCampo(f"variables[{i}].nombre", f"La variable {v.nombre!r} está repetida"))
            vistos.add(v.nombre)
        if not self.canales:
            errores.append(ErrorDeCampo("variantes", "La plantilla necesita al menos una variante (email o sms)"))
        for campo, fuente in self.fuentes():
            errores.extend(renderizado.analizar(campo, fuente, self.nombres))
        if errores:
            raise PlantillaInvalida(f"La plantilla '{self.nombre}' no es válida", errores)

    def fuentes(self) -> list[tuple[str, str]]:
        """Cada campo de texto de las variantes, con su ubicación (`variantes.email.html`)."""
        campos: list[tuple[str, str]] = []
        if self.email is not None:
            campos += [
                ("variantes.email.asunto", self.email.asunto),
                ("variantes.email.html", self.email.html),
                ("variantes.email.texto", self.email.texto),
            ]
        if self.sms is not None:
            campos.append(("variantes.sms.texto", self.sms.texto))
        return campos

    # --- parámetros de un envío ---

    def validar_parametros(self, parametros: dict[str, Any]) -> None:
        """Requeridos presentes, sin desconocidos, solo tipos JSON, secretos de texto y hasta 16 KB."""
        errores: list[ErrorDeCampo] = []
        faltan = sorted(n for n in self.requeridas if _vacio(parametros.get(n)))
        if faltan:
            errores.append(ErrorDeCampo("parametros", f"Faltan parámetros para '{self.nombre}': {', '.join(faltan)}"))
        desconocidos = sorted(set(parametros) - self.nombres)
        if desconocidos:
            errores.append(
                ErrorDeCampo("parametros", f"Parámetros desconocidos para '{self.nombre}': {', '.join(desconocidos)}")
            )
        for n in sorted(self.secretas & set(parametros)):
            if parametros[n] is not None and not isinstance(parametros[n], str):
                errores.append(ErrorDeCampo(f"parametros.{n}", f"El parámetro secreto {n!r} tiene que ser texto"))
        try:
            tamano = len(json.dumps(parametros, ensure_ascii=False).encode())
        except (TypeError, ValueError):
            errores.append(ErrorDeCampo("parametros", "Los parámetros tienen que ser valores JSON"))
        else:
            if tamano > MAX_PARAMETROS_BYTES:
                errores.append(ErrorDeCampo("parametros", f"Los parámetros superan los 16 KB ({tamano} bytes)"))
        if errores:
            raise PlantillaInvalida(errores[0].mensaje, errores)

    def separar_secretos(self, parametros: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """`(para guardar, secretos)`: los secretos se reemplazan por `[redactado]` en lo que se guarda."""
        secretos = {k: v for k, v in parametros.items() if k in self.secretas}
        return self.redactar(parametros), secretos

    def redactar(self, parametros: dict[str, Any]) -> dict[str, Any]:
        return {k: (REDACTADO if k in self.secretas else v) for k, v in parametros.items()}

    # --- modificación ---

    def con_cambios(
        self,
        *,
        descripcion: str,
        variables: tuple[Variable, ...],
        email: VarianteEmail | None,
        sms: VarianteSms | None,
        activa: bool,
        ahora: datetime,
        actor: str | None,
    ) -> "Plantilla":
        """La plantilla modificada en la versión siguiente (sin guardar: la persistencia verifica la versión)."""
        return replace(
            self,
            descripcion=descripcion,
            variables=variables,
            email=email,
            sms=sms,
            activa=activa,
            version=self.version + 1,
            actualizada_en=ahora,
            actualizada_por=actor,
        )


def _vacio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


# --- plantillas del sistema (las cargan las migraciones con el contenido congelado; acá para las reglas y
# los tests). `cortesia-emitida` y `completar-registro`: `9c3e5b7a2d41`; `verificacion-email` y
# `compra-confirmada`: `b7e4d2a9c513`. ---

CORTESIA_EMITIDA = Plantilla(
    nombre="cortesia-emitida",
    descripcion="Aviso al invitado de una entrada de cortesía, con el enlace para completar su registro.",
    variables=(
        Variable("evento_nombre", descripcion="Nombre del evento"),
        Variable("inicio_evento", descripcion="Fecha y hora de inicio, ya formateadas"),
        Variable("link_registro", descripcion="Enlace a completar el registro en identity"),
    ),
    email=VarianteEmail(
        asunto="Tenés una entrada de cortesía para {{ evento_nombre }}",
        html=(
            "<p>¡Hola!</p>"
            "<p>Te regalaron una entrada de cortesía para <strong>{{ evento_nombre }}</strong> ({{ inicio_evento }}).</p>"
            "<p>Para ver tu entrada, completá tu registro en tiketeAR con este mismo email:</p>"
            '<p><a href="{{ link_registro }}" style="color:#7c5cff">Completar mi registro</a></p>'
            "<p>Tu entrada vale para ingresar aunque todavía no completes el registro.</p>"
        ),
        texto=(
            "¡Hola!\n\n"
            "Te regalaron una entrada de cortesía para {{ evento_nombre }} ({{ inicio_evento }}).\n\n"
            "Para ver tu entrada, completá tu registro en tiketeAR con este mismo email:\n"
            "{{ link_registro }}\n\n"
            "Tu entrada vale para ingresar aunque todavía no completes el registro.\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

COMPLETAR_REGISTRO = Plantilla(
    nombre="completar-registro",
    descripcion="Link de un solo uso para completar el registro (lo pide identity).",
    variables=(
        Variable("link", secreta=True, descripcion="Link de un solo uso (secreto)"),
        Variable("nombre", requerida=False, descripcion="Nombre de la persona"),
    ),
    email=VarianteEmail(
        asunto="Completá tu registro en tiketeAR",
        html=(
            "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p>"
            "<p>Pediste completar tu registro en tiketeAR. Usá este link (es de un solo uso y vence pronto):</p>"
            '<p><a href="{{ link }}" style="color:#7c5cff">Completar mi registro</a></p>'
            "<p>Si no lo pediste, ignorá este mail.</p>"
        ),
        texto=(
            "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n\n"
            "Pediste completar tu registro en tiketeAR. Usá este link (es de un solo uso y vence pronto):\n"
            "{{ link }}\n\n"
            "Si no lo pediste, ignorá este mail.\n\n"
            "tiketeAR"
        ),
    ),
    sms=VarianteSms(texto="Completá tu registro con este link de un solo uso: {{ link }}"),
    sistema=True,
)

VERIFICACION_EMAIL = Plantilla(
    nombre="verificacion-email",
    descripcion="Código para verificar el email de un comprador invitado antes de pagar (lo pide sales).",
    variables=(
        Variable("codigo", secreta=True, descripcion="Código de verificación de 6 dígitos (secreto)"),
        Variable("vigencia_minutos", descripcion="Minutos que vale el código"),
        Variable("nombre", requerida=False, descripcion="Nombre del comprador"),
    ),
    email=VarianteEmail(
        asunto="Tu código para confirmar la compra en tiketeAR",
        html=(
            "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p>"
            "<p>Usá este código para confirmar tu email y seguir con tu compra:</p>"
            '<p style="font-size:28px;font-weight:bold;letter-spacing:6px">{{ codigo }}</p>'
            "<p>Vale {{ vigencia_minutos }} minutos. Si no estás comprando en tiketeAR, ignorá este mail.</p>"
        ),
        texto=(
            "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n\n"
            "Usá este código para confirmar tu email y seguir con tu compra:\n\n"
            "{{ codigo }}\n\n"
            "Vale {{ vigencia_minutos }} minutos. Si no estás comprando en tiketeAR, ignorá este mail.\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

COMPRA_CONFIRMADA = Plantilla(
    nombre="compra-confirmada",
    descripcion="Confirmación de una compra aprobada, con el link a las entradas (lo pide sales).",
    variables=(
        Variable("evento_nombre", descripcion="Nombre del evento"),
        Variable("inicio_evento", descripcion="Fecha y hora de inicio, ya formateadas"),
        Variable("cantidad_entradas", descripcion="Cantidad de entradas de la compra"),
        Variable("link", secreta=True, descripcion="Link a la compra (secreto: puede llevar el código de compra)"),
        Variable("nombre", requerida=False, descripcion="Nombre del comprador"),
        Variable("entradas", requerida=False, descripcion="Lista de entradas: sector y asiento (si es numerada)"),
        Variable("codigo_compra", requerida=False, secreta=True, descripcion="Código de compra de un invitado"),
    ),
    email=VarianteEmail(
        asunto="Tu compra para {{ evento_nombre }} está confirmada",
        html=(
            "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p>"
            "<p>Tu compra para <strong>{{ evento_nombre }}</strong> ({{ inicio_evento }}) está confirmada:"
            " {{ cantidad_entradas }} entrada{% if cantidad_entradas != 1 %}s{% endif %}.</p>"
            "{% if entradas %}<ul>{% for e in entradas %}<li>{{ e.sector }}"
            "{% if e.asiento is defined and e.asiento %}, asiento {{ e.asiento }}{% endif %}</li>"
            "{% endfor %}</ul>{% endif %}"
            "{% if codigo_compra %}<p>Tu código de compra es <strong>{{ codigo_compra }}</strong>. Guardalo:"
            " con tu email y este código podés ver tus entradas en «Ver mi compra».</p>{% endif %}"
            '<p><a href="{{ link }}" style="color:#7c5cff">Ver mis entradas</a></p>'
        ),
        texto=(
            "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n\n"
            "Tu compra para {{ evento_nombre }} ({{ inicio_evento }}) está confirmada:"
            " {{ cantidad_entradas }} entrada{% if cantidad_entradas != 1 %}s{% endif %}.\n"
            "{% if entradas %}{% for e in entradas %}\n- {{ e.sector }}"
            "{% if e.asiento is defined and e.asiento %}, asiento {{ e.asiento }}{% endif %}"
            "{% endfor %}\n{% endif %}"
            "{% if codigo_compra %}\nTu código de compra es {{ codigo_compra }}. Guardalo: con tu email y este"
            " código podés ver tus entradas en «Ver mi compra».\n{% endif %}"
            "\nVer mis entradas: {{ link }}\n\n"
            "tiketeAR"
        ),
    ),
    sms=VarianteSms(
        texto=(
            "Tu compra para {{ evento_nombre }} está confirmada."
            "{% if codigo_compra %} Código de compra: {{ codigo_compra }}.{% endif %}"
            " Tus entradas: {{ link }}"
        )
    ),
    sistema=True,
)

# --- avisos de identity (migración `d4a1f7c3e925`, change `etapa2-notifications-avisos-identity`) ---

BOTON = 'style="color:#7c5cff"'

BIENVENIDA = Plantilla(
    nombre="bienvenida",
    descripcion="Bienvenida a una persona que se registra, con el link a la cartelera.",
    variables=(
        Variable("nombre", descripcion="Nombre de la persona"),
        Variable("link_eventos", descripcion="Link a la cartelera de eventos (/events de catalog)"),
    ),
    email=VarianteEmail(
        asunto="Te damos la bienvenida a tiketeAR",
        html=(
            "<p>¡Hola {{ nombre }}!</p>"
            "<p>Tu cuenta en tiketeAR quedó creada con este email. Ya podés buscar eventos y comprar entradas.</p>"
            f'<p><a href="{{{{ link_eventos }}}}" {BOTON}>Ver la cartelera</a></p>'
        ),
        texto=(
            "¡Hola {{ nombre }}!\n\n"
            "Tu cuenta en tiketeAR quedó creada con este email. Ya podés buscar eventos y comprar entradas.\n\n"
            "Ver la cartelera: {{ link_eventos }}\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

RECUPERAR_CONTRASENA = Plantilla(
    nombre="recuperar-contrasena",
    descripcion="Link de un solo uso para elegir una contraseña nueva (lo pide identity).",
    variables=(
        Variable("link", secreta=True, descripcion="Link de un solo uso para restablecer la contraseña (secreto)"),
        Variable("vigencia_minutos", descripcion="Minutos que vale el link"),
        Variable("nombre", requerida=False, descripcion="Nombre de la persona"),
    ),
    email=VarianteEmail(
        asunto="Restablecé tu contraseña de tiketeAR",
        html=(
            "<p>¡Hola{% if nombre %} {{ nombre }}{% endif %}!</p>"
            "<p>Pediste restablecer tu contraseña de tiketeAR. Usá este link para elegir una nueva:"
            " sirve una sola vez y vale {{ vigencia_minutos }} minutos.</p>"
            f'<p><a href="{{{{ link }}}}" {BOTON}>Elegir una contraseña nueva</a></p>'
            "<p>Si no lo pediste, ignorá este mail: tu contraseña no cambia.</p>"
        ),
        texto=(
            "¡Hola{% if nombre %} {{ nombre }}{% endif %}!\n\n"
            "Pediste restablecer tu contraseña de tiketeAR. Usá este link para elegir una nueva:"
            " sirve una sola vez y vale {{ vigencia_minutos }} minutos.\n\n"
            "{{ link }}\n\n"
            "Si no lo pediste, ignorá este mail: tu contraseña no cambia.\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

CONTRASENA_RESTABLECIDA = Plantilla(
    nombre="contrasena-restablecida",
    descripcion="Aviso de que se cambió la contraseña y se cerraron las sesiones.",
    variables=(Variable("link_login", descripcion="Link al login de identity"),),
    email=VarianteEmail(
        asunto="Cambiaste tu contraseña de tiketeAR",
        html=(
            "<p>¡Hola!</p>"
            "<p>La contraseña de tu cuenta de tiketeAR se cambió y se cerraron todas tus sesiones abiertas.</p>"
            f'<p>Si fuiste vos, iniciá sesión con la contraseña nueva: <a href="{{{{ link_login }}}}" {BOTON}>'
            "Iniciar sesión</a></p>"
            "<p><strong>Si no fuiste vos, hablá enseguida con un administrador de tiketeAR.</strong></p>"
        ),
        texto=(
            "¡Hola!\n\n"
            "La contraseña de tu cuenta de tiketeAR se cambió y se cerraron todas tus sesiones abiertas.\n\n"
            "Si fuiste vos, iniciá sesión con la contraseña nueva: {{ link_login }}\n\n"
            "Si no fuiste vos, hablá enseguida con un administrador de tiketeAR.\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

SOLICITUD_ROL_NUEVA = Plantilla(
    nombre="solicitud-rol-nueva",
    descripcion="Aviso a cada admin de una solicitud de rol nueva, con el link a las solicitudes.",
    variables=(
        Variable("solicitante_nombre", descripcion="Nombre de quien pide el rol"),
        Variable("solicitante_email", secreta=True, descripcion="Email de quien pide el rol (secreto)"),
        Variable("rol", descripcion="Rol pedido, con su nombre legible"),
        Variable("servicio", descripcion="Servicio que pide el rol"),
        Variable("link_solicitudes", descripcion="Link a la página de solicitudes de identity"),
    ),
    email=VarianteEmail(
        asunto="Nueva solicitud de rol: {{ rol }}",
        html=(
            "<p>¡Hola!</p>"
            "<p>{{ solicitante_nombre }} ({{ solicitante_email }}) pidió el rol <strong>{{ rol }}</strong>"
            " desde {{ servicio }}.</p>"
            f'<p><a href="{{{{ link_solicitudes }}}}" {BOTON}>Ver las solicitudes pendientes</a></p>'
        ),
        texto=(
            "¡Hola!\n\n"
            "{{ solicitante_nombre }} ({{ solicitante_email }}) pidió el rol {{ rol }} desde {{ servicio }}.\n\n"
            "Ver las solicitudes pendientes: {{ link_solicitudes }}\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

SOLICITUD_ROL_APROBADA = Plantilla(
    nombre="solicitud-rol-aprobada",
    descripcion="Aviso a quien pidió un rol de que se lo aprobaron.",
    variables=(
        Variable("rol", descripcion="Rol aprobado, con su nombre legible"),
        Variable("link_login", descripcion="Link al login de identity"),
    ),
    email=VarianteEmail(
        asunto="Te aprobaron el rol de {{ rol }}",
        html=(
            "<p>¡Hola!</p>"
            "<p>Aprobaron tu solicitud: ahora tenés el rol <strong>{{ rol }}</strong> en tiketeAR.</p>"
            "<p>Para empezar a usarlo, volvé a iniciar sesión.</p>"
            f'<p><a href="{{{{ link_login }}}}" {BOTON}>Iniciar sesión</a></p>'
        ),
        texto=(
            "¡Hola!\n\n"
            "Aprobaron tu solicitud: ahora tenés el rol {{ rol }} en tiketeAR.\n\n"
            "Para empezar a usarlo, volvé a iniciar sesión: {{ link_login }}\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

SOLICITUD_ROL_RECHAZADA = Plantilla(
    nombre="solicitud-rol-rechazada",
    descripcion="Aviso a quien pidió un rol de que no se lo aprobaron.",
    variables=(Variable("rol", descripcion="Rol pedido, con su nombre legible"),),
    email=VarianteEmail(
        asunto="Tu solicitud del rol de {{ rol }} no fue aprobada",
        html=(
            "<p>¡Hola!</p>"
            "<p>Revisamos tu solicitud del rol <strong>{{ rol }}</strong> y no fue aprobada."
            " Tu cuenta sigue funcionando como hasta ahora.</p>"
            "<p>Si tenés dudas, hablá con un administrador de tiketeAR.</p>"
        ),
        texto=(
            "¡Hola!\n\n"
            "Revisamos tu solicitud del rol {{ rol }} y no fue aprobada. Tu cuenta sigue funcionando como hasta"
            " ahora.\n\n"
            "Si tenés dudas, hablá con un administrador de tiketeAR.\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

ROL_ACTUALIZADO = Plantilla(
    nombre="rol-actualizado",
    descripcion="Aviso de un rol que un admin asignó o quitó directamente.",
    variables=(
        Variable("accion", descripcion="asignado o revocado"),
        Variable("rol", descripcion="Rol, con su nombre legible"),
    ),
    email=VarianteEmail(
        asunto=(
            '{% if accion == "asignado" %}Ahora tenés el rol de {{ rol }}'
            "{% else %}Ya no tenés el rol de {{ rol }}{% endif %}"
        ),
        html=(
            "<p>¡Hola!</p>"
            '{% if accion == "asignado" %}'
            "<p>Un administrador te asignó el rol <strong>{{ rol }}</strong> en tiketeAR."
            " Para verlo reflejado, volvé a iniciar sesión.</p>"
            "{% else %}"
            "<p>Un administrador te quitó el rol <strong>{{ rol }}</strong> en tiketeAR:"
            " ya no vas a ver las páginas de ese rol.</p>"
            "{% endif %}"
            "<p>Si tenés dudas, hablá con un administrador de tiketeAR.</p>"
        ),
        texto=(
            "¡Hola!\n\n"
            '{% if accion == "asignado" %}'
            "Un administrador te asignó el rol {{ rol }} en tiketeAR. Para verlo reflejado, volvé a iniciar sesión."
            "{% else %}"
            "Un administrador te quitó el rol {{ rol }} en tiketeAR: ya no vas a ver las páginas de ese rol."
            "{% endif %}\n\n"
            "Si tenés dudas, hablá con un administrador de tiketeAR.\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

CUENTA_ESTADO = Plantilla(
    nombre="cuenta-estado",
    descripcion="Aviso de que un admin desactivó o reactivó la cuenta.",
    variables=(
        Variable("estado", descripcion="desactivada o reactivada"),
        Variable("link_login", descripcion="Link al login de identity (solo se muestra al reactivar)"),
    ),
    email=VarianteEmail(
        asunto=(
            '{% if estado == "desactivada" %}Tu cuenta de tiketeAR fue desactivada'
            "{% else %}Tu cuenta de tiketeAR está activa de nuevo{% endif %}"
        ),
        html=(
            "<p>¡Hola!</p>"
            '{% if estado == "desactivada" %}'
            "<p>Un administrador desactivó tu cuenta de tiketeAR: no vas a poder iniciar sesión.</p>"
            "<p>Si creés que es un error, hablá con un administrador de tiketeAR.</p>"
            "{% else %}"
            "<p>Un administrador reactivó tu cuenta de tiketeAR: ya podés volver a iniciar sesión.</p>"
            f'<p><a href="{{{{ link_login }}}}" {BOTON}>Iniciar sesión</a></p>'
            "{% endif %}"
        ),
        texto=(
            "¡Hola!\n\n"
            '{% if estado == "desactivada" %}'
            "Un administrador desactivó tu cuenta de tiketeAR: no vas a poder iniciar sesión.\n\n"
            "Si creés que es un error, hablá con un administrador de tiketeAR."
            "{% else %}"
            "Un administrador reactivó tu cuenta de tiketeAR: ya podés volver a iniciar sesión.\n\n"
            "Iniciar sesión: {{ link_login }}"
            "{% endif %}\n\n"
            "tiketeAR"
        ),
    ),
    sistema=True,
)

PLANTILLAS_IDENTITY: tuple[Plantilla, ...] = (
    BIENVENIDA,
    RECUPERAR_CONTRASENA,
    CONTRASENA_RESTABLECIDA,
    SOLICITUD_ROL_NUEVA,
    SOLICITUD_ROL_APROBADA,
    SOLICITUD_ROL_RECHAZADA,
    ROL_ACTUALIZADO,
    CUENTA_ESTADO,
)

PLANTILLAS_SISTEMA: tuple[Plantilla, ...] = (
    CORTESIA_EMITIDA,
    COMPLETAR_REGISTRO,
    VERIFICACION_EMAIL,
    COMPRA_CONFIRMADA,
    *PLANTILLAS_IDENTITY,
)

# Las plantillas del sistema que otros servicios piden con `POST /api/v1/envios`: no se pueden desactivar
# (409), porque cortarían un flujo de otro servicio. Las demás del sistema solo las usan las reglas de
# eventos, y desactivarlas solo suprime ese aviso.
PLANTILLAS_DE_ENVIO_DIRECTO: frozenset[str] = frozenset(
    {COMPLETAR_REGISTRO.nombre, VERIFICACION_EMAIL.nombre, COMPRA_CONFIRMADA.nombre, RECUPERAR_CONTRASENA.nombre}
)


def se_puede_desactivar(p: Plantilla) -> bool:
    """Una plantilla del admin siempre; una del sistema, solo si no la piden otros servicios por envío directo."""
    return not p.sistema or p.nombre not in PLANTILLAS_DE_ENVIO_DIRECTO
