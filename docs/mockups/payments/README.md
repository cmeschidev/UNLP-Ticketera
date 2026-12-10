# Mockups de payments

Wireframes de las pantallas de la interfaz Reflex de `payments` (`http://localhost:3004`). Cada
archivo es un SVG generado como texto: el mismo archivo es la fuente editable (con cualquier
editor de texto o con Inkscape) y se ve en el navegador.

| Ruta | Acceso | Mockup |
|---|---|---|
| `/checkout/[intento_id]` | el cliente de la orden | [checkout.svg](checkout.svg) |
| `/checkout/[intento_id]/resultado` | el cliente de la orden | [resultado.svg](resultado.svg) |
| `/fake-gw/[gateway]/pagar/[referencia]` | pública (página del gateway simulado) | [gateway-simulado.svg](gateway-simulado.svg) |
| `/owner/saldo` | `event_owner` | [owner-saldo.svg](owner-saldo.svg) |
| `/simulador` | `admin`, con `PAYMENTS_SIMULADOR=true` | [simulador.svg](simulador.svg) |

La ruta `/` no tiene pantalla propia: lleva a la entrada de tiketeAR, `/events` de catalog.
