# Design

## Context

`etapa1-sales-historial-admin` concentró la regla de quién compra en `puede_comprar(roles)` de
`sales/presentation/roles.py`. La usan la dependencia `require_comprador` de la API (reservar y
pagar) y las páginas del evento, de la reserva y de Mis entradas.

Afecta solo a sales (contexto de ventas, agregados Reserva y Orden), sin eventos de dominio ni
contratos nuevos. Roles: reservar y pagar exigen `customer` y la ausencia de `admin` y de
`event_owner`; el resto de los endpoints no cambia.

## Goals / Non-Goals

**Goals:**
- Que un `event_owner` no reserve ni pague, por la API ni por las páginas.

**Non-Goals:**
- Quitar `customer` al asignar `event_owner` en identity: los roles siguen siendo acumulables, y la
  regla se aplica en sales.
- Las cortesías para owners, que son de la Etapa II.

## Decisions

- **Una sola regla:** `puede_comprar` suma `event_owner` a los roles que excluyen; como todo pasa por
  ahí, la API y las páginas cambian juntas.
- **Mensaje del 403:** pasa de "Un administrador no puede comprar entradas" a "Tu usuario no puede
  comprar entradas", el mismo texto de las páginas, que ahora vale para los dos roles. El evento de
  log pasa a `auth_no_compra`, con los roles que lo impiden.
- **Alternativa descartada:** chequear el rol en cada página y endpoint. Duplica la regla y ya
  existe el punto único.

## Risks / Trade-offs

- Un usuario de demo con `event_owner` y `customer` que compraba deja de poder hacerlo: el recorrido
  del README se ajusta.
- Un token emitido antes de asignar `event_owner` sigue permitiendo comprar hasta que se renueve,
  igual que con `admin`.

## Despliegue

Sin cambios en `docker-compose.yml`: alcanza con reconstruir la imagen de sales.
