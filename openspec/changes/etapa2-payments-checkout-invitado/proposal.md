# Proposal

## Why

Con la compra sin iniciar sesión (spec `.scratch/compra-sin-sesion`, ADR-0002), un comprador invitado
llega al checkout de payments sin sesión de identity y sin un id de usuario. Hoy
`/checkout/{intento_id}` exige sesión y solo deja pagar al usuario cuyo id es el `cliente_id` del
intento, así que un invitado no puede pagar.

## What Changes

- **Intento de un comprador invitado:** sales lo crea con `cliente_id` `invitado:<orden_id>`. El
  contrato de creación no cambia de forma: el campo sigue siendo texto de hasta 64 caracteres.
- **Token de checkout:** para un intento de invitado, la `checkout_url` que devuelve payments (al
  crear y al consultar el intento) lleva un token que autoriza ver y pagar ese checkout:
  `/checkout/<intento_id>?token=<token>`. Vale mientras el intento se pueda pagar.
- **Checkout de un invitado:** `/checkout/{intento_id}` y `/checkout/{intento_id}/resultado` de un
  intento de invitado no piden sesión: piden el token correcto. Sin token, o con uno incorrecto,
  muestran "Pago no encontrado", sin revelar que el intento existe. El regreso del gateway y el
  reintento conservan el token.
- **Intentos de un usuario:** sin cambios. Siguen exigiendo sesión y que el usuario sea el
  `cliente_id`, y su `checkout_url` no lleva token.
- El token no queda en la bitácora de solicitudes, en los logs ni en la base.

## Etapa y requisitos

Etapa II de `docs/requerimientos.pdf`: "compra de tickets para eventos listados" por clientes sin
cuenta, decidida para la Etapa II el 2026-12-10 (entrevista de `/grilling`, Q8). Mantiene el
desafío "garantizar que un ticket no se venda dos veces": el cobro sigue siendo idempotente por
intento y la orden tiene un solo intento.

## Capabilities

### New Capabilities
- Ninguna.

### Modified Capabilities
- `payments/payment-intents`: la creación acepta el `cliente_id` de un comprador invitado y su
  `checkout_url` lleva el token de checkout.
- `payments/checkout`: la página de checkout y la de resultado autorizan un intento de invitado por
  el token de checkout en lugar de la sesión.

## Impact

- **payments:** casos de uso del checkout (`VerCheckout`, `IniciarCobro`), vista del intento, páginas
  de checkout y resultado, y una variable de entorno nueva con el secreto del token (con un valor por
  defecto para desarrollo, así `docker compose up --build` funciona sin `.env`). Sin migraciones: el
  token no se guarda.
- **sales:** cuando implemente `etapa2-sales-checkout-invitado`, manda `cliente_id`
  `invitado:<orden_id>` y redirige a la `checkout_url` tal cual la recibe. Hoy sales no crea
  intentos de invitado, así que nada cambia para el flujo actual.
- **Contrato con sales:** compatible. Sales ya trata `checkout_url` como opaca.
- **Plan de rollback:** revertir el commit. No hay datos nuevos ni migraciones. Si sales ya creó
  intentos de invitado, sus checkouts dejan de abrirse y esas órdenes vencen sin cobrarse; por eso el
  rollback de payments va después del de `etapa2-sales-checkout-invitado`.
