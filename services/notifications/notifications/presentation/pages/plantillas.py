"""Editor de plantillas (admin): lista en `/plantillas`, alta en `/plantillas/nueva` y edición en
`/plantillas/[nombre]`.

Las páginas llaman a los casos de uso de `application.plantillas` (los mismos que la API). El formulario
vive en el estado de la página. Si la sesión vence al guardar, se aplica el criterio de ADR-0001: el
borrador se guarda en un campo backend-only antes de redirigir a renovar y se restaura al volver, solo
para el mismo usuario y la misma plantilla, durante una hora.

La lógica está en funciones de módulo que reciben el estado, para probarla sin Reflex.
"""

import asyncio
import json
from datetime import UTC, datetime
from urllib.parse import urlsplit

import reflex as rx

from notifications import container as container_module
from notifications.application import plantillas as up
from notifications.application.errores import Conflicto, DatosInvalidos, NoEncontrado
from notifications.domain.canales import Canal
from notifications.domain.plantillas import (
    MAX_SMS,
    Plantilla,
    Variable,
    VarianteEmail,
    VarianteSms,
    se_puede_desactivar,
)
from notifications.domain.puertos import FiltroPlantillas
from notifications.domain.renderizado import PREFIJO_SMS, html_para_vista_previa
from notifications.infrastructure.email_smtp import logo_data_uri
from notifications.presentation.pages.comun import no_disponible, principal_o_respuesta, sin_permiso
from notifications.presentation.pages.encabezado import encabezado

FILTROS = ["todas", "activas", "inactivas"]
# Campos del formulario que pueden tener un error al lado (claves de `ErrorDeCampo.campo`).
CAMPOS = (
    "nombre",
    "variables",
    "variantes",
    "variantes.email.asunto",
    "variantes.email.html",
    "variantes.email.texto",
    "variantes.sms.texto",
    "parametros",
    "canal",
)
BORRADOR_TTL_SEGUNDOS = 3600
AVISO_BORRADOR = "Recuperamos lo que estabas editando. Revisalo y volvé a guardar."
AVISO_CONFLICTO = "La plantilla cambió mientras la editabas."
CAMPOS_BORRADOR = (
    "nombre",
    "descripcion",
    "variables",
    "tiene_email",
    "asunto",
    "html",
    "texto_email",
    "tiene_sms",
    "texto_sms",
    "parametros_json",
    "version",
)


def _c():
    return container_module.get_container()


def _ahora() -> float:
    return datetime.now(UTC).timestamp()


def nombre_de_url(url: object) -> str | None:
    """`/plantillas/<nombre>` → nombre; `/plantillas/nueva` y `/plantillas` → None."""
    partes = [p for p in urlsplit(str(url)).path.split("/") if p]
    if len(partes) == 2 and partes[0] == "plantillas" and partes[1] != "nueva":
        return partes[1]
    return None


# --- lista ---


class PlantillasState(rx.State):
    estado: str = "cargando"  # cargando | ok | sin_permiso | no_disponible
    filtro: str = "todas"
    filas: list[dict[str, str]] = []

    @rx.event
    async def on_load(self):
        principal, respuesta = await principal_o_respuesta(self)
        if respuesta is not None:
            return respuesta
        if principal is None:
            self.filas = []
            return None
        await asyncio.to_thread(cargar_lista, self)
        self.estado = "ok"
        return None

    @rx.event
    async def cambiar_filtro(self, valor: str):
        if self.estado != "ok" or valor not in FILTROS:
            return
        self.filtro = valor
        await asyncio.to_thread(cargar_lista, self)


def cargar_lista(s) -> None:
    activa = {"activas": True, "inactivas": False}.get(s.filtro)
    s.filas = [
        {
            "nombre": p.nombre,
            "descripcion": p.descripcion,
            "canales": ", ".join(c.value for c in p.canales),
            "estado": "activa" if p.activa else "inactiva",
            "sistema": "sí" if p.sistema else "",
            "version": str(p.version),
        }
        for p in _c().caso(up.ListarPlantillas)(FiltroPlantillas(activa=activa))
    ]


# --- editor ---


class EditorPlantillaState(rx.State):
    estado: str = "cargando"  # cargando | ok | sin_permiso | no_disponible | no_encontrada
    es_nueva: bool = True
    nombre: str = ""
    descripcion: str = ""
    variables: list[dict[str, str]] = []  # nombre, requerida ("true"/"false"), secreta, descripcion
    tiene_email: bool = True
    asunto: str = ""
    html: str = ""
    texto_email: str = ""
    tiene_sms: bool = False
    texto_sms: str = ""
    pestana: str = "email"
    version: int = 0
    sistema: bool = False
    desactivable: bool = True
    activa: bool = True
    parametros_json: str = "{}"
    previa_asunto: str = ""
    previa_html: str = ""
    previa_texto: str = ""
    errores: dict[str, str] = dict.fromkeys(CAMPOS, "")
    error_general: str = ""
    mensaje: str = ""
    conflicto: bool = False
    version_actual: int = 0
    aviso_borrador: str = ""
    guardando: bool = False

    _borrador: dict = {}
    _usuario: str = ""

    @rx.var
    def largo_sms(self) -> str:
        return f"{len(PREFIJO_SMS) + len(self.texto_sms)}/{MAX_SMS} caracteres (con el prefijo, antes de reemplazar variables)"

    @rx.event
    async def on_load(self):
        principal, respuesta = await principal_o_respuesta(self)
        if respuesta is not None:
            return respuesta
        if principal is None:
            return None
        await asyncio.to_thread(cargar_editor, self, principal.user_id, nombre_de_url(self.router.url))
        return None

    # campos simples
    @rx.event
    def set_campo(self, campo: str, valor):
        cambiar_campo(self, campo, valor)

    @rx.event
    def agregar_variable(self):
        self.variables = [*self.variables, {"nombre": "", "requerida": "true", "secreta": "false", "descripcion": ""}]

    @rx.event
    def quitar_variable(self, i: int):
        self.variables = [v for j, v in enumerate(self.variables) if j != i]

    @rx.event
    def cambiar_variable(self, i: int, campo: str, valor):
        cambiar_variable(self, i, campo, valor)

    @rx.event
    def completar_parametros(self):
        completar_parametros(self)

    @rx.event
    async def previsualizar(self):
        await asyncio.to_thread(previsualizar, self)

    @rx.event
    async def guardar(self):
        capturar_borrador(self)
        principal, respuesta = await principal_o_respuesta(self)
        if respuesta is not None:
            return respuesta
        if principal is None:
            return None
        return await asyncio.to_thread(guardar, self, principal.user_id)

    @rx.event
    async def recargar(self):
        """Ante un conflicto: descarta lo escrito y trae la versión vigente."""
        principal, respuesta = await principal_o_respuesta(self)
        if respuesta is not None:
            return respuesta
        if principal is None:
            return None
        self._borrador = {}
        await asyncio.to_thread(cargar_editor, self, principal.user_id, self.nombre)
        return None

    @rx.event
    def mantener_lo_mio(self):
        """Ante un conflicto: conserva lo escrito y lo prepara para guardarlo sobre la versión vigente."""
        self.version = self.version_actual
        self.conflicto = False
        self.error_general = ""
        self.mensaje = f"Guardá para reemplazar la versión {self.version_actual} con lo que escribiste."

    @rx.event
    async def cambiar_activa(self, activa: bool):
        principal, respuesta = await principal_o_respuesta(self)
        if respuesta is not None:
            return respuesta
        if principal is None:
            return None
        await asyncio.to_thread(cambiar_activa, self, principal.user_id, activa)
        return None


def _limpiar_errores(s) -> None:
    s.errores = dict.fromkeys(CAMPOS, "")
    s.error_general = ""


def _mostrar_errores(s, exc: DatosInvalidos) -> None:
    errores = dict.fromkeys(CAMPOS, "")
    generales: list[str] = []
    for e in exc.errores:
        campo = "variables" if e.campo.startswith("variables") else e.campo
        if campo.startswith("parametros"):
            campo = "parametros"
        if campo in errores:
            errores[campo] = f"{errores[campo]} {e.mensaje}".strip()
        else:
            generales.append(e.mensaje)
    s.errores = errores
    s.error_general = " ".join(generales) or ("" if any(errores.values()) else str(exc))


def _desde_plantilla(s, p: Plantilla) -> None:
    s.nombre = p.nombre
    s.descripcion = p.descripcion
    s.variables = [
        {
            "nombre": v.nombre,
            "requerida": str(v.requerida).lower(),
            "secreta": str(v.secreta).lower(),
            "descripcion": v.descripcion,
        }
        for v in p.variables
    ]
    s.tiene_email = p.email is not None
    s.asunto = p.email.asunto if p.email else ""
    s.html = p.email.html if p.email else ""
    s.texto_email = p.email.texto if p.email else ""
    s.tiene_sms = p.sms is not None
    s.texto_sms = p.sms.texto if p.sms else ""
    s.pestana = "email" if p.email else "sms"
    s.version = p.version
    s.sistema = p.sistema
    s.desactivable = se_puede_desactivar(p)
    s.activa = p.activa


def _formulario_vacio(s) -> None:
    _desde_plantilla(s, Plantilla(nombre="", email=VarianteEmail("", "", ""), version=0))
    s.parametros_json = "{}"


def _limpiar_vista(s) -> None:
    s.previa_asunto = s.previa_html = s.previa_texto = ""
    s.mensaje = ""
    s.conflicto = False
    s.aviso_borrador = ""
    _limpiar_errores(s)


def cargar_editor(s, usuario: str, nombre: str | None) -> None:
    """Carga la plantilla (o el formulario vacío) y restaura el borrador si corresponde (ADR-0001)."""
    operacion = nombre or "nueva"
    _limpiar_vista(s)
    s._usuario = usuario
    s.es_nueva = nombre is None
    if nombre is None:
        _formulario_vacio(s)
    else:
        try:
            _desde_plantilla(s, _c().caso(up.VerPlantilla)(nombre))
        except NoEncontrado:
            s.estado = "no_encontrada"
            return
        completar_parametros(s)
    restaurar_borrador(s, usuario, operacion)
    s.estado = "ok"


def cambiar_campo(s, campo: str, valor) -> None:
    if campo in ("tiene_email", "tiene_sms"):
        setattr(s, campo, bool(valor))
        if bool(valor):
            s.pestana = "email" if campo == "tiene_email" else "sms"
    elif campo in ("nombre", "descripcion", "asunto", "html", "texto_email", "texto_sms", "parametros_json", "pestana"):
        setattr(s, campo, "" if valor is None else str(valor))


def cambiar_variable(s, i: int, campo: str, valor) -> None:
    if not 0 <= i < len(s.variables) or campo not in ("nombre", "requerida", "secreta", "descripcion"):
        return
    nuevas = [dict(v) for v in s.variables]
    nuevas[i][campo] = str(bool(valor)).lower() if campo in ("requerida", "secreta") else str(valor or "")
    s.variables = nuevas


def completar_parametros(s) -> None:
    """Agrega al JSON de ejemplo un valor para cada variable declarada que falte."""
    try:
        actuales = json.loads(s.parametros_json or "{}")
        if not isinstance(actuales, dict):
            actuales = {}
    except ValueError:
        actuales = {}
    for v in s.variables:
        if v["nombre"] and v["nombre"] not in actuales:
            actuales[v["nombre"]] = f"ejemplo de {v['nombre']}"
    s.parametros_json = json.dumps(actuales, ensure_ascii=False, indent=2)


def borrador_de(s) -> up.BorradorPlantilla:
    return up.BorradorPlantilla(
        descripcion=s.descripcion.strip(),
        variables=tuple(
            Variable(
                nombre=v["nombre"].strip(),
                requerida=v["requerida"] == "true",
                secreta=v["secreta"] == "true",
                descripcion=v.get("descripcion", ""),
            )
            for v in s.variables
        ),
        email=VarianteEmail(asunto=s.asunto, html=s.html, texto=s.texto_email) if s.tiene_email else None,
        sms=VarianteSms(texto=s.texto_sms) if s.tiene_sms else None,
        activa=s.activa,
    )


def previsualizar(s) -> None:
    _limpiar_errores(s)
    s.previa_asunto = s.previa_html = s.previa_texto = ""
    try:
        parametros = json.loads(s.parametros_json or "{}")
        if not isinstance(parametros, dict):
            raise ValueError
    except ValueError:
        s.errores = {
            **dict.fromkeys(CAMPOS, ""),
            "parametros": "Los parámetros de ejemplo tienen que ser un objeto JSON",
        }
        return
    canal = Canal.SMS if s.pestana == "sms" else Canal.EMAIL
    try:
        m = _c().caso(up.PrevisualizarBorrador)(s.nombre, borrador_de(s), canal, parametros)
    except DatosInvalidos as exc:
        _mostrar_errores(s, exc)
        return
    s.previa_asunto = m.asunto or ""
    s.previa_html = html_para_vista_previa(m.html, logo_data_uri()) if m.html else ""
    s.previa_texto = m.texto


def guardar(s, usuario: str):
    if s.guardando:
        return None
    s.guardando = True
    _limpiar_errores(s)
    s.mensaje = ""
    try:
        if s.es_nueva:
            _c().caso(up.CrearPlantilla)(s.nombre.strip(), borrador_de(s), usuario)
            s._borrador = {}
            return rx.redirect("/plantillas", replace=True)
        p = _c().caso(up.ModificarPlantilla)(s.nombre, s.version, borrador_de(s), usuario)
    except DatosInvalidos as exc:
        _mostrar_errores(s, exc)
        return None
    except Conflicto as exc:
        _conflicto(s, exc)
        return None
    except NoEncontrado as exc:
        s.error_general = str(exc)
        return None
    finally:
        s.guardando = False
    s._borrador = {}
    _desde_plantilla(s, p)
    s.mensaje = f"Plantilla guardada (versión {p.version})."
    return None


def _conflicto(s, exc: Conflicto) -> None:
    """Distingue el conflicto de versión (otro admin guardó) de una regla del sistema o un nombre repetido."""
    if not s.es_nueva:
        try:
            actual = _c().caso(up.VerPlantilla)(s.nombre)
        except NoEncontrado:
            actual = None
        if actual is not None and actual.version != s.version:
            s.conflicto = True
            s.version_actual = actual.version
            s.error_general = AVISO_CONFLICTO
            return
    s.error_general = str(exc)


def cambiar_activa(s, usuario: str, activa: bool) -> None:
    """Activa o desactiva la plantilla guardada (no guarda lo que se está editando)."""
    _limpiar_errores(s)
    c = _c()
    try:
        if not activa:
            c.caso(up.DesactivarPlantilla)(s.nombre, usuario)
        else:
            p = c.caso(up.VerPlantilla)(s.nombre)
            b = up.BorradorPlantilla(p.descripcion, p.variables, p.email, p.sms, activa=True)
            c.caso(up.ModificarPlantilla)(s.nombre, p.version, b, usuario)
        guardada = c.caso(up.VerPlantilla)(s.nombre)
    except (Conflicto, NoEncontrado) as exc:
        s.error_general = str(exc)
        return
    s.activa = guardada.activa
    s.version = guardada.version
    s.mensaje = "Plantilla activada." if guardada.activa else "Plantilla desactivada."


# --- borrador ante el vencimiento de la sesión (ADR-0001) ---


def capturar_borrador(s) -> None:
    if not s._usuario:
        return
    s._borrador = {
        "usuario": s._usuario,
        "operacion": "nueva" if s.es_nueva else s.nombre,
        "guardado_en": _ahora(),
        "campos": {k: getattr(s, k) for k in CAMPOS_BORRADOR},
    }


def restaurar_borrador(s, usuario: str, operacion: str) -> bool:
    b = s._borrador
    if not b:
        return False
    s._borrador = {}
    if (
        b.get("usuario") != usuario
        or b.get("operacion") != operacion
        or _ahora() - float(b.get("guardado_en", 0)) > BORRADOR_TTL_SEGUNDOS
    ):
        return False
    for k, v in b["campos"].items():
        setattr(s, k, v)
    s.aviso_borrador = AVISO_BORRADOR
    return True


# --- componentes ---


def _fila_lista(f: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(rx.link(rx.code(f["nombre"]), href="/plantillas/" + f["nombre"].to(str))),
        rx.table.cell(rx.text(f["descripcion"], size="2")),
        rx.table.cell(f["canales"]),
        rx.table.cell(rx.badge(f["estado"], color_scheme=rx.cond(f["estado"] == "activa", "green", "gray"))),
        rx.table.cell(rx.cond(f["sistema"] != "", rx.badge("sistema", variant="outline"), rx.fragment())),
        rx.table.cell(f["version"]),
    )


def _lista() -> rx.Component:
    return rx.el.div(
        rx.hstack(
            rx.heading("Plantillas", size="6"),
            rx.spacer(),
            rx.select(FILTROS, value=PlantillasState.filtro, on_change=PlantillasState.cambiar_filtro),
            rx.link(rx.button("Nueva plantilla"), href="/plantillas/nueva"),
            width="100%",
            align="center",
        ),
        rx.cond(
            PlantillasState.filas.length() > 0,
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        *(
                            rx.table.column_header_cell(t)
                            for t in ("Nombre", "Descripción", "Canales", "Estado", "", "Versión")
                        )
                    )
                ),
                rx.table.body(rx.foreach(PlantillasState.filas, _fila_lista)),
                width="100%",
            ),
            rx.text("No hay plantillas para este filtro."),
        ),
        class_name="tk-tarjeta",
        width="100%",
    )


def _pagina(contenido: rx.Component) -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(contenido, padding="3em 1em", max_width="80em", margin="0 auto"),
        class_name="tk-pagina",
    )


def plantillas_page() -> rx.Component:
    return _pagina(
        rx.match(
            PlantillasState.estado,
            ("ok", _lista()),
            ("sin_permiso", sin_permiso()),
            ("no_disponible", no_disponible()),
            rx.spinner(size="3"),
        )
    )


E = EditorPlantillaState


def _error(campo: str) -> rx.Component:
    return rx.cond(E.errores[campo] != "", rx.text(E.errores[campo], color_scheme="red", size="2"), rx.fragment())


def _campo(etiqueta: str, control: rx.Component, campo: str | None = None) -> rx.Component:
    return rx.vstack(
        rx.text(etiqueta, size="2", weight="bold"),
        control,
        *([_error(campo)] if campo else []),
        width="100%",
        spacing="1",
    )


def _fila_variable(v: rx.Var, i: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(
            rx.input(value=v["nombre"], on_change=lambda x: E.cambiar_variable(i, "nombre", x), placeholder="nombre")
        ),
        rx.table.cell(
            rx.checkbox(checked=v["requerida"] == "true", on_change=lambda x: E.cambiar_variable(i, "requerida", x))
        ),
        rx.table.cell(
            rx.checkbox(checked=v["secreta"] == "true", on_change=lambda x: E.cambiar_variable(i, "secreta", x))
        ),
        rx.table.cell(rx.input(value=v["descripcion"], on_change=lambda x: E.cambiar_variable(i, "descripcion", x))),
        rx.table.cell(
            rx.icon_button(rx.icon("trash-2"), variant="ghost", color_scheme="red", on_click=E.quitar_variable(i))
        ),
    )


def _variables() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.text("Variables", size="2", weight="bold"),
            rx.spacer(),
            rx.button("Agregar variable", size="1", variant="soft", on_click=E.agregar_variable),
            width="100%",
        ),
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    *(rx.table.column_header_cell(t) for t in ("Nombre", "Requerida", "Secreta", "Descripción", ""))
                )
            ),
            rx.table.body(rx.foreach(E.variables, _fila_variable)),
            width="100%",
            size="1",
        ),
        _error("variables"),
        width="100%",
    )


def _textarea(valor, campo: str, filas: int = 6) -> rx.Component:
    return rx.text_area(
        value=valor, on_change=lambda x: E.set_campo(campo, x), rows=str(filas), width="100%", font_family="monospace"
    )


def _variante_email() -> rx.Component:
    return rx.cond(
        E.tiene_email,
        rx.vstack(
            _campo(
                "Asunto",
                rx.input(value=E.asunto, on_change=lambda x: E.set_campo("asunto", x), width="100%"),
                "variantes.email.asunto",
            ),
            _campo(
                "HTML (se inserta en el layout con el logo; los valores se escapan)",
                _textarea(E.html, "html", 8),
                "variantes.email.html",
            ),
            _campo("Texto", _textarea(E.texto_email, "texto_email"), "variantes.email.texto"),
            rx.button(
                "Quitar la variante email",
                size="1",
                variant="ghost",
                color_scheme="red",
                on_click=E.set_campo("tiene_email", False),
            ),
            width="100%",
        ),
        rx.button("Agregar variante email", variant="soft", on_click=E.set_campo("tiene_email", True)),
    )


def _variante_sms() -> rx.Component:
    return rx.cond(
        E.tiene_sms,
        rx.vstack(
            _campo("Texto del SMS", _textarea(E.texto_sms, "texto_sms", 4), "variantes.sms.texto"),
            rx.text(E.largo_sms, size="1", color_scheme="gray"),
            rx.button(
                "Quitar la variante sms",
                size="1",
                variant="ghost",
                color_scheme="red",
                on_click=E.set_campo("tiene_sms", False),
            ),
            width="100%",
        ),
        rx.button("Agregar variante sms", variant="soft", on_click=E.set_campo("tiene_sms", True)),
    )


def _vista_previa() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.heading("Vista previa", size="4"),
            rx.spacer(),
            rx.button("Completar con las variables", size="1", variant="soft", on_click=E.completar_parametros),
            width="100%",
        ),
        _campo("Parámetros de ejemplo (JSON)", _textarea(E.parametros_json, "parametros_json", 5), "parametros"),
        rx.button("Previsualizar " + E.pestana, on_click=E.previsualizar),
        _error("canal"),
        rx.cond(E.previa_asunto != "", rx.text(rx.text.strong("Asunto: "), E.previa_asunto)),
        rx.cond(
            E.previa_html != "",
            rx.el.iframe(
                src_doc=E.previa_html,
                sandbox="",
                title="Vista previa del mail",
                width="100%",
                height="420px",
                style={"border": "1px solid #334155", "borderRadius": "8px", "background": "#ffffff"},
            ),
        ),
        rx.cond(
            E.previa_texto != "", rx.code_block(E.previa_texto, language="markdown", wrap_long_lines=True, width="100%")
        ),
        width="100%",
        class_name="tk-tarjeta",
    )


def _conflicto_callout() -> rx.Component:
    return rx.cond(
        E.conflicto,
        rx.callout(
            rx.vstack(
                rx.text(AVISO_CONFLICTO, " Lo que escribiste sigue acá: no se guardó nada."),
                rx.hstack(
                    rx.button("Ver la versión actual (descarta lo mío)", size="1", variant="soft", on_click=E.recargar),
                    rx.button("Mantener lo mío", size="1", on_click=E.mantener_lo_mio),
                ),
            ),
            color_scheme="orange",
        ),
    )


def _avisos() -> rx.Component:
    return rx.vstack(
        rx.cond(E.aviso_borrador != "", rx.callout(E.aviso_borrador, color_scheme="amber")),
        _conflicto_callout(),
        rx.cond((E.error_general != "") & ~E.conflicto, rx.callout(E.error_general, color_scheme="red")),
        rx.cond(E.mensaje != "", rx.callout(E.mensaje, color_scheme="green")),
        width="100%",
    )


def _activacion() -> rx.Component:
    return rx.cond(
        E.es_nueva,
        rx.fragment(),
        rx.cond(
            E.activa,
            rx.tooltip(
                rx.button(
                    "Desactivar",
                    variant="outline",
                    color_scheme="red",
                    disabled=~E.desactivable,
                    on_click=E.cambiar_activa(False),
                ),
                content=rx.cond(
                    ~E.desactivable,
                    "La piden otros servicios por envío directo: no se puede desactivar",
                    "Baja lógica: los envíos con esta plantilla se rechazan",
                ),
            ),
            rx.button("Activar", variant="outline", color_scheme="green", on_click=E.cambiar_activa(True)),
        ),
    )


def _editor() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.link("← Plantillas", href="/plantillas"),
            rx.spacer(),
            rx.cond(E.sistema, rx.badge("sistema", variant="outline")),
            rx.cond(
                E.es_nueva,
                rx.fragment(),
                rx.badge(rx.cond(E.activa, "activa", "inactiva"), color_scheme=rx.cond(E.activa, "green", "gray")),
            ),
            rx.cond(E.es_nueva, rx.fragment(), rx.badge("versión ", E.version.to(str))),
            width="100%",
            align="center",
        ),
        rx.heading(rx.cond(E.es_nueva, "Nueva plantilla", E.nombre), size="6"),
        _avisos(),
        rx.grid(
            rx.vstack(
                rx.cond(
                    E.es_nueva,
                    _campo(
                        "Nombre (kebab-case)",
                        rx.input(
                            value=E.nombre,
                            on_change=lambda x: E.set_campo("nombre", x),
                            placeholder="recordatorio-evento",
                            width="100%",
                        ),
                        "nombre",
                    ),
                ),
                _campo(
                    "Descripción",
                    rx.input(value=E.descripcion, on_change=lambda x: E.set_campo("descripcion", x), width="100%"),
                ),
                _variables(),
                rx.tabs.root(
                    rx.tabs.list(rx.tabs.trigger("Email", value="email"), rx.tabs.trigger("SMS", value="sms")),
                    rx.tabs.content(_variante_email(), value="email", padding_top="1em"),
                    rx.tabs.content(_variante_sms(), value="sms", padding_top="1em"),
                    value=E.pestana,
                    on_change=lambda x: E.set_campo("pestana", x),
                    width="100%",
                ),
                _error("variantes"),
                rx.hstack(
                    rx.button("Guardar", on_click=E.guardar, loading=E.guardando, disabled=E.conflicto),
                    _activacion(),
                    spacing="3",
                ),
                width="100%",
                class_name="tk-tarjeta",
            ),
            _vista_previa(),
            columns=rx.breakpoints(initial="1", lg="2"),
            spacing="4",
            width="100%",
        ),
        width="100%",
    )


def editor_page() -> rx.Component:
    return _pagina(
        rx.match(
            E.estado,
            ("ok", _editor()),
            ("sin_permiso", sin_permiso()),
            ("no_disponible", no_disponible()),
            ("no_encontrada", rx.callout("No existe esa plantilla.", color_scheme="orange")),
            rx.spinner(size="3"),
        )
    )
