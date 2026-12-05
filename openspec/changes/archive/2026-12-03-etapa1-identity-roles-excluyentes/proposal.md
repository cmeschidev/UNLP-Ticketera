# Proposal

## Why

Hoy los roles de negocio se acumulan: un cliente que pasa a organizador o a administrador conserva
`customer`. Eso obliga a cada servicio a combinar reglas (sales rechaza la compra de admin y owner
aunque tengan `customer`) y deja datos incoherentes, como las cuentas de demo con `admin` y
`customer`. Se decidió (grill-me del 2026-12-03, ver `.scratch/admin-sin-customer/`) que `admin` y
`event_owner` nunca tengan `customer`, y que identity lo garantice.

Pertenece a la Etapa I: ordena los tres tipos de usuario de `docs/requerimientos.pdf`
(administradores, organizadores y clientes) y la autenticación.

## What Changes

- **Roles excluyentes:** al asignar o aprobar `admin` o `event_owner`, identity quita `customer` en la
  misma transacción. Al revocar el último de los dos, por un admin o por la baja de un servicio,
  devuelve `customer`. Asignar `customer` a una cuenta con `admin` o `event_owner` responde 409. Los
  roles `<servicio>:<permiso>` no cuentan.
- **Eventos:** el `customer` que se quita o se devuelve se publica como `RolRevocado` o `RolAsignado`,
  igual que cualquier cambio de roles.
- **Normalización:** una migración quita `customer` a las cuentas que ya tienen `admin` o
  `event_owner`, para que las bases existentes no tengan que borrarse.
- **Semilla:** el admin inicial queda solo con `admin` y el owner de demo solo con `event_owner`.
- **`/cuenta`:** se quita el link "Mis entradas", que existía para el caso de cliente con admin u
  owner.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `identity/role-management`: nuevos "Roles de negocio excluyentes" y "Normalización de las cuentas
  existentes"; cambian "Asignación de roles" y "Revocación de roles".
- `identity/role-requests`: cambian "Aprobación" y "Baja de un rol por el servicio".
- `identity/user-accounts`: cambian "Admin inicial" y "Usuarios demo"; se quita "Acceso a las
  entradas desde la cuenta".

## Impact

- identity: dominio (`Usuario`), casos de uso de asignar, revocar, aprobar y dar de baja, semilla,
  una migración de Alembic y la página `/cuenta`.
- Los demás servicios no cambian: sales mantiene su rechazo de compra a admin y owner como defensa.
  El menú de usuario lo ajusta `etapa1-platform-menu-ajustes`.
- Las cuentas de demo cambian de roles: el recorrido del README se ajusta.
- **Rollback:** revertir el commit. La migración solo quita `customer`; para volver atrás hay que
  reasignarlo a mano, porque no se guarda el estado anterior (no hay datos de producción).
