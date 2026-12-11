# 03 — Platform: "Mis entradas" en el menú también para el admin

Status: wontfix
Spec: [`admin-sin-customer`](../spec.md)
Change OpenSpec sugerido: sumarlo a `etapa1-platform-navegacion` si todavía no se archivó, o un change
chico propio (`feature/platform/...`, desde `service/platform`).
Depende de: issue 01 en `dev` (o mergeado junto). Si no, el admin ve "Mis entradas" en el menú y
`/mis-entradas` le responde 403.

## Contexto

`etapa1-platform-navegacion` agrega "Mis entradas" al menú de usuario de `ticketera-ui` para quien
tiene `customer` (ver `.scratch/sales-menu-usuario/`, issue 02). Con la spec `admin-sin-customer`, un
admin deja de tener `customer` pero puede ver las entradas que compró antes (D4). La decisión D7 dice
que el menú muestra "Mis entradas" para `customer` y `admin`, siempre, tenga o no entradas. El menú
solo conoce los roles del token, así que no tiene que consultar a sales.

## Pendiente

- La entrada "Mis entradas" del menú se muestra para `customer` o `admin`. Lleva a `/mis-entradas`
  de sales.
- Orden en el menú del admin: "Mis entradas", "Servicios", "Perfil" y "Cerrar sesión" (ver el
  diagrama de la spec).
- Actualizar la spec `platform/user-menu`, los tests de `ticketera-ui`, su README y el mockup
  `docs/mockups/platform/menu-usuario.svg`.

## Criterios de aceptación

- Un `customer` y un `admin` ven "Mis entradas" en el menú, en cualquiera de los cinco servicios.
- Un usuario con solo `event_owner` no la ve.
- `uv run pytest packages/ticketera-ui/tests` y `openspec validate --specs --strict` pasan.

## Comments

- 2026-12-03: descartado. "Mis entradas" va en el menú solo para `customer`; con roles excluyentes,
  el admin ya no tiene `customer`. Ver la revisión de las decisiones en la spec.
