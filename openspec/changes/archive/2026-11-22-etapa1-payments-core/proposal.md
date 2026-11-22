# Proposal

## Why

payments es hoy un esqueleto, y la compra de tickets de la Etapa I necesita cobrar. Además de
cobrar, tiene que:
- separar la comisión de tiketeAR de lo que le corresponde a cada event owner;
- retener ese dinero hasta que el evento termine, para cubrir cancelaciones y devoluciones;
- avisarle a sales que una orden se pagó.

Todo esto sin depender de gateways reales, que en el TP no están disponibles, pero recorriendo el
mismo flujo que con un gateway real (redirección, webhook firmado, consulta de estado) y
tolerando que el gateway falle.

## What Changes

- **Intentos de pago para sales:**
  - `POST /api/v1/intentos-de-pago`, solo para servicios con `payments:client` y con
    `Idempotency-Key`, devuelve la URL de checkout;
  - consulta del intento;
  - vencimiento automático;
  - eventos `payments.pago.aprobado` y `payments.pago.vencido` en el stream `payments.pago`, con
    outbox transaccional.
- **Checkout hospedado en payments** (`:3004/checkout/{intento_id}`), con la estética común:
  - el cliente elige el medio de pago entre los gateways disponibles;
  - reintenta si un pago se rechaza;
  - vuelve a la `return_url` de sales.
- **Gateways simulados:** "Mercado Pago (simulado)" y "MODO (simulado)", detrás de un puerto
  común. Cada uno:
  - tiene su página de pago con aprobar, rechazar, dejar pendiente y abandonar;
  - manda webhooks firmados con HMAC;
  - tiene una API de consulta por HTTP;
  - acepta fallas inyectables (caído, latencia, tasa de error, webhooks perdidos).
- **Resiliencia frente a los gateways:** timeouts, reintentos con backoff solo en operaciones
  idempotentes y un circuit breaker por gateway compartido entre procesos (librerías `httpx`,
  `tenacity` y `pybreaker`). Además, conciliación periódica de los cobros sin respuesta y
  verificación de cada webhook contra el estado real del gateway.
- **Ledger de doble entrada:**
  - por cada pago aprobado asienta el cobro, la comisión de tiketeAR (porcentaje y fijo
    configurables, congelados en el intento) y lo retenido para el owner;
  - retención por evento hasta su fin + N días;
  - liberación automática a disponible;
  - liquidaciones a owners con transferencia simulada;
  - consulta de saldo para el owner.
- **Administración de retenciones:** el admin puede bloquear o desbloquear la retención de un
  evento y corregir su fecha de fin. La fecha llega como snapshot desde sales; los eventos de
  catalog quedan para más adelante.
- **Simulador** (`:3004/simulador`), solo para `admin` y solo con `PAYMENTS_SIMULADOR=true`:
  - crea órdenes de prueba por la API real, como si fuera sales;
  - muestra la línea de tiempo del pago, los eventos publicados, el ledger y el estado de los
    circuit breakers;
  - permite inyectar fallas en caliente, forzar la liberación y generar liquidaciones.

## Etapa y requisitos

Etapa I (Core) de `docs/requerimientos.pdf`: "compra de tickets" y "APIs". Deja preparado el
reembolso para "devoluciones" de la Etapa III (el puerto de gateway y el ledger lo contemplan,
pero no se implementa).

## Capabilities

### New Capabilities
- `payments/payment-intents`: contrato con sales: creación idempotente y consulta de intentos de
  pago, estados, vencimiento y eventos `payments.pago.*`.
- `payments/checkout`: páginas de checkout y resultado para el cliente, elección de gateway,
  reintento y regreso a sales.
- `payments/gateway-integration`: puerto de gateway, gateways simulados, webhooks, conciliación,
  resiliencia e inyección de fallas.
- `payments/ledger`: comisiones, asientos de doble entrada, retención por evento, liberación,
  liquidaciones y saldos de owners.
- `payments/simulator`: página de simulación de compras para probar y demostrar el flujo de
  pago.

### Modified Capabilities
- Ninguna. `payments/service-base` no cambia.

## Impact

- **payments:**
  - dominio, aplicación, infraestructura y presentación nuevos;
  - tablas nuevas en el schema `payments`;
  - tareas en segundo plano para relay, vencimiento, conciliación y liberación;
  - dependencias `httpx`, `tenacity` y `pybreaker`.
- **sales:** cuando implemente la compra, creará intentos con su cliente de servicio `sales` y
  consumirá `payments.pago`. Este change no toca sales; el simulador hace de sales.
- **catalog:** ninguno. `etapa1-catalog-contrato-eventos` define los eventos que payments podrá
  consumir más adelante.
- **Depende de:**
  - `etapa1-identity-service-clients`, por el cliente `payments-simulador` y los tokens de
    servicio;
  - `etapa1-platform-service-tokens`, por `require_service` y `ServiceAuth`.
- **docker-compose:**
  - variables nuevas de payments (comisión, días de retención, simulador, secretos de los
    gateways simulados, cliente de servicio);
  - sin contenedores ni puertos nuevos.
- **Plan de rollback:**
  - revertir el merge y aplicar el `downgrade` de la migración, que borra las tablas nuevas del
    schema `payments`;
  - sales todavía no depende de payments, así que no hay consumidores que romper;
  - en Etapa I los datos son de prueba (gateways simulados), así que perderlos no tiene impacto
    real.
