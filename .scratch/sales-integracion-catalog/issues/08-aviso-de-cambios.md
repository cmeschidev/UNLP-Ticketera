# Aviso de cambios a sales

Status: needs-triage

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Avisar a sales cuando un evento se publica o cambia: el stream `catalog.evento` del contrato o una llamada a `PUT /api/v1/events/{event_id}/inventory` de sales con el cliente de servicio `catalog` (rol `sales:inventario`).

## Por qué lo necesita sales

Reflejar los cambios enseguida, sin depender de una consulta periódica.

## Qué hace sales mientras tanto

Consulta el listado cada N segundos (configurable).

## Comments
