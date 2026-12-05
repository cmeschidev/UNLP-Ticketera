# Fin del evento

Status: ready-for-agent

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Agregar la fecha y hora de fin del evento (el contrato la llama `fin`) al modelo y a la API.

## Por qué lo necesita sales

Payments la recibe como `fin_evento` para calcular cuándo liquidar al owner, y la entrada la muestra.

## Qué hace sales mientras tanto

Usa inicio + `SALES_DURACION_EVENTO_HORAS` (3 h por defecto).

## Comments
- 2026-12-03: triage. El campo `fin` está definido en `etapa1-catalog-contrato-eventos`, que sigue sin decidir.
- 2026-12-03: estado `ready-for-agent` para la Etapa II: el contrato se pasó a la Etapa II y se renombró a `etapa2-catalog-contrato-eventos`, que cubre el campo `fin`.
