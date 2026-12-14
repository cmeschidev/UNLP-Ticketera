# ADR-0002 — Comprador invitado sin cuenta

- **Estado:** aceptada
- **Fecha:** 2026-12-10
- **Spec:** [`compra-sin-sesion`](../../.scratch/compra-sin-sesion/spec.md)

Para comprar entradas sin iniciar sesión, el **comprador invitado** no tiene cuenta en identity: sus
datos (nombre, apellido, email y teléfono opcional) viven en la orden de sales, la reserva le
pertenece por un **token de invitado** y vuelve a sus entradas con un **código de compra** que recibe
por mail. Lo decidimos así porque identity no verifica emails: crear o vincular cuentas a partir de
un email que escribe cualquiera permitiría que una persona viera o se apropiara de las compras de
otra, y obligaría a identity a dar de alta cuentas a pedido de otro servicio.

## Considered Options

- **Cuenta implícita:** el formulario de pago crea o reusa por email un `customer` sin contraseña.
  Cambia menos en sales y payments, pero una compra con un email ajeno aparecería en la cuenta del
  otro, y entrar a esa cuenta exigiría un flujo nuevo de contraseña o link mágico. Descartada.
- **Vincular las compras al registrarse con el mismo email:** solo es seguro si identity verifica el
  email al registrar. Queda para la Etapa III.
- **Formulario con email antes de reservar:** daría un email desde la reserva, pero no verificado,
  así que no sirve para identificar al dueño ni para limitar por persona, y agrega fricción justo
  cuando los asientos se disputan. Descartada: se reserva sin datos y el formulario va antes del
  pago.

## Consequences

- `usuario_id` es opcional en la reserva, la orden y el ticket de sales, y la idempotencia pasa a ser
  por `(dueño, clave)`, con el dueño fijo desde la creación.
- Sales no tiene el login como freno contra bots: la reserva anónima lleva límites propios por token
  y por IP.
- Payments autoriza el checkout de un invitado con un **token de checkout** en lugar de la sesión.
- Si el invitado pierde el mail, pierde el acceso a sus entradas hasta que exista la recuperación por
  email (Etapa III).
- Sin sesión cualquiera es comprador; la restricción de admin y owner solo se puede aplicar con
  sesión.
