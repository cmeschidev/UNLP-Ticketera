# Reserva de invitado en sales

Status: done

Change `etapa2-sales-reserva-invitado`. Ver [la spec](../spec.md).

## Qué se pide

- `POST /api/v1/reservations` sin sesión: emite o reusa el token de invitado (cookie `HttpOnly`,
  `Secure`, `SameSite=Lax`, o header `X-Guest-Token`), guarda su hash y deja la reserva con ese
  dueño. `usuario_id` pasa a ser opcional.
- La consulta de la reserva y su página aceptan al dueño por sesión o por token. Con otro dueño
  responden 404.
- Idempotencia por `(dueño, clave)`.
- Si hay sesión, se usa siempre la sesión, con la restricción actual de admin y owner. Nunca se pasa
  al modo invitado.
- Dueño fijo desde la creación.
- Límites solo para invitados y configurables: 2 reservas pendientes por token, 10 reservas nuevas
  por IP cada 10 minutos, 5 tokens nuevos por IP por hora y el tope de 10 entradas por reserva. Rate
  limiter en Redis como el de identity. Si Redis no está, solo el límite por token. Los rechazos van
  al registro de intentos de reserva.
- El botón "Reservar" de la página del evento deja de mandar al login.

## Por qué

Es la base del flujo de invitado y la que necesita el stress test: con ella el simulador reserva sin
crear usuarios.

## Dependencias

Ninguna técnica. Va antes del issue 04.

## Comments
- 2026-12-10: creado a partir de la entrevista con `/grilling`.
- 2026-12-15 (cierre de la Etapa II): hecho con `etapa2-sales-reserva-invitado`, archivado el
  2026-12-11.
