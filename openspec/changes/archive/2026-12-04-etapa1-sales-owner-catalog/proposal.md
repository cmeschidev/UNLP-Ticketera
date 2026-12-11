# Proposal

## Why

Sales manda a payments el owner de cada venta, y payments le liquida el dinero a ese owner. Como el
listado de catalog no traía `owner_id`, sales usaba un owner provisorio para todos los eventos y el
dinero no llegaba al organizador real. Con `etapa1-catalog-owner-moneda`, el listado trae `owner_id`
y `moneda`. Cierra, del lado de sales, los issues 02 y 10 de `.scratch/sales-integracion-catalog`.

## What Changes

- El owner de un evento sincronizado es el `owner_id` del listado. `SALES_OWNER_PROVISORIO_ID` queda
  como respaldo para un catalog que no lo traiga.
- Un evento ya sincronizado con el owner provisorio pasa al owner real en el ciclo siguiente: el
  inventario ya trata un cambio de owner como actualización. Las compras hechas antes conservan el
  owner con el que se cobraron.
- Un evento con `moneda` distinta de `ARS` se saltea como inválido; sin `moneda`, se asume `ARS`.
- Sin cambios de esquema ni de API.

## Etapa y requisitos

Etapa I. Depende de `etapa1-catalog-owner-moneda` y de `etapa1-identity-ids-demo`.

## Capabilities

### Modified Capabilities
- `sales/inventory-sync`: owner y moneda tomados del listado.

## Impact

- `sales/domain/listado.py` y sus tests; README, `.env.example` y `docs/sales/modelo-de-datos.md`.
