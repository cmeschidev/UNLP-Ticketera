# 02 — Logo compartido, raíz de sales y "Mis entradas" en el menú

Status: done
Spec: [`sales-menu-usuario`](../spec.md)
Change OpenSpec sugerido: `etapa1-sales-menu-usuario`
Depende de: tareas 1 y 2 de `etapa1-platform-navegacion` en `dev` (`logo_inicio()`, `pagina_raiz()`
y la entrada "Mis entradas" del menú en `ticketera-ui`)

## Contexto

El logo de sales arma su URL al compilar la interfaz, "Mis entradas" aparece solo si el cliente ya
tiene entradas (y cada página las consulta para saberlo) y la `/` de sales es una página de prueba.

## Pendiente

- Reemplazar el logo propio de `encabezado()` por `logo_inicio()` de `ticketera-ui`.
- Quitar "Mis entradas" del header, el parámetro `tiene_entradas` de `encabezado()` y el campo de los
  seis States.
- Quitar de `_cargar_sesion_header` la consulta a `consultar_tickets()`, y de `/compra/[id]` y
  `/mis-entradas` la escritura de `tiene_entradas`.
- Registrar `pagina_raiz()` en la `/` de sales y eliminar `presentation/pages/inicio.py` con su header.
- Actualizar los tests de encabezados, de páginas y de la raíz, y los mockups de `docs/mockups/sales/`.

## Criterios de aceptación

- El header de sales es: logo (link a `/events` tomado de la configuración en ejecución), "Mis
  reservas" para el customer con reservas pendientes y el menú de usuario al final.
- Un customer llega a "Mis entradas" desde el menú, tenga o no entradas.
- Ninguna página de sales consulta las entradas del usuario solo para el header.
- `http://localhost:3003/` lleva a `http://localhost:3002/events` sin pedir sesión.
- `uv run pytest services/sales/tests/unit`, `uv run ruff check` y `uv run ruff format --check` pasan.

## Comments

- 2026-12-03: el logo, la raíz y "Mis entradas" en el menú los implementó
  `etapa1-platform-navegacion`. "Mis entradas" para el admin se descartó: el menú la muestra solo a
  `customer` (`etapa1-platform-menu-ajustes`).

- 2026-11-29: queda bloqueado hasta que `ticketera-ui` tenga `logo_inicio()`, `pagina_raiz()` y "Mis
  entradas" en el menú. Si se hace antes, el customer pierde el link a sus entradas.
- 2026-11-29: "Mis entradas" en el menú pasa a ser también para `admin` (decisión D7 de
  `.scratch/admin-sin-customer/`). La parte del menú está en el issue 03 de esa spec, y la de
  `/mis-entradas` para el admin, en su issue 01.
