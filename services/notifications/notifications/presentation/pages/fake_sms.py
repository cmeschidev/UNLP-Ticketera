"""Página `/fake-sms`: bandeja del gateway SMS simulado y sus fallas. Herramienta de desarrollo, como la
bandeja de Mailpit: no requiere sesión. Solo se registra con `NOTIFICATIONS_SMS_SIMULADOR`."""

import asyncio

import redis
import reflex as rx

from notifications import container as container_module
from notifications.fake_sms.bandeja import FallasSms
from notifications.presentation.pages.encabezado import encabezado


class FakeSmsState(rx.State):
    estado: str = "cargando"  # cargando | ok | no_disponible
    mensajes: list[dict[str, str]] = []
    caido: bool = False
    latencia_ms: str = "0"
    tasa_error: str = "0"
    mensaje: str = ""

    @rx.event
    async def on_load(self):
        await asyncio.to_thread(cargar, self)

    @rx.event
    async def actualizar(self):
        await asyncio.to_thread(cargar, self)

    @rx.event
    async def vaciar(self):
        await asyncio.to_thread(vaciar, self)

    @rx.event
    def set_falla(self, campo: str, valor):
        if campo == "caido":
            self.caido = bool(valor)
        elif campo in ("latencia_ms", "tasa_error"):
            setattr(self, campo, str(valor))

    @rx.event
    async def guardar_fallas(self):
        await asyncio.to_thread(guardar_fallas, self)


def _bandeja():
    return container_module.get_container().bandeja_sms


def cargar(s) -> None:
    try:
        b = _bandeja()
        s.mensajes = [
            {"para": m.para, "texto": m.texto, "recibido_en": m.recibido_en[:19].replace("T", " ")} for m in b.listar()
        ]
        f = b.fallas()
    except redis.RedisError:
        s.estado = "no_disponible"
        s.mensajes = []
        return
    s.caido, s.latencia_ms, s.tasa_error = f.caido, str(f.latencia_ms), str(f.tasa_error)
    s.estado = "ok"


def vaciar(s) -> None:
    try:
        _bandeja().vaciar()
    except redis.RedisError:
        s.estado = "no_disponible"
        return
    s.mensajes = []
    s.mensaje = "Bandeja vacía."


def guardar_fallas(s) -> None:
    try:
        latencia = int(s.latencia_ms or 0)
        tasa = float(s.tasa_error or 0)
        if not (0 <= latencia <= 30000 and 0 <= tasa <= 1):
            raise ValueError
    except ValueError:
        s.mensaje = "La latencia va de 0 a 30000 ms y la tasa de error de 0 a 1."
        return
    try:
        _bandeja().guardar_fallas(FallasSms(caido=s.caido, latencia_ms=latencia, tasa_error=tasa))
    except redis.RedisError:
        s.estado = "no_disponible"
        return
    s.mensaje = "Fallas guardadas."


def _sms(m: rx.Var) -> rx.Component:
    return rx.box(
        rx.hstack(
            rx.code(m["para"]), rx.spacer(), rx.text(m["recibido_en"], size="1", color_scheme="gray"), width="100%"
        ),
        rx.text(m["texto"], white_space="pre-wrap", margin_top="0.4em"),
        class_name="tk-tarjeta",
        width="100%",
    )


def _contenido() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.heading("Bandeja SMS (simulador)", size="6"),
            rx.spacer(),
            rx.button("Actualizar", variant="soft", on_click=FakeSmsState.actualizar),
            rx.button("Vaciar", variant="outline", color_scheme="red", on_click=FakeSmsState.vaciar),
            width="100%",
            align="center",
        ),
        rx.cond(FakeSmsState.mensaje != "", rx.callout(FakeSmsState.mensaje, color_scheme="blue")),
        rx.box(
            rx.heading("Fallas inyectadas", size="3"),
            rx.hstack(
                rx.checkbox(
                    "Caído (503)", checked=FakeSmsState.caido, on_change=lambda x: FakeSmsState.set_falla("caido", x)
                ),
                rx.text("Latencia (ms)", size="2"),
                rx.input(
                    value=FakeSmsState.latencia_ms,
                    on_change=lambda x: FakeSmsState.set_falla("latencia_ms", x),
                    width="7em",
                ),
                rx.text("Tasa de error (0 a 1)", size="2"),
                rx.input(
                    value=FakeSmsState.tasa_error,
                    on_change=lambda x: FakeSmsState.set_falla("tasa_error", x),
                    width="6em",
                ),
                rx.button("Guardar", size="2", on_click=FakeSmsState.guardar_fallas),
                align="center",
                spacing="3",
                wrap="wrap",
            ),
            rx.text(
                "Los números que terminan en 0000 no existen: el simulador los rechaza.", size="1", color_scheme="gray"
            ),
            class_name="tk-tarjeta",
            width="100%",
        ),
        rx.cond(
            FakeSmsState.mensajes.length() > 0,
            rx.vstack(rx.foreach(FakeSmsState.mensajes, _sms), width="100%"),
            rx.text("No llegó ningún SMS todavía."),
        ),
        width="100%",
    )


def fake_sms_page() -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(
            rx.match(
                FakeSmsState.estado,
                ("ok", _contenido()),
                ("no_disponible", rx.callout("El simulador no tiene Redis disponible.", color_scheme="orange")),
                rx.spinner(size="3"),
            ),
            padding="3em 1em",
            max_width="60em",
            margin="0 auto",
        ),
        class_name="tk-pagina",
    )
