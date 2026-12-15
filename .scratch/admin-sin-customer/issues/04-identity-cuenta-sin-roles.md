# 04 — Identity: una cuenta activa nunca queda sin roles de negocio

Status: done
Spec: [`admin-sin-customer`](../spec.md)
Change OpenSpec sugerido: `etapa2-identity-customer-minimo` (rama
`feature/identity/etapa2-identity-customer-minimo`, desde `service/identity`)
Depende de: nada. Retoma la pregunta abierta del issue 02 sobre revocar `customer`.

## Contexto

`customer` es el rol mínimo de una cuenta. Toda cuenta nace con él, se le quita al recibir `admin` o
`event_owner` y se le devuelve al perder el último de esos dos (`etapa1-identity-roles-excluyentes`,
`services/identity/identity/domain/usuario.py`).

Quedan dos formas de llegar a una cuenta activa sin ningún rol de negocio, que no puede comprar ni
organizar (sales responde 403 "Tu usuario no puede comprar entradas"):

1. **Revocación directa de `customer`.** `Usuario.revocar_rol` permite quitar `customer` a una cuenta
   que no tiene otro rol de negocio. La operación existe en la API
   (`DELETE /api/v1/users/{id}/roles/customer`) y en `/admin/usuarios`.
2. **Bases anteriores a la regla.** La migración `c4e1a7d2f905_roles_excluyentes` solo quita
   `customer` a las cuentas con `admin` o `event_owner`. No repara las cuentas que antes del
   2026-12-03 perdieron `customer` y después `event_owner`, sin que nada les devolviera `customer`.

Se vio en la prueba local de `etapa2-sales-reserva-invitado` (2026-12-11). En una base del
2026-11-30, `cliente@ticketera.local` estaba activo y sin roles, porque el 2026-12-01 se le asignó
`event_owner`, se le revocó `customer` y se le revocó `event_owner`. Hubo que asignarle `customer`
a mano.

## Pendiente

- Invariante en el agregado `Usuario`: una cuenta tiene al menos un rol de negocio (`admin`,
  `event_owner` o `customer`).
- Revocar `customer` a una cuenta sin otro rol de negocio se rechaza (supuesto: 409, con un código
  propio). Con `admin` o `event_owner`, la cuenta ya no tiene `customer` y la revocación no cambia
  nada, como hoy.
- Revocar el último `admin` o `event_owner` sigue devolviendo `customer` (sin cambios).
- Migración de datos: asignar `customer` a toda cuenta sin ningún rol de negocio. Los permisos
  `<servicio>:<rol>` no cuentan como rol de negocio.
- En `/admin/usuarios`, ocultar o deshabilitar "Quitar" sobre `customer` cuando es el único rol de
  negocio, o mostrar el error del rechazo.
- Deltas MODIFIED en `identity/role-management`: requisito "Revocación de roles", con el escenario
  del rechazo.

## Preguntas abiertas

- ¿La migración publica `RolAsignado(customer)` por el outbox para cada cuenta reparada, o es una
  corrección silenciosa de datos? Supuesto: silenciosa, como la migración de roles excluyentes.
- ¿Las cuentas desactivadas también se reparan? Supuesto: sí. La regla no depende de `activo`.

## Criterios de aceptación

- Revocar `customer` a `[customer]` responde el error acordado y la cuenta sigue con `[customer]`.
- Revocar `event_owner` a `[event_owner]` deja `[customer]` (sin cambios respecto de hoy).
- Después de migrar, ninguna cuenta queda sin rol de negocio.
- Con una base vieja como la del contexto, `cliente@ticketera.local` puede reservar sin intervención
  manual.
- Los tests de identity y `openspec validate --specs --strict` pasan.

## Comments

- 2026-12-11: creado a partir de la prueba local de la reserva sin sesión
  (`compra-sin-sesion`, issue 03).
- 2026-12-15 (cierre de la Etapa II): hecho con `etapa2-identity-customer-minimo`, archivado el
  2026-12-11.
