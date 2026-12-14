# Aviso de cambios a sales

Status: done

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Avisar a sales cuando un evento se publica o cambia: el stream `catalog.evento` del contrato o una llamada a `PUT /api/v1/events/{event_id}/inventory` de sales con el cliente de servicio `catalog` (rol `sales:inventario`).

## Por qué lo necesita sales

Reflejar los cambios enseguida, sin depender de una consulta periódica.

## Qué hace sales mientras tanto

Consulta el listado cada N segundos (configurable).

## Comments
- 2026-12-03: triage. El stream `catalog.evento` con outbox es `etapa1-catalog-contrato-eventos`, que sigue sin decidir.
- 2026-12-03: estado `ready-for-agent` para la Etapa II: el contrato se pasó a la Etapa II y se renombró a `etapa2-catalog-contrato-eventos`, que cubre el stream `catalog.evento` con outbox.
- 2026-12-10: estado `done`. Catalog avisa a sales al publicar con `PUT /api/v1/events/{evento_id}/inventory` (`etapa2-catalog-layouts-y-publicacion`, PR #158); el ciclo periódico sigue reconciliando. El stream `catalog.evento` queda en `etapa2-catalog-contrato-eventos`, recortado a la publicación.
- 2026-12-14: `done` acredita únicamente el aviso HTTP. El contrato de Streams, outbox y
  versionado sigue abierto en el [issue 11](11-contrato-de-eventos-pendiente.md).
