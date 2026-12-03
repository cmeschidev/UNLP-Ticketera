# Proposal

## Why

La página pública `/events` es la entrada a toda la aplicación (`platform/navigation`), pero hoy es
un listado plano: un carrusel de tarjetas con una ilustración elegida por palabras del nombre, sin
buscador, sin imágenes propias de cada evento y sin forma de ver qué hay este fin de semana. La spec
`.scratch/catalog-landing/spec.md` (grill-me del 2026-11-23, con el campo `tipo` agregado el
2026-12-02) y el mockup `docs/mockups/catalog/landing.svg` definen la portada que se espera de una
ticketera moderna, con la identidad de tiketeAR.

Pertenece a la Etapa I de `docs/requerimientos.pdf`: mejora la consulta del catálogo de eventos,
que es parte del núcleo (visualización de eventos por parte de los clientes). Adelanta de la Etapa
III solo el campo `tipo` del evento, para el color de cada tarjeta; la búsqueda avanzada y las
secciones por categoría siguen en la III.

## What Changes

- **Búsqueda en la API:** `GET /api/v1/events` suma los filtros opcionales `q` (texto en el nombre o
  el lugar, sin distinguir mayúsculas) y `desde`/`hasta` (fechas inclusivas), combinables con la
  paginación. Los valores inválidos responden 422. Sin filtros, la respuesta es la misma de hoy.
- **Campos nuevos del evento:** `tipo` (concierto, jazz, teatro, electrónica, folk o danza) y dos
  rutas de imagen opcionales, `imagen_hero` (horizontal) e `imagen_tile` (póster 4:5). Las rutas son
  relativas a los assets de catalog: el dominio rechaza URLs, rutas absolutas y `..`. `EventoOut`
  devuelve los tres campos, con `null` si faltan.
- **Tipo obligatorio para publicar:** el formulario del organizador suma el selector de tipo, la API
  de gestión lo acepta y lo devuelve, y publicar un evento sin tipo responde 409 con `campo` `tipo`.
  Las imágenes no se cargan desde la gestión en este change: solo la semilla de demo las define.
- **Landing `/events`:**
  - en el header, el buscador (texto y rango de fechas);
  - un hero con hasta cinco próximos eventos que tienen imagen de hero, o una imagen de marca si no
    hay ninguno;
  - las filas "Este fin de semana" y "Esta semana", que se omiten si están vacías;
  - la grilla de próximos eventos con "Ver más eventos".
  Cada tarjeta es un boleto: el póster arriba y un talón con lugar, nombre, fecha grande, hora,
  precio desde y la etiqueta del tipo, sobre el color de ese tipo. Con una búsqueda activa, la
  página muestra solo los resultados. Reemplaza el carrusel y las ilustraciones por palabras del
  nombre.
- **Imágenes:** las fotos del mockup (Wikimedia Commons, dominio público o CC BY) pasan a los assets
  de catalog, recortadas para hero y tile, con su autor, licencia y origen en un README. Las
  imágenes de respaldo, un hero de marca y un póster genérico, van a los assets compartidos.
- **Semilla de demo:** los seis eventos actuales reciben tipo e imágenes, y se suman tres
  (electrónica, folk y danza) para que la portada muestre todos los tipos. Todos los eventos demo
  quedan con fecha posterior al 20 de diciembre de 2026: `e-1` y `e-2`, que eran del 15 y del 20,
  pasan al 21 y al 23.
- **Mockup:** `docs/mockups/catalog/landing.svg` suma los estados sin resultados y sin eventos.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `catalog/event-catalog`: "Evento publicado en el catálogo" (tipo e imágenes, semilla), "Consulta
  pública y contrato" (filtros y campos nuevos), "Validación y errores de API" (422 de los filtros),
  "Seguridad de la consulta y de los errores" (texto de búsqueda enlazado), "Página pública del
  catálogo" (la landing) y "Encabezado y representación segura" (el buscador). Agrega "Tarjeta de
  evento con el color de su tipo".
- `catalog/event-management`: "Creación de un evento en borrador", "Publicación de un evento",
  "Contrato de API y documentación", "Formulario de alta y edición de eventos" y "Límites del
  change" (las imágenes dejan de estar prohibidas en el contrato, pero la gestión no las edita).

## Impact

- **catalog:**
  - dominio `Evento` (tipo, rutas de imagen, validación de publicación);
  - `RepositorioEventosSQL` (filtros con parámetros enlazados);
  - `ListarEventos`;
  - API `events.py`, `owner_events.py` y `schemas.py`;
  - páginas `eventos.py` y `owner_events.py` (selector de tipo);
  - una migración de columnas y otra de semilla;
  - assets `services/catalog/assets/eventos/`.
- **Assets compartidos:** imágenes de respaldo en `assets/` y estilos de la landing y del boleto en
  `assets/styles/ticketera.css`.
- **Contrato:** `GET /api/v1/events` suma parámetros y campos opcionales. Es compatible hacia atrás:
  sales sigue leyendo los mismos campos. `EventoGestionIn` acepta `tipo` opcional.
- **Coordinación:** catalog lo lleva jaque12. `etapa1-catalog-listar-eventos` y
  `etapa1-catalog-gestion-eventos` ya están archivados, así que no hay change de catalog en curso
  que pise estos archivos.
- **Rollback:** revertir los commits del change. El downgrade de las migraciones quita las tres
  columnas y los tres eventos demo nuevos. Los tipos que hayan cargado los organizadores se pierden.
