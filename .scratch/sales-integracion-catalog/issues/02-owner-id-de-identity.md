# owner_id igual al id de usuario de identity

Status: done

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
- 2026-12-03: triage. Los eventos nuevos ya guardan como `owner_id` el `sub` del token; falta que la semilla use el id del owner demo de identity y exponer `owner_id` (en el listado o en la consulta por id). Es lo que más afecta a payments, que liquida a ese owner.
- 2026-12-04: estado `done`: identity crea los usuarios demo con ids fijos (`etapa1-identity-ids-demo`), los eventos demo pasan al organizador demo y el listado expone `owner_id` (`etapa1-catalog-owner-moneda`), y sales lo toma del listado (`etapa1-sales-owner-catalog`). Probado de punta a punta: payments recibe `00000000-0000-4000-8000-000000000101` como owner.
