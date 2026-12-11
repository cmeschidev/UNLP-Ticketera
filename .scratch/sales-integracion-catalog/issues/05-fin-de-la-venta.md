# Fin de la venta

Status: ready-for-agent

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Agregar el fin de la ventana de venta (hoy solo existe `inicio_venta`).

## Por qué lo necesita sales

Cerrar la venta en el momento que decide el owner.

## Qué hace sales mientras tanto

Cierra la venta al inicio del evento.

## Comments
- 2026-12-03: triage. Independiente del contrato: un campo más en el evento, en el formulario del owner y en `GET /api/v1/events`.
