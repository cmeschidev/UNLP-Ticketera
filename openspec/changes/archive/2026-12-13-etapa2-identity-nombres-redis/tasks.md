# Tasks

Todo el change es de `services/identity`, salvo los pasos del `README.md` raíz.

## 1. Streams

- [x] 1.1 `infrastructure/sql.py`: `STREAM_USUARIO` y `STREAM_SOLICITUD_ROL` pasan a `identity.usuario` e `identity.solicitud_rol`; los tests usan las constantes.
- [x] 1.2 Migración `e5b2c8d1f047` que renombra `outbox.stream`, con downgrade; verificar con un test de migración de ida y vuelta.
- [x] 1.3 `infrastructure/outbox.py`: `XADD` con `maxlen=MAXLEN_STREAM` (10.000) y `approximate=True`; verificar con un test del relay.

## 2. Cierre

- [x] 2.1 README de identity y `README.md` raíz (pasos con `XRANGE`).
- [x] 2.2 Suite completa de identity, `ruff check`, `ruff format --check` y `openspec validate etapa2-identity-nombres-redis --strict`.
