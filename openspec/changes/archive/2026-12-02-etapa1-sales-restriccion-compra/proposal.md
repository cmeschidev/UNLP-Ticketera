# Proposal

## Why

La spec de navegación (`.scratch/navegacion/spec.md`) decidió que ni el administrador ni el
organizador compran entradas, aunque su cuenta también tenga `customer`: el owner gestiona sus
eventos y no debe poder comprar los propios ni los ajenos con la misma cuenta. Hoy sales solo
excluye al `admin` (`etapa1-sales-historial-admin`), así que un `event_owner` con `customer` reserva y
paga como cualquier cliente.

Pertenece a la Etapa I: ajusta la compra de entradas, que es parte del núcleo de
`docs/requerimientos.pdf` (tipos de usuario y compra de entradas).

## What Changes

- **Quién compra:** compra quien tiene `customer` y no tiene `admin` ni `event_owner`.
- **API:** `POST /api/v1/reservations` y el checkout responden 403 a un usuario con `event_owner`,
  tenga o no `customer`.
- **Páginas:** "Reservar" en la página del evento y "Pagar" en la página de la reserva muestran
  "Tu usuario no puede comprar entradas." a un owner, sin reservar ni pagar. En `/mis-entradas`, el
  link al catálogo no aparece para un owner.
- **Sin cambios:** el owner sigue viendo sus entradas anteriores (`GET /api/v1/tickets` y
  `/mis-entradas`), sus reservas y "Mis reservas". Puede recibir cortesías en la Etapa II.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `sales/reservations`: "Crear una reserva", "Reserva desde la página del evento" y "Página de la
  reserva" excluyen también a `event_owner`.
- `sales/checkout`: "Iniciar el pago de una reserva" excluye también a `event_owner`.
- `sales/tickets`: "Página de mis entradas" no muestra el link al catálogo a un owner.

## Impact

- sales: `presentation/roles.py` (`puede_comprar`, `require_comprador`) y sus tests. Las páginas y
  la API ya usan esa regla, así que no cambian.
- Sin cambios de base, contratos, eventos ni contenedores.
- La página de solicitud del rol de owner en catalog debería avisar que un owner no compra: queda
  para `etapa1-catalog-solicitud-event-owner`.
- **Rollback:** revertir el commit del change; no hay datos que migrar.
