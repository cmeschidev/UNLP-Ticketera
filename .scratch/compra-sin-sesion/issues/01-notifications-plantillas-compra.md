# Plantillas de compra en notifications

Status: done

Change `etapa2-notifications-plantillas-compra`. Ver [la spec](../spec.md).

## Qué se pide

Cargar por migración las plantillas que usa la compra:

- `verificacion-email` (email): el código de verificación de 6 dígitos, con su vigencia. El código es
  una variable secreta.
- `compra-confirmada` (email y SMS): el evento, la fecha, la cantidad de entradas, el código de compra
  y el link `/mi-compra?orden=<orden_id>&codigo=<código>`. El código y el link son variables
  secretas. El SMS lleva el código y el link, con el prefijo `tiketeAR:`.

## Por qué

Sales las pide por envío directo (`POST /api/v1/envios`) en el checkout de invitado y en la
confirmación de todas las compras.

## Dependencias

Ninguna. Puede ir en paralelo con el issue 02.

## Comments
- 2026-12-10: creado a partir de la entrevista con `/grilling`.
- 2026-12-11: done. Change `etapa2-notifications-plantillas-compra` implementado, probado en local y archivado; PR #169 a `service/notifications`.
