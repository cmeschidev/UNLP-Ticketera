# 01 — Etiqueta "Identity" en español en la sección Servicios

Status: done
Spec: [`menu-usuario`](../spec.md)
Change OpenSpec sugerido: `etapa1-platform-etiquetas-menu` (o sumarlo a `etapa1-platform-navegacion`
si todavía no se archivó)
Depende de: nada

## Contexto

En el menú de usuario, la sección "Servicios" (solo para `admin` o `<servicio>:admin`) muestra
"Identity", "Catálogo", "Ventas", "Pagos" y "Notificaciones". La primera es la única en inglés. Lo
encontramos el 2026-11-29 al probar `etapa1-sales-header-limpieza` con `admin@ticketera.local`.

La etiqueta está en `packages/ticketera-ui/src/ticketera_ui/entradas.py` (tupla
`("identity", "Identity", "/admin/usuarios", True)`), y también en la spec `platform/user-menu`
(requisitos "Secciones del menú por rol" y "Destinos de la sección Servicios": escenarios de las
líneas 121 y 141), en `packages/ticketera-ui/tests/unit/test_entradas.py` y en
`packages/ticketera-ui/README.md`.

## Pendiente

- Elegir el nombre en español. Propuesta: **"Usuarios"**, porque la entrada lleva a
  `/admin/usuarios` y nombra lo que el admin hace ahí. La alternativa literal es "Identidad".
- Cambiar la etiqueta en `entradas.py`, los tests y el README de `ticketera-ui`.
- Delta MODIFIED de `platform/user-menu` con los escenarios que nombran "Identity".
- Revisar el mockup `docs/mockups/platform/menu-usuario.svg` y el README raíz (paso 16), si nombran
  "Identity".

## Criterios de aceptación

- Ninguna etiqueta del menú de usuario está en inglés.
- Para un `admin`, la sección "Servicios" muestra el nombre nuevo primero y sigue llevando a
  `http://localhost:3001/admin/usuarios`.
- `uv run pytest packages/ticketera-ui/tests` y `openspec validate --specs --strict` pasan.

## Comments

- 2026-12-03: se eligió "Usuarios". Lo implementa `etapa1-platform-menu-ajustes`.
- 2026-12-03: estado `done`; `etapa1-platform-menu-ajustes` cambió la etiqueta a "Usuarios" (#114).
