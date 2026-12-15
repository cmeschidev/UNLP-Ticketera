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
from catalog.presentation.pages.localidades import PROVINCIAS_AR, ciudades_para
from catalog.presentation.pages.recomendaciones import columna_recomendaciones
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

# Carrusel del hero: scroll nativo (dedo y touchpad), arrastre con mouse, flechas, teclado y
# puntos. Rotación automática cada 2,5 s con transición de 600 ms y continuidad circular
# animada en ambos sentidos (slides clonados en los extremos: al llegar al clon se reubica
# sin transición, sin saltos visibles). Se pausa durante la interacción (hover, foco, contacto
# táctil, arrastre) **conservando la posición**: al reanudar sigue desde donde quedó. Con
# `prefers-reduced-motion` no rota y los pasos son instantáneos. Observa mutaciones del DOM
# porque se ejecuta al renderizar y también tras `on_load`; si Reflex recrea la raíz, se
# restaura la última posición conocida en vez de volver al primer evento.
CARRUSEL_SCRIPT = """
(() => {
  if (window.__tkCarruselObserver) return;
  const INTERVALO_MS = 2500;
  const TRANSICION_MS = 600;
  let posicionGuardada = 0;
  function iniciar(raiz) {
    if (raiz.dataset.tkCarruselListo === '1') return;
    const pista = raiz.querySelector('[data-tk-carrusel-pista]');
    if (!pista) return;
    raiz.dataset.tkCarruselListo = '1';
    const reales = () => [...pista.querySelectorAll('[data-tk-carrusel-tarjeta]:not([data-tk-clon])')];
    // Clones en los extremos para envolver sin saltos: [último, ...reales, primero].
    if (!pista.querySelector('[data-tk-clon]') && reales().length > 1) {
      const lista = reales();
      const clonUltimo = lista[lista.length - 1].cloneNode(true);
      const clonPrimero = lista[0].cloneNode(true);
      for (const clon of [clonUltimo, clonPrimero]) {
        clon.setAttribute('data-tk-clon', '');
        clon.setAttribute('aria-hidden', 'true');
        clon.setAttribute('tabindex', '-1');
        clon.removeAttribute('data-tk-carrusel-id');
      }
      pista.insertBefore(clonUltimo, lista[0]);
      pista.appendChild(clonPrimero);
    }
    const paso = () => {
      const tarjeta = pista.querySelector('[data-tk-carrusel-tarjeta]');
      const ancho = tarjeta ? tarjeta.getBoundingClientRect().width : 280;
      const estilo = window.getComputedStyle(pista);
      const gap = parseFloat(estilo.columnGap || estilo.gap || '0') || 0;
      return Math.max(120, ancho + gap);
    };
    // La posición guardada (índice visual) se conserva entre re-inicializaciones; sin
    // guardada se arranca en el primer evento real (visual 1, detrás del clon inicial).
    pista.scrollLeft = posicionGuardada > 0 ? posicionGuardada : paso();
    const reducido = () => window.matchMedia('(prefers-reduced-motion: reduce)').matches;
    let rafId = null;
    let alTerminar = null;
    const cancelarAnimacion = () => {
      if (rafId !== null) { cancelAnimationFrame(rafId); rafId = null; }
      alTerminar = null;
    };
    function animarA(destino, duracion, alLlegar) {
      cancelarAnimacion();
      const desde = pista.scrollLeft;
      pista.style.scrollSnapType = 'none';
      const fin = () => {
        rafId = null;
        pista.style.scrollSnapType = '';
        if (alLlegar) alLlegar();
      };
      if (reducido() || duracion <= 0 || desde === destino) {
        pista.scrollLeft = destino;
        fin();
        return;
      }
      const inicio = performance.now();
      const cuadro = (ahora) => {
        const t = Math.min(1, (ahora - inicio) / duracion);
        const eased = t < 0.5 ? 2 * t * t : 1 - Math.pow(-2 * t + 2, 2) / 2;
        pista.scrollLeft = desde + (destino - desde) * eased;
        if (t < 1) { rafId = requestAnimationFrame(cuadro); } else { fin(); }
      };
      alTerminar = fin;
      rafId = requestAnimationFrame(cuadro);
    }
    // Índice visual: 0 = clon del último, 1..total = reales, total+1 = clon del primero.
    const visualActual = () => Math.round(pista.scrollLeft / paso());
    const realActual = () => {
      const total = reales().length;
      if (!total) return 0;
      return (((visualActual() - 1) % total) + total) % total;
    };
    function irA(realDestino, deltaPasos) {
      const total = reales().length;
      if (!total) return;
      const destino = ((realDestino % total) + total) % total;
      const conClones = total > 1 && !!pista.querySelector('[data-tk-clon]');
      let visualDestino = destino + 1;
      if (conClones && deltaPasos !== undefined) {
        visualDestino = visualActual() + deltaPasos;
      } else if (conClones && destino === 0 && realActual() === total - 1 && deltaPasos === undefined) {
        visualDestino = total + 1;
      } else if (conClones && destino === total - 1 && realActual() === 0 && deltaPasos !== undefined && deltaPasos < 0) {
        visualDestino = 0;
      }
      animarA(visualDestino * paso(), TRANSICION_MS, () => {
        if (!conClones) return;
        if (visualDestino === 0) pista.scrollLeft = total * paso();
        else if (visualDestino === total + 1) pista.scrollLeft = paso();
        posicionGuardada = pista.scrollLeft;
      });
      actualizarPuntos();
    }
    const avanzar = (delta) => irA(realActual() + delta, delta);
    // Autoplay: pausa durante la interacción sin tocar la posición; al volver sigue desde
    // la posición actual (con el intervalo completo, nunca vuelve al primer evento).
    let temporizador = null;
    let pausado = false;
    const detener = () => { if (temporizador !== null) { clearInterval(temporizador); temporizador = null; } };
    const rotar = () => { if (!pausado && !reducido() && !document.hidden) avanzar(1); };
    const reiniciar = () => {
      detener();
      if (!reducido() && reales().length > 1) temporizador = setInterval(rotar, INTERVALO_MS);
    };
    const interactuar = (fn) => (...args) => { fn(...args); reiniciar(); };
    raiz.querySelectorAll('[data-tk-carrusel-anterior]').forEach((boton) => {
      boton.addEventListener('click', interactuar(() => avanzar(-1)));
    });
    raiz.querySelectorAll('[data-tk-carrusel-siguiente]').forEach((boton) => {
      boton.addEventListener('click', interactuar(() => avanzar(1)));
    });
    raiz.querySelectorAll('[data-tk-carrusel-punto]').forEach((punto) => {
      punto.addEventListener('click', interactuar(() => {
        const id = punto.getAttribute('data-tk-carrusel-punto');
        const idx = reales().findIndex((t) => t.getAttribute('data-tk-carrusel-id') === id);
        if (idx >= 0) irA(idx);
      }));
    });
    const puntos = () => [...raiz.querySelectorAll('[data-tk-carrusel-punto]')];
    function actualizarPuntos() {
      const actual = realActual();
      puntos().forEach((punto, i) => {
        const activo = i === actual;
        punto.classList.toggle('tk-hero__punto--activo', activo);
        if (activo) { punto.setAttribute('aria-current', 'true'); } else { punto.removeAttribute('aria-current'); }
      });
    }
    let rafPendiente = false;
    pista.addEventListener('scroll', () => {
      posicionGuardada = pista.scrollLeft;
      if (rafPendiente) return;
      rafPendiente = true;
      requestAnimationFrame(() => { rafPendiente = false; actualizarPuntos(); });
    }, { passive: true });
    const pausar = () => { pausado = true; detener(); };
    const reanudar = () => { pausado = false; reiniciar(); };
    raiz.addEventListener('pointerenter', pausar);
    raiz.addEventListener('pointerleave', reanudar);
    raiz.addEventListener('focusin', pausar);
    raiz.addEventListener('focusout', reanudar);
    document.addEventListener('visibilitychange', () => { document.hidden ? pausar() : reanudar(); });
    // Contacto táctil y rueda: pausan sin mover la pista; el scroll táctil lo maneja el navegador.
    pista.addEventListener('touchstart', pausar, { passive: true });
    pista.addEventListener('touchend', () => { window.setTimeout(() => { if (!document.hidden) reanudar(); }, 300); }, { passive: true });
    pista.addEventListener('wheel', pausar, { passive: true });
    let presionando = false;
    let arrastrando = false;
    let movido = false;
    let inicioX = 0;
    let inicioScroll = 0;
    pista.addEventListener('pointerdown', (evento) => {
      pausar();
      cancelarAnimacion();
      if (evento.pointerType !== 'mouse' || evento.button !== 0) return;
      presionando = true;
      arrastrando = false;
      movido = false;
      inicioX = evento.clientX;
      inicioScroll = pista.scrollLeft;
      pista.style.cursor = 'grabbing';
    });
    window.addEventListener('pointermove', (evento) => {
      if (!presionando) return;
      if (!arrastrando && Math.abs(evento.clientX - inicioX) > 4) arrastrando = true;
      if (!arrastrando) return;
      movido = true;
      pista.scrollLeft = inicioScroll - (evento.clientX - inicioX);
    });
    window.addEventListener('pointerup', () => {
      presionando = false;
      if (!arrastrando) { reanudar(); return; }
      arrastrando = false;
      pista.style.cursor = '';
      reanudar();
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
      avanzar(evento.key === 'ArrowRight' ? 1 : -1);
      reiniciar();
    });
    actualizarPuntos();
    reiniciar();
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
        "ciudad": evento.ciudad or "",
        "provincia": evento.provincia or "",
        "url": f"{_url_ventas()}/eventos/{evento.id}",
    }


MESES_RECO = ("ene", "feb", "mar", "abr", "may", "jun", "jul", "ago", "sep", "oct", "nov", "dic")


def fecha_localizada(fecha_inicio: object) -> str:
    """`2026-12-21` → `21 dic 2026` (formato localizado de las tarjetas compactas)."""
    texto = str(fecha_inicio or "")
    try:
        fecha = date.fromisoformat(texto[:10])
    except ValueError:
        return texto
    return f"{fecha.day} {MESES_RECO[fecha.month - 1]} {fecha.year}"


def recomendacion_como_dict(recomendacion: dict) -> dict:
    """Tarjeta compacta de la columna: miniatura, nombre, localidad, fecha y primer motivo.

    Sin puntajes internos: al usuario solo le llega lo explicable."""
    evento = recomendacion.get("evento") or {}
    motivos = recomendacion.get("motivos") or []
    # Sin duplicar cuando ciudad y provincia coinciden (p. ej. Ciudad Autónoma de Buenos Aires).
    partes: list[str] = []
    for valor in (evento.get("ciudad"), evento.get("provincia")):
        texto = str(valor).strip() if valor else ""
        if texto and all(texto.casefold() != p.casefold() for p in partes):
            partes.append(texto)
    localidad = ", ".join(partes)
    return {
        "id": str(evento.get("id") or ""),
        "nombre": str(evento.get("nombre") or ""),
        "localidad": localidad,
        "fecha": fecha_localizada(evento.get("fecha_inicio")),
        "motivo": " · ".join(str(m) for m in motivos[:2]),
        "poster": _url_imagen(evento.get("imagen_tile"), POSTER_RESPALDO),
        "url": f"{_url_ventas()}/eventos/{evento.get('id') or ''}",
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


TIPOS_EVENTO = ("concierto", "jazz", "teatro", "electronica", "folk", "danza")
RECO_LIMITE = 3
RECO_TIMEOUT_SEGUNDOS = 3.0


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
    # Columna de recomendaciones (servicio `recommendations`, server-side vía API).
    rec_estado: str = "ocioso"  # ocioso | cargando | ok | error
    rec_populares: list[dict] = []
    rec_recomendados: list[dict] = []
    rec_porque: list[dict] = []
    rec_avisos: list[str] = []
    rec_provincia: str = ""
    rec_ciudad: str = ""
    rec_provincia_aplicada: str = ""
    rec_ciudad_aplicada: str = ""
    rec_opciones_provincia: list[str] = []
    rec_opciones_ciudad: list[str] = []
    rec_ciudades_por_provincia: dict[str, list[str]] = {}
    # Modal de preferencias (solo con sesión).
    pref_modal: bool = False
    pref_provincia: str = ""
    pref_ciudad: str = ""
    pref_ciudad_libre: str = ""
    pref_tipos: list[str] = []
    pref_mensaje: str = ""
    pref_guardando: bool = False
    # Pestañas móviles (≤ 900 px): catálogo por defecto o recomendaciones.
    vista_movil: str = "catalogo"  # catalogo | reco
    rec_zona_guardada: bool = False
    rec_guardada_provincia: str = ""
    rec_guardada_ciudad: str = ""
    # Resumen «Tus intereses» (sesión): lo guardado en el servidor, tal como quedó.
    pref_guardada_provincia: str = ""
    pref_guardada_ciudad: str = ""
    pref_tipos_guardados: list[str] = []
    pref_confirmacion: str = ""
    pref_confirmar_limpieza: bool = False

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

    @rx.var
    def rec_aviso_fallback(self) -> bool:
        return "populares_fallback_global" in self.rec_avisos

    @rx.var
    def rec_aviso_sales(self) -> bool:
        return "sales_no_disponible" in self.rec_avisos

    @rx.var
    def rec_sin_resultados(self) -> bool:
        return self.rec_estado == "ok" and not (self.rec_populares or self.rec_recomendados or self.rec_porque)

    @rx.var
    def rec_titulo_populares(self) -> str:
        if self.rec_provincia_aplicada or self.rec_ciudad_aplicada or self.rec_zona_guardada:
            return "Populares en tu zona"
        return "Eventos populares"

    @rx.var
    def mostrar_volver_mi_zona(self) -> bool:
        guardada = (self.rec_guardada_provincia, self.rec_guardada_ciudad)
        aplicada = (self.rec_provincia_aplicada, self.rec_ciudad_aplicada)
        return bool(self.con_sesion and self.rec_zona_guardada and guardada != aplicada)

    @rx.var
    def mostrar_ver_todas(self) -> bool:
        return bool(not self.rec_zona_guardada and (self.rec_provincia_aplicada or self.rec_ciudad_aplicada))

    @rx.var
    def pref_opciones_provincia(self) -> list[str]:
        opciones = list(PROVINCIAS_AR)
        if self.pref_provincia and self.pref_provincia not in opciones:
            opciones.append(self.pref_provincia)
        return opciones

    @rx.var
    def pref_opciones_ciudad(self) -> list[str]:
        extra = (self.pref_ciudad,) if self.pref_ciudad else ()
        return ciudades_para(self.pref_provincia or None, extra=extra)

    @rx.event
    def set_pref_provincia_sel(self, valor: str):
        self.pref_provincia = valor or ""

    @rx.event
    def set_pref_ciudad_sel(self, valor: str):
        self.pref_ciudad = valor or ""

    @rx.event
    def set_pref_ciudad_libre(self, valor: str):
        self.pref_ciudad_libre = valor or ""

    def _ciudad_efectiva(self) -> str:
        """La ciudad a guardar: el texto libre si se eligió «Otra ciudad…»."""
        if getattr(self, "pref_ciudad", "") == "__otra__":
            return (getattr(self, "pref_ciudad_libre", "") or "").strip()
        return (getattr(self, "pref_ciudad", "") or "").strip()

    @rx.var
    def clase_contenido_movil(self) -> str:
        return f"tk-landing__con-reco tk-landing__con-reco--{self.vista_movil}"

    @rx.var
    def clase_tab_catalogo(self) -> str:
        return "tk-tabs__btn tk-tabs__btn--activo" if self.vista_movil == "catalogo" else "tk-tabs__btn"

    @rx.var
    def clase_tab_reco(self) -> str:
        return "tk-tabs__btn tk-tabs__btn--activo" if self.vista_movil == "reco" else "tk-tabs__btn"

    @rx.event
    def mostrar_catalogo(self):
        self.vista_movil = "catalogo"

    @rx.event
    def mostrar_para_vos(self):
        self.vista_movil = "reco"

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
        if not self.con_busqueda:
            await EventosState._cargar_opciones_localidad(self)
            await EventosState._cargar_recomendaciones(self)
        return None

    # --- Recomendaciones (columna lateral, servicio `recommendations`) -------

    def _derivar_opciones_localidad(self) -> dict[str, list[str]]:
        """Respaldo: localidades derivadas de la página de eventos ya cargada."""
        por_provincia: dict[str, set[str]] = {}
        for e in getattr(self, "eventos", []) or []:
            provincia = (e.get("provincia") or "").strip()
            ciudad = (e.get("ciudad") or "").strip()
            if provincia:
                por_provincia.setdefault(provincia, set())
                if ciudad:
                    por_provincia[provincia].add(ciudad)
        return {p: sorted(c) for p, c in por_provincia.items()}

    async def _cargar_opciones_localidad(self) -> None:
        """Localidades desde el repositorio (todos los publicados), no solo la página cargada.

        Si el repositorio no las expone o devuelve vacío, se deriva de lo ya mostrado. Si
        ningún evento publicado tiene localidad estructurada, las opciones quedan en "Todas"
        (no es un error: es ausencia de datos)."""
        mapa: dict[str, list[str]] = {}
        try:
            repo = container_module.get_container().repositorio_eventos
            obtener = getattr(repo, "localidades", None)
            if obtener is not None:
                mapa = await asyncio.to_thread(obtener) or {}
        except Exception:  # noqa: BLE001 - se deriva de la página como respaldo
            mapa = {}
        if not mapa:
            mapa = EventosState._derivar_opciones_localidad(self)
        self.rec_ciudades_por_provincia = mapa
        # Base de referencia argentina siempre presente, más lo que traiga el catálogo: los
        # selectores funcionan aunque ningún publicado tenga localidad cargada.
        self.rec_opciones_provincia = sorted(set(mapa) | set(PROVINCIAS_AR))
        provincia = getattr(self, "rec_provincia", "") or ""
        if provincia:
            self.rec_opciones_ciudad = ciudades_para(provincia, extra=tuple(mapa.get(provincia, ())))
        else:
            self.rec_opciones_ciudad = ciudades_para(None, extra=tuple(c for cs in mapa.values() for c in cs))

    @staticmethod
    def _headers_reco(state) -> dict:
        cookie = getattr(getattr(getattr(state, "router", None), "headers", None), "cookie", "") or ""
        return {"cookie": cookie} if cookie else {}

    @staticmethod
    def _base_reco() -> str:
        return container_module.get_container().settings.recommendations_api_url.rstrip("/")

    async def _cargar_recomendaciones(self, evento_contexto_id: str | None = None) -> None:
        """Pide las tres estrategias; cualquier fallo deja la columna en error suave (el
        catálogo nunca se bloquea por recommendations)."""
        import httpx

        self.rec_estado = "cargando"
        params: dict[str, object] = {"limite": RECO_LIMITE}
        provincia = (getattr(self, "rec_provincia_aplicada", "") or "").strip()
        ciudad = (getattr(self, "rec_ciudad_aplicada", "") or "").strip()
        if provincia:
            params["provincia"] = provincia
        if ciudad:
            params["ciudad"] = ciudad
        if evento_contexto_id:
            params["evento_id"] = evento_contexto_id
        try:
            async with httpx.AsyncClient(timeout=RECO_TIMEOUT_SEGUNDOS) as cliente:
                respuesta = await cliente.get(
                    f"{EventosState._base_reco()}/api/v1/recommendations",
                    params=params,
                    headers=EventosState._headers_reco(self),
                )
            if respuesta.status_code != 200:
                raise RuntimeError(f"recommendations respondió {respuesta.status_code}")
            datos = respuesta.json()["estrategias"]
            por_clave = {e["clave"]: e.get("recomendaciones") or [] for e in datos}
            self.rec_populares = [recomendacion_como_dict(r) for r in por_clave.get("populares_en_tu_zona", [])]
            self.rec_recomendados = [recomendacion_como_dict(r) for r in por_clave.get("recomendados_para_vos", [])]
            self.rec_porque = [recomendacion_como_dict(r) for r in por_clave.get("porque_viste", [])]
            self.rec_avisos = list(respuesta.json().get("avisos") or [])
            self.rec_estado = "ok"
            if getattr(self, "con_sesion", False):
                # La zona guardada también titula «Populares en tu zona» cuando no hay explícita.
                try:
                    async with httpx.AsyncClient(timeout=RECO_TIMEOUT_SEGUNDOS) as cliente_pref:
                        pref = await cliente_pref.get(
                            f"{EventosState._base_reco()}/api/v1/preferencias",
                            headers=EventosState._headers_reco(self),
                        )
                    if pref.status_code == 200:
                        datos_pref = pref.json()
                        self.rec_guardada_provincia = datos_pref.get("provincia") or ""
                        self.rec_guardada_ciudad = datos_pref.get("ciudad") or ""
                        self.rec_zona_guardada = bool(self.rec_guardada_provincia or self.rec_guardada_ciudad)
                        self.pref_guardada_provincia = self.rec_guardada_provincia
                        self.pref_guardada_ciudad = self.rec_guardada_ciudad
                        self.pref_tipos_guardados = list(datos_pref.get("tipos") or [])
                except Exception:  # noqa: BLE001 - el título cae a «Eventos populares»
                    self.rec_zona_guardada = False
        except Exception:  # noqa: BLE001 - degradación: la columna avisa y el catálogo sigue
            self.rec_populares, self.rec_recomendados, self.rec_porque = [], [], []
            self.rec_estado = "error"

    @rx.event
    def set_rec_provincia(self, valor: str):
        self.rec_provincia = valor or ""
        self.rec_ciudad = ""
        mapa = getattr(self, "rec_ciudades_por_provincia", {}) or {}
        if self.rec_provincia:
            self.rec_opciones_ciudad = ciudades_para(self.rec_provincia, extra=tuple(mapa.get(self.rec_provincia, ())))
        else:
            self.rec_opciones_ciudad = ciudades_para(None, extra=tuple(c for cs in mapa.values() for c in cs))

    @rx.event
    def set_rec_ciudad(self, valor: str):
        self.rec_ciudad = valor or ""

    @rx.event
    async def ver_recomendaciones_zona(self):
        self.rec_provincia_aplicada = self.rec_provincia
        self.rec_ciudad_aplicada = self.rec_ciudad
        await EventosState._cargar_recomendaciones(self)

    @rx.event
    async def volver_a_mi_zona(self):
        """Exploración temporal: restaura la localidad guardada sin tocar las preferencias."""
        self.rec_provincia = getattr(self, "rec_guardada_provincia", "") or ""
        self.rec_ciudad = getattr(self, "rec_guardada_ciudad", "") or ""
        self.rec_provincia_aplicada = self.rec_provincia
        self.rec_ciudad_aplicada = self.rec_ciudad
        await EventosState._cargar_recomendaciones(self)

    @rx.event
    async def ver_todas_localidades(self):
        self.rec_provincia = ""
        self.rec_ciudad = ""
        self.rec_provincia_aplicada = ""
        self.rec_ciudad_aplicada = ""
        await EventosState._cargar_recomendaciones(self)

    @rx.event
    async def registrar_vista(self, evento_id: str, url: str):
        """Registra la visualización (con sesión) y navega al detalle en sales.

        El detalle vive en sales: el click en una tarjeta es la señal de «ingresé al evento».
        Sin sesión o ante un fallo del registro, navega igual (nunca bloquea la navegación).
        """
        if getattr(self, "con_sesion", False):
            import httpx

            try:
                async with httpx.AsyncClient(timeout=1.5) as cliente:
                    await cliente.post(
                        f"{EventosState._base_reco()}/api/v1/vistas",
                        json={"evento_id": evento_id},
                        headers=EventosState._headers_reco(self),
                    )
            except Exception:  # noqa: BLE001
                pass
        return rx.redirect(url)

    # --- Modal de preferencias (solo con sesión) -----------------------------

    @rx.event
    async def abrir_preferencias(self):
        self.pref_modal = True
        self.pref_mensaje = ""
        import httpx

        try:
            async with httpx.AsyncClient(timeout=RECO_TIMEOUT_SEGUNDOS) as cliente:
                respuesta = await cliente.get(
                    f"{EventosState._base_reco()}/api/v1/preferencias", headers=EventosState._headers_reco(self)
                )
            if respuesta.status_code == 200:
                datos = respuesta.json()
                self.pref_provincia = datos.get("provincia") or ""
                guardada = datos.get("ciudad") or ""
                # Una ciudad guardada fuera de la lista se conserva como texto libre.
                if guardada and guardada not in ciudades_para(self.pref_provincia or None):
                    self.pref_ciudad = "__otra__"
                    self.pref_ciudad_libre = guardada
                else:
                    self.pref_ciudad = guardada
                    self.pref_ciudad_libre = ""
                self.pref_tipos = list(datos.get("tipos") or [])
        except Exception:  # noqa: BLE001 - el modal abre vacío y se puede guardar igual
            pass

    @rx.event
    def cerrar_preferencias(self):
        self.pref_modal = False
        self.pref_mensaje = ""

    @rx.event
    def set_pref_provincia(self, valor: str):
        self.pref_provincia = valor or ""

    @rx.event
    def set_pref_ciudad(self, valor: str):
        self.pref_ciudad = valor or ""

    @rx.event
    def toggle_pref_tipo(self, tipo: str):
        actuales = list(getattr(self, "pref_tipos", []) or [])
        if tipo in actuales:
            actuales.remove(tipo)
        else:
            actuales.append(tipo)
        self.pref_tipos = actuales

    @rx.event
    async def guardar_preferencias(self):
        import httpx

        self.pref_guardando = True
        self.pref_mensaje = ""
        try:
            async with httpx.AsyncClient(timeout=RECO_TIMEOUT_SEGUNDOS) as cliente:
                respuesta = await cliente.put(
                    f"{EventosState._base_reco()}/api/v1/preferencias",
                    json={
                        "provincia": self.pref_provincia.strip() or None,
                        "ciudad": EventosState._ciudad_efectiva(self) or None,
                        "tipos": list(self.pref_tipos),
                    },
                    headers=EventosState._headers_reco(self),
                )
            if respuesta.status_code == 200:
                self.pref_modal = False
                self.rec_provincia_aplicada = ""
                self.rec_ciudad_aplicada = ""
                self.rec_provincia = ""
                self.rec_ciudad = ""
                self.rec_guardada_provincia = self.pref_provincia.strip()
                self.rec_guardada_ciudad = EventosState._ciudad_efectiva(self)
                self.rec_zona_guardada = bool(self.rec_guardada_provincia or self.rec_guardada_ciudad)
                self.pref_guardada_provincia = self.pref_provincia.strip()
                self.pref_guardada_ciudad = EventosState._ciudad_efectiva(self)
                self.pref_tipos_guardados = list(self.pref_tipos)
                self.pref_confirmacion = "Preferencias guardadas"
                await EventosState._cargar_recomendaciones(self)
            elif respuesta.status_code == 422:
                self.pref_mensaje = "Revisá la localidad y los tipos elegidos."
            else:
                self.pref_mensaje = "No pudimos guardar tus preferencias. Probá de nuevo."
        except Exception:  # noqa: BLE001
            self.pref_mensaje = "No pudimos guardar tus preferencias. Probá de nuevo."
        finally:
            self.pref_guardando = False

    @rx.event
    def solicitar_limpieza(self):
        self.pref_confirmar_limpieza = True

    @rx.event
    def cancelar_limpieza(self):
        self.pref_confirmar_limpieza = False

    @rx.event
    async def confirmar_limpieza(self):
        """Limpia localidad y tipos con el PUT existente (nulls + lista vacía).

        No toca el historial de compras ni las visualizaciones: solo las preferencias.
        La invalidación de la caché de resultados ocurre en recommendations al guardar.
        """
        import httpx

        self.pref_confirmar_limpieza = False
        try:
            async with httpx.AsyncClient(timeout=RECO_TIMEOUT_SEGUNDOS) as cliente:
                respuesta = await cliente.put(
                    f"{EventosState._base_reco()}/api/v1/preferencias",
                    json={"provincia": None, "ciudad": None, "tipos": []},
                    headers=EventosState._headers_reco(self),
                )
            if respuesta.status_code == 200:
                self.pref_provincia = ""
                self.pref_ciudad = ""
                self.pref_ciudad_libre = ""
                self.pref_tipos = []
                self.rec_guardada_provincia = ""
                self.rec_guardada_ciudad = ""
                self.rec_zona_guardada = False
                self.pref_guardada_provincia = ""
                self.pref_guardada_ciudad = ""
                self.pref_tipos_guardados = []
                self.pref_confirmacion = "Preferencias limpiadas"
                await EventosState._cargar_recomendaciones(self)
            else:
                self.pref_confirmacion = "No pudimos limpiar tus preferencias. Probá de nuevo."
        except Exception:  # noqa: BLE001
            self.pref_confirmacion = "No pudimos limpiar tus preferencias. Probá de nuevo."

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
            uc.ListarEventos(c.repositorio_eventos, c.cache_listado),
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
        # Las fechas van dentro de un desplegable «Filtros»: en escritorio siempre se ven
        # (el summary se oculta por CSS); en móvil ocupan una segunda fila solo al abrirlo.
        rx.el.details(
            rx.el.summary("Filtros", class_name="tk-buscador__filtros-titulo"),
            rx.el.div(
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
                class_name="tk-buscador__filtros",
            ),
            class_name="tk-buscador__detalle",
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
        class_name="tk-encabezado tk-encabezado--sticky",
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
        on_click=EventosState.registrar_vista(evento["id"].to(str), evento["url"].to(str)),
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
        on_click=EventosState.registrar_vista(evento["id"].to(str), evento["url"].to(str)),
        class_name="tk-hero__slide",
        data_tk_carrusel_tarjeta="",
        data_tk_carrusel_id=evento["id"].to(str),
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
                        rx.foreach(
                            EventosState.hero,
                            lambda evento: rx.el.button(
                                "",
                                type="button",
                                aria_label="Ir a un evento destacado",
                                data_tk_carrusel_punto=evento["id"].to(str),
                                class_name="tk-hero__punto",
                            ),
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
        rx.cond(
            EventosState.con_busqueda,
            rx.link("← Volver a todos los eventos", href="/events", class_name="tk-link tk-volver-todos"),
        ),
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
                        rx.el.div(
                            hero(),
                            rx.el.div(
                                rx.el.button(
                                    "Próximos eventos",
                                    type="button",
                                    on_click=EventosState.mostrar_catalogo,
                                    class_name=EventosState.clase_tab_catalogo,
                                    aria_label="Ver próximos eventos",
                                ),
                                rx.el.button(
                                    "Para vos",
                                    type="button",
                                    on_click=EventosState.mostrar_para_vos,
                                    class_name=EventosState.clase_tab_reco,
                                    aria_label="Ver recomendaciones para vos",
                                ),
                                class_name="tk-tabs",
                                role="tablist",
                                aria_label="Catálogo y recomendaciones",
                            ),
                            rx.el.div(
                                columna_recomendaciones(EventosState),
                                rx.el.div(
                                    rx.cond(
                                        EventosState.estado == "vacio",
                                        _aviso(MENSAJE_VACIO, "gray"),
                                        rx.fragment(
                                            _fila("Este fin de semana", EventosState.fin_de_semana),
                                            _fila("Esta semana", EventosState.semana),
                                            _grilla(),
                                        ),
                                    ),
                                    class_name="tk-landing__principal",
                                ),
                                class_name=EventosState.clase_contenido_movil,
                            ),
                            class_name="tk-landing__flujo",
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
