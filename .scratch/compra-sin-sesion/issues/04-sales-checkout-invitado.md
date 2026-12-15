# Checkout de invitado en sales

Status: done

Change `etapa2-sales-checkout-invitado`. Ver [la spec](../spec.md).

## Qué se pide

- Formulario del comprador antes de pagar, solo para invitados: nombre, apellido y email (dos
  veces), obligatorios, y teléfono, opcional. Se guardan en la orden.
- Código de verificación por email: 6 dígitos, hash, 10 minutos sin pasar el vencimiento de la
  reserva, 5 intentos y reenvío cada 60 segundos. Sin código verificado no se crea el intento de
  pago.
- `SALES_VERIFICACION_EMAIL=false` apaga el código; solo se acepta fuera de producción y se registra
  al arrancar.
- Al crear el intento de un invitado, `cliente_id` `invitado:<orden_id>` y redirección a la
  `checkout_url` con el token de checkout.
- Una reserva de invitado no se puede pagar con una sesión de admin o de owner.
- Al aprobarse el pago de un invitado, código de compra de 10 caracteres sin ambiguos, guardado
  como hash.
- Página "Ver mi compra" (`/mi-compra`): email y código, o el link con `orden` y `codigo`. 5 intentos
  fallidos cada 15 minutos por IP y por email, con un mensaje de error único. El código no se
  registra en la bitácora de solicitudes.
- Mail de compra confirmada por envío directo para todos los compradores (con o sin sesión), con
  idempotencia por `orden_id` y reintento desde el outbox. SMS si hay teléfono.
- Escenario chico de prueba de la verificación leyendo el código de Mailpit.

## Dependencias

- 2026-12-10: bloqueado por los issues 01 (plantillas), 02 (token de checkout) y 03 (reserva de
  invitado).
- El cliente de servicio `sales` necesita el rol `notifications:send` (hoy
  `SERVICE_CLIENT_SALES_ROLES` es `payments:client,catalog:reader`, en `docker-compose.yml`).
- La bitácora enmascara solo los parámetros de query de `SENSITIVE_KEYS` de `ticketera-logging`
  (incluye `token`, no `codigo`). Para `/mi-compra?orden=…&codigo=…` hay que sumar `codigo` a esa
  lista (platform) o nombrar el parámetro con una clave ya enmascarada.
- Las variables de `verificacion-email` y `compra-confirmada` están en el design de
  `etapa2-notifications-plantillas-compra` (D3).

## Comments
- 2026-12-10: creado a partir de la entrevista con `/grilling`. Estado `blocked` hasta que estén los
  issues 01, 02 y 03.
- 2026-12-15 (cierre de la Etapa II): hecho con `etapa2-sales-checkout-invitado` y
  `etapa2-sales-compra-confirmada`, archivados el 2026-12-11.
