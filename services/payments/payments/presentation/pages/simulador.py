"""`/simulador`: crea compras de prueba como si fuera sales y muestra cada paso del pago.

Solo para `admin` y solo con `PAYMENTS_SIMULADOR=true`: la ruta existe siempre (el frontend se
compila en el build de la imagen) y sin la variable muestra "Página no encontrada".

- La orden se crea por la API real (`POST /api/v1/intentos-de-pago`) con el token del cliente de
  servicio `payments-simulador` y una `Idempotency-Key` fija por formulario (un doble clic crea un
  solo intento). El admin es el cliente de la orden, así puede pagarla en el checkout.
- Las fallas de los gateways se cambian en caliente y se ve el estado de cada circuito.
- La línea de tiempo, los eventos que leería sales (grupo de consumidores `simulador`), el ledger
  y las retenciones se actualizan solos cada 3 segundos.
"""

import asyncio
import uuid
from dataclasses import asdict, replace
from datetime import UTC, date, datetime, timedelta

import httpx
import redis
import reflex as rx

from payments import container as container_module
from payments.application import casos as uc
from payments.application.errores import Conflicto, NoEncontrado
from payments.infrastructure.consultas import leer_eventos, linea_de_tiempo, owners_de_identity
from payments.presentation.pages.comun import aviso, formatear_ars, no_encontrado, pagina, tarjeta
from payments.presentation.pages.encabezado import encabezado
from ticketera_auth import ServiceAuth, ServiceTokenUnavailable
from ticketera_auth.validation import parse_cookie_header

REFRESCO = 3.0
REFRESCOS_MAXIMOS = 200  # 10 minutos con la página abierta
EVENTOS_MAXIMOS = 30


def _texto(detalle: dict) -> str:
    return ", ".join(f"{k}={v}" for k, v in detalle.items() if v is not None)


class SimuladorState(rx.State):
    estado: str = "cargando"  # cargando | ok | no_encontrado | sin_permiso | no_disponible
    owners: list[dict[str, str]] = []
    owner_id: str = ""
    evento_id: str = "sim-evento-1"
    evento_nombre: str = "Recital X"
    fin_evento: str = ""
    monto: str = "15000.00"
    mensaje: str = ""
    mensaje_ok: bool = False
    ordenes: list[dict[str, str]] = []
    seleccionado: str = ""
    checkout_url: str = ""
    linea: list[dict[str, str]] = []
    eventos: list[dict[str, str]] = []
    gateways: list[dict[str, str | bool | int | float]] = []
    saldos: list[dict[str, str]] = []
    retenciones: list[dict[str, str]] = []
    _usuario_id: str = ""
    _clave: str = ""
    _consumidor: str = ""

    # --- carga ---

    @rx.event
    async def on_load(self):
        from payments.presentation.pages.comun import sesion

        c = container_module.get_container()
        if not c.settings.simulador:
            self.estado = "no_encontrado"
            return None
        principal, evento, estado = await sesion(self, ("admin",))
        if principal is None:
            self.estado = estado
            return evento
        self._usuario_id = principal.user_id
        self._consumidor = self._consumidor or f"sim-{uuid.uuid4().hex[:8]}"
        self._clave = self._clave or str(uuid.uuid4())
        self.fin_evento = self.fin_evento or (date.today() + timedelta(days=3)).isoformat()
        token = parse_cookie_header(self.router.headers.cookie).get("access_token", "")
        self.owners = await asyncio.to_thread(owners_de_identity, c.auth_config.jwks_url, token) if token else []
        self.owner_id = self.owner_id or (self.owners[0]["id"] if self.owners else principal.user_id)
        self.estado = "ok"
        await self._refrescar()
        return SimuladorState.auto

    @rx.event(background=True)
    async def auto(self):
        for _ in range(REFRESCOS_MAXIMOS):
            await asyncio.sleep(REFRESCO)
            async with self:
                if self.estado != "ok":
                    return
                await self._refrescar()

    @rx.event
    async def refrescar(self):
        await self._refrescar()

    async def _refrescar(self) -> None:
        c = container_module.get_container()
        gws = c.gateways.todos()

        def leer() -> dict:
            datos = {
                "gateways": [
                    {
                        "gateway": g.nombre,
                        "etiqueta": g.etiqueta,
                        "circuito": g.estado_circuito(),
                        **asdict(c.fallas.obtener(g.nombre)),
                    }
                    for g in gws
                ],
                "linea": linea_de_tiempo(c.engine, self.seleccionado) if self.seleccionado else [],
                "estados": {},
            }
            try:
                datos["eventos"] = leer_eventos(c.redis, self._consumidor or "sim")
            except redis.RedisError as exc:  # Redis caído: el panel no se actualiza
                datos["eventos"] = []
                datos["error_eventos"] = type(exc).__name__
            with c.deps.uow() as uow:
                datos["saldos"] = uow.ledger.saldos()
                for o in self.ordenes:
                    i = uow.intentos.por_id(o["intento_id"])
                    datos["estados"][o["intento_id"]] = i.estado.value if i else "?"
            datos["retenciones"] = c.caso(uc.AdministrarRetencion).listar()
            return datos

        d = await asyncio.to_thread(leer)
        self.gateways = d["gateways"]
        self.linea = [{"ts": e["ts"][11:19], "tipo": e["tipo"], "detalle": _texto(e["detalle"])} for e in d["linea"]]
        nuevos = [
            {
                "event_type": e["event_type"],
                "event_id": e["event_id"][:8],
                "orden_id": e["data"].get("orden_id", ""),
                "detalle": _texto(e["data"]),
            }
            for e in d["eventos"]
        ]
        self.eventos = (nuevos[::-1] + self.eventos)[:EVENTOS_MAXIMOS]
        self.saldos = [{"cuenta": cuenta, "saldo": f"{saldo:.2f}"} for cuenta, saldo in d["saldos"].items()]
        self.retenciones = [
            {
                "evento_id": r["evento_id"],
                "evento": r["evento_nombre"],
                "estado": r["estado"],
                "libera_en": r["libera_en"][:16].replace("T", " "),
                "retenido": formatear_ars(r["monto_retenido"]),
            }
            for r in d["retenciones"]
        ]
        self.ordenes = [{**o, "estado": d["estados"].get(o["intento_id"], o["estado"])} for o in self.ordenes]

    # --- formulario ---

    @rx.event
    def cambiar(self, campo: str, valor: str):
        if campo in ("owner_id", "evento_id", "evento_nombre", "fin_evento", "monto"):
            setattr(self, campo, valor)

    def _aviso(self, texto: str, ok: bool = False) -> None:
        self.mensaje, self.mensaje_ok = texto, ok

    @rx.event
    async def crear_orden(self):
        if not self._usuario_id:
            return None
        c = container_module.get_container()
        try:
            fin = datetime.combine(date.fromisoformat(self.fin_evento), datetime.min.time(), UTC).replace(hour=23)
        except ValueError:
            self._aviso("La fecha de fin del evento no es válida")
            return None
        orden_id = f"sim-{self._clave[:8]}"
        cuerpo = {
            "orden_id": orden_id,
            "cliente_id": self._usuario_id,
            "monto": self.monto.strip(),
            "moneda": "ARS",
            "evento_id": self.evento_id.strip(),
            "owner_id": self.owner_id.strip(),
            "evento_nombre": self.evento_nombre.strip(),
            "fin_evento": fin.isoformat(),
            "descripcion": "Orden del simulador",
            "return_url": f"{c.settings.public_ui_url}/simulador",
        }
        try:
            async with httpx.AsyncClient(auth=ServiceAuth(c.service_tokens), timeout=10) as client:
                r = await client.post(
                    f"{c.settings.api_interna_url}/api/v1/intentos-de-pago",
                    json=cuerpo,
                    headers={"Idempotency-Key": self._clave},
                )
        except ServiceTokenUnavailable:
            self._aviso("No se pudo obtener el token de servicio de identity: la orden no se creó")
            return None
        except httpx.HTTPError as exc:
            self._aviso(f"La API de payments no respondió ({type(exc).__name__})")
            return None
        if r.status_code != 201:
            self._aviso(f"La API respondió {r.status_code}: {r.text[:200]}")
            return None
        intento = r.json()
        if not any(o["intento_id"] == intento["intento_id"] for o in self.ordenes):
            self.ordenes = [
                {
                    "intento_id": intento["intento_id"],
                    "orden_id": orden_id,
                    "monto": formatear_ars(cuerpo["monto"]),
                    "estado": intento["estado"],
                },
                *self.ordenes,
            ]
        self.seleccionado, self.checkout_url = intento["intento_id"], intento["checkout_url"]
        self._clave = str(uuid.uuid4())  # la próxima orden usa otra clave
        self._aviso(f"Orden {orden_id} creada por la API con el token de servicio", ok=True)
        await self._refrescar()
        return None

    @rx.event
    async def seleccionar(self, intento_id: str):
        self.seleccionado = intento_id
        self.checkout_url = f"{container_module.get_container().settings.public_ui_url}/checkout/{intento_id}"
        await self._refrescar()

    # --- fallas, liberación y liquidación ---

    @rx.event
    async def cambiar_falla(self, gateway: str, campo: str, valor: str | bool):
        c = container_module.get_container()
        if c.gateways.obtener(gateway) is None or campo not in (
            "caido",
            "latencia_ms",
            "tasa_error",
            "perder_webhooks",
        ):
            return None
        actual = await asyncio.to_thread(c.fallas.obtener, gateway)
        try:
            convertido = {
                "latencia_ms": lambda v: max(0, int(v or 0)),
                "tasa_error": lambda v: min(1.0, max(0.0, float(v or 0) / 100)),
            }.get(campo, bool)(valor)
        except ValueError:
            return None
        await asyncio.to_thread(c.fallas.guardar, gateway, replace(actual, **{campo: convertido}))
        await self._refrescar()
        return None

    @rx.event
    async def forzar_liberacion(self, evento_id: str):
        c = container_module.get_container()
        try:
            await asyncio.to_thread(c.caso(uc.AdministrarRetencion).forzar_liberacion, evento_id)
        except (Conflicto, NoEncontrado) as exc:
            self._aviso(str(exc))
            return None
        liberadas = await asyncio.to_thread(c.caso(uc.LiberarFondos))
        self._aviso(f"Liberación forzada: {liberadas} retención(es) liberada(s)", ok=True)
        await self._refrescar()
        return None

    @rx.event
    async def liquidar(self):
        _, liquidaciones = await asyncio.to_thread(
            container_module.get_container().caso(uc.GenerarLiquidaciones), str(uuid.uuid4())
        )
        total = sum(float(liq["monto"]) for liq in liquidaciones)
        self._aviso(f"{len(liquidaciones)} liquidación(es) generada(s) por {formatear_ars(f'{total:.2f}')}", ok=True)
        await self._refrescar()


# --- Vistas -----------------------------------------------------------------------------------------


def _campo(etiqueta: str, campo: str, valor: rx.Var, tipo: str = "text") -> rx.Component:
    return rx.vstack(
        rx.text(etiqueta, size="1", color_scheme="gray"),
        rx.input(value=valor, on_change=lambda v: SimuladorState.cambiar(campo, v), type=tipo),
        spacing="1",
    )


def panel_orden() -> rx.Component:
    s = SimuladorState
    return tarjeta(
        rx.heading("1. Orden simulada (hace de sales por la API real)", size="4"),
        rx.flex(
            rx.vstack(
                rx.text("Owner", size="1", color_scheme="gray"),
                rx.cond(
                    s.owners.length() > 0,
                    rx.select.root(
                        rx.select.trigger(),
                        rx.select.content(rx.foreach(s.owners, lambda o: rx.select.item(o["email"], value=o["id"]))),
                        value=s.owner_id,
                        on_change=lambda v: SimuladorState.cambiar("owner_id", v),
                    ),
                    rx.input(value=s.owner_id, on_change=lambda v: SimuladorState.cambiar("owner_id", v)),
                ),
                spacing="1",
            ),
            _campo("Evento (id)", "evento_id", s.evento_id),
            _campo("Nombre del evento", "evento_nombre", s.evento_nombre),
            _campo("Fin del evento", "fin_evento", s.fin_evento, "date"),
            _campo("Monto", "monto", s.monto),
            rx.button("Crear orden", on_click=SimuladorState.crear_orden, size="3", align_self="end"),
            wrap="wrap",
            spacing="3",
        ),
        rx.text(
            "Montos de prueba con el pago rápido del gateway: .13 se rechaza y .99 queda pendiente.",
            size="1",
            color_scheme="gray",
        ),
        rx.cond(s.mensaje != "", rx.callout(s.mensaje, color_scheme=rx.cond(s.mensaje_ok, "green", "red"))),
    )


def _fila_gateway(g: rx.Var) -> rx.Component:
    return rx.table.row(
        rx.table.cell(g["etiqueta"]),
        rx.table.cell(
            rx.switch(
                checked=g["caido"].to(bool),
                on_change=lambda v: SimuladorState.cambiar_falla(g["gateway"].to(str), "caido", v),
            )
        ),
        rx.table.cell(
            rx.input(
                default_value=g["latencia_ms"].to(str),
                on_blur=lambda v: SimuladorState.cambiar_falla(g["gateway"].to(str), "latencia_ms", v),
                width="6em",
            )
        ),
        rx.table.cell(
            rx.input(
                default_value=(g["tasa_error"].to(float) * 100).to(str),
                on_blur=lambda v: SimuladorState.cambiar_falla(g["gateway"].to(str), "tasa_error", v),
                width="5em",
            )
        ),
        rx.table.cell(
            rx.switch(
                checked=g["perder_webhooks"].to(bool),
                on_change=lambda v: SimuladorState.cambiar_falla(g["gateway"].to(str), "perder_webhooks", v),
            )
        ),
        rx.table.cell(
            rx.badge(
                g["circuito"],
                color_scheme=rx.cond(
                    g["circuito"] == "abierto", "red", rx.cond(g["circuito"] == "semiabierto", "amber", "green")
                ),
            )
        ),
    )


def panel_fallas() -> rx.Component:
    return tarjeta(
        rx.heading("2. Fallas de los gateways y circuitos", size="4"),
        rx.table.root(
            rx.table.header(
                rx.table.row(
                    *(
                        rx.table.column_header_cell(h)
                        for h in ("Gateway", "Caído", "Latencia (ms)", "Error (%)", "Perder webhooks", "Circuito")
                    )
                )
            ),
            rx.table.body(rx.foreach(SimuladorState.gateways, _fila_gateway)),
            width="100%",
        ),
    )


def panel_linea() -> rx.Component:
    s = SimuladorState
    return tarjeta(
        rx.heading("3. Órdenes y línea de tiempo", size="4"),
        rx.foreach(
            s.ordenes,
            lambda o: rx.hstack(
                rx.button(
                    o["orden_id"],
                    on_click=SimuladorState.seleccionar(o["intento_id"]),
                    variant=rx.cond(s.seleccionado == o["intento_id"], "solid", "soft"),
                    size="1",
                ),
                rx.text(o["monto"]),
                rx.badge(o["estado"]),
            ),
        ),
        rx.cond(s.checkout_url != "", rx.link(rx.button("Ir al checkout", variant="outline"), href=s.checkout_url)),
        rx.foreach(
            s.linea,
            lambda e: rx.hstack(
                rx.code(e["ts"]),
                rx.text(e["tipo"], weight="bold"),
                rx.text(e["detalle"], color_scheme="gray", size="1"),
            ),
        ),
    )


def panel_eventos() -> rx.Component:
    return tarjeta(
        rx.heading("Eventos que vería sales (grupo simulador)", size="4"),
        rx.cond(
            SimuladorState.eventos.length() > 0,
            rx.foreach(
                SimuladorState.eventos,
                lambda e: rx.vstack(
                    rx.text(e["event_type"], weight="bold"),
                    rx.text(e["detalle"], size="1", color_scheme="gray"),
                    spacing="0",
                ),
            ),
            rx.text("Todavía no llegaron eventos.", color_scheme="gray"),
        ),
    )


def panel_ledger() -> rx.Component:
    s = SimuladorState
    return tarjeta(
        rx.heading("4. Ledger y retenciones", size="4"),
        rx.foreach(s.saldos, lambda r: rx.hstack(rx.code(r["cuenta"]), rx.text(r["saldo"]))),
        rx.foreach(
            s.retenciones,
            lambda r: rx.hstack(
                rx.text(r["evento"]),
                rx.badge(r["estado"]),
                rx.text("libera ", r["libera_en"]),
                rx.text(r["retenido"]),
                rx.cond(
                    r["estado"] == "liberada",
                    rx.fragment(),
                    rx.button(
                        "Forzar liberación",
                        on_click=SimuladorState.forzar_liberacion(r["evento_id"]),
                        size="1",
                        variant="outline",
                    ),
                ),
                align="center",
            ),
        ),
        rx.button("Generar liquidaciones", on_click=SimuladorState.liquidar),
    )


def contenido() -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.heading("Simulador de pagos", size="6"),
            rx.button("Actualizar", on_click=SimuladorState.refrescar, variant="soft", size="1"),
            align="center",
        ),
        panel_orden(),
        panel_fallas(),
        rx.grid(panel_linea(), panel_eventos(), columns="2", spacing="3", width="100%"),
        panel_ledger(),
        width="100%",
        spacing="4",
    )


def simulador_page() -> rx.Component:
    s = SimuladorState
    return pagina(
        rx.cond(s.estado == "ok", contenido(), rx.cond(s.estado == "no_encontrado", no_encontrado(), aviso(s.estado))),
        encabezado=encabezado(),
        ancho="72em",
    )
