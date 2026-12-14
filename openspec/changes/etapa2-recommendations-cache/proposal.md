## Why

El motor (incremento 4) recalcula todo por pedido: una pasada paginada a catalog y los
agregados de sales por solicitud. Antes de la interfaz conviene cerrar las correcciones del
motor y sumar la caché pedida por el ADR-0003, que anticipó este servicio («cuando se
agreguen [las recomendaciones], van en esta misma caché»).

## What Changes

### Correcciones previas del motor

- La afinidad de compras anteriores a 90 días se resuelve estirando la ventana de la pasada
  hasta la compra más antigua (acotada a 365 días): una pasada más grande, sin consultas
  por evento comprado.
- El tope de 500 candidatos cuenta solo eventos futuros (los pasados del perfil no lo
  consumen), eliminando el sesgo hacia atrás del corte anterior.
- La venta cierra 1 hora antes del inicio (misma regla que sales): elegible solo si
  `inicio_venta ≤ ahora < inicio − 1 h`.
- Los resultados parciales son explícitos en `avisos`: `catalogo_parcial`,
  `candidatos_de_cache` y `populares_fallback_global` (cuando no hay eventos en la zona
  elegida y populares cae a la lista global).
- Las visualizaciones decaen dentro de la ventana de 24 h (vida media 12 h) en «recomendados
  para vos» y como peso de semilla en «porque viste».
- La evaluación offline mapea los géneros `fiesta/*` y `cultura/*` con la correspondencia
  que ya usa el dataset (`generos.csv` → `tipo_catalog`), sin mapeo ad hoc.

### Caché (ADR-0003, solo en recommendations)

- Candidatos compartidos por zona y filtros de la pasada, reutilizables entre usuarios;
  agregados de vendidos reutilizados entre solicitudes (el historial personal no se cachea).
- Resultados personalizados por (usuario, zona efectiva, tipos guardados, contexto,
  estrategia, límite), TTL inicial de 60 s, invalidados al guardar preferencias o registrar
  una vista nueva. Las respuestas degradadas o parciales no se guardan como normales.
- Circuit breaker en memoria (5 fallos ⇒ 10 s sin consultar Redis), timeouts de 0,5 s/0,2 s,
  interruptor `RECOMMENDATIONS_CACHE_HABILITADA` y endpoint
  `GET /api/v1/cache/estadisticas` con el formato común del ADR-0003.
- Ante caída de Redis se continúa con las fuentes; ante caída de catalog se sirve el último
  barrido conocido si tiene ≤ 300 s, revalidando la ventana de venta al puntuar.

### Decisión de arquitectura

- ADR-0005 «Estrategia de recomendación híbrida de eventos»: compara filtrado colaborativo,
  RAG vectorial con LLM, GraphRAG y el híbrido determinista implementado.
