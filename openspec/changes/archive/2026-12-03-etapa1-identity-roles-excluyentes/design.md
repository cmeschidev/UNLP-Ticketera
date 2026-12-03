# Design

## Context

Los roles viven en identity (agregado `Usuario`, tabla de roles por usuario). Se cambian por cuatro
caminos: `AsignarRol` y `RevocarRol` (admin o `identity:admin`), `AprobarSolicitud` (solicitudes de
roles) y la baja de un rol por un servicio (`POST /api/v1/role-revocations`). Todos bloquean la fila
del usuario (`_buscar_bloqueado`) y registran los eventos en el outbox en la misma transacción.

Afecta solo a identity. Eventos de dominio: `RolAsignado` y `RolRevocado`, sin cambios de forma.
No cambian contratos ni endpoints; un endpoint existente suma una respuesta 409.

## Goals / Non-Goals

**Goals:**
- Que ninguna cuenta tenga `customer` junto con `admin` o `event_owner`, por ningún camino.
- Que las bases existentes queden coherentes sin borrarlas.

**Non-Goals:**
- El historial de entradas de quien pasa a admin u owner (no hay datos de producción).
- Cambiar las reglas de sales o el menú (otro change).

## Decisions

- **La regla vive en el dominio.** `Usuario.asignar_rol` y `Usuario.revocar_rol` devuelven la lista de
  eventos del cambio: el rol pedido y, si corresponde, el `customer` quitado o devuelto. Así los cuatro
  casos de uso la aplican igual, sin repetirla.
- **`customer` manual rechazado** con un error de dominio que la API traduce a 409 con un mensaje que
  explica la exclusión.
- **Eventos del `customer` implícito:** `RolRevocado` o `RolAsignado` con el mismo actor (`por`) que el
  cambio que lo provocó, para que los consumidores vean el estado real sin una regla aparte.
- **Concurrencia:** sin cambios; el bloqueo de la fila serializa las operaciones sobre un usuario, y la
  idempotencia actual se mantiene (asignar un rol que ya tiene no publica eventos).
- **Migración de Alembic** con un `DELETE` de `customer` para los usuarios con `admin` o `event_owner`.
  No publica eventos: corrige datos de demo, no es una decisión de nadie. Es idempotente.
- **Semilla:** `AsegurarAdminInicial` crea con `admin` y, si la cuenta existe, asegura `admin` y quita
  `customer`; el owner de demo se crea solo con `event_owner`.
- **Roles requeridos:** sin cambios (`admin` o, dentro de sus límites, `identity:admin`; los servicios
  con `identity:role_manager` para la baja).

## Risks / Trade-offs

- Un access token emitido antes del cambio sigue con los roles anteriores hasta que vence (15 minutos):
  sales conserva su rechazo de compra a admin y owner para cubrir ese intervalo.
- Quien deja de ser owner vuelve a ser cliente sin pedirlo; es lo esperado, porque toda cuenta tiene
  un rol de negocio.

## Despliegue

La migración corre en el arranque de identity, como las demás. No cambia `docker-compose.yml`. Para
verlo alcanza con reconstruir identity: las cuentas de demo de una base existente quedan normalizadas.
