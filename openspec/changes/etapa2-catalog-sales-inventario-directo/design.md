## Context

Mediciones con 1.500 eventos (proyecto aislado, sales activo): el alta en catalog es plana por
tramos de 200 (mediana 12–27 ms) mientras el `PUT /inventory` de sales crece de 63 a 306 ms y
el publish (que espera el aviso) de 92 a 331 ms. La causa es única:
`CatalogoHttp.obtener_configuracion` descarga **todas** las páginas del listado público
(`size=100`) y busca el id en memoria, en cada notificación.

El endpoint individual de catalog ya resuelve por PK y ya carga los sectores en el agregado;
solo le faltan `inicio_venta` y los sectores para que sales pueda sincronizar desde ahí.

## Decision

Extender aditivamente `GET /api/v1/events/{evento_id}` y que sales lo consuma directamente:

1. **Catalog** agrega `inicio_venta`, `moneda` (ARS) y `sectores` (reusando `SectorOut`,
   incluido `asientos_por_fila`) a `EventoPublicadoOut`. Sin endpoint nuevo, sin repo nuevo,
   sin índices nuevos: PK de `evento.id` y carga de sectores existente.
2. **Sales** reemplaza el escaneo por una consulta directa con su token de servicio
   (`catalog:reader`, ya aprovisionado), reutilizando el `TokenDeServicio` sincrónico de
   payments (renovación única ante 401; el `ServiceAuth` de ticketera-auth es solo async y el
   cliente de sales es sincrónico). La respuesta se convierte al mismo ítem que consume
   `configuracion_desde_listado`, así el dominio, la conciliación idempotente y los ids
   deterministas de asientos no cambian.
3. **Sin fallback:** ante un 404 de evento se responde 404 como hoy. Un catalog anterior sin
   el endpoint daría el mismo 404 de ruta, por lo que el despliegue debe ser conjunto; a cambio
   se elimina el escaneo también en el camino de error.
4. El ciclo periódico sigue leyendo el listado público completo (sin token), que es la
   reconciliación del universo y la detección de despublicaciones.

## Alternatives considered

- **Endpoint específico de inventario (`/sales-configuration`):** duplicaría ruta, auth, caso
  de uso y consulta para devolver lo mismo. Se justifica solo si el contrato individual debiera
  permanecer mínimo; ningún consumidor actual valida campos exactos (sales parsea el JSON a
  mano e ignora extras).
- **Índice nuevo en `sector.evento_id`:** innecesario hoy (miles de filas; la medición incluye
  `EXPLAIN ANALYZE` de ambas consultas para decidirlo con datos si a 5.000 hiciera falta).

## Resultado de la medición (misma carga de 1.500, entorno aislado)

Con el cliente directo: 374,3 s totales contra 566,3 s con escaneo (−34 %). El `PUT` de
inventory por tramos de 200 quedó **plano** (mediana 25–68 ms, sin tendencia; antes
63 → 306 ms), el `GET` individual de catalog respondió con mediana de 4 ms en todos los
tramos, hubo exactamente una renovación de token ante 401 (la reintento único funcionó) y
cero errores. La correspondencia fue completa e idéntica a la corrida anterior, incluidos los
identificadores individuales de asiento. `EXPLAIN ANALYZE` en catalog: PK por id en 0,11 ms;
sectores por `evento_id` con seq scan de 0,58 ms sobre ~3.000 filas — sin índice nuevo.

## Verification

- Suites unitarias de catalog y sales.
- Integración de catalog (contrato extendido) y de sales (PUT inventory de punta a punta).
- Medición comparativa aislada con los mismos 1.500 eventos: se espera PUT plano por tramos
  (~30–60 ms todos), publish plano y correspondencia completa Catalog↔Sales idéntica a la
  corrida anterior, incluida la igualdad de identificadores individuales de asientos.
