# Proposal

## Why

Identity crea los usuarios demo con un UUID aleatorio, distinto en cada base. Por eso la semilla de
catalog no puede asignar sus eventos demo al organizador demo y usa un owner inventado (`o-1`), y
sales le manda a payments un owner provisorio: el dinero de una venta demo no queda asociado a ningún
usuario real. Resuelve, del lado de identity, el issue 02 de `.scratch/sales-integracion-catalog`.

## What Changes

- Los usuarios demo se crean con ids fijos y documentados: el organizador demo
  `00000000-0000-4000-8000-000000000101` y el cliente demo `00000000-0000-4000-8000-000000000102`.
- Una base creada antes conserva los ids que tenía: identity no cambia el id de un usuario existente y
  deja un aviso `usuario_demo_con_id_distinto` en el log.
- Sin cambios de API, de esquema ni de roles.

## Etapa y requisitos

Etapa I. Parte de un trabajo en tres changes: este, `etapa1-catalog-owner-moneda` (la semilla usa el
id del organizador demo y el listado expone `owner_id` y la moneda) y `etapa1-sales-owner-catalog`
(sales toma el owner del listado).

## Capabilities

### Modified Capabilities
- `identity/user-accounts`: los usuarios demo tienen ids fijos.

## Impact

- `identity/application/use_cases.py` (`USUARIOS_DEMO`, `AsegurarUsuariosDemo`) y sus tests.
- README: la tabla de usuarios demo suma los ids.
