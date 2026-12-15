# Proposal

## Why

El ADR-0003 define la caché del listado público de eventos en catalog (issue 02 de
`.scratch/estrategia-de-cache`), pero nunca se implementó: `ListarEventos` va siempre a la base y
`CATALOG_CACHE_HABILITADA`, que el compose ya le pasa, no la lee nadie. La decisión Q2 del cierre de
la Etapa II la vuelve obligatoria antes de cerrar: el listado es la lectura más repetida durante una
venta (landing, `GET /api/v1/events` y el polling de sales) y el stress test compara corridas con y
sin caché.

Pertenece a la **Etapa II** de `docs/requerimientos.pdf`: estrategias de caché (qué, dónde,
invalidación y TTL) que después se miden en el stress test.

## What Changes

- `ListarEventos` lee primero de Redis (`catalog:cache:eventos:v<N>:<parámetros>`, TTL 60 s) y, si no
  está, consulta la base y guarda la página en segundo plano.
- La **versión del catálogo** `N` vive en Redis y `PublicarEvento` la sube después del commit y antes
  de avisar a sales. Si falla, se ignora: el TTL corrige.
- `GET /api/v1/events` responde `Cache-Control: public, max-age=10`. `GET /api/v1/events/{id}` no se
  cachea.
- Base de la caché como en sales: plazo total por operación (`CACHE_TIMEOUT_SEGUNDOS`, 0,5 s,
  resolución del nombre incluida), corte en memoria con una sola prueba, contadores
  `catalog:cache:stats:listado:aciertos|fallos` en el mismo viaje de la lectura y errores en memoria.
- `CATALOG_CACHE_HABILITADA` (encendida por defecto) con aviso al arrancar si está apagada.
- `GET /api/v1/cache/estadisticas` con el formato común del ADR-0003, para `admin`, `catalog:admin` o
  un token de servicio con `catalog:stats_reader`.

## Capabilities

### New Capabilities

- `catalog/listing-cache`: caché del listado público, su invalidación por versión, su degradación sin
  Redis y sus estadísticas.

### Modified Capabilities

Ninguna: el contrato del listado no cambia, salvo el header `Cache-Control`.

## Impact

- `services/catalog`: `application/use_cases.py`, `infrastructure/cache_listado.py` (nuevo),
  `settings.py`, `container.py`, `presentation/api/events.py`, `owner_events.py`, `cache_stats.py`
  (nuevo), `app.py`, la landing y la página del owner, README y tests.
- Sin migraciones. El compose ya pasa `CATALOG_CACHE_HABILITADA` y `CACHE_TIMEOUT_SEGUNDOS`.
- **Rollback**: `CATALOG_CACHE_HABILITADA=false` deja de usar Redis sin desplegar nada; si no,
  revertir el commit. Las claves `catalog:cache:*` vencen solas a los 60 s.
