# Tasks

## 1. Catalog: extender la consulta individual

- [x] 1.1 `EventoPublicadoOut` suma `inicio_venta`, `moneda` y `sectores` (reusando
  `SectorOut`), poblados desde el agregado ya cargado por `obtener_publicado_por_id`.
- [x] 1.2 Descripción OpenAPI de la ruta actualizada; tests unitarios e integración del
  contrato extendido (campos exactos, contenido de sectores, matriz de auth sin cambios).

## 2. Sales: sincronizar por ID directo

- [x] 2.1 `CatalogoHttp.obtener_configuracion` consulta `GET /api/v1/events/{evento_id}` con
  token de servicio (`TokenDeServicio` existente, renovación única ante 401), mapea
  404/5xx/4xx a los errores actuales y convierte UTC→hora de Argentina reusando
  `configuracion_desde_listado`. Sin fallback al listado.
- [x] 2.2 `container.catalogo()` pasa a factory async (patrón payments/notifications) y se
  actualizan los call sites (`inventario.py`, tarea periódica en `app.py`); el ciclo por
  listado no cambia.
- [x] 2.3 Tests unitarios del cliente: una sola petición por id con token, conversión de
  fechas, renovación ante 401, y errores 404/503/inválido.

## 3. Medición comparativa (entorno aislado)

- [x] 3.1 `EXPLAIN ANALYZE` de la consulta por id y de sectores en catalog con 1.500 eventos
  cargados, sin agregar índices.
- [x] 3.2 Repetición de la carga integral de 1.500 en proyecto aislado nuevo (sales activo):
  374,3 s contra 566,3 s con escaneo (−34 %); PUT por tramos de 200 plano (mediana 25–68 ms,
  contra 63 → 306 ms crecientes), GET individual de catalog plano (mediana 4 ms), 1 renovación
  de token ante 401 ejercida con éxito, 0 5xx y 0 avisos no notificados. Correspondencia
  completa Catalog↔Sales (1.500/1.500, con igualdad de identificadores individuales de asiento
  en los 1.550 sectores numerados) e idempotencia por re-corrida (1.500 salteados). `EXPLAIN
  ANALYZE`: PK por id en 0,11 ms y sectores por `evento_id` en 0,58 ms (seq scan sobre ~3.000
  filas): no hace falta índice nuevo. Entorno de prueba dado de baja al terminar.

## 4. Cierre

- [x] 4.1 Suites completas de catalog y sales (923 y 1.270), Ruff global (lint y formato) y
  validación estricta del change, como parte de la validación integral de
  `91e3ced0dbd951380bb48bd4c10584d40aa454f7`.
- [x] 4.2 Archivar el change con su entrada en `docs/bitacora.md`.

El cierre cubre la consulta individual por HTTP. No completa los requisitos de
`catalog/event-contract` sobre Redis Streams, outbox ni versionado incremental;
la consulta individual todavía devuelve `version_evento: 1`.
