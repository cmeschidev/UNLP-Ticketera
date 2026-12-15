# Consulta de un evento por id

Status: done

Entregado para la sincronización individual HTTP. Ver [la spec](../spec.md).

## Qué se pide

Exponer `GET /api/v1/events/{id}`, en inglés como el listado `GET /api/v1/events` (el contrato propone `/api/v1/eventos/{evento_id}`; conviene unificar), con los mismos campos del listado más los de los issues 04 a 07.

## Por qué lo necesita sales

Sincronizar un solo evento cuando cambia, sin recorrer el listado completo.

## Qué hace sales mientras tanto

Ante un aviso consulta el evento directamente por ID. Solo la reconciliación periódica
recorre el listado completo.

## Comments
- 2026-12-03: triage. Es parte de `etapa1-catalog-contrato-eventos`, que sigue sin decidir (implementar en la Etapa I o pasar a la II).
- 2026-12-03: estado `ready-for-agent` para la Etapa II: el contrato se pasó a la Etapa II y se renombró a `etapa2-catalog-contrato-eventos`, que cubre la consulta por id.
- 2026-12-11: **parcialmente cubierto.** Catalog implementó `GET /api/v1/events/{evento_id}` según la spec vigente `catalog/event-contract` (token de servicio `catalog:reader` o `admin`; solo eventos publicados, 404 para borradores; `evento_id`, `owner_id`, `nombre`, `estado`, `inicio`/`fin` en UTC y `version_evento` = 1 sin persistir). Pero el endpoint **no devuelve la configuración comercial** (sectores, capacidades, precios, asientos, `inicio_venta` ni lugar), así que sales no puede sincronizar un solo evento desde acá: sigue necesitando recorrer el listado público `GET /api/v1/events` (con los datos provisorios de §8 de su modelo de datos) o un contrato nuevo con la configuración de venta. El issue no se cierra: queda pendiente acordar con Catalog cómo se obtiene esa configuración por id.
- 2026-12-14: `done` para el alcance HTTP por `etapa2-catalog-sales-inventario-directo`.
  Catalog expone sectores, `inicio_venta` y moneda; Sales consulta con `catalog:reader`.
  No se acredita versionado incremental: `version_evento` sigue siendo `1`.
