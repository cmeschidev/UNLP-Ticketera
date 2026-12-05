# Proposal

## Why

Sales le pasa a payments el owner de cada venta para que liquide el dinero, pero el listado de
catalog no expone `owner_id` y los eventos demo pertenecen a owners inventados (`o-1` a `o-9`). Por
eso sales usa un owner provisorio para todos los eventos y el dinero no llega al organizador real.
Además, el contrato no dice en qué moneda están los precios. Resuelve los issues 02 y 10 de
`.scratch/sales-integracion-catalog`.

## What Changes

- `GET /api/v1/events` suma `owner_id` (el `sub` del organizador en identity) y `moneda`, que es
  siempre `ARS`. Cambio aditivo: los clientes actuales siguen funcionando.
- Migración: los nueve eventos demo pasan al organizador demo de identity
  (`00000000-0000-4000-8000-000000000101`), solo si todavía tienen su owner inventado. El downgrade
  los devuelve.
- La API de gestión no cambia: ya expone `owner_id` y no suma `moneda`.

## Etapa y requisitos

Etapa I. Depende de `etapa1-identity-ids-demo`, que fija el id del organizador demo. Sales lo
aprovecha en `etapa1-sales-owner-catalog`.

## Capabilities

### Modified Capabilities
- `catalog/event-catalog`: owner de los eventos demo, y `owner_id` y `moneda` en el listado.

## Impact

- `EventoOut` (y la exclusión en `EventoGestionOut`), una migración de Alembic y sus tests.
- Con los datos demo, `owner@ticketera.local` ve los nueve eventos demo en "Mis eventos".
