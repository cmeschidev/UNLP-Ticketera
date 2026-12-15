# Proposal

## Why

Los servicios comparten un solo Redis y payments nombra la configuración de fallas de sus pasarelas
simuladas con una abreviatura en inglés (`payments:fakegw:<pasarela>:fallas`). Además, el stream
`payments.pago` crece sin tope: Redis guarda todos los eventos publicados aunque la fuente durable
sea el outbox de la base. ADR-0004 (`docs/adr/0004-nombres-de-claves-en-redis.md`, en revisión en
platform) fija la convención: claves internas `<servicio>:<componente>:...` en español y streams con
tope. Es el issue 03 de `.scratch/nombres-en-redis` (en la rama de documentación de platform).

## What Changes

- La configuración de fallas de cada pasarela simulada pasa a
  `payments:simulador_de_pagos:<pasarela>:fallas`. Las rutas, las páginas, las variables
  `FAKE_GW_*` y el módulo `fake_gateways` no cambian.
- El relay del outbox publica en `payments.pago` con `MAXLEN ~ 10000`: Redis conserva unos 10.000
  eventos como máximo y descarta los más viejos.

## Etapa y requisitos

Etapa II: orden de Redis, que es parte de la caché y la mensajería del enunciado. No cambia ningún
requisito de `docs/requerimientos.pdf`.

## Capabilities

### New Capabilities

Ninguna.

### Modified Capabilities

- `payments/simulator`: nombre de la clave de las fallas en caliente.
- `payments/payment-intents`: tope del stream `payments.pago`.

## Impact

- `services/payments/payments/fake_gateways/fallas.py` (clave) e
  `infrastructure/outbox.py` (tope), con sus tests.
- Al desplegar, la configuración de fallas guardada con la clave vieja no se lee: las pasarelas
  vuelven a los valores de `FAKE_GW_*`. La clave vieja queda huérfana y se borra a mano.
- Sales y el simulador leen `payments.pago` igual que antes.
