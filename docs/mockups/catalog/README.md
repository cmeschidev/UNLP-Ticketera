# Mockups de catalog

Wireframes de las pantallas de la interfaz Reflex de `catalog` (`http://localhost:3002`). Cada
archivo es un SVG escrito a mano: el mismo archivo es la fuente editable (se modifica con
cualquier editor de texto o con Inkscape) y se ve en el navegador.

| Ruta / estado | Acceso | Mockup |
|---|---|---|
| `/owner/events` | `event_owner` | [owner-events.svg](owner-events.svg) |
| `/owner/events/nuevo` | `event_owner` | [nuevo-evento.svg](nuevo-evento.svg) |
| Formulario con errores | `event_owner` | [formulario-errores.svg](formulario-errores.svg) |
| `/owner/events/<id>` en edición de borrador | `event_owner` o `admin` | [edicion-borrador.svg](edicion-borrador.svg) |
| Confirmación de publicación | `event_owner` o `admin` | [modal-publicacion.svg](modal-publicacion.svg) |
| `/owner/events/<id>` publicado | `event_owner` o `admin` | [detalle-publicado.svg](detalle-publicado.svg) |
| Confirmaciones one-shot | `event_owner` | [notificaciones.svg](notificaciones.svg) |
| `/events` | público | [events.svg](events.svg) |

La ruta `/` no tiene pantalla propia: lleva a la entrada de tiketeAR, `/events` de catalog.

La referencia visual usa el
tema oscuro de TiketeAR: contenedores `#161b24` sobre `#0d1117`, texto claro y controles de entrada
blancos con texto `#111827` y placeholders grises legibles. Los tres recorridos vuelven a Mis
eventos; el detalle de un publicado es de solo lectura y no muestra el UUID del propietario.
