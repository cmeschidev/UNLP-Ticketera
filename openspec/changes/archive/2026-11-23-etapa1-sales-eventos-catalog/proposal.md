# Proposal

## Why

Sales solo vende su evento demo (`900001`), porque espera de catalog un contrato que no existe
(`GET /api/v1/events/{id}/sales-configuration` con asientos y el aviso `PUT .../inventory`). Catalog
ya publica sus eventos en el listado público `GET /api/v1/events`, con sectores, tipo, capacidad y
precio, y desde `etapa1-sales-ids-catalog` sales acepta sus ids de texto. Es la Etapa 2 del plan de
`.scratch/sales-integracion-catalog/spec.md`: vender los eventos reales del catálogo sin esperar
el contrato definitivo.

**Etapa:** I (Core) de `docs/requerimientos.pdf`. Cubre la compra de entradas numeradas y por zona
de los eventos que el event owner publica en catalog.

## What Changes

- Sales sincroniza periódicamente (al arrancar y cada `CATALOG_SYNC_INTERVALO_SEGUNDOS`, 60 por
  defecto) todos los eventos del listado público de catalog, recorriendo todas sus páginas, sin
  token. Cada evento se aplica con las reglas actuales: todo o nada, serializado por evento y con
  la configuración comercial inmutable una vez sincronizado.
- Sales completa de forma **provisoria** los datos que el listado no trae, hasta que catalog los
  publique (Etapa 3):
  - inicio del evento: `fecha_inicio` + `hora_inicio` en hora de Argentina (UTC−3);
  - fin del evento: inicio + `SALES_DURACION_EVENTO_HORAS` (3 por defecto);
  - ventana de venta: desde `inicio_venta` hasta el inicio del evento;
  - asientos de un sector numerado: generados desde la capacidad, en filas de 10 (A1..A10,
    B1..B10, ...), con ids estables derivados del sector;
  - owner: `SALES_OWNER_PROVISORIO_ID`, porque el listado no expone `owner_id`.
- Un evento sincronizado que deja de aparecer en el listado pasa a `SUSPENDIDO` (deja de venderse)
  sin borrar reservas, órdenes ni tickets; si vuelve a aparecer, vuelve a `HABILITADO`.
- `PUT /api/v1/events/{event_id}/inventory` se conserva como "sincronizá ya" de un evento: busca el
  evento en el listado y aplica la misma sincronización. Sigue exigiendo el rol `sales:inventario`.
- **BREAKING** Se quitan el evento demo, `SALES_DEMO_SEED` y `SALES_DEMO_OWNER_ID`. El evento demo
  existente en una base local queda `SUSPENDIDO` por la regla anterior, con sus compras intactas.
- Un cambio comercial (sectores, capacidad, precio) en un evento ya sincronizado no se aplica: el
  evento sigue como estaba y la sincronización periódica registra un aviso.
- README "Cómo levantar y verificar" pasa a usar el evento `e-1` de catalog.

Fuera de alcance: el contrato definitivo con catalog y reemplazar los datos provisorios (Etapa 3,
`etapa1-sales-contrato-catalog`), los cambios comerciales permitidos (issue 09 de catalog) y las
devoluciones de un evento cancelado (Etapa III).

## Capabilities

### New Capabilities
<!-- Ninguna: la sincronización pertenece a la capability existente. -->

### Modified Capabilities
- `sales/inventory-sync`: la fuente pasa a ser el listado público de catalog, con sincronización
  periódica, datos provisorios, owner provisorio y suspensión de los eventos que dejan de
  publicarse; la notificación se vuelve "sincronizá ya"; se quita el evento demo.
- `sales/availability`: los escenarios del evento demo pasan a un evento sincronizado de catalog.
- `sales/reservations`: ídem.
- `sales/tickets`: ídem en "Mis entradas".

## Impact

- **Código:** `services/sales/`: cliente nuevo del listado de catalog (reemplaza el de
  `sales-configuration`), mapeo con datos provisorios en el dominio, caso de uso de sincronización
  periódica, tarea en el `lifespan`, endpoint `PUT .../inventory`, settings, y se borran el evento
  demo y su siembra.
- **Datos:** sin migración de esquema. El evento demo de una base existente queda `SUSPENDIDO`.
- **API:** `PUT /api/v1/events/{event_id}/inventory` mantiene su contrato; `GET .../availability` y
  las reservas no cambian.
- **Otros servicios:** catalog (sync HTTP, listado público, sin token). Payments recibe el owner
  provisorio hasta que catalog exponga el owner real.
- **Infraestructura:** variables nuevas `CATALOG_SYNC_INTERVALO_SEGUNDOS`,
  `SALES_DURACION_EVENTO_HORAS` y `SALES_OWNER_PROVISORIO_ID`; se quitan `SALES_DEMO_SEED` y
  `SALES_DEMO_OWNER_ID` (compose, `.env.example`, README). Sales pasa a depender de catalog en el
  arranque solo de forma blanda: si catalog no responde, la tarea reintenta.

## Rollback

- Revertir los commits del change. Sin migración de esquema, no hay downgrade.
- Los eventos de catalog ya sincronizados quedan en la base; con el código anterior se pueden
  consultar pero la venta sigue igual. El evento demo vuelve a `HABILITADO` con la siembra anterior
  solo si se borra su fila (la siembra no pisa un evento existente); si no, se reactiva con un
  `UPDATE estado_venta_evento SET estado = 'HABILITADO' WHERE evento_id = '900001'`.
