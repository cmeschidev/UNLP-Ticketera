# Tasks

## 1. Incremento 1: pares artista–lugar desde el sitemap de Ticketek (platform: `ticketera-eventos-ar`)

- [x] 1.1 Módulo `construccion/pares.py`:
  - descarga del índice `sitemap.xml` siguiendo sus hijos (o un `urlset` directo), sin abrir páginas;
  - extracción pura de pares de dos segmentos con descarte motivado (`seccion`, `sin_par`,
    `slug_invalido`, `duplicado`) y resumen que cuadra (`urls_totales = pares + descartes`);
  - escritura atómica de la instantánea con `url_origen`, sitemap, fuente y fecha de consulta;
  - comando `extraer-pares` (`--url`, `--salida`, `--fecha`): refresca solo esta etapa.
- [x] 1.2 Tests unitarios sin red (`tests/unit/test_construccion_pares.py`), con XML grabado y
  `httpx.MockTransport`: raíz=índice y raíz=urlset, cada motivo de descarte, deduplicado, orden
  estable, contenido exacto de la instantánea, reemplazo atómico, error HTTP sin tocar el archivo
  anterior, y CLI de punta a punta con transporte simulado.
- [x] 1.3 Consulta real controlada al sitemap de Ticketek y volcado de
  `datos/etapas/pares.csv` versionada, con el resumen de la corrida asentado en el README del
  paquete (URLs leídas, pares únicos, descartes por motivo, ejemplos).
- [x] 1.4 Documentar en el README del paquete la etapa de pares (comando, formato, trazabilidad y
  cómo refrescarla) y que las etapas siguientes todavía no existen.

## 2. Resolución de lugares y géneros (incremento 2)

- [x] 2.1 Etapa `lugares`: resolver cada lugar de `pares.csv` contra Wikidata, aceptando solo
  matches inequívocos (filtro de Argentina por P17/coordenadas) y descartando el resto con su
  motivo; capacidad faltante estimada por tipo de sala y marcada. Cliente con espaciado de 1 s,
  reintentos acotados con `Retry-After` y estado JSON reanudable. BA Data queda como complemento
  para el incremento de generación, no implementado acá.
- [x] 2.2 Etapa `artistas`: géneros de Wikidata mapeados a la taxonomía existente, excluidas las
  obras (álbumes/canciones) como candidatas y sin restricción de nacionalidad; el artista sin
  género resoluble se descarta con su motivo y los géneros crudos se conservan.
- [x] 2.3 Tests sin red con respuestas simuladas de la API (resolución, ambigüedad, descartes,
  reintentos, espaciado, estado reanudable, CLI) y prueba real controlada de 50 lugares y 100
  artistas con tasas, coberturas, tiempos y ejemplos asentados en el README del paquete. La
  resolución masiva no se ejecutó.

## 2 bis. Fuentes nacionales SINCA (incremento A)

- [x] Descarga fijada por ID de recurso CKAN (salas de teatro, centros culturales, casas del
  Bicentenario, fiestas y festivales) con crudos preservados byte a byte, `metadatos.json`
  (URL, fecha, licencia CC-BY-4.0, sha256) y refresco independiente por recurso (`--recurso`).
- [x] Normalización sin inventar datos: decodificación UTF-8/latin-1, provincias por código de
  la fuente (verificado contra texto y coordenadas), localidades, coordenadas validadas y
  capacidad tal cual viene (vacía si falta); `asistentes_aprox` histórico, nunca capacidad.
  Dedup por (slug, provincia, coordenadas redondeadas) con el conteo de descartes por motivo.
- [x] Descarga real completa de los 4 recursos y salidas `lugares-fuentes.csv` (2.561) y
  `fiestas.csv` (3.243) en las 24 jurisdicciones, con hashes verificados contra el tamaño
  publicado; tests sin red con CSV grabados en ambas codificaciones.
- [x] Incremento B: cruce con `pares.csv` (SINCA primero, Wikidata como enriquecimiento) y
  re-medición con los mismos 50 candidatos de lugares de la prueba controlada: 11/50 resueltos
  (vs 6/50 solo-Wikidata), 94 consultas externas (vs 125), 9 capacidades reales sobre 11
  resueltos. Sin resolución masiva.
- [x] Incremento C: fiestas como semilla de la generación — etapa `construccion/fiestas.py` que
  mapea temáticas a la taxonomía conservando la clasificación original, separa lo histórico de
  lo sintético por generar, marca `artistas_requeridos` según la naturaleza del evento y no
  interpreta asistentes como capacidad. Incluye el análisis de compatibilidad con el modelo
  SQLite y las reglas de calidad (decisión 8 del design): las incompatibilidades (artistas
  obligatorios en eventos, lugar completo obligatorio, fecha exacta) quedan asentadas para
  resolverlas en la etapa de generación, sin modificar el esquema en este incremento.

## 2 ter. Ajustes previos a la generación (sin tocar el esquema)

- [x] Calidad: se permiten eventos con cero artistas y lugares sintéticos con referencia a la
  semilla y capacidad marcada como estimada (tests de ambas reglas, válidas e inválidas).
- [x] Taxonomía: nueve géneros temáticos nuevos en `generos.csv` (fiesta/carnaval, patronal,
  tradicional, originarios; cultura/aniversario, artistica, gastronomica, productiva, general)
  revisados contra los seis tipos vigentes de Catalog; el carnaval ya no mapea a cuarteto y
  ninguna temática comunitaria se fuerza a un género musical. Limitación asentada en el design.
- [x] Semillas regeneradas: las 3.243 fiestas quedan utilizables (género siempre asignable);
  los 915 meses faltantes se asignan por hash del slug con la distribución observada
  (`mes_fuente=generado-semilla`), con la política de capacidad sintética acotada implementada
  y testeada en `capacidad_sintetica()`. SQLite re-ensamblado (versión de dataset 1.1.0).
- [x] La generación propiamente dicha (sección 3) reutiliza lugar SINCA en la localidad cuando
  existe y recién entonces crea el sintético, sin atribuir recintos por proximidad.

## 3. Generación sintética parametrizable

- [x] 3.0 Fase 0 dirigida: lugares de Ticketek resueltos offline contra el índice SINCA
  (match inequívoco) reutilizando los resueltos por Wikidata ya corridos, y resolución de los
  200 artistas más frecuentes contra Wikidata con el estado reanudable existente (300
  procesados acumulados, 83 resueltos). Pool de pares elegible resultante: 174.
- [x] 3.1 Generador con semilla en `construccion/generacion.py`: objetivo inicial de 1.500
  eventos (parametrizable 100–5.000), muestreo estratificado por provincia con pesos de raíz
  cuadrada y cuotas por fuente 70/30 flexibles con redistribución asentada, ediciones para
  superar el pool sin duplicados exactos, sectores por plantilla según tipo de sala con tope de
  numerados parametrizable (1.500 por defecto) y precios ARS por bandas de clase.
- [x] 3.2 Productoras expandidas a 40 y personas a 300 con la misma semilla, en la salida
  independiente `datos/generado/` (instantáneas + SQLite + reporte con trazabilidad por evento:
  fuente, semilla, lugar y su origen —las asociaciones por proximidad marcadas sintéticas—).
- [x] 3.3 Descripciones por plantillas deterministas (sin LLM ni hechos sobre personas reales),
  dentro del límite de 1.000 caracteres de catalog.
- [x] 3.4 Validación previa al ensamblado con las reglas de calidad completas en cero, doble
  corrida con `eventos.jsonl` byte-idéntico, y compatibilidad con el adaptador del cargador
  verificada por test sobre el dataset generado. Volumen de la primera corrida: 3.004 sectores
  y 755.130 asientos numerados. La carga en los servicios sigue en la sección 4.

## 4. Medición de la carga (validación integral ejecutada)

- [x] 4.1 Validación offline de los 1.500 contra el espejo del contrato de Catalog (0 errores,
  tipos dentro de los seis vigentes) y determinismo completo: doble generación con las
  instantáneas y el SQLite byte-idénticos. Muestra reproducible de 200 (misma estratificación
  del generador: 118 fiestas, 51 pares, 31 curados; 24 provincias; 135 con numerados).
- [x] 4.2 Carga controlada en el proyecto aislado `ticketera-validacion-test` (puertos 18xxx,
  volúmenes propios, payments excluido por puerto fijo) con el cargador existente y **sales
  activo**: 200 publicados, 0 fallidos en 108,3 s (64 s de alta de 39 owners por el limitador
  de logins de identity + 44 s de eventos). Sin degradación progresiva: la mediana de publish
  bajó de 148 ms a 92 ms entre tramos y la de PUT a sales de 125 ms a 65 ms; 0 5xx y 0 avisos
  no notificados. Correspondencia Catalog↔Sales verificada en los 200 (sectores, capacidades y
  conteo de asientos idénticos; disponibilidad mediana 16 ms). Re-corrida idempotente: 200
  salteados, listado invariante. Extrapolación: ~7 min para 1.500 y ~2–3,5 h para 5.000 en
  serie, dominados por el escaneo de listado que sales hace en cada PUT de inventario
  (crece con las páginas) y, una sola vez por corrida, por el alta de owners. Entorno aislado
  dado de baja con `down -v`; el principal no se tocó.
- [x] 4.3 Carga integral de los 1.500 en el mismo proyecto aislado (sales activo): 1.500
  publicados, 0 fallidos, en 566 s (64 s de owners + 502 s de eventos). Degradación localizada
  y medida por tramos de 200: el alta en Catalog es plana (mediana 12–27 ms), pero publish y
  el PUT de sales crecen monótonos con el tamaño del listado (PUT: 63 → 306 ms), porque cada
  aviso re-escanea el listado paginado completo en sales. Correspondencia completa (1.500/1.500,
  3.004 sectores, 755.130 asientos) e idempotencia (1.500 salteados) verificadas; extrapolación
  refinada a 5.000: ~50–70 min en serie con sales activo. Entorno aislado dado de baja.

## 5. Cierre del change

- [x] 5.1 Suite completa del paquete, `ruff check` y `ruff format --check` desde la raíz,
  `openspec validate etapa2-platform-dataset-fuentes --strict`.
- [x] 5.2 Archivar el change con su entrada en `docs/bitacora.md` y actualizar los comentarios de
  `.scratch/dataset-eventos-ar/spec.md` (fase 2 en curso/hecha).
