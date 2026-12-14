# Checkout de invitado en payments

Status: done

Change `etapa2-payments-checkout-invitado`. Ver [la spec](../spec.md).

## Qué se pide

- Aceptar `cliente_id` con la forma `invitado:<orden_id>` al crear un intento de pago.
- Para un intento de invitado, emitir un token de checkout aleatorio, guardar solo su hash y
  devolver `checkout_url` `/checkout/<intento_id>?t=<token>`, válido hasta `vence_en`.
- En `/checkout/{intento_id}`, un intento de invitado exige el `t` correcto y no pide sesión. Sin él,
  o con uno incorrecto, muestra "Pago no encontrado". El pago y el regreso a sales conservan el
  token.
- Un intento de usuario sigue igual: sesión y dueño.
- El parámetro `t` no se registra en la bitácora de solicitudes.

## Por qué

La spec [`payments/checkout`](../../../openspec/specs/payments/checkout/spec.md) exige sesión y que
el usuario sea el `cliente_id` del intento; un invitado no tiene ninguna de las dos cosas.

## Dependencias

Ninguna. Puede ir en paralelo con el issue 01.

## Comments
- 2026-12-10: creado a partir de la entrevista con `/grilling`.
- 2026-12-11: done. Change `etapa2-payments-checkout-invitado` implementado, probado en local y archivado; PR #170 a `service/payments` (también la sincroniza con `dev`).
