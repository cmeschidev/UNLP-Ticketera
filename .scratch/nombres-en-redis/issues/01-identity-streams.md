# Streams de identity con punto y con tope

Status: done

Ver [la spec](../spec.md) y [ADR-0004](../../../docs/adr/0004-nombres-de-claves-en-redis.md).

## Qué se pide

- `identity:events:usuario` pasa a `identity.usuario` e `identity:events:solicitud_rol` a
  `identity.solicitud_rol` (`STREAM_USUARIO` y `STREAM_SOLICITUD_ROL` en
  `identity/infrastructure/sql.py`).
- El relay del outbox publica con `MAXLEN ~ 10000`.
- Se actualizan los tests y los pasos del `README.md` raíz que usan `XRANGE identity:events:...`.

## Por qué

Son eventos de dominio, así que siguen el formato de `payments.pago`. Hoy ningún servicio los
consume y crecen sin tope.

## Pruebas

Los tests del outbox publican en el stream nuevo y respetan el tope. Con el sistema levantado, un
registro de usuario aparece en `XRANGE identity.usuario - +`.

## Dependencias

Ninguna. No hay consumidores, así que no hace falta `RENAME`.

## Comments

- 2026-12-13: creado. needs-triage hasta revisar ADR-0004.
- 2026-12-13: done con el PR #222 (`etapa2-identity-nombres-redis`): los streams pasan a `identity.usuario` e
  `identity.solicitud_rol`, con tope. ADR-0004 aceptado.
