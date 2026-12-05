"""Página pública `/events`: la landing del catálogo, sin exigir sesión.

Sin búsqueda muestra un hero con hasta cinco próximos eventos con imagen de hero (o la imagen de
marca), las filas "Este fin de semana" y "Esta semana" (omitidas si están vacías) y la grilla de
"Próximos eventos" con "Ver más eventos". Con `q`, `desde` o `hasta` en la URL muestra solo los
resultados. El buscador del encabezado es un formulario GET a `/events`, así la búsqueda queda en
la URL y se puede compartir o recargar.

La carga usa directamente `ListarEventos` con el repositorio del contenedor: no hay una llamada
HTTP interna a `GET /api/v1/events`. "Hoy" sale de `Container.reloj` (los tests lo fijan). La cookie
se valida con el `TokenValidator` del contenedor solo para decidir si el encabezado muestra "Mis
reservas"; cualquier rechazo o fallo de identity lo oculta, sin redirigir. El login, el perfil y el
cierre de sesión son del menú de usuario compartido (`ticketera_ui`).

Cada evento es un boleto: póster arriba y un talón con los datos sobre el color de su tipo
(`colores_tipo.py`). Los datos se enlazan a componentes de texto, nunca como HTML.
"""

from __future__ import annotations

import asyncio
from datetime import date, timedelta
from decimal import Decimal
from urllib.parse import parse_qs, urlencode, urlsplit

import reflex as rx

from catalog import container as container_module
from catalog.application import use_cases as uc
from catalog.domain.evento import Evento
from catalog.presentation.pages.colores_tipo import color_de
from ticketera_auth import ACCESS_TOKEN_COOKIE, Principal, TokenSource
from ticketera_auth.validation import parse_cookie_header
from ticketera_ui import logo_inicio, menu_usuario

TITULO = "Eventos"
MENSAJE_VACIO = "No hay eventos publicados por ahora."
MENSAJE_SIN_RESULTADOS = "No hay eventos que coincidan con la búsqueda."
SUGERENCIA_SIN_RESULTADOS = "Probá con menos palabras o sin las fechas."
MENSAJE_NO_DISPONIBLE = "El catálogo no está disponible en este momento. Probá de nuevo en unos minutos."
MENSAJE_RANGO_INVALIDO = "El rango de fechas no es válido: la fecha desde debe ser anterior o igual a la fecha hasta."
MENSAJE_FECHA_INVALIDA = "Alguna de las fechas de la búsqueda no es válida."
MENSAJE_TEXTO_LARGO = f"La búsqueda no puede superar {uc.TEXTO_BUSQUEDA_MAX} caracteres."

HERO_MAXIMO = 5
TAMANIO_PAGINA = uc.TAMANIO_POR_DEFECTO
HERO_RESPALDO = "/shared/eventos/hero-respaldo.svg"
POSTER_RESPALDO = "/shared/eventos/poster-respaldo.svg"
MESES = ("ENE", "FEB", "MAR", "ABR", "MAY", "JUN", "JUL", "AGO", "SEP", "OCT", "NOV", "DIC")
DIAS = ("lun", "mar", "mié", "jue", "vie", "sáb", "dom")

# Carrusel del hero: scroll nativo (dedo y touchpad), arrastre con mouse, flechas y teclado.
# Se ejecuta al renderizar y también tras `on_load`, por eso observa mutaciones del DOM.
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


def fin_de_semana(hoy: date) -> tuple[date, date]:
    """Sábado y domingo de la semana en curso; si hoy es domingo, solo hoy."""
    if hoy.weekday() == 6:
        return hoy, hoy
    sabado = hoy + timedelta(days=5 - hoy.weekday()) if hoy.weekday() < 5 else hoy
    return sabado, sabado + timedelta(days=1)


def esta_semana(hoy: date) -> tuple[date, date]:
    """De hoy al domingo."""
    return hoy, hoy + timedelta(days=6 - hoy.weekday())


def _precio(importe: Decimal | None) -> str:
    """Precio desde en formato local: sin decimales si es entero, con coma decimal si no."""
    if importe is None:
        return "Sin precio"
    if importe == importe.to_integral_value():
        return f"Desde $ {int(importe):,}".replace(",", ".")
    entero, decimales = f"{importe:.2f}".split(".")
    return f"Desde $ {int(entero):,}".replace(",", ".") + f",{decimales}"


def _url_imagen(ruta: str | None, respaldo: str) -> str:
    """Las rutas del evento son relativas a los assets de catalog, servidos desde la raíz."""
    return f"/{ruta}" if ruta else respaldo


def _url_ventas() -> str:
    return container_module.get_container().settings.sales_ui_url.rstrip("/")


def evento_como_dict(evento: Evento) -> dict:
    """Convierte la entidad a datos primitivos, seguros para el estado de Reflex."""
    color = color_de(evento.tipo)
    return {
        "id": evento.id,
        "nombre": evento.nombre,
        "lugar": evento.lugar,
        "fecha_inicio": evento.fecha_inicio.isoformat(),
        "dia": f"{evento.fecha_inicio.day:02d}",
        "mes_anio": f"{MESES[evento.fecha_inicio.month - 1]} {evento.fecha_inicio.year}",
        "fecha_larga": (
            f"{DIAS[evento.fecha_inicio.weekday()]} {evento.fecha_inicio.day} "
            f"{MESES[evento.fecha_inicio.month - 1].lower()} · {evento.hora_inicio:%H:%M}"
        ),
        "hora": f"{evento.hora_inicio:%H:%M}",
        "precio": _precio(evento.precio_desde),
        "clase_tipo": color.clase,
        "etiqueta_tipo": color.etiqueta,
        "poster": _url_imagen(evento.imagen_tile, POSTER_RESPALDO),
        "hero": _url_imagen(evento.imagen_hero, HERO_RESPALDO),
        "con_hero": evento.imagen_hero is not None,
        "url": f"{_url_ventas()}/eventos/{evento.id}",
    }


def leer_busqueda(url: object) -> tuple[str, str, str]:
    """`q`, `desde` y `hasta` de la URL, como texto (vacío si no están)."""
    params = parse_qs(urlsplit(str(url)).query)
    return tuple(params.get(nombre, [""])[0].strip() for nombre in ("q", "desde", "hasta"))  # type: ignore[return-value]


def url_de_busqueda(datos: dict) -> str:
    """`/events` con los campos no vacíos del buscador como query (`q`, `desde`, `hasta`)."""
    consulta = {campo: str(datos.get(campo) or "").strip() for campo in ("q", "desde", "hasta")}
    consulta = {campo: valor for campo, valor in consulta.items() if valor}
    return "/events" + (f"?{urlencode(consulta)}" if consulta else "")


def mensaje_sin_resultados(q: str) -> str:
    """Repite el texto buscado; se enlaza como texto, así que llega escapado al navegador."""
    texto = q.strip()
    return f"No encontramos eventos para “{texto}”." if texto else MENSAJE_SIN_RESULTADOS


def validar_busqueda(q: str, desde: str, hasta: str) -> tuple[str | None, date | None, date | None, str]:
    """Convierte la búsqueda de la URL; el último valor es el mensaje de error o vacío."""
    if len(q) > uc.TEXTO_BUSQUEDA_MAX:
        return None, None, None, MENSAJE_TEXTO_LARGO
    try:
        fecha_desde = date.fromisoformat(desde) if desde else None
        fecha_hasta = date.fromisoformat(hasta) if hasta else None
    except ValueError:
        return None, None, None, MENSAJE_FECHA_INVALIDA
    if fecha_desde is not None and fecha_hasta is not None and fecha_desde > fecha_hasta:
        return None, None, None, MENSAJE_RANGO_INVALIDO
    return q or None, fecha_desde, fecha_hasta, ""


class EventosState(rx.State):
    estado: str = "cargando"  # cargando | ok | vacio | sin_resultados | busqueda_invalida | no_disponible
    mensaje_busqueda: str = ""
    q: str = ""
    desde: str = ""
    hasta: str = ""
    con_busqueda: bool = False
    hero: list[dict] = []
    fin_de_semana: list[dict] = []
    semana: list[dict] = []
    eventos: list[dict] = []
    total: int = 0
    pagina: int = 1
    cargando_mas: bool = False
    con_sesion: bool = False
    roles: list[str] = []
    reservas_pendientes: int = 0

    @rx.var
    def mostrar_mis_reservas(self) -> bool:
        return self.con_sesion and "customer" in self.roles and self.reservas_pendientes > 0

    @rx.var
    def etiqueta_mis_reservas(self) -> str:
        return "Mis reservas"

    @rx.var
    def hay_mas(self) -> bool:
        return len(self.eventos) < self.total

    @rx.var
    def mensaje_sin_resultados(self) -> str:
        return mensaje_sin_resultados(self.q)

    @rx.var
    def titulo_grilla(self) -> str:
        return "Resultados de la búsqueda" if self.con_busqueda else "Próximos eventos"

    @rx.event
    def set_q(self, valor: str):
        self.q = valor

    @rx.event
    def set_desde(self, valor: str):
        self.desde = valor

    @rx.event
    def set_hasta(self, valor: str):
        self.hasta = valor

    @rx.event
    def buscar(self, datos: dict):
        """Reflex cancela el envío nativo del formulario: la búsqueda navega a la URL con la query."""
        return rx.redirect(url_de_busqueda(datos))

    @rx.event
    async def on_load(self):
        c = container_module.get_container()

        self.con_sesion = False
        self.roles = []
        self.reservas_pendientes = 0
        token = parse_cookie_header(self.router.headers.cookie).get(ACCESS_TOKEN_COOKIE)
        if token:
            try:
                resultado = await c.validator.validate(token, TokenSource.COOKIE)
                if isinstance(resultado, Principal):
                    self.con_sesion = True
                    self.roles = sorted(resultado.roles)
            except Exception:  # noqa: BLE001 - cualquier fallo de identity deja el encabezado de visitante
                self.con_sesion = False
                self.roles = []

        if self.con_sesion and "customer" in self.roles:
            await EventosState._cargar_estado_customer(self)

        self.estado = "cargando"
        self.hero, self.fin_de_semana, self.semana, self.eventos = [], [], [], []
        self.total, self.pagina, self.mensaje_busqueda = 0, 1, ""
        self.q, self.desde, self.hasta = leer_busqueda(self.router.url)
        self.con_busqueda = bool(self.q or self.desde or self.hasta)

        texto, desde, hasta, error = validar_busqueda(self.q, self.desde, self.hasta)
        if error:
            self.mensaje_busqueda = error
            self.estado = "busqueda_invalida"
            return None

        hoy = c.reloj().date()
        try:
            if self.con_busqueda:
                pagina = await EventosState._listar(texto=texto, desde=desde, hasta=hasta)
            else:
                pagina = await EventosState._listar(desde=hoy)
                sabado, domingo = fin_de_semana(hoy)
                _, fin_semana = esta_semana(hoy)
                del_finde = await EventosState._listar(desde=max(sabado, hoy), hasta=domingo)
                de_la_semana = await EventosState._listar(desde=hoy, hasta=fin_semana)
                self.fin_de_semana = [evento_como_dict(e) for e in del_finde.eventos]
                self.semana = [evento_como_dict(e) for e in de_la_semana.eventos]
        except Exception:  # noqa: BLE001 - la interfaz nunca expone el detalle del fallo
            self.hero, self.fin_de_semana, self.semana = [], [], []
            self.estado = "no_disponible"
            return None

        self.total = pagina.total
        self.eventos = [evento_como_dict(evento) for evento in pagina.eventos]
        if not self.con_busqueda:
            self.hero = [e for e in self.eventos if e["con_hero"]][:HERO_MAXIMO]
        if self.eventos:
            self.estado = "ok"
        else:
            self.estado = "sin_resultados" if self.con_busqueda else "vacio"
        return None

    @rx.event
    async def ver_mas(self):
        """Agrega la página siguiente de la misma consulta debajo de lo ya mostrado."""
        if self.cargando_mas or len(self.eventos) >= self.total:
            return None
        texto, desde, hasta, error = validar_busqueda(self.q, self.desde, self.hasta)
        if error:
            return None
        if not self.con_busqueda:
            desde = container_module.get_container().reloj().date()
        self.cargando_mas = True
        try:
            pagina = await EventosState._listar(texto=texto, desde=desde, hasta=hasta, page=self.pagina + 1)
        except Exception:  # noqa: BLE001 - se conserva lo ya mostrado
            self.cargando_mas = False
            return None
        self.pagina += 1
        vistos = {e["id"] for e in self.eventos}
        self.eventos = self.eventos + [evento_como_dict(e) for e in pagina.eventos if e.id not in vistos]
        self.total = pagina.total
        self.cargando_mas = False
        return None

    @staticmethod
    async def _listar(
        *,
        texto: str | None = None,
        desde: date | None = None,
        hasta: date | None = None,
        page: int = 1,
    ) -> uc.ResultadoListado:
        c = container_module.get_container()
        return await asyncio.to_thread(
            uc.ListarEventos(c.repositorio_eventos),
            page=page,
            size=TAMANIO_PAGINA,
            texto=texto,
            desde=desde,
            hasta=hasta,
        )

    async def _cargar_estado_customer(self) -> None:
        """Consulta a sales las reservas pendientes, para "Mis reservas". Falla en silencio."""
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
        except Exception:  # noqa: BLE001
            return


def buscador() -> rx.Component:
    """Formulario GET a `/events`: la búsqueda queda en la URL."""
    return rx.el.form(
        rx.el.label("Buscar eventos", html_for="tk-buscar-texto", class_name="tk-solo-lectores"),
        rx.el.input(
            id="tk-buscar-texto",
            name="q",
            type="search",
            placeholder="Buscá por evento o lugar",
            max_length=uc.TEXTO_BUSQUEDA_MAX,
            value=EventosState.q,
            on_change=EventosState.set_q,
            class_name="tk-buscador__texto",
        ),
        rx.el.label("Desde", html_for="tk-buscar-desde", class_name="tk-buscador__etiqueta"),
        rx.el.input(
            id="tk-buscar-desde",
            name="desde",
            type="date",
            value=EventosState.desde,
            on_change=EventosState.set_desde,
            class_name="tk-buscador__fecha",
        ),
        rx.el.label("Hasta", html_for="tk-buscar-hasta", class_name="tk-buscador__etiqueta"),
        rx.el.input(
            id="tk-buscar-hasta",
            name="hasta",
            type="date",
            value=EventosState.hasta,
            on_change=EventosState.set_hasta,
            class_name="tk-buscador__fecha",
        ),
        rx.el.button("Buscar", type="submit"),
        # `method` y `action` quedan para un navegador sin JavaScript; con Reflex navega `buscar`.
        on_submit=EventosState.buscar,
        method="get",
        action="/events",
        role="search",
        class_name="tk-buscador",
    )


def encabezado() -> rx.Component:
    """Logo con link a la entrada, buscador, "Mis reservas" y, al final, el menú de usuario compartido."""
    return rx.el.header(
        logo_inicio(),
        buscador(),
        rx.hstack(
            rx.cond(
                EventosState.mostrar_mis_reservas,
                rx.link(EventosState.etiqueta_mis_reservas, href=f"{_url_ventas()}/mis-reservas", class_name="tk-link"),
            ),
            menu_usuario(),
            align="center",
            spacing="4",
            wrap="wrap",
        ),
        class_name="tk-encabezado",
    )


def boleto(evento: rx.Var) -> rx.Component:
    """Tarjeta-boleto enlazada al evento en sales: póster arriba y talón con los datos."""
    return rx.el.a(
        rx.el.div(
            rx.image(src=evento["poster"].to(str), alt=evento["nombre"].to(str), loading="lazy"),
            class_name="tk-boleto__poster",
        ),
        rx.el.div(
            rx.el.div(
                rx.text(evento["dia"].to(str), as_="span", class_name="tk-boleto__dia"),
                rx.text(evento["mes_anio"].to(str), as_="span", class_name="tk-boleto__mes"),
                rx.text(evento["hora"].to(str), as_="span", class_name="tk-boleto__hora"),
                class_name="tk-boleto__fecha",
            ),
            rx.el.div(
                rx.text(evento["lugar"].to(str), as_="span", class_name="tk-boleto__lugar"),
                rx.heading(evento["nombre"].to(str), as_="h3", class_name="tk-boleto__nombre"),
                rx.el.div(
                    rx.text(evento["precio"].to(str), as_="span", class_name="tk-boleto__precio"),
                    rx.text(evento["etiqueta_tipo"].to(str), as_="span", class_name="tk-boleto__tipo"),
                    class_name="tk-boleto__pie",
                ),
                class_name="tk-boleto__datos",
            ),
            class_name="tk-boleto__talon",
        ),
        href=evento["url"].to(str),
        class_name="tk-boleto " + evento["clase_tipo"].to(str),
        aria_label="Ver evento " + evento["nombre"].to(str),
    )


def _slide(evento: rx.Var) -> rx.Component:
    return rx.el.a(
        rx.image(src=evento["hero"].to(str), alt=""),
        rx.el.div(
            rx.heading(evento["nombre"].to(str), as_="h2", class_name="tk-hero__nombre"),
            rx.text(evento["fecha_larga"].to(str), class_name="tk-hero__fecha"),
            class_name="tk-hero__texto",
        ),
        href=evento["url"].to(str),
        class_name="tk-hero__slide",
        data_tk_carrusel_tarjeta="",
        aria_label="Ver evento " + evento["nombre"].to(str),
    )


def hero() -> rx.Component:
    """Carrusel de próximos eventos con imagen de hero, o la imagen de marca si no hay ninguno."""
    return rx.el.section(
        rx.cond(
            EventosState.hero.length() > 0,
            rx.el.div(
                rx.el.div(
                    rx.foreach(EventosState.hero, _slide),
                    data_tk_carrusel_pista="",
                    class_name="tk-hero__pista",
                    role="region",
                    aria_label="Próximos eventos destacados",
                    tab_index=0,
                ),
                rx.cond(
                    EventosState.hero.length() > 1,
                    rx.el.div(
                        rx.button(
                            "‹",
                            type="button",
                            aria_label="Evento anterior",
                            data_tk_carrusel_anterior="",
                            variant="soft",
                            size="2",
                        ),
                        rx.button(
                            "›",
                            type="button",
                            aria_label="Evento siguiente",
                            data_tk_carrusel_siguiente="",
                            variant="soft",
                            size="2",
                        ),
                        class_name="tk-hero__flechas",
                    ),
                ),
                data_tk_carrusel="",
                class_name="tk-hero",
            ),
            rx.el.div(
                rx.el.div(
                    rx.image(src=HERO_RESPALDO, alt=""),
                    rx.el.div(
                        rx.heading("Viví lo que viene", as_="h2", class_name="tk-hero__nombre"),
                        rx.text("Buscá tu próximo evento en tiketeAR", class_name="tk-hero__fecha"),
                        class_name="tk-hero__texto",
                    ),
                    class_name="tk-hero__slide",
                ),
                class_name="tk-hero",
            ),
        ),
        aria_label="Destacados",
    )


def _fila(titulo: str, eventos: rx.Var) -> rx.Component:
    return rx.cond(
        eventos.length() > 0,
        rx.el.section(
            rx.heading(titulo, as_="h2", class_name="tk-seccion__titulo"),
            rx.el.div(rx.foreach(eventos, boleto), class_name="tk-fila", role="list"),
            class_name="tk-seccion",
        ),
    )


def _grilla() -> rx.Component:
    return rx.el.section(
        rx.heading(EventosState.titulo_grilla, as_="h2", class_name="tk-seccion__titulo"),
        rx.el.div(rx.foreach(EventosState.eventos, boleto), class_name="tk-grilla"),
        rx.cond(
            EventosState.hay_mas,
            rx.button(
                "Ver más eventos",
                on_click=EventosState.ver_mas,
                loading=EventosState.cargando_mas,
                size="3",
                variant="outline",
                class_name="tk-ver-mas",
            ),
        ),
        class_name="tk-seccion",
    )


def _aviso(mensaje: rx.Var | str, color: str, *, con_link: bool = False, sugerencia: str | None = None) -> rx.Component:
    hijos = [rx.callout(mensaje, color_scheme=color)]
    if sugerencia:
        hijos.append(rx.text(sugerencia, color="var(--tk-color-texto-suave)"))
    if con_link:
        hijos.append(rx.link("Ver todos los eventos", href="/events", class_name="tk-link"))
    return rx.center(rx.vstack(*hijos, align="center", spacing="3"), padding="3em")


def _contenido() -> rx.Component:
    return rx.cond(
        EventosState.estado == "cargando",
        rx.center(rx.spinner(size="3"), padding="3em"),
        rx.cond(
            EventosState.estado == "no_disponible",
            _aviso(MENSAJE_NO_DISPONIBLE, "orange"),
            rx.cond(
                EventosState.estado == "busqueda_invalida",
                _aviso(EventosState.mensaje_busqueda, "orange", con_link=True),
                rx.cond(
                    EventosState.estado == "sin_resultados",
                    _aviso(
                        EventosState.mensaje_sin_resultados,
                        "gray",
                        con_link=True,
                        sugerencia=SUGERENCIA_SIN_RESULTADOS,
                    ),
                    rx.cond(
                        EventosState.con_busqueda,
                        _grilla(),
                        rx.fragment(
                            hero(),
                            rx.cond(
                                EventosState.estado == "vacio",
                                _aviso(MENSAJE_VACIO, "gray"),
                                rx.fragment(
                                    _fila("Este fin de semana", EventosState.fin_de_semana),
                                    _fila("Esta semana", EventosState.semana),
                                    _grilla(),
                                ),
                            ),
                        ),
                    ),
                ),
            ),
        ),
    )


def eventos_page() -> rx.Component:
    return rx.box(
        encabezado(),
        rx.el.main(
            rx.heading(TITULO, as_="h1", class_name="tk-solo-lectores"),
            _contenido(),
            class_name="tk-landing",
        ),
        rx.el.script(CARRUSEL_SCRIPT),
        class_name="tk-pagina tk-pagina--landing",
    )
