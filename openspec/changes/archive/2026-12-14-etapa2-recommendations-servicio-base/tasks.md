# Tasks

- [x] 1.1 Microservicio `recommendations` (capas domain/application/infrastructure/presentation,
  container, settings, FastAPI + Reflex mínimo) siguiendo las convenciones de notifications.
- [x] 1.2 Persistencia en el schema `recommendations`: migración inicial Alembic con
  `preferencia` (tipos JSONB), `vista` (PK usuario/evento/minuto) y `log_entry`.
- [x] 1.3 `GET`/`PUT /api/v1/preferencias` y `POST /api/v1/vistas` con la identidad siempre
  desde el token; deduplicación por minuto, ventana de 24 h y purga por retención (30 días).
- [x] 1.4 Compose: servicio en 8006/3006 con healthcheck, `db-init` con el schema nuevo,
  cliente de servicio `recommendations` (`catalog:reader`,
  `sales:recommendations_reader`) y variables en `.env.example`.
- [x] 1.5 Contrato formalizado en la capability `recommendations/preferences` y documentado
  en el README del servicio.
- [x] 1.6 Tests unitarios (dominio, casos de uso, API sin base, settings) e integración
  (persistencia, migraciones con downgrade, autorización, aislamiento, dedup y purga).
