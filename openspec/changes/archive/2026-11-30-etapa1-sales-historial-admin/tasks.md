# Tasks

Todo el trabajo es de sales, en la capa `presentation` (no se tocan `domain/`, `application/` ni
`infrastructure/`). Rutas relativas a `services/sales/`. Los tests corren con
`uv run --package sales pytest`.

## 1. sales / presentation / api: mis entradas para customer o admin

- [x] 1.1 En `sales/presentation/api/compras.py`, cambiar la dependencia de `mis_tickets` a
  `require_roles("customer", "admin")` y su descripción OpenAPI a "Requiere el rol `customer` o
  `admin`" (decisiones 1 y 4 del design).
- [x] 1.2 En `tests/integration/test_api_compras.py`, ampliar `test_mis_tickets` o agregar tests según
  los escenarios de "Mis entradas por la API":
  - un token con `roles=("admin",)` del mismo usuario que compró recibe 200 con sus tickets
  - un admin sin compras recibe `[]`
  - un admin no ve tickets de otro usuario
  - `event_owner` solo y un token de servicio siguen recibiendo 403, y sin token, 401

  Verificar que pasan con `uv run --package sales pytest services/sales/tests/integration/test_api_compras.py`.
- [x] 1.3 Crear `sales/presentation/roles.py` con `puede_comprar(roles)` y `require_comprador`, y
  usar `require_comprador` en `POST /api/v1/reservations` y en el checkout, con sus descripciones
  OpenAPI (decisión 3). Agregar en `tests/integration/test_api_reservas.py` y `test_api_compras.py`
  que un token con `roles=("admin",)` o `("admin", "customer")` recibe 403 al reservar y al pagar.
- [x] 1.4 En `tests/unit/test_api.py`, verificar que la descripción OpenAPI de `GET /api/v1/tickets`
  menciona `customer` y `admin`, y que sigue documentando 200, 401 y 403. Pasa con
  `uv run --package sales pytest services/sales/tests/unit/test_api.py`.

## 2. sales / presentation / pages: mis entradas sin link de compra para quien no compra

- [x] 2.1 En `sales/presentation/pages/mis_entradas.py`, agregar a `MisEntradasState` el campo
  `puede_comprar: bool = False`. Calcularlo en `on_load` con `puede_comprar(session.principal.roles)`,
  a partir de la sesión ya resuelta. Mostrar el link "Ver el catálogo de eventos" con
  `rx.cond(M.puede_comprar, ...)` (decisión 2). En `pages/evento.py` ("Reservar") y
  `pages/reserva.py` ("Pagar"), usar `puede_comprar` y mostrar "Tu usuario no puede comprar
  entradas." (decisión 3).
- [x] 2.2 Tests de la página, en `tests/unit/test_pages.py` o en un `test_pagina_mis_entradas.py` nuevo,
  con el `on_load` real sobre un State simulado, como los tests existentes:
  - `customer` sin tickets: `puede_comprar` verdadero
  - `admin` sin `customer`: `puede_comprar` falso y la lista de eventos con sus tickets
  - `admin` con `customer`: `puede_comprar` falso
  - "Reservar" y "Pagar" con `admin` (con o sin `customer`) muestran el mensaje y no llaman al caso
    de uso, en `test_pagina_evento.py` y `test_pagina_reserva.py`
  - el render de la página contiene el link condicionado por `puede_comprar`

  Verificar que pasan con `uv run --package sales pytest services/sales/tests/unit`.

## 3. Calidad y documentación

- [x] 3.1 `uv run --package sales pytest services/sales/tests/unit`, los tests de integración de sales,
  `uv run ruff check`, `uv run ruff format --check` y
  `openspec validate etapa1-sales-historial-admin --strict` pasan.
- [x] 3.2 En el README, al final del paso 14 (detalle de una entrada), agregar la verificación del
  admin con los pasos del "Migration Plan" del design. El admin no puede reservar. El cliente
  compra, el admin le asigna `admin` en `http://localhost:3001/admin/usuarios` y el cliente vuelve a
  entrar. Entonces ve sus entradas en `http://localhost:3003/mis-entradas`, `GET /api/v1/tickets` con
  su token responde 200 y reservar le muestra "Tu usuario no puede comprar entradas". Cerrar el paso
  con `docker compose down -v` para volver al estado inicial.

## 4. Verificación integral

- [x] 4.1 Desde un clon limpio y solo con Docker, `docker compose up --build` levanta todo el sistema y
  el paso del README de la tarea 3.2 se cumple como está escrito:
  - `admin@ticketera.local`, con `admin` y `customer`, no puede reservar
  - un cliente al que se le asignó `admin` ve sus entradas y no puede reservar
  - un admin sin entradas ve "Todavía no tenés entradas" sin el link al catálogo
  - `cliente@ticketera.local` sigue comprando y viendo sus entradas como antes

## Workflow follow-up

- Crear la rama `feature/sales/etapa1-sales-historial-admin` desde `service/sales` antes de
  implementar. Mover este change a esa rama.
- Archivar el change en esa rama, con la entrada en `docs/bitacora.md` y
  `openspec validate --specs --strict` en verde, y abrir el PR contra `service/sales`. Tiene que
  llegar a `dev` antes que los issues 02 (identity) y 03 (platform) de `.scratch/admin-sin-customer/`,
  o al mismo tiempo.
- Marcar como hecho el issue `.scratch/admin-sin-customer/issues/01-sales-historial-admin.md`.
