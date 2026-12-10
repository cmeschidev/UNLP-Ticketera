# 05 — Decisiones pendientes

Este archivo registra inconsistencias verificadas y puntos que requieren consenso. Ninguna fila
autoriza por sí sola un cambio de código, migración, spec o contrato.

| # | Tema | Estado | Evidencia | Decisión a consensuar |
| ---: | --- | --- | --- | --- |
| 1 | Skill PostgreSQL de Claudio | **PROPUESTA PENDIENTE DE APROBACIÓN** | En `origin/dev` (`af381e0`) hay siete skills en `.agents/skills/`: `domain-modeling`, `grill-me`, `grilling`, `semver`, `setup-matt-pocock-skills`, `skill-finder`, `to-spec`; ninguna define convenciones PostgreSQL/SQLModel/Alembic | Esperar a que se incorpore la skill específica; leerla antes de fijar convenciones definitivas. |
| 2 | `event_id` vs `evento_id` | **INCONSISTENCIA SEMÁNTICA VERIFICADA** | `services/identity/identity/domain/events.py:22`; `services/payments/payments/domain/eventos.py:12-19`; `services/payments/payments/infrastructure/models.py:34,109`; `openspec/config.yaml:97-104` | Mantener ambos conceptos con definición formal: `event_id` = mensaje/outbox; `evento_id` = evento de negocio. No unirlos. |
| 3 | `organizador_id` vs `owner_id` | **RESUELTO EN DEV para Catalog** | `services/catalog/catalog/infrastructure/models.py:35-46`; `services/payments/payments/infrastructure/models.py:33,150,164` | Catalog implementó `evento.owner_id VARCHAR(64)` y no existe `organizador_id`. **No se declara equivalencia** con `usuario.id`; mantener `owner_id` como identificador del organizador. |
| 4 | Longitud de ID de evento: 36 vs 64 | **DECISIÓN PENDIENTE** | `services/catalog/catalog/infrastructure/models.py:38` (36 implementado); `services/payments/payments/infrastructure/models.py:34,109,149,176` (64 implementado) | Aceptar 36 como generación local y 64 como límite de consumidor, o unificar. No reducir columnas existentes sin migración. |
| 5 | `user_id` / `usuario_id` / `cliente_id` / `owner_id` | **INCONSISTENCIA POR CONTEXTO** | `services/identity/identity/infrastructure/models.py:24,36,46,87`; `services/identity/identity/infrastructure/security.py:156-158`; `packages/ticketera-auth/src/ticketera_auth/validation.py:130-142`; `services/payments/payments/presentation/api/schemas.py:34-38` | Publicar glosario por capa y contexto. No renombrar lo implementado. En identity la columna es `cliente_servicio.client_id` (`services/identity/identity/infrastructure/models.py:87`), no `cliente_id`; `cliente_id` sin sufijo es el comprador en payments. |
| 6 | Contrato sales → payments | **DECISIÓN PENDIENTE** | `openspec/specs/payments/payment-intents/spec.md:3-7,11-15`; `services/sales/sales/infrastructure/models.py:1-4`; `openspec/specs/sales/service-base/spec.md:28-36` | Definir quién crea la orden y con qué ID. No agregar tablas de sales al diccionario sin implementación o spec. |
| 7 | `orden_id` UNIQUE en `intento_pago` | **DECISIÓN PENDIENTE** | `services/payments/payments/infrastructure/models.py:31`; `services/payments/alembic/versions/9a8de93e42b9_pagos.py:126-127`; `openspec/specs/payments/payment-intents/spec.md:57-60` | La regla implementada es “una orden, un intento”. Confirmar si se mantiene o si una orden podrá tener varios intentos. |
| 8 | Defaults solo de ORM, no `server_default` | **PROPUESTA PENDIENTE DE APROBACIÓN** | Modelos con `Field(default=True/0/None)` y migraciones sin `server_default`, p. ej. `services/identity/alembic/versions/6d1bab757700_initial_revision.py:67,69` | Decidir si futuras migraciones declaran defaults de BD. No alterar las tablas actuales en esta documentación. |
| 9 | FKs y UNIQUE sin nombre | **PROPUESTA PENDIENTE DE APROBACIÓN** | `services/identity/alembic/versions/6d1bab757700_initial_revision.py:71,82,92,107,109`; `services/payments/alembic/versions/9a8de93e42b9_pagos.py:127,218-221` | Adoptar `fk_<tabla>_<columna>` y `uq_<tabla>_<columna[s]>` solo en objetos nuevos; evaluar renombrados con migración separada. |
| 10 | Timestamps mezclados | **INCONSISTENCIA DE ESTILO** | `packages/ticketera-logging/src/ticketera_logging/db.py:39`; `services/payments/payments/infrastructure/models.py:101,114-117,128,156-157` | Aplicar `_en` a campos nuevos de dominio y conservar `occurred_at`/`published_at`/`timestamp`/`ts` por contrato existente. |
| 11 | `descripcion`: DTO 300 vs BD 500 | **COMPATIBLE, documentar** | `services/payments/payments/presentation/api/schemas.py:41`; `services/payments/payments/infrastructure/models.py:37` | Confirmar que el DTO es más estricto a propósito; no cambiar la columna. |
| 12 | Catálogo: feature vs dev | **RESUELTO EN DEV** | `services/catalog/catalog/infrastructure/models.py:25-91`; migraciones `2f647bd02629_eventos_y_sectores.py`, `e5b2c8d1f7a3_tipo_e_imagenes_del_evento.py` y `b7e4c2a9d1f6_sectores_con_asientos.py` | `evento`, `sector` y `asiento` están implementados en `dev`; las etiquetas de estos documentos se actualizaron para Catalog. |
| 13 | Semilla demo dentro de la migración 2.1 | **RESUELTO EN DEV** | Migraciones separadas `5759f691b78e_semilla_demo_de_eventos.py`, `d4e8f1a2b3c4_semilla_demo_eventos_adicionales.py`, `f1c9a4e6b2d8_semilla_landing.py`; `a3d8f2c6e9b1_owner_demo_de_la_semilla.py` | El DDL y las semillas demo quedaron en migraciones separadas. No requiere acción documental. |
| 14 | Convenciones PostgreSQL globales | **PROPUESTA PENDIENTE DE APROBACIÓN** | `02-convenciones-postgresql.md`; skill PostgreSQL no disponible entre las siete skills de `.agents/skills/` | Aprobar, rechazar o condicionar la matriz provisional después de revisar la skill de Claudio. |
| 15 | `GET /api/v1/events` y tablas `evento`/`sector`/`asiento` | **IMPLEMENTADO EN DEV** | `openspec/specs/catalog/event-catalog/spec.md`; `services/catalog/catalog/presentation/api/events.py`; `services/catalog/catalog/infrastructure/models.py:25-91` | La nomenclatura es específica de Catalog; no obliga a renombrar otros servicios. |

## Puntos que no están en discusión

Estos hechos tienen evidencia directa y no deben reabrirse como “propuesta”:

- Existen cuatro schemas de servicio: `identity`, `catalog`, `sales` y `payments`
  (`docker-compose.yml:37-49`; `packages/ticketera-dbtools/src/ticketera_dbtools/provision.py:64-92`).
- No hay FK cross-schema (`openspec/config.yaml:68-69`).
- `log_entry` está en los cuatro schemas (`packages/ticketera-logging/src/ticketera_logging/db.py:28-46`).
- `catalog` tiene tablas de dominio `evento`, `sector` y `asiento`
  (`services/catalog/catalog/infrastructure/models.py:25-91`), y `sales` tiene su modelo de
  inventario, reservas, órdenes y tickets (`services/sales/sales/infrastructure/models.py`).
- El ledger de payments tiene CHECK, trigger de balance y triggers de inmutabilidad
  (`services/payments/alembic/versions/9a8de93e42b9_pagos.py:23-53,209-260`).

## Orden sugerido de resolución

1. Incorporar y leer la skill PostgreSQL; cerrar la matriz provisional.
2. Definir el significado de `event_id` vs `evento_id` en el glosario.
3. ~~Decidir si `organizador_id` y `owner_id` son conceptos distintos.~~ Catalog implementó
   `evento.owner_id`; no existe `organizador_id`.
4. Decidir longitudes de ID de evento y el alcance de `orden_id` UNIQUE.
5. Recién entonces revisar nombres, defaults y migraciones futuras.

Este orden es una recomendación documental, **PROPUESTA PENDIENTE DE APROBACIÓN**.
