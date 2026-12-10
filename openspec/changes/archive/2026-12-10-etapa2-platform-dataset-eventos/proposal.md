## Why

El stress test (adelantado a la Etapa II) y el sistema de recomendación de la Etapa II necesitan muchos
eventos creíbles, con artistas, lugares, géneros, productoras y clientes con gustos definidos. Hoy
catalog solo tiene los nueve eventos demo de su semilla, y no hay forma de cargar eventos de prueba
por la API. Este change es la **fase 1** de `.scratch/dataset-eventos-ar/spec.md`:

- arma la base del dataset, es decir el modelo, la API de lectura y el ensamblado reproducible;
- cura a mano un conjunto chico de eventos reales;
- agrega el cargador que los crea en catalog por la API, de punta a punta.

Así el simulador y las recomendaciones pueden empezar antes de que exista el dataset masivo. La
fase 2 suma las fuentes reales, la generación sintética de unos 5.000 eventos y las descripciones con
un LLM, sobre las mismas piezas.

Pertenece a la **Etapa II** de `docs/requerimientos.pdf`:

- da el corpus y las personas de referencia para el desafío funcional "Sistema de recomendación"
  (recomendaciones según historial y preferencias);
- da las semillas para las pruebas de rendimiento con y sin caché acordadas en la minuta del
  2026-12-09.

El informe del stress test sigue siendo un entregable de la Etapa III.

## What Changes

- **Paquete nuevo del workspace, `ticketera-eventos-ar`.** No es un servicio: no tiene contenedor ni
  base propia.
- **Modelo SQLite normalizado del dataset:**
  - lugares, con ciudad, provincia, coordenadas, capacidad y tipo de sala;
  - artistas con sus géneros;
  - una taxonomía de dos niveles (categoría y género) con su correspondencia hacia los 6 tipos de
    catalog;
  - productoras ficticias;
  - eventos con sus artistas y sectores (forma y precio);
  - personas sintéticas con gustos;
  - la fuente de cada dato y los metadatos del dataset.
- **Instantáneas curadas a mano,** versionadas como CSV y JSONL:
  - unos 30 eventos en unos 15 lugares reales del AMBA y del interior;
  - unos 25 artistas reales;
  - unas 10 productoras ficticias con perfiles distintos;
  - unas 30 personas;
  - todos los géneros de la taxonomía.

  Fechas, precios y sectores son sintéticos. Las descripciones las escribe una persona.
- **Ensamblado determinista:** un comando arma el SQLite desde las instantáneas sin red. Con las mismas
  instantáneas y la misma semilla da el mismo contenido, y en un mismo entorno el mismo archivo byte
  a byte. El SQLite resultante se versiona en
  el paquete.
- **API Python de lectura,** en modo solo lectura: eventos con filtros básicos, lugares, artistas,
  géneros, productoras, personas, la correspondencia de tipos y los metadatos.
- **Comando de carga `cargar-eventos`,** que crea los eventos en catalog por las APIs públicas:
  - un `event_owner` por productora en identity: registro, asignación del rol por el admin e inicio de
    sesión;
  - creación y publicación de los eventos, con un porcentaje configurable en borrador;
  - corrimiento de fechas en múltiplos de 7 días, con opción de mantener la estacionalidad;
  - factor de ajuste de precios y tope de asientos numerados por evento;
  - concurrencia limitada, sin pasar el límite de inicios de sesión de identity, y renovación de los
    tokens;
  - registro por corrida para reanudar sin duplicar, y resumen final.
- **Sin cambios** en los servicios ni en sus APIs. Tampoco se sirve el dataset por HTTP.

## Capabilities

### New Capabilities

- `platform/event-dataset`: el dataset de eventos de Argentina. Cubre el modelo, las instantáneas, el
  ensamblado reproducible, las reglas de calidad que cumplen sus datos y la API de lectura.
- `platform/event-seeding`: la carga del dataset en el sistema por las APIs de identity y catalog.
  Cubre los owners por productora, la publicación, el corrimiento de fechas, los ajustes de precios y
  numerados, los límites de identity, el registro por corrida y el resumen.

### Modified Capabilities

Ninguna. El paquete nuevo entra al workspace por la regla vigente de `platform/monorepo-workspace`
(miembros detectados automáticamente), sin cambiar sus requisitos.

## Impact

- **Código nuevo:** `packages/ticketera-eventos-ar`, que incluye:
  - el modelo;
  - el ensamblado;
  - las instantáneas;
  - el SQLite;
  - la API de lectura;
  - el cargador;
  - los tests unitarios y de integración.
- **Dependencias:** solo las que el workspace ya usa, como `httpx` para el cargador. SQLite viene con
  Python. Las de la fase 2 (Anthropic, lectura de fuentes) no entran en este change.
- **`uv.lock`:** suma el miembro nuevo.
- **APIs usadas, sin modificarlas:**
  - en identity: `POST /api/v1/auth/register`, `POST /api/v1/auth/login`,
    `POST /api/v1/auth/refresh` y `PUT /api/v1/users/{id}/roles/event_owner`;
  - en catalog: `POST /api/v1/owner/events` y `POST /api/v1/owner/events/{id}/publish`.
- **Documentación:** README del paquete con cómo reconstruir el dataset y cómo cargarlo; entrada en
  `docs/bitacora.md` al archivar.
- **Sin migraciones ni variables de compose:** el cargador se corre a mano contra un entorno levantado.
- **Plan de rollback:** el change es aditivo. Para revertirlo se quita el paquete y su entrada de
  `uv.lock`, sin tocar ningún servicio. Los eventos y owners que se hayan cargado en un entorno de
  prueba se descartan bajándolo con `docker compose down -v`, como cualquier corrida del simulador.
