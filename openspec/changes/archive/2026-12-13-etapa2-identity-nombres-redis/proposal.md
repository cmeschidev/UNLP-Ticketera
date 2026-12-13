# Proposal

## Why

Identity publica sus eventos de dominio en `identity:events:usuario` e
`identity:events:solicitud_rol`, mientras que payments y sales usan `<servicio>.<agregado>`
(`payments.pago`, `sales.cortesia`). Además, sus streams crecen sin tope: hoy ningún servicio los
consume, así que Redis acumula todos los eventos aunque la fuente durable sea el outbox de la base.
ADR-0004 (`docs/adr/0004-nombres-de-claves-en-redis.md`, en revisión en platform) fija la
convención: streams de eventos con punto y con tope. Es el issue 01 de `.scratch/nombres-en-redis`
(en la rama de documentación de platform).

## What Changes

- Los streams pasan a `identity.usuario` e `identity.solicitud_rol`. Los eventos, su formato y su
  orden no cambian.
- Una migración de datos renombra el stream de las filas del outbox, así los eventos que queden sin
  publicar al desplegar salen por el stream nuevo. El downgrade vuelve a los nombres viejos.
- El relay del outbox publica con `MAXLEN ~ 10000`.

## Etapa y requisitos

Etapa II: orden de Redis. No cambia ningún requisito de `docs/requerimientos.pdf`.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `identity/role-management`: nombre y tope del stream de cambios de usuarios.
- `identity/role-requests`: nombre y tope del stream de solicitudes.

## Impact

- `identity/infrastructure/sql.py` (constantes), `infrastructure/outbox.py` (tope), una migración de
  Alembic, el README del servicio, el `README.md` raíz (pasos con `XRANGE`) y los tests.
- No hay consumidores de estos streams, así que no hace falta `RENAME` en Redis. Los streams viejos
  quedan con sus mensajes y se borran a mano.
