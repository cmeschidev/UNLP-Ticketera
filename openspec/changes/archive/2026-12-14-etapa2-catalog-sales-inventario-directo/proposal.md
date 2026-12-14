## Why

La carga de 1.500 eventos del dataset ampliado midió una degradación localizada: cada
`PUT /api/v1/events/{id}/inventory` de sales re-escanea el listado público completo de catalog
buscando el evento, así que la mediana del PUT crece de 63 ms a 306 ms entre el primer y el
último tramo de 200 (el alta en catalog, en cambio, es plana: 12–27 ms). El endpoint individual
`GET /api/v1/events/{evento_id}` ya existe (commit `86f6809`) pero no trae la configuración de
inventario que sales necesita.

## What Changes

- **Catalog:** `GET /api/v1/events/{evento_id}` suma `inicio_venta`, `moneda` y `sectores`
  (con `asientos_por_fila`), reusando el `SectorOut` existente. Aditivo y compatible: sin
  cambios de ruta, auth, repositorio ni índices (la consulta por PK ya trae los sectores).
- **Sales:** `obtener_configuracion` consulta ese endpoint directamente por id con el token de
  servicio (`catalog:reader`, ya aprovisionado para `svc:sales`), con renovación única ante
  401 vía el `TokenDeServicio` existente, y convierte la respuesta (fechas UTC → hora de
  Argentina) al mismo mapeo que usa el listado. Sin fallback al escaneo paginado.
- **Sin cambios** en el ciclo periódico de reconciliación por listado, en la notificación
  best-effort de catalog, en los ids deterministas de asientos, ni en la idempotencia de la
  conciliación.

## Capabilities

### Modified Capabilities

- `catalog/event-contract`: la consulta individual suma la apertura de venta, la moneda y los
  sectores (configuración de inventario).
- `sales/inventory-sync`: la sincronización individual consulta a catalog por id directamente,
  sin recorrer el listado; la periódica sigue desde el listado público.

## Impact

- **Catalog:** `presentation/api/schemas.py` (campos aditivos en `EventoPublicadoOut`),
  `presentation/api/events.py` (descripción OpenAPI) y tests. Sin migraciones.
- **Sales:** `infrastructure/catalog_client.py` (consulta directa + conversión),
  `container.py` (token de servicio en el cliente, factory async como payments/notifications),
  `presentation/api/app.py` e `inventario.py` (call sites async) y tests.
- **Sin endpoints, DTOs ni lógica de negocio nuevos.** Despliegue conjunto: sales nuevo contra
  catalog anterior daría 404 de ruta interpretado como evento inexistente; por eso ambas
  ramas van juntas.
