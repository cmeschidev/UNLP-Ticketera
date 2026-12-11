# Consulta de un evento por id

Status: ready-for-agent

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Exponer `GET /api/v1/events/{id}`, en inglés como el listado `GET /api/v1/events` (el contrato propone `/api/v1/eventos/{evento_id}`; conviene unificar), con los mismos campos del listado más los de los issues 04 a 07.

## Por qué lo necesita sales

Sincronizar un solo evento cuando cambia, sin recorrer el listado completo.

## Qué hace sales mientras tanto

Recorre todas las páginas de `GET /api/v1/events` en cada sincronización.

## Comments
- 2026-12-03: triage. Es parte de `etapa1-catalog-contrato-eventos`, que sigue sin decidir (implementar en la Etapa I o pasar a la II).
- 2026-12-03: estado `ready-for-agent` para la Etapa II: el contrato se pasó a la Etapa II y se renombró a `etapa2-catalog-contrato-eventos`, que cubre la consulta por id.
