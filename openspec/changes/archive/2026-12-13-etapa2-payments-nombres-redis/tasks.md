# Tasks

Todo el change es de `services/payments`.

## 1. Simulador de pagos

- [x] 1.1 `fake_gateways/fallas.py`: la clave pasa a `payments:simulador_de_pagos:<pasarela>:fallas` (función `_clave` y docstring); verificar con un test que lea la clave nueva en Redis.

## 2. Stream de eventos

- [x] 2.1 `infrastructure/outbox.py`: `XADD` con `maxlen=MAXLEN_STREAM` (10.000) y `approximate=True`; verificar con un test que el relay pase el tope.

## 3. Cierre

- [x] 3.1 README de payments: nombre de la clave y tope del stream.
- [x] 3.2 Suite completa de payments, `ruff check`, `ruff format --check` y `openspec validate etapa2-payments-nombres-redis --strict`.
