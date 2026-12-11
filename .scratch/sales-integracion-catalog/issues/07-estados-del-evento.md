# Estados del evento

Status: blocked

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Modelar y exponer los estados cancelado, suspendido y despublicado (hoy el listado solo trae publicados).

## Por qué lo necesita sales

Detener la venta de un evento suspendido o cancelado y, en la Etapa III, iniciar las devoluciones.

## Qué hace sales mientras tanto

Si un evento deja de aparecer en el listado, detiene su venta sin borrar reservas ni tickets.

## Comments
- 2026-12-03: triage. La cancelación y la reprogramación están en `etapa1-catalog-contrato-eventos`; las devoluciones son de la Etapa III.
- 2026-12-03: estado `ready-for-agent` para la Etapa II: el contrato se pasó a la Etapa II y se renombró a `etapa2-catalog-contrato-eventos`, que cubre la cancelación y la reprogramación.
- 2026-12-10: estado `blocked`. Por decisión del equipo, la cancelación, la suspensión y la reprogramación pasan a la Etapa III (minuta del 2026-12-09); se retoma con el change de ciclo de vida de esa etapa.
