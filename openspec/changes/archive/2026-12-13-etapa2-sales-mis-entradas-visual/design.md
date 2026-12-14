# Design

## Context

- `EstadoVentaEventoRow` guarda nombre, owner, estado y fechas de cada evento. `TicketVista` lleva
  nombre, inicio y fin del evento. La página agrupa por evento en el orden en que llegan los
  tickets (del más reciente al más antiguo) y muestra solo el nombre.
- La sincronización tiene dos fuentes: el listado público (ciclo periódico, ya trae `lugar`,
  `imagen_hero` e `imagen_tile`) y la consulta individual por id (notificación de catalog, que hoy
  no los trae). Las dos se mapean con `configuracion_desde_listado`.
- Las rutas de imagen son relativas a los assets de catalog, que los sirve desde la raíz de su
  interfaz: la landing arma `/<ruta>`. Catalog valida las rutas con una lista de caracteres
  permitidos (`[a-z0-9_-]` y `/`, con extensión de imagen).

## Goals / Non-Goals

**Goals:** una página que responda primero "cuál es mi próxima entrada y cuándo", con la imagen y el
lugar de cada evento, sin consultar a catalog al mostrarla.

**Non-Goals:** cambiar `GET /api/v1/tickets` o la página del detalle (`/entradas`); copiar las
imágenes a sales; mostrar el QR en la lista.

## Decisions

- **Guardar en sales, no consultar al mostrar.** La página no depende de catalog: si catalog está
  caído, las entradas se ven igual. Son tres columnas de texto (`lugar` hasta 200, rutas hasta 200,
  como en catalog), nulas para los eventos ya sincronizados hasta el próximo ciclo.
- **Dato descriptivo, no comercial.** El lugar y las imágenes se actualizan como el nombre y las
  fechas. No entran en la regla de configuración comercial inmutable (sectores, asientos, precios).
- **URL de la imagen en sales:** `{CATALOG_UI_URL}/{ruta}`, la misma raíz que usa la landing. Sales
  revalida la ruta con la misma expresión que catalog antes de guardarla; una ruta inválida se
  guarda como nula y se registra un aviso, sin rechazar el evento.
- **Sin imagen, la inicial.** Si el evento no tiene `imagen_tile` (o `imagen_hero` en el destacado),
  se muestra la primera letra del nombre sobre el color de superficie destacada. No se usa el póster
  de respaldo de catalog porque se repetiría igual en todos los eventos sin imagen.
- **Próximo, próximos y pasados por la hora de Argentina.** Un evento es pasado si su fin (o su
  inicio, si no tiene fin) ya pasó. El destacado es el próximo evento no pasado. La cuenta regresiva
  cuenta días de calendario en hora de Argentina (UTC−3 fijo, como el resto de sales): "Hoy",
  "Mañana", "Faltan N días", o "En curso" si un evento de varios días empezó antes de hoy y todavía
  no terminó. Se calcula al cargar la página.
- **Orden:** el destacado y los próximos, por inicio ascendente; los pasados, por inicio
  descendente.
- **Talones:** el destacado reusa `tk-entrada`. Las filas desplegables usan una variante compacta
  (`tk-entrada--fila`) con las mismas muescas.
- **Consulta individual de catalog con campos opcionales.** Sales lee `lugar`, `imagen_hero` e
  `imagen_tile` con `get`: un catalog anterior no rompe la sincronización. Si la respuesta no trae
  `lugar`, la configuración no informa los descriptivos (`None`, distinto de "sin imagen") y sales
  conserva los guardados en vez de borrarlos.
- **Estilos en la hoja compartida.** Las clases `tk-me-*` y el talón compacto `tk-entrada--fila` van
  en una sección propia de `assets/styles/ticketera.css`, como la landing de catalog: sales no tiene
  hoja propia.

## Risks / Trade-offs

- **Imagen que no carga:** si catalog no sirve una ruta (por ejemplo, borrada de los assets), la
  imagen va como fondo de una capa encima de la inicial: si no carga, la capa queda transparente y
  se ve la inicial, sin JavaScript ni ícono de imagen rota.
- **Dependencia de la URL pública de catalog:** si `CATALOG_UI_URL` está mal configurada, las
  imágenes no cargan, pero el resto de la página sí.
- **Eventos sincronizados antes:** quedan sin lugar ni imagen hasta el próximo ciclo periódico (o
  una notificación). Mientras tanto se ve la inicial y no se muestra el lugar.
