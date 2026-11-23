# owner_id igual al id de usuario de identity

Status: needs-triage

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Que `evento.owner_id` sea el id (`sub`) del usuario `event_owner` en identity, no un valor propio como `o-1`. Corregir la semilla demo.

## Por qué lo necesita sales

Sales envía `owner_id` a payments al crear el intento de pago, y payments liquida el dinero a ese owner. El dashboard del owner filtra por el `sub` del token. Con `o-1` el dinero de la venta no queda asociado a ningún usuario real.

Además, el listado público `GET /api/v1/events` no expone `owner_id`: sales no puede saber el
owner de un evento aunque catalog lo tenga guardado. Hace falta agregarlo al listado (o a la
consulta por id del issue 03).

## Qué hace sales mientras tanto

Desde `etapa1-sales-eventos-catalog` usa un owner provisorio para todos los eventos
(`SALES_OWNER_PROVISORIO_ID`): payments liquida todas las ventas a ese owner. Es el pendiente más
urgente.

## Comments
