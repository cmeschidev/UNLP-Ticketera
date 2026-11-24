# Estados del evento

Status: needs-triage

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Modelar y exponer los estados cancelado, suspendido y despublicado (hoy el listado solo trae publicados).

## Por qué lo necesita sales

Detener la venta de un evento suspendido o cancelado y, en la Etapa III, iniciar las devoluciones.

## Qué hace sales mientras tanto

Si un evento deja de aparecer en el listado, detiene su venta sin borrar reservas ni tickets.

## Comments
