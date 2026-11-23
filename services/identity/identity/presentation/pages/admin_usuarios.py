"""`/admin/usuarios`: listado paginado con filtros, roles y activación (rol `admin`).

Cada handler que modifica datos vuelve a revisar la sesión antes de ejecutar el caso de uso:
un rol `admin` revocado durante la sesión se respeta en cuanto vence el access token.
"""

import reflex as rx

from identity.application import use_cases as uc
from identity.application.errors import ApplicationError
from identity.presentation.pages.common import aviso, boton_logout, contenedor, ejecutar, pagina, revisar_sesion

ROLES_GESTIONADOS = ("event_owner", "admin")
TAMANIO = 20


class AdminUsuariosState(rx.State):
    cargado: bool = False
    no_autorizado: bool = False
    no_disponible: bool = False
    mi_id: str = ""
    filtro_email: str = ""
    filtro_rol: str = ""
    page: int = 1
    total: int = 0
    usuarios: list[dict] = []
    mensaje: str = ""

    @rx.var
    def hay_anterior(self) -> bool:
        return self.page > 1

    @rx.var
    def hay_siguiente(self) -> bool:
        return self.page * TAMANIO < self.total

    async def _admin(self):
        """Devuelve `(principal, None)` si la sesión es de un admin, o `(None, evento)` si no."""
        session = await revisar_sesion(self, ("admin",))
        if session.redirect_to:
            return None, rx.redirect(session.redirect_to)
        self.no_autorizado = session.forbidden
        self.no_disponible = session.unavailable
        if session.principal is None:
            self.usuarios = []
            return None, None
        self.mi_id = session.principal.user_id
        return session.principal, None

    async def _cargar(self) -> None:
        pagina = await ejecutar(
            contenedor().caso(uc.ListarUsuarios),
            email=self.filtro_email or None,
            rol=self.filtro_rol or None,
            page=self.page,
            size=TAMANIO,
        )
        self.total = pagina.total
        self.usuarios = [
            {
                "id": u.id,
                "email": u.email,
                "nombre": u.nombre,
                "roles": ", ".join(u.roles),
                "activo": u.activo,
                "propio": u.id == self.mi_id,
                "tiene_event_owner": "event_owner" in u.roles,
                "tiene_admin": "admin" in u.roles,
            }
            for u in pagina.items
        ]
        self.cargado = True

    @rx.event
    async def on_load(self):
        principal, evento = await self._admin()
        if principal is None:
            return evento
        self.mensaje = ""
        await self._cargar()
        return None

    @rx.event
    async def filtrar(self, form_data: dict):
        principal, evento = await self._admin()
        if principal is None:
            return evento
        self.filtro_email = (form_data.get("email") or "").strip()
        rol = form_data.get("rol") or ""
        self.filtro_rol = "" if rol == "todos" else rol
        self.page = 1
        await self._cargar()
        return None

    @rx.event
    async def cambiar_pagina(self, delta: int):
        principal, evento = await self._admin()
        if principal is None:
            return evento
        self.page = max(1, self.page + delta)
        await self._cargar()
        return None

    async def _modificar(self, caso: type, **kwargs):
        principal, evento = await self._admin()
        if principal is None:
            return evento  # sin admin no se ejecuta el caso de uso
        self.mensaje = ""
        try:
            await ejecutar(contenedor().caso(caso), actor_id=principal.user_id, **kwargs)
        except ApplicationError as exc:
            self.mensaje = str(exc)
        await self._cargar()
        return None

    @rx.event
    async def asignar(self, usuario_id: str, rol: str):
        return await self._modificar(uc.AsignarRol, usuario_id=usuario_id, rol=rol)

    @rx.event
    async def revocar(self, usuario_id: str, rol: str):
        return await self._modificar(uc.RevocarRol, usuario_id=usuario_id, rol=rol)

    @rx.event
    async def desactivar(self, usuario_id: str):
        return await self._modificar(uc.DesactivarUsuario, usuario_id=usuario_id)

    @rx.event
    async def activar(self, usuario_id: str):
        return await self._modificar(uc.ReactivarUsuario, usuario_id=usuario_id)


def _boton_rol(u: rx.Var, rol: str) -> rx.Component:
    tiene = u[f"tiene_{rol}"].to(bool)
    return rx.cond(
        tiene,
        rx.button(
            f"Quitar {rol}",
            size="1",
            variant="outline",
            disabled=u["propio"].to(bool) & (rol == "admin"),
            on_click=AdminUsuariosState.revocar(u["id"].to(str), rol),
        ),
        rx.button(f"+ {rol}", size="1", variant="soft", on_click=AdminUsuariosState.asignar(u["id"].to(str), rol)),
    )


def _fila(u: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(u["email"].to(str)),
        rx.table.cell(u["nombre"].to(str)),
        rx.table.cell(u["roles"].to(str)),
        rx.table.cell(
            rx.cond(
                u["activo"].to(bool), rx.badge("Activo", color_scheme="green"), rx.badge("Inactivo", color_scheme="red")
            )
        ),
        rx.table.cell(
            rx.cond(
                u["propio"].to(bool),
                rx.text("(cuenta propia)", color="gray", size="1"),
                rx.hstack(
                    *(_boton_rol(u, rol) for rol in ROLES_GESTIONADOS),
                    rx.cond(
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
                    ),
                    spacing="2",
                ),
            )
        ),
    )


def _listado() -> rx.Component:
    return rx.vstack(
        rx.heading("Usuarios", size="6"),
        rx.cond(AdminUsuariosState.mensaje != "", aviso(AdminUsuariosState.mensaje, "red")),
        rx.form(
            rx.hstack(
                rx.input(name="email", placeholder="Buscar por email…", width="20em"),
                rx.select(["todos", "admin", "event_owner", "customer"], name="rol", default_value="todos"),
                rx.button("Filtrar", type="submit"),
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
        items_barra=(rx.link("Mi cuenta", href="/cuenta", class_name="tk-link"), boton_logout()),
    )
