"""Columna lateral de recomendaciones de la landing (debajo del carrusel, a la izquierda).

Tres bloques verticales («Populares en tu zona», «Recomendados para vos», «Porque viste…»)
con tarjetas compactas (miniatura, nombre, localidad, fecha y motivo, sin puntajes). Los
bloques sin resultados no se muestran. La zona se elige sin sesión; el modal de preferencias
solo aparece con sesión. Recibe el estado por parámetro para no importar `eventos` (que la
importa a ella).
"""

from __future__ import annotations

import reflex as rx

ESTILO_MODAL_CONTENIDO = {
    "width": "calc(100vw - 2em)",
    "maxWidth": "30em",
    "padding": "1.5em",
    "backgroundColor": "var(--tk-color-fondo, #0b0f14)",
    "border": "1px solid var(--tk-color-borde, #2a3340)",
    "borderRadius": "12px",
    "color": "var(--tk-color-texto, #f2f5f8)",
}


def _tarjeta(item: rx.Var, state) -> rx.Component:
    return rx.el.a(
        rx.image(src=item["poster"].to(str), alt="", loading="lazy", class_name="tk-reco__mini"),
        rx.el.span(
            rx.text(item["nombre"].to(str), as_="span", class_name="tk-reco__nombre"),
            rx.text(item["localidad"].to(str), as_="span", class_name="tk-reco__localidad"),
            rx.text(item["fecha"].to(str), as_="span", class_name="tk-reco__fecha"),
            rx.text(item["motivo"].to(str), as_="span", class_name="tk-reco__motivo"),
            class_name="tk-reco__datos",
        ),
        href=item["url"].to(str),
        on_click=state.registrar_vista(item["id"].to(str), item["url"].to(str)),
        class_name="tk-reco__tarjeta",
        aria_label="Ver evento " + item["nombre"].to(str),
    )


def _bloque(titulo: str, items: rx.Var, state, aviso_fallback=None) -> rx.Component:
    hijos = [rx.heading(titulo, as_="h3", class_name="tk-reco__titulo")]
    if aviso_fallback is not None:
        hijos.append(
            rx.cond(
                aviso_fallback,
                rx.text(
                    "Todavía no hay favoritos en tu zona: te mostramos los más vendidos.",
                    as_="span",
                    class_name="tk-reco__aviso",
                ),
            )
        )
    hijos.append(rx.foreach(items, lambda item: _tarjeta(item, state)))
    return rx.cond(items.length() > 0, rx.el.section(*hijos, class_name="tk-reco__bloque"))


def _select_zona(etiqueta: str, opciones: rx.Var, valor: rx.Var, on_change, nombre: str) -> rx.Component:
    return rx.el.label(
        etiqueta,
        rx.el.select(
            rx.el.option("Todas", value=""),
            rx.foreach(opciones, lambda op: rx.el.option(op.to(str), value=op.to(str))),
            value=valor,
            on_change=on_change,
            name=nombre,
            class_name="tk-reco__select",
            aria_label=etiqueta,
        ),
        class_name="tk-reco__campo",
    )


def _select_pref(etiqueta: str, opciones: rx.Var, valor: rx.Var, on_change, nombre: str) -> rx.Component:
    return rx.el.label(
        etiqueta,
        rx.el.select(
            rx.el.option("Sin elegir", value=""),
            rx.foreach(opciones, lambda op: rx.el.option(op.to(str), value=op.to(str))),
            value=valor,
            on_change=on_change,
            name=nombre,
            class_name="tk-reco__select",
            aria_label=etiqueta,
        ),
        class_name="tk-reco__campo",
    )


def _modal_preferencias(state) -> rx.Component:
    tipos = ("concierto", "jazz", "teatro", "electronica", "folk", "danza")
    return rx.dialog.root(
        rx.dialog.content(
            rx.vstack(
                rx.dialog.title("Mis preferencias"),
                rx.dialog.description("Zona y tipos de eventos que te interesan."),
                _select_pref(
                    "Provincia",
                    state.pref_opciones_provincia,
                    state.pref_provincia,
                    state.set_pref_provincia_sel,
                    "pref-provincia",
                ),
                rx.el.label(
                    "Ciudad",
                    rx.el.select(
                        rx.el.option("Sin elegir", value=""),
                        rx.foreach(
                            state.pref_opciones_ciudad,
                            lambda op: rx.el.option(op.to(str), value=op.to(str)),
                        ),
                        rx.el.option("Otra ciudad…", value="__otra__"),
                        value=state.pref_ciudad,
                        on_change=state.set_pref_ciudad_sel,
                        name="pref-ciudad",
                        class_name="tk-reco__select",
                        aria_label="Ciudad",
                    ),
                    class_name="tk-reco__campo",
                ),
                rx.cond(
                    state.pref_ciudad == "__otra__",
                    rx.el.label(
                        "Tu ciudad",
                        rx.el.input(
                            value=state.pref_ciudad_libre,
                            on_change=state.set_pref_ciudad_libre,
                            placeholder="Escribí tu ciudad",
                            class_name="tk-reco__input",
                            aria_label="Tu ciudad",
                        ),
                        class_name="tk-reco__campo",
                    ),
                ),
                rx.el.fieldset(
                    rx.el.legend("Tipos de eventos"),
                    *[
                        rx.el.label(
                            rx.el.input(
                                type="checkbox",
                                checked=state.pref_tipos.contains(tipo),
                                on_change=state.toggle_pref_tipo(tipo),
                                aria_label=f"Tipo {tipo}",
                            ),
                            f" {tipo}",
                            class_name="tk-reco__check",
                        )
                        for tipo in tipos
                    ],
                    class_name="tk-reco__tipos",
                ),
                rx.cond(
                    state.pref_mensaje != "",
                    rx.text(state.pref_mensaje, as_="span", class_name="tk-reco__aviso"),
                ),
                rx.hstack(
                    rx.button("Cancelar", variant="outline", on_click=state.cerrar_preferencias),
                    rx.button(
                        "Guardar",
                        on_click=state.guardar_preferencias,
                        loading=state.pref_guardando,
                    ),
                    spacing="3",
                    justify="end",
                    width="100%",
                ),
                spacing="4",
                width="100%",
                align="start",
            ),
            style=ESTILO_MODAL_CONTENIDO,
        ),
        open=state.pref_modal,
        on_open_change=state.cerrar_preferencias,
    )


def _resumen_intereses(state) -> rx.Component:
    """Lo guardado en el servidor (localidad y tipos), con editar/limpiar. Solo con sesión."""
    return rx.el.section(
        rx.el.div(
            rx.heading("Tus intereses", as_="h3", class_name="tk-reco__titulo"),
            rx.el.span(
                rx.el.button(
                    "✎",
                    type="button",
                    on_click=state.abrir_preferencias,
                    aria_label="Editar mis preferencias",
                    class_name="tk-reco__icono",
                    title="Editar preferencias",
                ),
                rx.el.button(
                    rx.el.svg(
                        rx.el.path(
                            d="M3 6h18", fill="none", stroke="currentColor", stroke_width="2", stroke_linecap="round"
                        ),
                        rx.el.path(
                            d="M19 6v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6",
                            fill="none",
                            stroke="currentColor",
                            stroke_width="2",
                            stroke_linecap="round",
                            stroke_linejoin="round",
                        ),
                        rx.el.path(
                            d="M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2",
                            fill="none",
                            stroke="currentColor",
                            stroke_width="2",
                            stroke_linecap="round",
                            stroke_linejoin="round",
                        ),
                        rx.el.path(d="M10 11v6", stroke="currentColor", stroke_width="2", stroke_linecap="round"),
                        rx.el.path(d="M14 11v6", stroke="currentColor", stroke_width="2", stroke_linecap="round"),
                        width="16",
                        height="16",
                        viewBox="0 0 24 24",
                        aria_hidden="true",
                    ),
                    type="button",
                    on_click=state.solicitar_limpieza,
                    aria_label="Limpiar mis preferencias",
                    class_name="tk-reco__icono",
                    title="Limpiar preferencias",
                ),
                class_name="tk-reco__acciones",
            ),
            class_name="tk-reco__intereses-cabeza",
        ),
        rx.cond(
            state.pref_guardada_provincia != "",
            rx.fragment(
                rx.text(
                    state.pref_guardada_ciudad + ", " + state.pref_guardada_provincia,
                    as_="span",
                    class_name="tk-reco__intereses-zona",
                )
            ),
            rx.text("Sin localidad guardada", as_="span", class_name="tk-reco__aviso"),
        ),
        rx.cond(
            state.pref_tipos_guardados.length() > 0,
            rx.el.div(
                rx.foreach(
                    state.pref_tipos_guardados, lambda tipo: rx.el.span(tipo.to(str), class_name="tk-reco__chip")
                ),
                class_name="tk-reco__chips",
            ),
            rx.text("Sin tipos elegidos", as_="span", class_name="tk-reco__aviso"),
        ),
        class_name="tk-reco__bloque tk-reco__intereses",
    )


def _dialogo_limpieza(state) -> rx.Component:
    return rx.dialog.root(
        rx.dialog.content(
            rx.vstack(
                rx.dialog.title("¿Limpiar tus preferencias?"),
                rx.dialog.description(
                    "Se borran la localidad y los tipos guardados. Tu historial de compras y "
                    "visualizaciones no se modifica."
                ),
                rx.hstack(
                    rx.button("Cancelar", variant="outline", on_click=state.cancelar_limpieza),
                    rx.button("Sí, limpiar", color_scheme="red", on_click=state.confirmar_limpieza),
                    spacing="3",
                    justify="end",
                    width="100%",
                ),
                spacing="4",
                width="100%",
                align="start",
            ),
            style=ESTILO_MODAL_CONTENIDO,
        ),
        open=state.pref_confirmar_limpieza,
        on_open_change=state.cancelar_limpieza,
    )


def columna_recomendaciones(state) -> rx.Component:
    """La columna completa: selector de zona, bloques, avisos y (con sesión) preferencias."""
    return rx.el.aside(
        rx.heading("Recomendaciones", as_="h2", class_name="tk-reco__principal"),
        _select_zona(
            "Provincia", state.rec_opciones_provincia, state.rec_provincia, state.set_rec_provincia, "rec-provincia"
        ),
        _select_zona("Ciudad", state.rec_opciones_ciudad, state.rec_ciudad, state.set_rec_ciudad, "rec-ciudad"),
        rx.button("Ver recomendaciones", on_click=state.ver_recomendaciones_zona, size="2", width="100%"),
        rx.cond(
            state.mostrar_volver_mi_zona,
            rx.button("Volver a mi zona", variant="soft", size="2", on_click=state.volver_a_mi_zona, width="100%"),
        ),
        rx.cond(
            state.mostrar_ver_todas,
            rx.button(
                "Ver todas las localidades",
                variant="ghost",
                size="2",
                on_click=state.ver_todas_localidades,
                width="100%",
            ),
        ),
        rx.cond(state.con_sesion, _resumen_intereses(state)),
        rx.cond(
            state.pref_confirmacion != "",
            rx.text(state.pref_confirmacion, as_="span", class_name="tk-reco__confirmacion", role="status"),
        ),
        rx.cond(state.rec_estado == "cargando", rx.spinner(size="2")),
        rx.cond(
            state.rec_estado == "error",
            rx.text("No pudimos cargar las recomendaciones en este momento.", as_="span", class_name="tk-reco__aviso"),
        ),
        rx.cond(
            state.rec_aviso_sales,
            rx.text(
                "Las recomendaciones personalizadas no están disponibles ahora.",
                as_="span",
                class_name="tk-reco__aviso",
            ),
        ),
        _bloque(state.rec_titulo_populares, state.rec_populares, state, aviso_fallback=state.rec_aviso_fallback),
        _bloque("Recomendados para vos", state.rec_recomendados, state),
        _bloque("Porque viste…", state.rec_porque, state),
        rx.cond(
            state.rec_sin_resultados,
            rx.text("Todavía no hay recomendaciones para mostrar.", as_="span", class_name="tk-reco__aviso"),
        ),
        _modal_preferencias(state),
        _dialogo_limpieza(state),
        class_name="tk-reco",
        aria_label="Recomendaciones",
    )
