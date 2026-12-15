## Why

El microservicio `recommendations` ya persiste preferencias y visualizaciones (incremento 3),
y catalog/sales ya exponen los contratos que el motor necesita (incrementos 1 y 2). Falta el
motor mismo: probabilidades deterministas y explicables, sin ML ni bases ajenas.

## What Changes

- `GET /api/v1/recommendations` devuelve tres estrategias (`populares_en_tu_zona`,
  `recomendados_para_vos`, `porque_viste`), cada una con puntaje normalizado [0,1] y motivos
  respaldados por señales reales. Anónimo responde (cold start); con sesión personaliza.
- Consumo por API: catalog (listado paginado, una pasada por pedido, con token de servicio
  `catalog:reader`) y sales (historial y vendidos por evento, rol
  `sales:recommendations_reader`). Nunca lectura directa de bases ajenas.
- Ponderaciones centralizadas en `domain/motor.py` (`Pesos`), normalizadas por señal
  disponible: la señal ausente se excluye y renormaliza el resto.
- Exclusiones: eventos pasados, venta aún no abierta, eventos ya comprados; el evento de
  contexto se excluye de «porque viste». Los eventos de hoy con inicio futuro y venta abierta
  sí entran. Desempate determinista (puntaje, inicio, nombre, id).
- Degradación: si sales falla, responde sin historial/popularidad y con
  `avisos: ["sales_no_disponible"]`; si catalog falla, 503.
- Obtención de candidatos abstraída en `ProveedorDeCandidatos` (el incremento de caché se
  apoyará ahí) y sin consultas N+1: una pasada a catalog reutilizada por las tres estrategias
  y por el perfil (la ventana trae también eventos recientes pasados para resolver compras y
  vistas contra el mismo mapa).
- Evaluación offline reproducible (`evaluacion_offline.py`) sobre el dataset de 1.500 eventos
  y las 300 personas sintéticas, separando afinidad con preferencias declaradas de
  comportamiento de compra simulado.

## Fuera de alcance

Redis y la caché de candidatos/resultados (incremento siguiente), la interfaz, ML y cualquier
infraestructura nueva (Cassandra/Streams/outbox).
