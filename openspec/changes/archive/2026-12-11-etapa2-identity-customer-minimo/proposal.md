# Proposal

## Why

Una cuenta activa puede quedar sin ningún rol de negocio, y entonces no puede comprar ni organizar:
sales responde "Tu usuario no puede comprar entradas". Pasa por dos caminos. Un admin le revoca
`customer` a una cuenta que no tiene otro rol, cosa que la API y `/admin/usuarios` permiten hoy. O la
base es anterior a la regla de roles excluyentes (2026-12-03), cuando revocar `event_owner` no
devolvía `customer`. Se vio en la prueba local de la compra sin sesión: `cliente@ticketera.local`
estaba sin roles y hubo que asignarle `customer` a mano (issue 04 de
`.scratch/admin-sin-customer/`).

## What Changes

- Una cuenta SHALL tener siempre un rol de negocio (`admin`, `event_owner` o `customer`). Los roles
  `<servicio>:<permiso>` no cuentan.
- Revocar `customer` se rechaza con 409 y los roles no cambian. Como `customer` nunca convive con
  `admin` ni `event_owner`, una cuenta con `customer` lo tiene como único rol de negocio: `customer`
  solo se quita al asignar `admin` o `event_owner`, como hasta ahora.
- `/admin/usuarios` no muestra la acción "Quitar" sobre `customer`.
- Una migración de datos asigna `customer` a toda cuenta sin rol de negocio, activa o no, sin
  publicar eventos e idempotente, como la migración de roles excluyentes.
- Sin cambios en revocar `admin` o `event_owner` (sigue devolviendo `customer` si era el último) ni
  en la asignación.

## Etapa y requisitos

Etapa II de `docs/requerimientos.pdf`. Corrige la gestión de usuarios y roles de la Etapa I
("administradores", "customers que compran tickets"): toda cuenta que entra al sistema tiene un rol
con el que puede operar. Lo pide la prueba de la compra sin sesión de la Etapa II, donde una cuenta
sin roles no se distingue de una que no puede comprar.

## Capabilities

### New Capabilities
- Ninguna.

### Modified Capabilities
- `identity/role-management`: agrega "Rol de negocio mínimo" (toda cuenta tiene un rol de negocio y
  revocar `customer` responde 409) y modifica "Revocación de roles" (remite a esa regla),
  "Administración de roles en la interfaz" (sin "Quitar" sobre `customer`) y "Normalización de las
  cuentas existentes" (la migración repara las cuentas sin rol de negocio).

## Impact

- **identity:** agregado `Usuario` (`revocar_rol`), página `/admin/usuarios`, documentación OpenAPI
  de `DELETE /api/v1/users/{id}/roles/{rol}`, una migración de datos y sus tests. Sin cambios de
  tablas, variables ni contenedores.
- **API:** `DELETE /api/v1/users/{id}/roles/customer` pasa de 200 a 409. Ningún servicio lo llama
  hoy: `QuitarRolPorServicio` solo quita roles que el servicio administra, y `customer` no es uno.
- **Otros servicios:** ninguno. Sales deja de ver cuentas activas sin roles.
- **Plan de rollback:** revertir el commit restaura la revocación de `customer`. La migración no se
  deshace (el downgrade no quita los `customer` agregados), y las cuentas reparadas quedan como
  cualquier cliente.
