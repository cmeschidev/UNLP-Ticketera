"""Página pública `/events`: catálogo de eventos publicados, sin exigir sesión.

La carga usa directamente `ListarEventos` con el repositorio del contenedor: no hay una llamada
HTTP interna a `GET /api/v1/events`. La cookie se valida con el `TokenValidator` del contenedor;
cualquier rechazo o fallo de identity deja el encabezado en modo visitante, sin redirigir.

El listado es un carrusel: la pista tiene `overflow-x` nativo (dedo y touchpad) y un control de
arrastre con `pointer` solo para mouse. Las flechas y el teclado usan el mismo `scrollBy`.
"""

from __future__ import annotations

import asyncio
from decimal import Decimal
from urllib.parse import quote

import reflex as rx

from catalog import container as container_module
from catalog.application import use_cases as uc
from catalog.domain.evento import Evento
from ticketera_auth import ACCESS_TOKEN_COOKIE, Principal, TokenSource
from ticketera_auth.validation import parse_cookie_header

TITULO = "Eventos"
MENSAJE_VACIO = "No hay eventos publicados por ahora."
MENSAJE_NO_DISPONIBLE = "El catálogo no está disponible en este momento. Probá de nuevo en unos minutos."

# Se ejecuta al renderizar y también desde `on_load`: la pista aparece recién cuando el estado pasa
# a `ok`, por eso se observan mutaciones en vez de depender de un único momento de montaje.
CARRUSEL_SCRIPT = """
(() => {
  if (window.__tkCarruselObserver) return;
  function iniciar(raiz) {
    if (raiz.dataset.tkCarruselListo === '1') return;
    const pista = raiz.querySelector('[data-tk-carrusel-pista]');
    if (!pista) return;
    raiz.dataset.tkCarruselListo = '1';
    const paso = () => {
      const tarjeta = pista.querySelector('[data-tk-carrusel-tarjeta]');
      const ancho = tarjeta ? tarjeta.getBoundingClientRect().width : 280;
      const estilo = window.getComputedStyle(pista);
      const gap = parseFloat(estilo.columnGap || estilo.gap || '0') || 0;
      return Math.max(120, ancho + gap);
    };
    raiz.querySelectorAll('[data-tk-carrusel-anterior]').forEach((boton) => {
      boton.addEventListener('click', () => pista.scrollBy({ left: -paso(), behavior: 'smooth' }));
    });
    raiz.querySelectorAll('[data-tk-carrusel-siguiente]').forEach((boton) => {
      boton.addEventListener('click', () => pista.scrollBy({ left: paso(), behavior: 'smooth' }));
    });
    let arrastrando = false;
    let movido = false;
    let inicioX = 0;
    let inicioScroll = 0;
    pista.addEventListener('pointerdown', (evento) => {
      if (evento.pointerType !== 'mouse' || evento.button !== 0) return;
      arrastrando = true;
      movido = false;
      inicioX = evento.clientX;
      inicioScroll = pista.scrollLeft;
      pista.style.cursor = 'grabbing';
    });
    window.addEventListener('pointermove', (evento) => {
      if (!arrastrando) return;
      const delta = evento.clientX - inicioX;
      if (Math.abs(delta) > 4) movido = true;
      if (movido) pista.scrollLeft = inicioScroll - delta;
    });
    window.addEventListener('pointerup', () => {
      if (!arrastrando) return;
      arrastrando = false;
      pista.style.cursor = '';
      window.setTimeout(() => { movido = false; }, 0);
    });
    pista.addEventListener('click', (evento) => {
      if (!movido) return;
      evento.preventDefault();
      evento.stopPropagation();
      movido = false;
    }, true);
    pista.addEventListener('keydown', (evento) => {
      if (evento.key !== 'ArrowLeft' && evento.key !== 'ArrowRight') return;
      evento.preventDefault();
      pista.scrollBy({ left: evento.key === 'ArrowRight' ? paso() : -paso(), behavior: 'smooth' });
    });
  }
  function buscar() {
    document.querySelectorAll('[data-tk-carrusel]').forEach(iniciar);
  }
  window.__tkCarruselObserver = new MutationObserver(buscar);
  window.__tkCarruselObserver.observe(document.body, { childList: true, subtree: true });
  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', buscar);
  } else {
    buscar();
  }
})()
"""

ILUSTRACIONES_POR_TIPO = (
    ("recital", "/shared/eventos/recital.svg"),
    ("rock", "/shared/eventos/recital.svg"),
    ("festival", "/shared/eventos/festival.svg"),
    ("jazz", "/shared/eventos/concierto.svg"),
    ("concierto", "/shared/eventos/concierto.svg"),
    ("teatro", "/shared/eventos/teatro.svg"),
    ("obra", "/shared/eventos/teatro.svg"),
    ("comedia", "/shared/eventos/comedia.svg"),
    ("stand up", "/shared/eventos/comedia.svg"),
)
ILUSTRACION_GENERICA = "/shared/eventos/generico.svg"


def ilustracion_evento(nombre: str) -> str:
    """Elige una ilustración local por palabras del nombre; si no coincide, usa la genérica."""
    nombre_normalizado = nombre.casefold()
    for palabra, ruta in ILUSTRACIONES_POR_TIPO:
        if palabra in nombre_normalizado:
            return ruta
    return ILUSTRACION_GENERICA


def _precio(importe: Decimal | None) -> str:
    """Formato de importe de la interfaz, con dos decimales fijos o texto sin precios."""
    return "Sin sectores" if importe is None else f"{importe:.2f}"


def _evento_como_dict(evento: Evento) -> dict:
    """Convierte la entidad a datos primitivos, seguros para el estado de Reflex."""
    return {
        "id": evento.id,
        "nombre": evento.nombre,
        "fecha_inicio": str(evento.fecha_inicio),
        "hora_inicio": str(evento.hora_inicio),
        "lugar": evento.lugar,
        "precio_desde": _precio(evento.precio_desde),
        "sectores": ", ".join(f"{sector.nombre}: {_precio(sector.precio)}" for sector in evento.sectores),
        "imagen": ilustracion_evento(evento.nombre),
    }


class EventosState(rx.State):
    estado: str = "cargando"  # cargando | ok | vacio | no_disponible
    eventos: list[dict] = []
    total: int = 0
    con_sesion: bool = False
    siguiente: str = ""  # URL absoluta ya codificada, para el `next` del login
    roles: list[str] = []
    reservas_pendientes: int = 0
    tiene_entradas: bool = False

    @rx.var
    def es_customer(self) -> bool:
        return "customer" in self.roles

    @rx.var
    def es_owner(self) -> bool:
        return "event_owner" in self.roles

    @rx.var
    def es_admin(self) -> bool:
        return "admin" in self.roles

    @rx.var
    def mostrar_mis_reservas(self) -> bool:
        return self.con_sesion and "customer" in self.roles and self.reservas_pendientes > 0

    @rx.var
    def mostrar_mis_entradas(self) -> bool:
        return self.con_sesion and "customer" in self.roles and self.tiene_entradas

    @rx.var
    def etiqueta_mis_reservas(self) -> str:
        return "Mis reservas"

    @rx.event
    async def on_load(self):
        c = container_module.get_container()

        self.con_sesion = False
        self.roles = []
        self.reservas_pendientes = 0
        self.tiene_entradas = False
        self.siguiente = quote(str(self.router.url), safe="")
        token = parse_cookie_header(self.router.headers.cookie).get(ACCESS_TOKEN_COOKIE)
        principal = None
        if token:
            try:
                resultado = await c.validator.validate(token, TokenSource.COOKIE)
                if isinstance(resultado, Principal):
                    principal = resultado
                    self.con_sesion = True
                    self.roles = sorted(resultado.roles)
            except Exception:  # noqa: BLE001 - cualquier fallo de identity deja el encabezado de visitante
                self.con_sesion = False
                self.roles = []

        if self.con_sesion and "customer" in self.roles:
            await EventosState._cargar_estado_customer(self)

        self.estado = "cargando"
        self.eventos = []
        self.total = 0
        try:
            pagina = await asyncio.to_thread(
                uc.ListarEventos(c.repositorio_eventos),
                page=uc.PAGINA_POR_DEFECTO,
                size=uc.TAMANIO_POR_DEFECTO,
            )
        except Exception:  # noqa: BLE001 - la interfaz nunca expone el detalle del fallo
            self.estado = "no_disponible"
            return None
        self.total = pagina.total
        self.eventos = [_evento_como_dict(evento) for evento in pagina.eventos]
        self.estado = "vacio" if not self.eventos else "ok"
        return None

    async def _cargar_estado_customer(self) -> None:
        """Consulta sales para Mis reservas/Mis entradas. Falla en silencio."""
        import httpx
        c = container_module.get_container()
        base = c.settings.sales_api_url.rstrip("/")
        cookie = self.router.headers.cookie or ""
        headers = {"cookie": cookie} if cookie else {}
        try:
            async with httpx.AsyncClient(timeout=3.0) as client:
                r = await client.get(f"{base}/api/v1/reservations/mine", headers=headers, params={"limite": 100})
                if r.status_code == 200:
                    data = r.json()
                    self.reservas_pendientes = sum(
                        1 for x in data if x.get("estado") in {"PENDIENTE", "PROCESANDO_PAGO"}
                    )
                t = await client.get(f"{base}/api/v1/tickets", headers=headers)
                if t.status_code == 200:
                    self.tiene_entradas = len(t.json()) > 0
        except Exception:  # noqa: BLE001
            return


def _urls_identity() -> tuple[str, str]:
    c = container_module.get_container()
    return c.auth_config.identity_public_url, c.auth_config.identity_ui_url


def _url_ventas() -> str:
    return container_module.get_container().settings.sales_ui_url.rstrip("/")


def boton_logout() -> rx.Component:
    """Formulario nativo: la respuesta de identity borra las cookies `HttpOnly`."""
    api, ui = _urls_identity()
    return rx.el.form(
        rx.button("Cerrar sesión", type="submit", variant="outline", color_scheme="gray"),
        action=f"{api}/api/v1/auth/logout?next={quote(ui + '/login', safe='')}",
        method="post",
        on_submit=None,
    )


def encabezado_visitante() -> rx.Component:
    _, ui = _urls_identity()
    return rx.hstack(
        rx.link("Inicio", href="/events", class_name="tk-link"),
        rx.link("Iniciar sesión", href=f"{ui}/login?next={EventosState.siguiente}", class_name="tk-link"),
        rx.link("Registrarse", href=f"{ui}/registro", class_name="tk-link"),
        align="center",
        spacing="4",
    )


def encabezado_sesion() -> rx.Component:
    _, ui = _urls_identity()
    ventas = _url_ventas()
    return rx.hstack(
        rx.link("Inicio", href="/events", class_name="tk-link"),
        rx.cond(
            EventosState.mostrar_mis_reservas,
            rx.link(EventosState.etiqueta_mis_reservas, href=f"{ventas}/mis-reservas", class_name="tk-link"),
        ),
        rx.cond(
            EventosState.mostrar_mis_entradas,
            rx.link("Mis entradas", href=f"{ventas}/mis-entradas", class_name="tk-link"),
        ),
        rx.cond(
            EventosState.es_admin,
            rx.link("Configuración", href=f"{ui}/admin/usuarios", class_name="tk-link"),
        ),
        rx.cond(
            EventosState.es_customer & ~EventosState.es_owner & ~EventosState.es_admin,
            rx.link("Mi cuenta", href=f"{ui}/cuenta", class_name="tk-link"),
        ),
        boton_logout(),
        align="center",
        spacing="4",
        wrap="wrap",
    )


def encabezado() -> rx.Component:
    return rx.el.header(
        rx.link(rx.image(src="/shared/brand/logo.svg", alt="tiketeAR", class_name="tk-logo"), href="/events"),
        rx.cond(EventosState.con_sesion, encabezado_sesion(), encabezado_visitante()),
        class_name="tk-encabezado",
    )


def _tarjeta(evento: rx.Var) -> rx.Component:
    """Tarjeta clicable: el `href` usa el id real del evento y la URL configurada de Sales."""
    return rx.card(
        rx.vstack(
            rx.image(
                src=evento["imagen"].to(str),
                alt="",
                class_name="tk-tarjeta-imagen",
                width="100%",
            ),
            rx.heading(evento["nombre"].to(str), size="5"),
            rx.text("Fecha: ", evento["fecha_inicio"].to(str)),
            rx.text("Hora: ", evento["hora_inicio"].to(str)),
            rx.text("Lugar: ", evento["lugar"].to(str)),
            rx.text("Precio: ", evento["precio_desde"].to(str), " — ", evento["sectores"].to(str)),
            spacing="2",
            width="100%",
        ),
        class_name="tk-tarjeta tk-tarjeta-evento",
        data_tk_carrusel_tarjeta="",
        width="100%",
        max_width="none",
        height="100%",
    )


def _tarjeta_enlazada(evento: rx.Var) -> rx.Component:
    """Envuelve la tarjeta en un enlace real: se puede abrir con click, tab y Enter."""
    return rx.link(
        _tarjeta(evento),
        href=_url_ventas() + "/eventos/" + evento["id"].to(str),
        data_tk_carrusel_tarjeta="",
        aria_label="Ver evento " + evento["nombre"].to(str),
        width="100%",
        height="100%",
        text_decoration="none",
    )


def _carrusel(eventos: rx.Var) -> rx.Component:
    """Pista deslizable con flechas; el scroll nativo cubre touchpad y gestos táctiles."""
    return rx.el.section(
        rx.hstack(
            rx.text("Deslizá para ver más eventos", size="2", color="var(--tk-color-texto-suave)"),
            rx.hstack(
                rx.button(
                    "‹",
                    type="button",
                    title="Evento anterior",
                    aria_label="Evento anterior",
                    data_tk_carrusel_anterior="",
                    class_name="tk-carrusel-boton",
                    variant="outline",
                    size="2",
                ),
                rx.button(
                    "›",
                    type="button",
                    title="Evento siguiente",
                    aria_label="Evento siguiente",
                    data_tk_carrusel_siguiente="",
                    class_name="tk-carrusel-boton",
                    variant="outline",
                    size="2",
                ),
                spacing="2",
            ),
            justify="between",
            align="center",
            width="100%",
        ),
        rx.el.div(
            rx.foreach(eventos, _tarjeta_enlazada),
            data_tk_carrusel_pista="",
            class_name="tk-carrusel-pista",
            role="region",
            aria_label="Lista de eventos deslizable",
            tab_index=0,
        ),
        data_tk_carrusel="",
        class_name="tk-carrusel",
        width="100%",
    )


def _estado_visible() -> rx.Component:
    return rx.cond(
        EventosState.estado == "cargando",
        rx.center(rx.spinner(size="3"), padding="3em"),
        rx.cond(
            EventosState.estado == "no_disponible",
            rx.center(rx.callout(MENSAJE_NO_DISPONIBLE, color_scheme="orange"), padding="3em"),
            rx.cond(
                EventosState.estado == "vacio",
                rx.center(rx.callout(MENSAJE_VACIO, color_scheme="gray"), padding="3em"),
                rx.vstack(
                    rx.text("Total: ", EventosState.total, size="2", color="gray"),
                    _carrusel(EventosState.eventos),
                    spacing="4",
                    width="100%",
                ),
            ),
        ),
    )


def eventos_page() -> rx.Component:
    return rx.box(
        encabezado(),
        rx.center(
            rx.vstack(
                rx.heading(TITULO, size="7"),
                _estado_visible(),
                spacing="4",
                width="100%",
                max_width="72em",
            ),
            padding="2em 1em",
        ),
        rx.el.script(CARRUSEL_SCRIPT),
        class_name="tk-pagina",
    )
