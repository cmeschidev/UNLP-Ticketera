## Why

El diseño aprobado de recommendations lo ubicaba como microservicio independiente (N = 6),
dueño de las preferencias y de las visualizaciones, consumiendo catalog y sales solo por sus
APIs. Los incrementos 1 y 2 dejaron esos contratos listos; falta el servicio mismo, con su
persistencia, antes de construir el motor.

## What Changes

- Nuevo microservicio `services/recommendations/` con la arquitectura de notifications:
  capas `domain`, `application`, `infrastructure` y `presentation`, `container`, `settings`
  (por entorno, patrón `SettingsError`), FastAPI montada en la app Reflex (`api_transformer`)
  y los paquetes compartidos (`ticketera-auth`, `ticketera-logging`, `ticketera-ui`,
  `ticketera-assets`).
- Persistencia PostgreSQL en el schema propio `recommendations` (aprovisionado por `db-init`),
  con migraciones Alembic (`reflex db migrate`): `preferencia` y `vista`, más `log_entry`.
- `GET`/`PUT /api/v1/preferencias`: provincia, ciudad y tipos de evento del usuario; los tipos
  se persisten como array JSONB. Sin preferencias guardadas, el `GET` devuelve los defaults.
- `POST /api/v1/vistas`: registro de visualizaciones con deduplicación por (usuario, evento,
  minuto UTC); ventana de actividad de las últimas 24 h y retención de 30 días con purga
  oportunista al registrar.
- Autenticación con identity: la identidad sale siempre del access token (`current_user`),
  nunca del cuerpo. Los tokens de servicio reciben 403 en estos endpoints.
- Cliente de servicio `recommendations` aprovisionado en identity (compose) con los roles
  `catalog:reader` y `sales:recommendations_reader` para los incrementos siguientes; en este
  todavía no llama a otros servicios.
- Docker Compose: servicio en 8006/3006 con healthcheck contra `/health/ready`, `db-init`
  incluyendo el schema nuevo y variables en `.env.example`.

## Fuera de alcance

El motor de recomendación (tres estrategias), la caché de candidatos/resultados y la interfaz
del dashboard (la raíz compartida de Reflex alcanza por ahora). Tampoco se tocan las cachés de
catalog y sales en desarrollo (ADR-0003).
