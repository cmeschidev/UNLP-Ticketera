## Why

La fase 1 del dataset (`etapa2-platform-dataset-eventos`, archivada) dejó el modelo, la API de
lectura, el ensamblado reproducible, el cargador por API y un contenido curado de 31 eventos. La
fase 2, prevista en `.scratch/dataset-eventos-ar/spec.md` y en la minuta de Etapa II del 2026-12-09
(punto 3: integración con fuentes externas), suma las fuentes reales: pares artista–lugar desde el
sitemap de Ticketek, atributos de Wikidata y datos abiertos, y la generación sintética de eventos
hasta una cantidad objetivo inicial de 1.500, parametrizable hasta 5.000.

Este change implementa el **primer incremento**: la obtención y extracción de pares artista–lugar
desde el sitemap de Ticketek, con su instantánea persistente y trazabilidad. Los incrementos de
resolución (Wikidata/BA Data), generación sintética, descripciones por plantillas deterministas y
la medición de la carga con 200 eventos quedan como tareas siguientes del mismo change.

## What Changes

- **Constructor por etapas, desacoplado del ensamblado.** Cada etapa lee su fuente una sola vez y
  escribe una instantánea CSV versionada; el ensamblado determinista del SQLite no cambia.
- **Incremento 1 (este PR): pares desde el sitemap de Ticketek.**
  - Sigue el índice `sitemap.xml` y sus sitemaps hijos; no abre páginas del sitio.
  - Extrae los pares de dos segmentos `<artista>/<lugar>`, descarta con motivo registrado las
    secciones del sitio, las profundidades distintas de dos, los slugs inválidos y los duplicados.
  - Persiste `datos/etapas/pares.csv` con `url_origen`, sitemap de procedencia, fuente y fecha de
    consulta por fila; la escritura es atómica y el refresco reemplaza solo esta instantánea.
  - Tests sin red: XML grabado y transporte simulado.
- **Incremento 2 (también implementado): resolución contra Wikidata.**
  - Lugares: aceptación solo si un único candidato supera el filtro de Argentina; ubicación,
    tipo de sala y capacidad real o estimada marcada. Artistas: aceptación solo si un único
    resultado no-obra tiene género mapeable a la taxonomía, sin restricción de nacionalidad.
  - Cliente con espaciado de 1 s, reintentos acotados ante 429/5xx y estado reanudable por
    candidato; instantáneas `lugares.csv` y `artistas.csv` con estado y motivo por candidato.
  - Prueba real controlada (50 lugares, 100 artistas) con tasas asentadas en el README del
    paquete; la resolución masiva no se ejecutó.
- **Incrementos A y B (también implementados): fuentes nacionales del SINCA y cruce.**
  - Descarga fijada por recurso CKAN con crudos preservados y procedencia (CC-BY-4.0), y
    normalización sin inventar datos (incremento A).
  - Resolución de lugares con el SINCA primero y Wikidata como complemento (incremento B):
    en la misma muestra controlada sube de 6/50 a 11/50 resueltos, con menos consultas externas.
- **Incremento C (también implementado): semillas de fiestas del SINCA.**
  - Mapeo de temáticas a la taxonomía conservando la clasificación original, con separación
    explícita entre datos históricos reales y atributos sintéticos por generar; los asistentes
    históricos nunca se interpretan como capacidad y no se exige artista donde la naturaleza
    del evento no lo requiere. Las incompatibilidades con el modelo vigente quedan asentadas
    para la etapa de generación, sin modificar el esquema todavía.
- **Incremento de generación (también implementado):** fase 0 dirigida (lugares inequívocos
  offline contra el SINCA + 200 artistas más frecuentes contra Wikidata) y generador
  reproducible (`generar-eventos`) con objetivo inicial de 1.500 eventos parametrizable hasta
  5.000, muestreo estratificado 70/30 flexible entre fiestas y pares, sectores por plantilla
  con tope de numerados y descripciones por plantillas. Salida independiente en
  `datos/generado/` con reporte de trazabilidad; la cuota de pares no alcanzada (pool elegible
  174) quedó asentada sin forzar datos.
- **Incrementos siguientes (tareas del change, todavía no implementadas):**
  - Medición de la carga con 200 eventos antes de decidir cualquier ajuste operativo.
- **Sin cambios en los servicios.** No se modifican catalog, sales ni identity, ni sus contratos.
  La carga sigue usando el comando `cargar-eventos` de la fase 1.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `platform/event-dataset`: se agregan los requisitos del constructor por etapas — extracción de
  pares artista–lugar desde el sitemap de Ticketek con descartes motivados, instantáneas de etapa
  persistentes con trazabilidad de origen y refresco independiente por etapa.

## Impact

- **Código nuevo:** `packages/ticketera-eventos-ar/src/ticketera_eventos_ar/construccion/` (solo el
  módulo de pares en este incremento), un script `extraer-pares` y sus tests en
  `tests/unit/test_construccion_pares.py`.
- **Datos:** instantánea nueva `datos/etapas/pares.csv`, generada con una consulta real controlada
  al sitemap público (el `robots.txt` de Ticketek permite `Allow: /` y declara ese sitemap).
- **Dependencias:** ninguna nueva; el constructor usa el `httpx` que el paquete ya declara para el
  cargador. Sin claves de API: la consulta al sitemap es anónima.
- **Servicios:** sin cambios. El SQLite y las instantáneas de la fase 1 no se tocan en este
  incremento.
- **Rollback:** quitar el módulo `construccion`, el script y la instantánea; nada más depende de
  ellos todavía.
