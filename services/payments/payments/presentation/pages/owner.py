"""`/owner/saldo`: saldo del event owner (retenido, disponible y liquidado), por evento y sus liquidaciones."""

import asyncio

import reflex as rx

from payments import container as container_module
from payments.application import casos as uc
from payments.presentation.pages.comun import aviso, formatear_ars, pagina, sesion, tarjeta
from payments.presentation.pages.encabezado import encabezado


def _fecha(iso: str) -> str:
    return iso[:16].replace("T", " ")


class OwnerSaldoState(rx.State):
    estado: str = "cargando"
    retenido: str = ""
    disponible: str = ""
    liquidado: str = ""
    eventos: list[dict[str, str]] = []
    liquidaciones: list[dict[str, str]] = []

    @rx.event
    async def on_load(self):
        principal, evento, estado = await sesion(self, ("event_owner",))
        if principal is None:
            self.estado = estado
            return evento
        saldo = await asyncio.to_thread(
            container_module.get_container().caso(uc.ConsultarSaldoOwner), principal.user_id
        )
        self.retenido = formatear_ars(saldo["retenido"])
        self.disponible = formatear_ars(saldo["disponible"])
        self.liquidado = formatear_ars(saldo["liquidado"])
        self.eventos = [
            {
                "evento": e["evento_nombre"],
                "retenido": formatear_ars(e["monto_retenido"]),
                "disponible": formatear_ars(e["monto_disponible"]),
                "libera_en": _fecha(e["libera_en"]),
                "estado": e["estado"],
            }
            for e in saldo["eventos"]
        ]
        self.liquidaciones = [
            {"fecha": _fecha(liq["creada_en"]), "monto": formatear_ars(liq["monto"]), "estado": liq["estado"]}
            for liq in saldo["liquidaciones"]
        ]
        self.estado = "ok"
        return None


def _cifra(titulo: str, valor: rx.Var) -> rx.Component:
    return tarjeta(rx.text(titulo, color_scheme="gray"), rx.heading(valor, size="6"))


def contenido() -> rx.Component:
    s = OwnerSaldoState
    return rx.vstack(
        rx.heading("Mi saldo", size="6"),
        rx.grid(
            _cifra("Retenido", s.retenido),
            _cifra("Disponible", s.disponible),
            _cifra("Liquidado", s.liquidado),
            columns="3",
            spacing="3",
            width="100%",
        ),
        rx.text(
            "Lo cobrado de cada evento queda retenido hasta su fin más los días de retención; después pasa a disponible y se liquida.",
            color_scheme="gray",
        ),
        tarjeta(
            rx.heading("Por evento", size="4"),
            rx.table.root(
                rx.table.header(
                    rx.table.row(
                        *(
                            rx.table.column_header_cell(h)
                            for h in ("Evento", "Retenido", "Disponible", "Se libera", "Estado")
                        )
                    )
                ),
                rx.table.body(
                    rx.foreach(
                        s.eventos,
                        lambda e: rx.table.row(
                            rx.table.cell(e["evento"]),
                            rx.table.cell(e["retenido"]),
                            rx.table.cell(e["disponible"]),
                            rx.table.cell(e["libera_en"]),
                            rx.table.cell(rx.badge(e["estado"])),
                        ),
                    )
                ),
                width="100%",
            ),
        ),
        tarjeta(
            rx.heading("Liquidaciones", size="4"),
            rx.cond(
                s.liquidaciones.length() > 0,
                rx.table.root(
                    rx.table.header(
                        rx.table.row(*(rx.table.column_header_cell(h) for h in ("Fecha", "Monto", "Estado")))
                    ),
                    rx.table.body(
                        rx.foreach(
                            s.liquidaciones,
                            lambda liq: rx.table.row(
                                rx.table.cell(liq["fecha"]),
                                rx.table.cell(liq["monto"]),
                                rx.table.cell(rx.badge(liq["estado"], color_scheme="green")),
                            ),
                        )
                    ),
                    width="100%",
                ),
                rx.text("Todavía no hay liquidaciones."),
            ),
        ),
        width="100%",
        spacing="4",
    )


def owner_saldo_page() -> rx.Component:
    return pagina(
        rx.cond(OwnerSaldoState.estado == "ok", contenido(), aviso(OwnerSaldoState.estado)), encabezado=encabezado()
    )
