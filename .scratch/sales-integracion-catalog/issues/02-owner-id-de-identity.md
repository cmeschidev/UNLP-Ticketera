# owner_id igual al id de usuario de identity

Status: needs-triage

Pendiente de catalog para la integración con sales. Ver [la spec](../spec.md).

## Qué se pide

Que `evento.owner_id` sea el id (`sub`) del usuario `event_owner` en identity, no un valor propio como `o-1`. Corregir la semilla demo.

## Por qué lo necesita sales

Sales envía `owner_id` a payments al crear el intento de pago, y payments liquida el dinero a ese owner. El dashboard del owner filtra por el `sub` del token. Con `o-1` el dinero de la venta no queda asociado a ningún usuario real.

## Qué hace sales mientras tanto

Guarda el `owner_id` tal cual llega (texto de hasta 64 caracteres). Es el pendiente más urgente: no conviene abrir la venta real de un evento con un owner que no existe en identity.

## Comments
