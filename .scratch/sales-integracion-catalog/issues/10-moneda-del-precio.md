# Moneda del precio

Status: done

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Hacer explícita la moneda de `precio` y `precio_desde` (campo `moneda` o una convención documentada).

## Por qué lo necesita sales

Sales y payments cobran en ARS; un precio en otra moneda se cobraría mal.

## Qué hace sales mientras tanto

Asume ARS.

## Comments
- 2026-12-03: triage. Chico: documentar ARS como convención en el contrato de `GET /api/v1/events` o sumar el campo `moneda`.
- 2026-12-04: estado `done`: el listado trae `moneda`, siempre `ARS` (`etapa1-catalog-owner-moneda`), y sales saltea un evento con otra moneda (`etapa1-sales-owner-catalog`).
