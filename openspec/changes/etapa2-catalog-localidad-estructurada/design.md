## Context

Diseño aprobado del microservicio `recommendations` (Etapa II, híbrido determinista): popularidad
por entradas vendidas en la zona elegida, personalización por historial, «porque viste» con
actividad de 24 h y preferencias explícitas de localidad/tipos; ponderaciones normalizadas por
señal disponible y tres estrategias de respuesta (populares en tu zona, recomendados para vos,
porque viste). El servicio será dueño de preferencias y visualizaciones y consumirá Catalog y
Sales por API. Este change implementa **solo su primer incremento**: la localidad estructurada
en Catalog, sin el servicio, sin Sales y sin caché (ADR-0003 sigue su propio curso en paralelo).

Hoy la localidad vive mezclada en `direccion` (texto): en los eventos del dataset el adaptador
arma `calle, ciudad, provincia`, pero un organizador puede escribir cualquier cosa y la semilla
demo ni siquiera trae dirección completa. Filtrar o recomendar por zona sobre ese texto es
frágil, así que la localidad pasa a ser dato.

## Decisions

### 1. Columnas opcionales `ciudad`/`provincia`, sin tocar `lugar` ni `direccion`

`Evento.ciudad` y `Evento.provincia` (≤100 caracteres, vacío ⇒ `None`), en dominio, modelo,
schemas (salida pública, de gestión y entre servicios) y gestión (entrada opcional). Aditivo:
ningún cliente vigente se rompe y un evento sin localidad sigue siendo válido en todo el
circuito (publicación, listado, sincronización).

### 2. Backfill conservador desde `direccion`

La migración completa solo cuando el último segmento de `direccion` (separado por `, `) es una
provincia conocida de la lista INDEC y el penúltimo calza en ≤100 caracteres: ahí
`provincia`=último segmento, `ciudad`=penúltimo. Todo lo demás queda nulo. No se infiere la
localidad por coordenadas ni por el nombre del lugar: preferimos huecos honestos a datos
inventados (las recomendaciones tratan el nulo como neutro).

### 3. Filtros `provincia`, `ciudad` y `tipo` en el listado público

Misma maquinaria que `q`/`desde`/`hasta`: `FiltroEventos` extendido, validación en el caso de
uso (longitudes) y en FastAPI (`tipo` como enum ⇒ 422 si no es de los seis), comparación
normalizada sin distinguir mayúsculas en SQL para provincia/ciudad. Sin índices nuevos: los
existentes (`publicado, fecha_inicio, id`) ordenan y la tabla es chica; un índice por
provincia se evalúa con datos si el listado filtrado se vuelve camino caliente.

### 4. El cargador manda la estructura que ya tiene

El adaptador del paquete dataset suma `ciudad`/`provincia` desde el lugar del evento (ya
estructurados en el SQLite del dataset). Como el campo es opcional en la API, cargadores viejos
y eventos viejos siguen funcionando, y la carga nueva deja la localidad lista para filtrar.

## Out of Scope

- El microservicio `recommendations` (persistencia, motor, endpoints) y sus endpoints internos
  en Sales: incrementos siguientes del diseño aprobado.
- La caché de Catalog/Sales (ADR-0003): en desarrollo paralelo, no se toca.
- Geocodificación o autocompletado de localidad en el formulario: texto libre validado por
  longitud, sin catálogo cerrado de localidades (las provincias son texto; la validación contra
  la lista INDEC se hace solo en el backfill, no al cargar, para no rechazar datos orgánicos).

## Risks / Trade-offs

- **Backfill ambiguo en direcciones con comas internas:** mitigado exigiendo que el último
  segmento sea provincia conocida y el penúltimo calze; una dirección callejera con comas y una
  provincia al final sigue dando la ciudad correcta solo en el formato del dataset.
- **Valores orgánicos con distinta ortografía** («Cordoba» sin tilde): el filtro compara sin
  distinguir mayúsculas pero no quita tildes; la UI y el cargador traen los nombres oficiales.
  Queda como limitación documentada, no se fuerza normalización silenciosa al guardar.
