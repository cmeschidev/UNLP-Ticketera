# 02 — Identity: un admin no tiene el rol customer

Status: done
Spec: [`admin-sin-customer`](../spec.md)
Change OpenSpec sugerido: `etapa1-identity-admin-sin-customer` (rama
`feature/identity/etapa1-identity-admin-sin-customer`, desde `service/identity`)
Depende de: issue 01 en `dev` (o mergeado junto), para que un admin que había comprado no pierda su
historial. Coordinar con quien lleve identity.

## Contexto

Los roles de identity se suman: toda cuenta nace con `customer` y el admin inicial se crea con
`admin` y `customer`. La spec `admin-sin-customer` decide que un usuario no puede tener `admin` y
`customer` a la vez (D1), y que identity lo hace cumplir al asignar y revocar `admin` (D2, D3), sin
tocar `event_owner` (D5).

Hoy el agregado `Usuario` (`services/identity/identity/domain/usuario.py`) agrega o quita roles sin
ninguna regla entre ellos, salvo que un admin no puede quitarse a sí mismo `admin`.

## Pendiente

- Invariante en el agregado `Usuario`: nunca `admin` y `customer` juntos, y nunca sin roles.
- Asignar `admin` quita `customer` en la misma transacción. Se publican `RolAsignado(admin)` y
  `RolRevocado(customer)` por el outbox.
- Revocar `admin` devuelve `customer`. Se publican `RolRevocado(admin)` y `RolAsignado(customer)`.
- `event_owner` se conserva en los dos sentidos.
- Asignar `customer` a un admin se rechaza (supuesto: 409).
- El admin inicial se crea solo con `admin`. Si ya existe con `customer`, se le quita.
- Migración de datos: quitar `customer` a todas las cuentas que hoy tienen los dos roles.
- La página de usuarios refleja el intercambio: al asignar `admin` desaparece `customer`.
- Deltas MODIFIED:
  - `identity/user-accounts`: requisito "Admin inicial".
  - `identity/role-management`: requisitos "Asignación de roles" y "Revocación de roles", con
    escenarios del intercambio y del rechazo.
- Actualizar el README: el admin demo ya no figura como cliente.

## Preguntas abiertas

- ¿La regla vale solo para el rol `admin` o también para permisos como `identity:admin`?
  Supuesto de la spec: solo `admin`.
- Revocar `customer` a un usuario que solo tiene `customer` lo deja sin roles. ¿Se rechaza también,
  por la invariante "nunca sin roles"?
- ¿Una solicitud de rol pendiente (`identity/role-requests`) cambia algo al pasar a admin?

## Criterios de aceptación

- Asignar `admin` a `[customer]` deja `[admin]`, y a `[customer, event_owner]` deja
  `[admin, event_owner]`, con los dos eventos publicados.
- Revocar `admin` a `[admin]` deja `[customer]`, y a `[admin, event_owner]` deja
  `[customer, event_owner]`.
- Asignar `customer` a un admin responde el error acordado y no cambia nada.
- Después de arrancar, `admin@ticketera.local` tiene solo `admin`, y ninguna cuenta tiene los dos roles.
- Con `admin@ticketera.local`, sales responde 403 al reservar y "Tu usuario no puede comprar
  entradas" en la página.
- Los tests de identity y `openspec validate --specs --strict` pasan.

## Comments

- 2026-12-03: se amplía a `event_owner` (roles excluyentes) y suma la migración que normaliza las
  bases existentes. Lo implementa `etapa1-identity-roles-excluyentes`.
- 2026-12-03: estado `done`; `etapa1-identity-roles-excluyentes` está archivado y en `dev` (#113, #116).
