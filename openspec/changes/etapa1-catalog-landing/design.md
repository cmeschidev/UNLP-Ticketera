# Design

## Context

Estado actual de `catalog`:

- **Agregado `Evento`:** tiene nombre, descripción, fechas, lugar, dirección, inicio de venta, owner,
  `publicado` y sectores. No tiene tipo ni imágenes.
- **Listado:** `GET /api/v1/events` y la página `/events` usan `ListarEventos`, que pagina todos los
  publicados por `fecha_inicio, id`, incluidos los pasados.
- **Página `/events`:** es un carrusel con una ilustración SVG elegida por palabras del nombre
  (`ilustracion_evento`). Ya tiene la clase `tk-pagina--landing`, que le quita el fondo de boletos.
- **Gestión:** el owner gestiona sus borradores en `/owner/events` con un formulario de siete
  campos. Solo los borradores se editan.
- **Assets:** los compartidos (`assets/` de la raíz) se copian a `services/catalog/assets/shared/`
  (ignorado por git) y se sirven en `/shared/...`. Lo que esté en `services/catalog/assets/`, fuera
  de `shared/`, Reflex lo sirve desde la raíz del frontend.
- **Semilla:** seis eventos demo (`e-1` a `e-6`) en dos migraciones, con fechas fijas del 15 al 29
  de diciembre de 2026.

El mockup `docs/mockups/catalog/landing.svg` fija la estructura, el boleto y los colores de talón.
Sus fotos (`docs/mockups/catalog/fotos/`, Wikimedia Commons) son de dominio público o CC BY.

## Goals / Non-Goals

**Goals:**
- Una landing con hero, filas por fecha, grilla con "Ver más" y buscador, construida sobre el mismo
  caso de uso que la API.
- Búsqueda por texto y fechas en la API, compatible hacia atrás y con parámetros enlazados.
- Tipo e imágenes como parte del agregado, validados en el dominio.
- Tipo obligatorio para publicar, sin romper los borradores ni los eventos que ya existen.

**Non-Goals:**
- Subida, recorte o edición de imágenes por el owner. En la Etapa I las define solo la semilla.
- Búsqueda por tipo, organizador o relevancia, y secciones por categoría (Etapa III).
- Editar eventos ya publicados. Un publicado anterior a este change queda sin tipo y su talón usa
  el color de la marca.
- Disponibilidad o "agotado" (depende de sales), destacados elegidos a mano y caché del listado.

## Decisions

### Contextos, agregado y eventos de dominio

Solo cambia `catalog`. El agregado `Evento` suma tres atributos:

- `tipo: TipoEvento | None`, un `StrEnum` del dominio con `concierto`, `jazz`, `teatro`,
  `electronica`, `folk` y `danza`;
- `imagen_hero: str | None`;
- `imagen_tile: str | None`.

La validación de las rutas está en el dominio (`_validar_ruta_imagen`). Acepta solo rutas
relativas: segmentos de `[a-z0-9_-]` separados por `/`, con extensión `.jpg`, `.png`, `.webp` o
`.svg` y hasta 200 caracteres. Rechaza esquemas (`https:`, `data:`), `/` inicial, `\` y segmentos
`..`. Se eligió una lista de permitidos y no de prohibidos para no depender de cómo el navegador
interpreta rutas raras.

`validar_publicacion` suma la regla del tipo (`PublicacionInvalida("tipo", ...)`). Va después de
las de texto y antes de las temporales, así que publicar sin tipo responde 409 con `campo` `tipo`.

`DatosEdicionEvento` y `Evento.crear_borrador` suman `tipo`. Las imágenes no se editan desde la
gestión. No hay eventos de dominio nuevos: catalog sigue sin publicar mensajes, y el contrato de
eventos queda para `etapa1-catalog-contrato-eventos`.

### Persistencia

Una migración agrega a `evento` tres columnas que aceptan nulos: `tipo VARCHAR(20)`,
`imagen_hero VARCHAR(200)` e `imagen_tile VARCHAR(200)`. `tipo` lleva un `CHECK` con la lista. Las
filas existentes quedan en `NULL`. La búsqueda no necesita índices nuevos: el volumen de demo es
chico y `ix_evento_publicado_fecha_inicio_id` sigue sirviendo para el rango y el orden. Si crece,
se evalúa `pg_trgm` en otro change.

Una segunda migración de semilla hace dos cosas:
- `UPDATE` de `e-1` a `e-6` con su tipo y sus rutas, y las fechas de `e-1` (del 15 al 21 de
  diciembre) y `e-2` (del 20 al 23), para que todos los eventos demo sean posteriores al 20 de
  diciembre de 2026;
- `INSERT ... ON CONFLICT (id) DO NOTHING` de `e-7` (electrónica, sábado 26/12), `e-8` (folk,
  domingo 27/12) y `e-9` (danza, miércoles 30/12), con sus sectores.

Así la portada tiene los seis colores, y la semana del 21 al 27 de diciembre llena las filas "Este
fin de semana" y "Esta semana". Antes de esa semana, las filas se omiten. Los tipos de los seis demo
actuales:

| Evento | Tipo |
|---|---|
| `e-1` Concierto de primavera | concierto |
| `e-2` Festival de jazz | jazz |
| `e-3` Obra de teatro | teatro |
| `e-4` Festival de Rock | concierto |
| `e-5` Una noche de comedia | teatro |
| `e-6` Jazz bajo las estrellas | jazz |

El downgrade borra `e-7` a `e-9` y sus sectores, y quita las columnas.

### Búsqueda: repositorio, caso de uso y API

`RepositorioEventos.listar_publicados(page, size, filtro: FiltroEventos | None = None)`.
`FiltroEventos` es un dataclass del puerto del dominio (`domain/repositories.py`) con `texto`, `desde` y `hasta`. La consulta SQL arma
el `WHERE` con SQLAlchemy:

- `nombre ILIKE :patron OR lugar ILIKE :patron`, con `%`, `_` y `\` escapados (`escape="\\"`), para
  que `q=%` busque el carácter literal;
- `fecha_inicio >= :desde` y `fecha_inicio <= :hasta`.

El total usa el mismo filtro. Nunca se interpola texto del request.

`ListarEventos.__call__(*, page, size, texto=None, desde=None, hasta=None)`:
- normaliza el texto con `strip`; si queda vacío, no filtra;
- valida `desde <= hasta` con un `FiltroInvalido` de aplicación.

La API mapea:

| Método y ruta | Parámetros nuevos | Respuesta | Errores |
|---|---|---|---|
| `GET /api/v1/events` (anónimo o con token de cualquier rol) | `q: str` (1..100, opcional), `desde: date`, `hasta: date` | `PaginaEventos` con `EventoOut` más `tipo`, `imagen_hero` e `imagen_tile` | 422 (tipos, largos o `desde > hasta`), 503, 500 |

Las rutas de gestión mantienen sus roles: `event_owner` para el alta y el listado propio,
`event_owner` o `admin` para el detalle, la edición y la publicación. `EventoGestionIn` suma
`tipo: TipoEvento | None = None` y sigue con `extra="forbid"`, así que `imagen_*` da 422.
`EventoGestionOut` suma `tipo`.

### Contrato con otros servicios

Sales lee `GET /api/v1/events?page=N&size=100` sin filtros, en forma sincrónica, hasta cubrir
`total` (`CatalogoHttp`). Por eso el listado sin filtros mantiene su semántica: todos los publicados,
incluidos los pasados, en el mismo orden. Los campos nuevos son aditivos y opcionales, y sales los
ignora. Su comportamiento ante una falla de catalog no cambia. No se agregan llamadas entre
servicios.

### Landing

```mermaid
sequenceDiagram
    participant N as Navegador
    participant P as EventosState (Reflex)
    participant UC as ListarEventos
    participant DB as PostgreSQL (catalog)
    participant I as identity
    participant S as sales
    N->>P: GET /events?q=&desde=&hasta=
    P->>I: valida la cookie (TokenValidator, ya existente)
    opt customer
        P->>S: GET /reservations/mine (falla en silencio)
    end
    alt con búsqueda
        P->>UC: page=1, texto, desde, hasta
        UC->>DB: SELECT filtrado
    else sin búsqueda
        P->>UC: próximos (desde=hoy, page=1)
        P->>UC: fin de semana (desde=sáb, hasta=dom)
        P->>UC: semana (desde=hoy, hasta=dom)
        UC->>DB: tres SELECT
    end
    P-->>N: hero, filas y grilla
    N->>P: "Ver más eventos"
    P->>UC: próximos, page+1
    P-->>N: agrega los eventos a la grilla
```

- **Búsqueda:** el buscador del header es un `<form method="get" action="/events">` con `q`, `desde`
  y `hasta`. La búsqueda queda en la URL (se puede compartir, recargar y volver atrás), y `on_load`
  la lee de los query params del router. Los mismos límites de la API se validan en la página. Un
  valor inválido muestra un aviso en lugar de los resultados, sin llamar al caso de uso.
- **Fechas:** "hoy" sale de una función `ahora()` nueva del módulo `container`, en
  `America/Argentina/Buenos_Aires`, que los tests reemplazan por un reloj fijo. "Este fin de semana" va
  del sábado al domingo de la semana en curso; si hoy es domingo, es solo hoy. "Esta semana" va de
  hoy al domingo.
- **Hero:** se arma con los primeros cinco eventos de la primera página de próximos que tienen
  `imagen_hero`. Si no hay ninguno, muestra la imagen de marca. Es un carrusel con scroll nativo y
  `scroll-snap`, sin autoplay, con flechas y teclado. Reusa el script actual del carrusel,
  generalizado.
- **Tarjeta (boleto):** un componente `boleto(evento)`. El color del talón sale de una clase
  `tk-boleto--<tipo>` en `ticketera.css`, con los tonos del mockup, o `tk-boleto--marca` sin tipo.
  Los contrastes (10:1 el texto principal y 7:1 el secundario) se verifican con un test que calcula
  la relación de luminancia de los pares declarados en un módulo `colores_tipo.py`, que también
  define la etiqueta en español de cada tipo.
- **Imágenes en la página:** cada ruta del evento se sirve como `/<ruta>`. Sin imagen, se usa
  `/shared/eventos/hero-respaldo.svg` o `/shared/eventos/poster-respaldo.svg`. El `alt` del póster
  es el nombre del evento, y el del hero, "nombre, fecha". `ilustracion_evento` y los SVG por
  palabra clave quedan en desuso y se borran.
- **Estados:** `cargando`, `ok`, `vacio`, `sin_resultados`, `busqueda_invalida` y
  `no_disponible`. "Ver más" usa `pagina_actual` y `total` para decidir si sigue.

### Imágenes de demo

Las seis fotos del mockup se recortan una sola vez con Pillow: hero 16:9 de 960×540 y tile 4:5 de
600×750, en JPEG de calidad 82. Quedan en `services/catalog/assets/eventos/<tipo>-hero.jpg` y
`<tipo>-tile.jpg`. El script de recorte no se versiona: se documenta el procedimiento en el README
de esos assets, junto con el autor, la licencia y el origen de cada foto. Los nueve eventos demo
reparten las seis fotos según su tipo, así que dos eventos del mismo tipo comparten foto.

### Caché y concurrencia

No hay caché: cada carga de la página consulta la base, como hoy. La búsqueda es solo lectura. La
edición del tipo usa el mismo camino que la edición de un borrador (última escritura gana, idempotente
con el mismo cuerpo), y la publicación conserva su UPDATE condicional.

### Docker

No hay contenedores, puertos ni variables nuevos. Las migraciones corren en el arranque de
`catalog` como hoy, y las imágenes viajan dentro de la imagen de catalog, porque
`COPY services/ services/` ya las incluye. Después de `docker compose up --build`, la landing
muestra los nueve eventos demo con sus fotos.

## Risks / Trade-offs

- **Fechas de la semilla:** las fechas fijas envejecen, y después del 30 de diciembre de 2026 la
  landing de demo queda vacía de próximos. Se acepta: es la semilla de la entrega de la Etapa I, y
  una semilla con fechas relativas haría distintos los datos de cada arranque.
- **Tres consultas por carga** sin búsqueda: son baratas con el índice actual y evitan traer todo
  para filtrar en memoria.
- **Fotos repetidas:** dos eventos del mismo tipo comparten foto. Es aceptable en la demo, y cuando
  llegue la subida de imágenes cada owner tendrá la suya.
- **Publicados sin tipo:** como un publicado no se edita, los eventos anteriores al change que no
  son demo quedan sin tipo. Se muestran con el color de la marca, que es lo que pidió la spec.
- **`ILIKE` sin índice:** suficiente para el volumen de demo; si crece, `pg_trgm`.
