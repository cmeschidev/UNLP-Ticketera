# Proposal

## Why

La compra sin iniciar sesión (spec `.scratch/compra-sin-sesion`, ADR-0002) necesita dos mensajes que
hoy no existen: el código que verifica el email del comprador invitado antes de pagar y la
confirmación de la compra con el código de compra y el link a las entradas. Sales los va a pedir por
envío directo (`POST /api/v1/envios`), que solo acepta plantillas activas que ya estén en la base.
Hoy ningún comprador, ni siquiera con cuenta, recibe un mail cuando compra.

## What Changes

- Dos plantillas nuevas **del sistema**, cargadas por migración de forma idempotente y sin pisar
  cambios del admin, igual que `cortesia-emitida` y `completar-registro`:
  - `verificacion-email` (variante `email`): el código de verificación de 6 dígitos y su vigencia.
    El código es una variable **secreta**.
  - `compra-confirmada` (variantes `email` y `sms`): el evento, la fecha, las entradas, el link a la
    compra y, para un comprador invitado, el código de compra. El link y el código son variables
    **secretas**.
- Nada cambia en el envío directo, la cola, el renderizado ni el editor de plantillas: el admin puede
  editar y desactivar las plantillas nuevas como cualquier otra.

## Etapa y requisitos

Etapa II de `docs/requerimientos.pdf`. Prepara la "compra de tickets para eventos listados" por
clientes sin cuenta, decidida para la Etapa II el 2026-12-10, y la confirmación de compra que la
spec `.scratch/servicio-de-notificaciones` tenía pendiente para sales.

## Capabilities

### New Capabilities
- Ninguna.

### Modified Capabilities
- `notifications/templates`: la lista de plantillas del sistema precargadas suma
  `verificacion-email` y `compra-confirmada`, con sus variables y variantes.

## Impact

- **notifications:** una migración de Alembic nueva que inserta las dos plantillas y sus constantes
  en `domain/plantillas.py`, como las plantillas del sistema existentes. Sin cambios de API ni
  interfaz.
- **sales:** podrá pedir los dos envíos cuando implemente `etapa2-sales-checkout-invitado`. Para eso
  su cliente de servicio necesita el rol `notifications:send` (hoy `SERVICE_CLIENT_SALES_ROLES` es
  `payments:client,catalog:reader`); ese ajuste de configuración no es parte de este change.
- **Dependencias:** ninguna. Es independiente de `etapa2-payments-checkout-invitado`.
- **Plan de rollback:** revertir el commit. El `downgrade` de la migración borra solo las dos
  plantillas nuevas, y solo si siguen siendo del sistema en la versión 1, para no perder ediciones
  del admin; si ya se editaron, quedan y se pueden desactivar desde `/plantillas`. Mientras sales no
  las use, quitarlas no afecta a ningún flujo.
