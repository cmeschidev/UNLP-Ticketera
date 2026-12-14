# ADR-0005 — Estrategia de recomendación híbrida de eventos

- **Estado:** aceptada
- **Fecha:** 2026-12-13
- **Specs:** [motor](../../openspec/specs/recommendations/engine/spec.md) y [caché](../../openspec/specs/recommendations/cache/spec.md); política operativa en [ADR-0003](0003-estrategia-de-cache.md).

El microservicio `recommendations` recomienda eventos combinando tres familias de señales que
el sistema ya tiene: la **popularidad** (entradas efectivamente vendidas, desde sales), la
**personalización** (historial de compras, preferencias explícitas de localidad/tipos y
visualizaciones de las últimas 24 h, propias) y la **similitud con lo visto** (tipo, localidad,
lugar y organizador). La decisión es implementarlo como un **motor híbrido determinista**:
reglas con ponderaciones centralizadas y normalización por señal disponible, sin machine
learning ni servicios externos. Las alternativas evaluadas fueron el filtrado colaborativo, el
RAG vectorial con LLM y GraphRAG.

## Alternativas consideradas

| Criterio | Filtrado colaborativo | RAG vectorial + LLM | GraphRAG | **Híbrido determinista (elegido)** |
|---|---|---|---|---|
| Cold start (usuario nuevo / sin historial) | Falla: sin interacciones no hay vecinos ni factores. Requiere popularidad como fallback igualmente | Parcial: el LLM razona sin historial, pero inventa afinidades | Falla igual que el colaborativo para usuarios sin aristas | **Nativo**: las preferencias declaradas, la zona y la popularidad son señales de primer nivel |
| Cold start (evento nuevo) | Falla: sin interacciones no existe en el modelo | Lo ubica por su descripción | Lo ubica por sus relaciones declaradas | **Nativo**: puntúa por tipo/zona/organizador/fechas desde el primer día |
| Costo | Entrenamiento/batch periódico + servir factores | Embeddings + LLM por consulta: costo variable por request y por token | Construcción del grafo + embeddings + LLM | **Cero marginal**: aritmética sobre datos ya cacheados; costo fijo conocido |
| Latencia | Baja tras precomputar | Alta y variable (red al proveedor + generación) | Alta (recorrido + LLM) | **Baja con caché disponible**: reutiliza candidatos y agregados; la caída de Redis no tiene un plazo total garantizado |
| Explicabilidad | Baja: «usuarios como vos» sin motivo verificable por evento | Baja: el motivo lo redacta el LLM y puede no corresponderse con los datos | Media: el camino del grafo es auditable, la síntesis no | **Total**: cada motivo es una señal real con su peso (`485 entradas vendidas`, «Tipo que ya compraste») |
| Reproducibilidad | Requiere fijar seed/modelo; reentrena y cambia | Nula: misma entrada, distinta respuesta entre corridas/proveedores | Baja (depende del LLM) | **Total**: mismos datos ⇒ mismo ranking, verificable en tests |
| Complejidad operativa | Pipeline de entrenamiento, versionado de modelos, monitoreo de drift | Proveedor externo, claves, cuotas, contingencia | Grafo + indexador vectorial + LLM | **La de un microservicio más** contra APIs existentes; sin piezas nuevas |
| Dependencias externas | Librerías/ML plataforma | **Proveedor de LLM y de embeddings** (datos de usuarios salen del sistema) | Ídem + base de grafo/vectorial | **Ninguna**: solo PostgreSQL, Redis y las APIs propias |
| Tolerancia a fallos | El modelo envejece si no se reentrena; el fallback es otro sistema | Si el proveedor cae, no hay recomendaciones | Ídem | **Degrada por diseño**: señal ausente se excluye y renormaliza; sales caído avisa y sigue, catalog caído responde 503 o usa el fallback de últimos candidatos con antigüedad máxima |

El filtrado colaborativo, además, no tiene con qué arrancar en este sistema: el historial de
compras es escaso (persona natural compra pocos eventos por año) y las visualizaciones son
efímeras por diseño (24 h). El RAG/GraphRAG resolverían un problema de descubrimiento
semántico sobre descripciones que hoy no es el cuello de botella —la landing ya filtra por
localidad y tipo— a cambio de costo, latencia variable, dependencia externa y motivos no
verificables.

## Decisión

1. **Tres estrategias** con ponderaciones centralizadas en `domain/motor.py` (`Pesos`),
   normalizadas por señal disponible: populares (popularidad 0,70 · localidad 0,20 ·
   proximidad 0,10), recomendados para vos (historial-tipo 0,25 · historial-zona 0,15 ·
   preferencias-tipo 0,15 · popularidad 0,15 · historial-organizador 0,10 · preferencias-zona
   0,10 · vistas-tipo 0,10) y porque viste (tipo 0,40 · localidad 0,25 · lugar 0,20 ·
   organizador 0,15). Las visualizaciones decaen con vida media de 12 h dentro de la ventana
   de 24 h.
2. **Solo APIs autenticadas**: catalog por su listado (token `catalog:reader`) y sales por sus
   contratos internos (`sales:recommendations_reader`). Nunca lectura de bases ajenas. Una
   pasada paginada reutilizada por las tres estrategias y por el perfil; puede haber otra
   pasada global cuando la zona no basta o falta el evento de contexto. La
   ventana hacia atrás llega hasta la compra más antigua (acotada a 365 días) para resolver
   la afinidad de compras viejas sin consultas por evento.
3. **Caché según ADR-0003** (60 s): candidatos compartidos por zona/filtros de la pasada y
   vendidos agregados en Redis; resultados personalizados por (usuario, zona efectiva, tipos
   guardados, contexto, estrategia, límite), invalidados al guardar preferencias o registrar
   una vista nueva. Las respuestas degradadas o parciales **no** se guardan como normales.
   Ante caída de Redis se lee de la fuente; ante caída de catalog se sirve el último barrido
   conocido si tiene ≤ 300 s (venta revalidada contra la hora actual al puntuar).
4. **Resultados parciales explícitos**: `avisos` distingue `sales_no_disponible`,
   `catalogo_parcial`, `candidatos_de_cache` y `populares_fallback_global`.

## Consecuencias

- El ranking es auditable evento por evento y reproducible: los tests fijan perfiles y
  resultados esperados exactos.
- Con datos escasos el motor degrada a popularidad + preferencias declaradas en vez de fallar:
  el cold start es un caso más, no un modo especial.
- Con Redis detenido se verificó fallback funcional, no latencia acotada: 27,56 s para
  obtener HTTP 200 en QA. Ver [validación final](../validacion-recommendations-etapa2.md).
- La calidad está acotada por lo que las APIs exponen: sin atributos de eventos muy viejos
  fuera de la ventana máxima, y con el tope de candidatos sesgando hacia las fechas más
  próximas (el orden de catalog es por fecha de inicio).
- Evaluación offline (`evaluacion_offline.py`, 1.500 eventos × 300 personas sintéticas,
  mapeo de géneros del propio dataset): P@5 0,185 con historial+vistas+preferencias contra
  0,115 solo con preferencias declaradas; Hit@5 0,390 vs 0,287. Medida relativa entre
  configuraciones (las compras simuladas derivan de los gustos que definen lo relevante), no
  precisión absoluta.

## Evoluciones posibles (no implementadas)

- **Señal semántica adicional**: embeddings de nombre/descripción como una señal más del
  «porque viste» (p. ej. similitud coseno artista↔artista), manteniendo el resto determinista
  y auditable. El LLM, si alguna vez entra, explicaría rankings ya calculados, nunca los
  decidiría.
- **Réplicas alimentadas por eventos**: un consumidor de eventos de dominio (Redis
  Streams/outbox, como notifications) mantendría una réplica de candidatos y agregados en el
  schema propio, eliminando el barrido por pedido y permitiendo ventana histórica completa
  sin coste por solicitud. Queda pendiente de alineación con el equipo y no forma parte
  de lo validado: no se declara cumplida la publicación en Streams, el outbox ni el
  versionado de eventos por implementar el motor HTTP.
- **Filtrado colaborativo como cuarta señal**, cuando el volumen de compras por usuario lo
  haga informativo: entraría como señal normalizada más, con su motivo explícito.
