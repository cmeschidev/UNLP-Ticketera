# Simulador de pagos y tope del stream de payments

Status: done

Ver [la spec](../spec.md) y [ADR-0004](../../../docs/adr/0004-nombres-de-claves-en-redis.md).

## Qué se pide

- `payments:fakegw:<pasarela>:fallas` pasa a `payments:simulador_de_pagos:<pasarela>:fallas`
  (función de la clave en `fake_gateways/fallas.py`). Las rutas, las páginas y el nombre del
  módulo no cambian.
- El relay del outbox publica en `payments.pago` con `MAXLEN ~ 10000`.

## Por qué

`fakegw` es una abreviatura en inglés de lo que la spec `payments/simulator` llama simulador. El
stream crece sin tope.

## Pruebas

Los tests del simulador leen y escriben la clave nueva, y los del outbox respetan el tope. Con el
sistema levantado, configurar una falla desde la página del simulador crea
`payments:simulador_de_pagos:<pasarela>:fallas`.

## Dependencias

Ninguna. La configuración de fallas guardada con la clave vieja se pierde: vuelve a los valores
por defecto.

## Comments

- 2026-12-13: creado. needs-triage hasta revisar ADR-0004.
- 2026-12-13: done con el PR #220 (`etapa2-payments-nombres-redis`). ADR-0004 aceptado.
