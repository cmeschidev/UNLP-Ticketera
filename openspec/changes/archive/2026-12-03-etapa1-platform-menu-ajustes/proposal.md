# Proposal

## Why

Dos ajustes pendientes del menú de usuario compartido (`ticketera-ui`):

- La entrada "Identity" de la sección Servicios es la única en inglés (`.scratch/menu-usuario/`,
  issue 01).
- "Mis entradas" se muestra a un `customer` sin `admin` ni `event_owner`, una regla pensada para roles
  acumulables. Se decidió (grill-me del 2026-12-03) que `admin` y `event_owner` nunca tengan `customer`
  y que "Mis entradas" sea solo para clientes. Lo garantiza `etapa1-identity-roles-excluyentes`.

Pertenece a la Etapa I: es parte de la navegación y de los mockups de las interfaces.

## What Changes

- **Etiqueta:** "Identity" pasa a "Usuarios" y sigue llevando a la administración de usuarios de
  identity (`/admin/usuarios`).
- **"Mis entradas":** se muestra si el usuario tiene `customer`, sin más condiciones.
- **Documentos:** spec `platform/user-menu`, mockup `docs/mockups/platform/menu-usuario.svg`, README de
  `ticketera-ui` y README raíz.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `platform/user-menu`: cambian "Contenido del menú", "Sección Servicios para administradores",
  "Destinos de la sección Servicios" y "URLs de las interfaces por configuración".

## Impact

- `packages/ticketera-ui` (`entradas.py` y sus tests), mockup y README.
- Todas las interfaces toman el cambio al reconstruirse; no cambian rutas, APIs ni datos.
- Es independiente de `etapa1-identity-roles-excluyentes`: si este llega antes, un owner o admin que
  todavía tenga `customer` en una base sin migrar vería "Mis entradas" hasta que identity lo normalice.
- **Rollback:** revertir el commit.
