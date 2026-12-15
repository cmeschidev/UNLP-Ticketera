"""`/admin/usuarios`: listado paginado con filtros, roles y activación, para `admin` e `identity:admin`.

Cada administrador ve solo las acciones que puede hacer (`puede_administrar_rol`); activar y
desactivar son de `admin`. Cada handler que modifica datos vuelve a revisar la sesión antes de
ejecutar el caso de uso: un rol revocado se respeta en cuanto vence el access token.
"""

import reflex as rx

from identity.application import solicitudes as sol
from identity.application import use_cases as uc
from identity.application.errors import ApplicationError
from identity.domain.permisos import ADMINISTRADORES, Actor, es_rol_de_administracion, puede_administrar_rol
from identity.domain.values import ADMIN, CUSTOMER, EVENT_OWNER, ROL_MAX
from identity.presentation.pages.common import aviso, contenedor, ejecutar, pagina, revisar_sesion
from ticketera_ui.config import SERVICIOS

TAMANIO = 20
GENERAL = "Toda la plataforma"  # roles de negocio, sin servicio
ALCANCES = [GENERAL, *SERVICIOS]


class AdminUsuariosState(rx.State):
    cargado: bool = False
    no_autorizado: bool = False
    no_disponible: bool = False
    mi_id: str = ""
    soy_admin: bool = False
    pendientes: int = 0
    filtro_email: str = ""
    filtro_rol: str = ""
    page: int = 1
    total: int = 0
    usuarios: list[dict] = []
    mensaje: str = ""
    # Popup para asignar un rol: abierto si hay una cuenta elegida.
    asignar_id: str = ""
    asignar_email: str = ""
    asignar_servicio: str = GENERAL
    asignar_generales: list[str] = []
    asignar_error: str = ""

    @rx.var
    def asignando(self) -> bool:
        return self.asignar_id != ""

    @rx.var
    def hay_anterior(self) -> bool:
        return self.page > 1

    @rx.var
    def hay_siguiente(self) -> bool:
        return self.page * TAMANIO < self.total

    async def _admin(self):
        """`(actor, None)` si la sesión es de un administrador, o `(None, evento)` si no."""
        session = await revisar_sesion(self, ADMINISTRADORES)
        if session.redirect_to:
            return None, rx.redirect(session.redirect_to)
        self.no_autorizado = session.forbidden
        self.no_disponible = session.unavailable
        if session.principal is None:
            self.usuarios = []
            return None, None
        actor = Actor.de(session.principal.user_id, session.principal.roles)
        self.mi_id, self.soy_admin = actor.id, actor.es_admin
        return actor, None

    def _acciones(self, actor: Actor, u) -> dict:
        """Qué puede hacer el actor con la cuenta. Un admin no se modifica a sí mismo desde acá."""
        propio = u.id == actor.id
        resguardada = propio and actor.es_admin

        def puede(rol: str) -> bool:
            return not resguardada and puede_administrar_rol(actor, rol, u.id, u.roles)

        return {
            # `customer` no se quita: es el único rol de negocio de la cuenta que lo tiene.
            "roles": [{"rol": r, "quitable": r != CUSTOMER and puede(r)} for r in u.roles],
            "propio": propio,
            "puede_asignar": puede(CUSTOMER),
            "puede_activar": actor.es_admin and not propio,
        }

    async def _cargar(self, actor: Actor) -> None:
        pagina = await ejecutar(
            contenedor().caso(uc.ListarUsuarios),
            email=self.filtro_email or None,
            rol=self.filtro_rol or None,
            page=self.page,
            size=TAMANIO,
        )
        self.pendientes = await ejecutar(contenedor().caso(sol.ContarSolicitudesPendientes)) or 0
        self.total = pagina.total
        self.usuarios = [
            {"id": u.id, "email": u.email, "nombre": u.nombre, "activo": u.activo, **self._acciones(actor, u)}
            for u in pagina.items
        ]
        self.cargado = True

    @rx.event
    async def on_load(self):
        actor, evento = await self._admin()
        if actor is None:
            return evento
        self.mensaje = self.asignar_id = ""
        await self._cargar(actor)
        return None

    @rx.event
    async def filtrar(self, form_data: dict):
        actor, evento = await self._admin()
        if actor is None:
            return evento
        self.filtro_email = (form_data.get("email") or "").strip()
        rol = form_data.get("rol") or ""
        self.filtro_rol = "" if rol == "todos" else rol
        self.page = 1
        await self._cargar(actor)
        return None

    @rx.event
    async def cambiar_pagina(self, delta: int):
        actor, evento = await self._admin()
        if actor is None:
            return evento
        self.page = max(1, self.page + delta)
        await self._cargar(actor)
        return None

    async def _modificar(self, caso: type, por, **kwargs):
        actor, evento = await self._admin()
        if actor is None:
            return evento  # sin admin no se ejecuta el caso de uso
        self.mensaje = ""
        try:
            await ejecutar(contenedor().caso(caso), **por(actor), **kwargs)
        except ApplicationError as exc:
            self.mensaje = str(exc)
        await self._cargar(actor)
        return None

    @rx.event
    def abrir_asignar(self, usuario_id: str):
        u = next((x for x in self.usuarios if x["id"] == usuario_id and x["puede_asignar"]), None)
        if u is None:
            return
        tiene = {r["rol"] for r in u["roles"]}
        self.asignar_id, self.asignar_email = u["id"], u["email"]
        self.asignar_servicio, self.asignar_error = GENERAL, ""
        self.asignar_generales = [
            r
            for r in (CUSTOMER, EVENT_OWNER, ADMIN)
            if r not in tiene and (self.soy_admin or not es_rol_de_administracion(r))
        ]

    @rx.event
    def cambiar_popup(self, abierto: bool):
        if not abierto:
            self.asignar_id = ""

    @rx.event
    def elegir_servicio(self, servicio: str):
        if servicio in ALCANCES:
            self.asignar_servicio, self.asignar_error = servicio, ""

    @rx.event
    async def asignar(self, form_data: dict):
        """Asigna el rol elegido en el popup. Si no se puede, el popup queda abierto con el motivo."""
        nombre = (form_data.get("rol") or "").strip()
        if not nombre:
            self.asignar_error = "Indicá el rol"
            return None
        rol = nombre if self.asignar_servicio == GENERAL else f"{self.asignar_servicio}:{nombre}"
        evento = await self._modificar(uc.AsignarRol, _con_roles, usuario_id=self.asignar_id, rol=rol)
        self.asignar_error, self.mensaje = self.mensaje, ""
        if not self.asignar_error:
            self.asignar_id = ""
        return evento

    @rx.event
    async def revocar(self, usuario_id: str, rol: str):
        return await self._modificar(uc.RevocarRol, _con_roles, usuario_id=usuario_id, rol=rol)

    @rx.event
    async def desactivar(self, usuario_id: str):
        return await self._activacion(uc.DesactivarUsuario, usuario_id)

    @rx.event
    async def activar(self, usuario_id: str):
        return await self._activacion(uc.ReactivarUsuario, usuario_id)

    async def _activacion(self, caso: type, usuario_id: str):
        actor, evento = await self._admin()
        if actor is None or not actor.es_admin:
            return evento  # un identity:admin no activa ni desactiva cuentas
        return await self._modificar(caso, _solo_id, usuario_id=usuario_id)


def _con_roles(actor: Actor) -> dict:
    return {"actor": actor}


def _solo_id(actor: Actor) -> dict:
    return {"actor_id": actor.id}


def _rol(u: rx.Var, r: rx.Var) -> rx.Component:
    rol = r["rol"].to(str)
    return rx.badge(
        rol,
        rx.cond(
            r["quitable"].to(bool),
            rx.icon_button(
                rx.icon("x", size=12),
                size="1",
                variant="ghost",
                aria_label="Quitar " + rol,
                title="Quitar " + rol,
                on_click=AdminUsuariosState.revocar(u["id"].to(str), rol),
            ),
        ),
        variant="soft",
    )


def _asignar(u: rx.Var) -> rx.Component:
    return rx.button(
        "Asignar rol", size="1", variant="soft", on_click=AdminUsuariosState.abrir_asignar(u["id"].to(str))
    )


def _campo(etiqueta: str, control: rx.Component) -> rx.Component:
    return rx.vstack(rx.text(etiqueta, size="2", weight="medium"), control, spacing="1", width="100%")


def _rol_a_asignar() -> rx.Component:
    """Con un servicio, el nombre del rol; para toda la plataforma, los roles que la cuenta no tiene."""
    S = AdminUsuariosState
    return rx.cond(
        S.asignar_servicio != GENERAL,
        rx.input(
            name="rol",
            placeholder="por ejemplo, moderator",
            aria_label="Nombre del rol",
            required=True,
            pattern="[a-z0-9_]+",
            title="Minúsculas, dígitos y guion bajo",
            max_length=ROL_MAX,
            width="100%",
        ),
        rx.cond(
            S.asignar_generales.length() > 0,
            rx.select(S.asignar_generales, name="rol", placeholder="Elegí un rol", width="100%"),
            rx.text("La cuenta ya tiene los roles que podés asignar.", size="2", color="gray"),
        ),
    )


def _popup_asignar() -> rx.Component:
    S = AdminUsuariosState
    return rx.dialog.root(
        rx.dialog.content(
            rx.dialog.title("Asignar un rol"),
            rx.dialog.description(S.asignar_email, color="gray"),
            rx.form(
                rx.vstack(
                    rx.cond(S.asignar_error != "", aviso(S.asignar_error, "red")),
                    _campo(
                        "Servicio",
                        rx.select(ALCANCES, value=S.asignar_servicio, on_change=S.elegir_servicio, width="100%"),
                    ),
                    _campo("Rol", _rol_a_asignar()),
                    rx.hstack(
                        rx.spacer(),
                        rx.dialog.close(rx.button("Cancelar", type="button", variant="soft", color_scheme="gray")),
                        rx.button("Asignar", type="submit"),
                        width="100%",
                    ),
                    spacing="4",
                    margin_top="1em",
                ),
                on_submit=S.asignar,
            ),
            max_width="26em",
        ),
        open=S.asignando,
        on_open_change=S.cambiar_popup,
    )


def _estado(u: rx.Var) -> rx.Component:
    """El botón que activa o desactiva la cuenta; sin permiso para hacerlo, solo el estado."""
    return rx.cond(
        u["puede_activar"].to(bool),
        _activacion(u),
        rx.cond(
            u["activo"].to(bool), rx.badge("Activo", color_scheme="green"), rx.badge("Inactivo", color_scheme="red")
        ),
    )


def _activacion(u: rx.Var) -> rx.Component:
    return rx.cond(
        u["activo"].to(bool),
        rx.button(
            "Desactivar",
            size="1",
            color_scheme="red",
            variant="outline",
            on_click=AdminUsuariosState.desactivar(u["id"].to(str)),
        ),
        rx.button(
            "Activar",
            size="1",
            color_scheme="green",
            variant="outline",
            on_click=AdminUsuariosState.activar(u["id"].to(str)),
        ),
    )


def _fila(u: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(u["email"].to(str)),
        rx.table.cell(u["nombre"].to(str)),
        rx.table.cell(
            rx.hstack(rx.foreach(u["roles"].to(list[dict[str, str]]), lambda r: _rol(u, r)), wrap="wrap", spacing="2")
        ),
        rx.table.cell(_estado(u)),
        rx.table.cell(
            rx.hstack(
                rx.cond(u["propio"].to(bool), rx.text("(cuenta propia)", color="gray", size="1")),
                rx.cond(u["puede_asignar"].to(bool), _asignar(u)),
                spacing="2",
                align="center",
                wrap="wrap",
            )
        ),
    )


def _solicitudes() -> rx.Component:
    return rx.link(
        "Solicitudes de roles ",
        rx.badge(AdminUsuariosState.pendientes, color_scheme="amber", aria_label="solicitudes pendientes"),
        href="/admin/solicitudes",
        class_name="tk-link",
    )


def _listado() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.heading("Usuarios", size="6"),
            rx.spacer(),
            rx.link("Estado del servicio", href="/admin/estado", class_name="tk-link"),
            align="center",
            width="100%",
        ),
        rx.cond(AdminUsuariosState.mensaje != "", aviso(AdminUsuariosState.mensaje, "red")),
        _popup_asignar(),
        rx.form(
            rx.hstack(
                rx.input(name="email", placeholder="Buscar por email…", width="20em"),
                rx.select(["todos", "admin", "event_owner", "customer"], name="rol", default_value="todos"),
                rx.button("Filtrar", type="submit"),
                _solicitudes(),
                align="center",
                wrap="wrap",
            ),
            on_submit=AdminUsuariosState.filtrar,
        ),
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    *(rx.table.column_header_cell(t) for t in ("Email", "Nombre", "Roles", "Estado", "Acciones"))
                )
            ),
            rx.table.body(rx.foreach(AdminUsuariosState.usuarios, _fila)),
            width="100%",
            variant="surface",
        ),
        rx.hstack(
            rx.text("Total: ", AdminUsuariosState.total, size="2", color="gray"),
            rx.spacer(),
            rx.button(
                "Anterior",
                size="1",
                variant="outline",
                disabled=~AdminUsuariosState.hay_anterior,
                on_click=AdminUsuariosState.cambiar_pagina(-1),
            ),
            rx.button(
                "Siguiente",
                size="1",
                variant="outline",
                disabled=~AdminUsuariosState.hay_siguiente,
                on_click=AdminUsuariosState.cambiar_pagina(1),
            ),
            width="100%",
        ),
        padding="2em",
        width="100%",
        max_width="70em",
        spacing="4",
    )


def admin_usuarios_page() -> rx.Component:
    return pagina(
        rx.cond(
            AdminUsuariosState.no_autorizado,
            rx.center(aviso("No tenés permiso para ver esta página.", "amber"), padding="3em"),
            rx.cond(
                AdminUsuariosState.no_disponible,
                rx.center(aviso("El servicio de identidad no está disponible.", "amber"), padding="3em"),
                rx.cond(AdminUsuariosState.cargado, rx.center(_listado()), rx.center(rx.spinner(), padding_top="4em")),
            ),
        ),
    )
