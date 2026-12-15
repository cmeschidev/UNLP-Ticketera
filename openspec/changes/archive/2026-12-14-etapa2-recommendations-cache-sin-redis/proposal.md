# Proposal

## Why

Con Redis caído, `GET /api/v1/recommendations` tardó 27,56 s en una medición y otra solicitud llegó al
timeout de 22 s. La decisión Q3 del cierre de la Etapa II pide que, sin Redis, recommendations
responda en menos de 2 s. Hoy la caché de recommendations (`etapa2-recommendations-cache`) tiene
timeouts de socket cortos, pero:

- El timeout del socket no cubre la resolución del nombre `redis`: con el contenedor detenido, cada
  operación puede tardar segundos (lo mismo que se midió en sales, ver el issue 02 de
  `.scratch/estrategia-de-cache`).
- El contador de estadísticas hace un `INCR` en Redis en cada lectura, aunque el breaker esté abierto.
- `ProveedorConCache` y `VentasConCache` llaman a Redis sin salir del event loop: mientras Redis no
  responde, el servicio no atiende otras solicitudes y los tiempos se suman.

Pertenece a la **Etapa II** de `docs/requerimientos.pdf`: estrategias de caché y su comportamiento
degradado, que después se comparan en el stress test.

## What Changes

- Cada operación contra Redis corre con un **plazo total** (`RECOMMENDATIONS_CACHE_TIMEOUT_SEGUNDOS`,
  0,5 s), resolución del nombre incluida, en un pool propio y acotado de hilos, como sales.
- El breaker en memoria pasa a ser un **corte con una sola prueba**: abierto, nadie toca Redis; a los
  10 s una sola operación prueba.
- La lectura y su contador viajan juntos (un script de Lua: `GET` + `INCR`), y no hay `INCR` aparte.
- Las **escrituras** de la caché corren en segundo plano, sin que la solicitud las espere; sin lugar
  libre en el pool se descartan.
- Las lecturas desde `ProveedorConCache` y `VentasConCache` corren fuera del event loop.
- Sin cambios de contrato HTTP, de claves ni de variables de entorno.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `recommendations/cache`: el requisito de la caché compartida fija el plazo total por operación y el
  tiempo de respuesta con Redis caído.

## Impact

- `services/recommendations/recommendations/infrastructure/cache.py` y sus tests.
- Sin migraciones ni cambios en `docker-compose.yml`.
- **Rollback**: revertir el commit; el comportamiento anterior vuelve sin tocar datos. Como
  alternativa inmediata, `RECOMMENDATIONS_CACHE_HABILITADA=false` deja de usar Redis.
