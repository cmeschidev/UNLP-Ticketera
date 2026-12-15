# Recommendations — Etapa II

Status: entrega integrada; queda seguimiento de latencia sin Redis

El alcance incluye localidad estructurada, contratos de historial y vendidos de Sales,
servicio y persistencia propios, motor determinista, caché y UI en Catalog. Ver
[arquitectura](../../docs/arquitectura.md) y [validación final](../../docs/validacion-recommendations-etapa2.md).

## Issues

- [01 — Entrega integrada](issues/01-entrega-integrada.md): `done`.
- [02 — Latencia sin Redis](issues/02-latencia-sin-redis.md): `needs-triage`.

## Comments

- 2026-12-14: la regresión y el recorrido funcional quedaron registrados sobre
  `91e3ced0dbd951380bb48bd4c10584d40aa454f7`. La mejora de resiliencia y los contratos
  de mensajería no quedan cerrados con esta entrega.
