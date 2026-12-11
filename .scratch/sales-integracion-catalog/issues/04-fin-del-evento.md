# Fin del evento

Status: done

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Agregar la fecha y hora de fin del evento (el contrato la llama `fin`) al modelo y a la API.

## Por qué lo necesita sales

Payments la recibe como `fin_evento` para calcular cuándo liquidar al owner, y la entrada la muestra.

## Qué hace sales ahora

Usa el fin real (`fecha_fin`/`hora_fin` del listado) como `finaliza_en`. El fallback
inicio + `SALES_DURACION_EVENTO_HORAS` (3 h por defecto) queda solo para eventos sin fin
(anteriores a este campo o cargados por el dataset).

## Comments
- 2026-12-03: triage. El campo `fin` está definido en `etapa1-catalog-contrato-eventos`, que sigue sin decidir.
- 2026-12-03: estado `ready-for-agent` para la Etapa II: el contrato se pasó a la Etapa II y se renombró a `etapa2-catalog-contrato-eventos`, que cubre el campo `fin`.
- 2026-12-11: estado `done`. Catalog implementó `fecha_fin`/`hora_fin` opcionales y coherentes en el modelo, la migración `a8d3f1c5e7b2`, el listado público y la API de gestión (con fin estricto en el formulario y conservación ante clientes antiguos que omiten el campo); sales los consume con prioridad sobre la duración provisoria y payments recibe el fin real vía el snapshot de sales (`fin_evento` al crear el intento). Este issue pedía el dato en el modelo y la API: ya está disponible en el listado. Nota: la spec vigente `catalog/event-contract` sigue especificando además el stream con outbox, el `version_evento` y la consulta por id, todavía sin implementar; eso no bloquea este issue.
