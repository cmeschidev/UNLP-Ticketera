# 01 — Historial de entradas para el admin

Status: done
Spec: [`admin-sin-customer`](../spec.md)
Change OpenSpec sugerido: `etapa1-sales-historial-admin` (rama `feature/sales/etapa1-sales-historial-admin`,
desde `service/sales`)
Depende de: nada. Tiene que llegar a `dev` antes que los issues 02 y 03, o al mismo tiempo.

## Contexto

Cuando identity haga cumplir que un admin no es cliente (issue 02), un usuario que compró entradas y
después pasa a ser admin pierde `customer`. Hoy `GET /api/v1/tickets` y la página `/mis-entradas`
exigen `customer`, así que no podría ver lo que compró. La decisión D4 dice que lo ve como historial,
solo en lectura.

## Pendiente

- `GET /api/v1/tickets` (mis tickets) acepta `customer` o `admin`. Sigue devolviendo solo los tickets
  del usuario autenticado, nunca los de otro.
- La página `/mis-entradas` acepta `customer` o `admin`.
- Un admin sin entradas ve un mensaje sin el link al catálogo para comprar (D7). El `customer` sin
  entradas sigue viendo "Todavía no tenés entradas" con el link.
- Reservar y pagar siguen solo para `customer`, sin cambios. Un test lo confirma para el admin.
- Delta MODIFIED de `sales/tickets`: "Mis entradas por la API" (hoy "SHALL exigir el rol `customer`"
  y el escenario "Sin sesión o sin rol") y "Página de mis entradas".
- Actualizar el README, en el paso de mis entradas.

## Criterios de aceptación

- Un `admin` con tickets propios consulta `GET /api/v1/tickets` y recibe 200 con sus tickets.
- Un `admin` sin tickets abre `/mis-entradas` y ve el mensaje sin el link de compra.
- Un `admin` que intenta reservar o pagar sigue recibiendo 403 en la API y "Tu usuario no puede
  comprar entradas" en la página.
- Un usuario con solo `event_owner`, o un token de servicio, sigue recibiendo 403.
- `uv run --package sales pytest services/sales/tests/unit`, `uv run ruff check`,
  `uv run ruff format --check` y `openspec validate --specs --strict` pasan.

## Comments
- 2026-11-30: en la prueba con Docker, `admin@ticketera.local` (con `admin` y `customer`) pudo
  comprar. Se suma a este issue que sales aplique D1 por su cuenta: con `admin` no se reserva ni se
  paga, tenga o no `customer` (API y páginas). El issue 02 de identity sigue haciendo falta para
  que los datos queden coherentes, pero ya no es la única barrera.
