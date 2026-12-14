# Tasks

- [x] 1.1 Correcciones del motor: afinidad histórica > 90 días sin N+1 (ventana al primer
  compra, acotada), tope de candidatos contando solo futuros, cierre de venta 1 h antes,
  decaimiento de vistas (vida media 12 h) y avisos de parcialidad/fallback geográfico.
- [x] 1.2 Caché compartida de candidatos por zona/filtros y de vendidos agregados; caché de
  resultados por (usuario, zona, tipos, contexto, estrategia, límite) con TTL 60 s.
- [x] 1.3 Invalidación por guardado de preferencias y por vista nueva; nunca cachear
  respuestas degradadas o parciales.
- [x] 1.4 Circuit breaker en memoria, timeouts, interruptor por configuración y endpoint
  `GET /api/v1/cache/estadisticas` según ADR-0003; fallback a últimos candidatos (≤ 300 s)
  ante caída de catalog con revalidación de la ventana de venta.
- [x] 1.5 ADR-0005 con la comparación de alternativas (colaborativo, RAG+LLM, GraphRAG,
  híbrido determinista).
- [x] 1.6 Evaluación offline repetida con el mapeo de géneros del dataset
  (`generos.csv` → `tipo_catalog`) y vistas con timestamp.
- [x] 1.7 Tests de caché, invalidación, aislamiento entre usuarios, expiración, estadísticas
  y fallos parciales (unitarios, de contrato y de integración con Redis real).
- [x] 1.8 OpenSpec y README actualizados.
