# Tasks

Todo el trabajo es de sales, en la capa `presentation` (no se tocan `domain/`, `application/` ni
`infrastructure/`). Rutas relativas a `services/sales/`.

## 1. sales / presentation: header sin "Inicio"

- [x] 1.1 En `sales/presentation/pages/evento.py`, quitar de `encabezado()` el link "Inicio" en las dos
  ramas (Vars de Reflex y valores estáticos) y actualizar su docstring (decisiones 3 y 4 del design).
  El logo sigue llevando a `{catalog_ui_url}/events`.
- [x] 1.2 Actualizar `tests/unit/test_encabezados.py` según los escenarios de
  `specs/sales/service-base`: el visitante ve logo y menú, sin "Inicio", "Mis reservas" ni "Mis
  entradas" (renombrar `test_visitante_solo_inicio_y_menu`). El customer con reservas y entradas ve
  logo, "Mis reservas", "Mis entradas" y el menú en ese orden, sin "Inicio". El customer sin
  reservas ni entradas y los roles `event_owner` y `admin` ven solo logo y menú. El logo enlaza a
  `/events` de `CATALOG_UI_URL`. `evento_page()` no dibuja "Inicio". Se verifica con
  `uv run pytest services/sales/tests/unit/test_encabezados.py` en verde.

## 2. sales / presentation: sin `siguiente`

- [x] 2.1 Quitar el parámetro `siguiente` de `encabezado()` (y el `del siguiente`) y cambiar las seis
  llamadas a `encabezado(X.con_sesion, X.roles, X.reservas_pendientes, X.tiene_entradas)` en
  `evento.py`, `reserva.py`, `compra.py`, `entrada.py`, `mis_entradas.py` y `mis_reservas.py`.
- [x] 2.2 Quitar el campo `siguiente` de `EventoDisponibilidadState`, `ReservaState`, `CompraState`,
  `EntradaState`, `MisEntradasState` y `MisReservasState`, junto con su cálculo en `on_load` (en
  evento, también el `urlsplit` que solo servía para eso). Agregar a `test_encabezados.py` un test
  parametrizado que verifique que `"siguiente"` no está en `State.base_vars` de ninguno de los seis.
- [x] 2.3 Verificar que no queda código muerto: `grep -rn siguiente services/sales/sales` no
  devuelve nada (el `siguiente` de `test_pagina_compra.py` es otra variable y se queda) y
  `uv run pytest services/sales/tests/unit`, `uv run ruff check` y `uv run ruff format --check`
  pasan.

## 3. Documentación

- [x] 3.1 En el README, paso 1 de la página del evento de sales (`http://localhost:3003/eventos/e-1`),
  agregar que el header muestra el logo (lleva a `http://localhost:3002/events`) y el menú de usuario,
  sin "Inicio". Verificar que `docs/mockups/sales/` no muestra "Inicio" (`grep -l Inicio
  docs/mockups/sales/*.svg` vacío). Hoy ya no lo muestra, así que no se cambia.

## 4. Verificación integral

- [x] 4.1 Desde un clon limpio y solo con Docker, `docker compose up --build` levanta todo el sistema.
  En `http://localhost:3003/eventos/e-1` como visitante, como `cliente@ticketera.local` (con y sin
  reserva pendiente), como `owner@ticketera.local` y como `admin@ticketera.local`, el header coincide
  con los escenarios de `specs/sales/service-base`: sin "Inicio", el logo lleva a
  `http://localhost:3002/events` y el menú es el último elemento. Lo mismo en `/mis-reservas`,
  `/mis-entradas` y una `/compra/{id}`, y el README describe lo que se ve.

## Workflow follow-up

- Archivar el change en `feature/sales/etapa1-sales-header-limpieza`, con la entrada en
  `docs/bitacora.md` y `openspec validate --specs --strict` en verde, y abrir el PR contra
  `service/sales`.
- Marcar el issue `.scratch/sales-menu-usuario/issues/01-limpieza-del-header.md` como hecho.
