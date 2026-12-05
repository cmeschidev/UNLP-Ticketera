"""`/admin/solicitudes`: solicitudes de roles de los servicios, para `admin` e `identity:admin`.

Cada handler vuelve a revisar la sesión antes de ejecutar su caso de uso, y solo se ofrecen las
decisiones que el actor puede tomar.
"""

import reflex as rx

from identity.application import solicitudes as sol
from identity.application.errors import ApplicationError
from identity.domain.permisos import ADMINISTRADORES, Actor
from identity.domain.solicitud_rol import EstadoSolicitud
from identity.domain.values import ROL_MAX
from identity.presentation.pages.common import aviso, contenedor, ejecutar, pagina, revisar_sesion

TAMANIO = 20
TODOS = "todos"
PENDIENTE = EstadoSolicitud.PENDIENTE.value
ESTADOS = [e.value for e in EstadoSolicitud]
COLORES = [("pendiente", "amber"), ("aprobada", "green"), ("rechazada", "red")]


def _fecha(valor) -> str:
    return valor.strftime("%d/%m/%Y %H:%M") if valor else ""


class AdminSolicitudesState(rx.State):
    cargado: bool = False
    no_autorizado: bool = False
    no_disponible: bool = False
    filtro_estado: str = PENDIENTE
    filtro_rol: str = ""
    page: int = 1
    total: int = 0
    solicitudes: list[dict] = []
    mensaje: str = ""

    @rx.var
    def hay_anterior(self) -> bool:
        return self.page > 1

    @rx.var
    def hay_siguiente(self) -> bool:
        return self.page * TAMANIO < self.total

    async def _administrador(self):
        """`(actor, None)` si la sesión es de un administrador, o `(None, evento)` si no."""
        session = await revisar_sesion(self, ADMINISTRADORES)
        if session.redirect_to:
            return None, rx.redirect(session.redirect_to)
        self.no_autorizado = session.forbidden
        self.no_disponible = session.unavailable
        if session.principal is None:
            self.solicitudes = []
            return None, None
        return Actor.de(session.principal.user_id, session.principal.roles), None

    async def _cargar(self, actor: Actor) -> None:
        p = await ejecutar(
            contenedor().caso(sol.ListarSolicitudes),
            actor=actor,
            estado=self.filtro_estado or None,
            rol=self.filtro_rol or None,
            page=self.page,
            size=TAMANIO,
        )
        self.total = p.total
        self.solicitudes = [
            {
                "id": s.id,
                "email": s.email,
                "nombre": s.nombre,
                "rol": s.rol,
                "servicio": s.servicio,
                "resumen": s.resumen,
                "link": s.link,
                "referencia": s.referencia or "",
                "estado": s.estado,
                "creada": _fecha(s.creada_en),
                "decidida_por": s.decidida_por_email or s.decidida_por or "",
                "decidida": _fecha(s.decidida_en),
                "puede_decidir": s.puede_decidir,
            }
            for s in p.items
        ]
        self.cargado = True

    @rx.event
    async def on_load(self):
        actor, evento = await self._administrador()
        if actor is None:
            return evento
        self.mensaje = ""
        self.filtro_estado, self.filtro_rol, self.page = PENDIENTE, "", 1
        await self._cargar(actor)
        return None

    @rx.event
    async def filtrar(self, form_data: dict):
        actor, evento = await self._administrador()
        if actor is None:
            return evento
        estado = form_data.get("estado") or ""
        self.filtro_estado = estado if estado in ESTADOS else ""
        self.filtro_rol = (form_data.get("rol") or "").strip()
        self.page = 1
        self.mensaje = ""
        await self._cargar(actor)
        return None

    @rx.event
    async def cambiar_pagina(self, delta: int):
        actor, evento = await self._administrador()
        if actor is None:
            return evento
        self.page = max(1, self.page + delta)
        await self._cargar(actor)
        return None

    async def _decidir(self, caso: type, solicitud_id: str):
        actor, evento = await self._administrador()
        if actor is None:
            return evento  # sin permiso no se ejecuta el caso de uso
        self.mensaje = ""
        try:
            await ejecutar(contenedor().caso(caso), actor=actor, solicitud_id=solicitud_id)
        except ApplicationError as exc:
            self.mensaje = str(exc)
        await self._cargar(actor)
        if not self.solicitudes and self.page > 1:  # se decidió la última de la página
            self.page -= 1
            await self._cargar(actor)
        return None

    @rx.event
    async def aprobar(self, solicitud_id: str):
        return await self._decidir(sol.AprobarSolicitud, solicitud_id)

    @rx.event
    async def rechazar(self, solicitud_id: str):
        return await self._decidir(sol.RechazarSolicitud, solicitud_id)


def _dato(etiqueta: str, *valor) -> rx.Component:
    return rx.data_list.item(rx.data_list.label(etiqueta), rx.data_list.value(*valor))


def _detalle(s: rx.Var) -> rx.Component:
    """Popup con lo que identity sabe de la solicitud. Los datos del trámite los tiene el servicio."""
    return rx.dialog.root(
        rx.dialog.trigger(rx.button("Ver detalle", size="1", variant="ghost")),
        rx.dialog.content(
            rx.dialog.title("Solicitud de ", s["rol"].to(str)),
            rx.dialog.description(s["email"].to(str), color="gray"),
            rx.data_list.root(
                _dato("Usuario", s["nombre"].to(str)),
                _dato("Servicio", s["servicio"].to(str)),
                _dato("Resumen", rx.text(s["resumen"].to(str), white_space="pre-wrap", overflow_wrap="anywhere")),
                rx.cond(s["referencia"].to(str) != "", _dato("Referencia", s["referencia"].to(str))),
                _dato("Pedida", s["creada"].to(str)),
                _dato("Estado", s["estado"].to(str)),
                rx.cond(
                    s["decidida_por"].to(str) != "",
                    _dato("Decidida", s["decidida"].to(str), " por ", s["decidida_por"].to(str)),
                ),
                margin_y="1em",
            ),
            rx.hstack(
                rx.el.a(
                    "Abrir el trámite en ",
                    s["servicio"].to(str),
                    href=s["link"].to(str),
                    target="_blank",
                    rel="noopener noreferrer",
                    class_name="tk-link",
                ),
                rx.spacer(),
                rx.dialog.close(rx.button("Cerrar", variant="soft")),
                align="center",
                width="100%",
            ),
            max_width="32em",
        ),
    )


def _decision(s: rx.Var) -> rx.Component:
    return rx.cond(
        s["puede_decidir"].to(bool),
        rx.hstack(
            rx.button(
                "Aprobar",
                size="1",
                color_scheme="green",
                on_click=AdminSolicitudesState.aprobar(s["id"].to(str)),
            ),
            rx.button(
                "Rechazar",
                size="1",
                color_scheme="red",
                variant="outline",
                on_click=AdminSolicitudesState.rechazar(s["id"].to(str)),
            ),
            spacing="2",
        ),
        rx.vstack(
            rx.match(
                s["estado"].to(str),
                *((estado, rx.badge(estado, color_scheme=color)) for estado, color in COLORES),
                rx.badge(s["estado"].to(str), color_scheme="gray"),
            ),
            rx.cond(
                s["decidida_por"].to(str) != "",
                rx.text(s["decidida"].to(str), " por ", s["decidida_por"].to(str), size="1", color="gray"),
            ),
            spacing="1",
        ),
    )


def _fila(s: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(rx.text(s["email"].to(str)), rx.text(s["nombre"].to(str), size="1", color="gray")),
        rx.table.cell(rx.badge(s["rol"].to(str))),
        rx.table.cell(s["servicio"].to(str)),
        rx.table.cell(
            rx.text(s["resumen"].to(str), white_space="pre-wrap", max_width="24em"),
            rx.cond(
                s["referencia"].to(str) != "",
                rx.text("Ref.: ", s["referencia"].to(str), size="1", color="gray"),
            ),
            _detalle(s),
        ),
        rx.table.cell(s["creada"].to(str)),
        rx.table.cell(_decision(s)),
    )


def _listado() -> rx.Component:
    S = AdminSolicitudesState
    return rx.vstack(
        rx.heading("Solicitudes de roles", size="6"),
        rx.cond(S.mensaje != "", aviso(S.mensaje, "red")),
        rx.form(
            rx.hstack(
                rx.select([*ESTADOS, TODOS], name="estado", default_value=PENDIENTE),
                rx.input(name="rol", placeholder="Rol…", max_length=ROL_MAX, width="16em"),
                rx.button("Filtrar", type="submit"),
            ),
            on_submit=S.filtrar,
        ),
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    *(
                        rx.table.column_header_cell(t)
                        for t in ("Usuario", "Rol", "Servicio", "Resumen", "Pedida", "Decisión")
                    )
                )
            ),
            rx.table.body(rx.foreach(S.solicitudes, _fila)),
            width="100%",
            variant="surface",
        ),
        rx.cond(S.total == 0, rx.text("No hay solicitudes con ese filtro.", color="gray")),
        rx.hstack(
            rx.text("Total: ", S.total, size="2", color="gray"),
            rx.spacer(),
            rx.button("Anterior", size="1", variant="outline", disabled=~S.hay_anterior, on_click=S.cambiar_pagina(-1)),
            rx.button(
                "Siguiente", size="1", variant="outline", disabled=~S.hay_siguiente, on_click=S.cambiar_pagina(1)
            ),
            width="100%",
        ),
        padding="2em",
        width="100%",
        max_width="75em",
        spacing="4",
    )


def admin_solicitudes_page() -> rx.Component:
    S = AdminSolicitudesState
    return pagina(
        rx.cond(
            S.no_autorizado,
            rx.center(aviso("No tenés permiso para ver esta página.", "amber"), padding="3em"),
            rx.cond(
                S.no_disponible,
                rx.center(aviso("El servicio de identidad no está disponible.", "amber"), padding="3em"),
                rx.cond(S.cargado, rx.center(_listado()), rx.center(rx.spinner(), padding_top="4em")),
            ),
        ),
        items_barra=(rx.link("Usuarios", href="/admin/usuarios", class_name="tk-link"),),
    )
