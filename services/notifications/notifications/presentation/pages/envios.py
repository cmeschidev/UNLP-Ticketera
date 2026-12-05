"""Página `/envios` (admin): registro de notificaciones con su estado, intentos y último error."""

import asyncio

import reflex as rx

from notifications import container as container_module
from notifications.application import casos as uc
from notifications.domain.notificacion import EstadoNotificacion
from notifications.domain.puertos import FiltroEnvios
from notifications.presentation.pages.encabezado import encabezado
from ticketera_auth import resolve_page_session

FILTROS = ["todos", "pendiente", "enviada", "fallida"]


class EnviosState(rx.State):
    estado: str = "cargando"  # cargando | ok | sin_permiso | no_disponible
    filtro: str = "todos"
    filas: list[dict[str, str]] = []

    def _cargar(self) -> None:
        c = container_module.get_container()
        estado = None if self.filtro == "todos" else EstadoNotificacion(self.filtro)
        items, _ = c.caso(uc.ConsultarEnvios)(FiltroEnvios(estado=estado, limite=100))
        self.filas = [
            {
                "envio_id": n.id,
                "creada_en": n.creada_en.strftime("%d/%m/%Y %H:%M:%S"),
                "plantilla": n.plantilla,
                "user_id": n.user_id,
                "origen": n.origen.value,
                "estado": n.estado.value,
                "intentos": str(n.intentos),
                "ultimo_error": n.ultimo_error or "",
            }
            for n in items
        ]

    @rx.event
    async def on_load(self):
        c = container_module.get_container()
        s = await resolve_page_session(
            self.router.headers.cookie, str(self.router.url), ("admin",), config=c.auth_config, validator=c.validator
        )
        if s.redirect_to:
            return rx.redirect(s.redirect_to)
        if s.unavailable:
            self.estado = "no_disponible"
            return None
        if s.forbidden:
            self.estado = "sin_permiso"
            self.filas = []
            return None
        await asyncio.to_thread(self._cargar)
        self.estado = "ok"
        return None

    @rx.event
    async def cambiar_filtro(self, valor: str):
        if self.estado != "ok" or valor not in FILTROS:
            return
        self.filtro = valor
        await asyncio.to_thread(self._cargar)


def _fila(f: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(f["creada_en"]),
        rx.table.cell(f["plantilla"]),
        rx.table.cell(rx.code(f["user_id"])),
        rx.table.cell(f["origen"]),
        rx.table.cell(
            rx.badge(
                f["estado"],
                color_scheme=rx.match(f["estado"], ("enviada", "green"), ("fallida", "red"), "orange"),
            )
        ),
        rx.table.cell(f["intentos"]),
        rx.table.cell(rx.text(f["ultimo_error"], size="1", color_scheme="gray")),
    )


def _tabla() -> rx.Component:
    return rx.el.div(
        rx.hstack(
            rx.heading("Envíos", size="6"),
            rx.spacer(),
            rx.select(FILTROS, value=EnviosState.filtro, on_change=EnviosState.cambiar_filtro),
            width="100%",
            align="center",
        ),
        rx.cond(
            EnviosState.filas.length() > 0,
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        *(
                            rx.table.column_header_cell(t)
                            for t in (
                                "Creada",
                                "Plantilla",
                                "Destinatario",
                                "Origen",
                                "Estado",
                                "Intentos",
                                "Último error",
                            )
                        )
                    )
                ),
                rx.table.body(rx.foreach(EnviosState.filas, _fila)),
                width="100%",
            ),
            rx.text("No hay envíos para este filtro."),
        ),
        class_name="tk-tarjeta",
        width="100%",
    )


def envios_page() -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(
            rx.match(
                EnviosState.estado,
                ("ok", _tabla()),
                ("sin_permiso", rx.callout("No tenés acceso a esta página: sin permiso.", color_scheme="red")),
                (
                    "no_disponible",
                    rx.callout(
                        "No se pudo validar la sesión porque identity no responde. Probá de nuevo en unos minutos.",
                        color_scheme="orange",
                    ),
                ),
                rx.spinner(size="3"),
            ),
            padding="3em 1em",
            max_width="72em",
            margin="0 auto",
        ),
        class_name="tk-pagina",
    )
