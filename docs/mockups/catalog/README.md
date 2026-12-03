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
| `/events`, propuesta de landing (escritorio, celular y estados) | público | [landing.svg](landing.svg) |

La ruta `/` no tiene pantalla propia: lleva a la entrada de tiketeAR, `/events` de catalog.

`landing.svg` es la propuesta para la landing de `.scratch/catalog-landing/spec.md`, hecha con el skill
`formidable` (`elevate`): cada tarjeta es un boleto cuyo talón muestra solo los datos, sobre el color de su
tipo de evento, y suma atajos de fecha al buscador. La landing no lleva el fondo con la ilustración de la marca. Incluye los estados de carga, búsqueda sin resultados, sin eventos y error, y los campos que el
evento necesita (`imagen_hero`, `imagen_tile`, `imagen_credito`, `imagen_descripcion` y `tipo`) con la
sección Fotos del formulario del owner. El change `etapa1-catalog-landing` implementa `tipo`,
`imagen_hero` e `imagen_tile`, con las imágenes cargadas solo por la semilla; el crédito, la
descripción y la sección Fotos quedan para cuando llegue la subida de imágenes. La página muestra el
estado sin resultados con el texto buscado y la sugerencia de esta propuesta, y el de carga con un
spinner en lugar del esqueleto. Las fotos están en [`fotos/`](fotos/README.md), con su autor
y licencia. El SVG lleva incrustadas una vez cada foto y el logo (`assets/brand/logo.svg`), así que se ve
completo en cualquier visor.

La referencia visual usa el
tema oscuro de TiketeAR: contenedores `#161b24` sobre `#0d1117`, texto claro y controles de entrada
blancos con texto `#111827` y placeholders grises legibles. Los tres recorridos vuelven a Mis
eventos; el detalle de un publicado es de solo lectura y no muestra el UUID del propietario.
