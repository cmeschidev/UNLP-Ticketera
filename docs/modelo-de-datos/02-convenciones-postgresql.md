# 02 — Convenciones PostgreSQL

> **PROPUESTA PENDIENTE DE APROBACIÓN — PROVISIONAL.**
> La skill de convenciones/documentación PostgreSQL que debe incorporar Claudio **sigue sin estar
> disponible**. En `origin/dev` (`af381e0`) hay siete skills en `.agents/skills/`: `domain-modeling`,
> `grill-me`, `grilling`, `semver`, `setup-matt-pocock-skills`, `skill-finder` y `to-spec`.
> `.claude/skills/` contiene punteros a ellas además de las `openspec-*`; `.opencode/skills/`
> contiene las `openspec-*`. Ninguna establece convenciones PostgreSQL, SQLModel ni Alembic.
> Ninguna regla de este archivo debe presentarse como oficial ni aplicarse como cambio automático de
> código, nombres o migraciones.

Cuando la skill exista, el procedimiento será:

1. Leer su `SKILL.md` y cualquier referencia que indique.
2. Reemplazar este bloque provisional por las reglas oficiales, citando la skill.
3. Revisar las excepciones actuales del código y decidir cuáles se documentan y cuáles requieren
   migración.
4. Dejar aquí solo las decisiones no cubiertas por la skill, marcadas como
   **PROPUESTA PENDIENTE DE APROBACIÓN**.

Las reglas vigentes que no dependen de esa skill son las de `openspec/config.yaml`: un schema por
servicio, propiedad exclusiva de los datos, DTOs en `presentation/api/`, APIs bajo `/api/v1` y
prohibición de joins, FKs o vistas entre schemas (`:43-82`).

## Matriz de reglas provisionales

| Elemento | Regla propuesta | Estado / excepciones verificadas | Evidencia |
| --- | --- | --- | --- |
| Schema | Un schema por servicio, con el mismo nombre del rol; modelos sin `schema=` y `search_path` del rol | **IMPLEMENTADO EN DEV** | `packages/ticketera-dbtools/src/ticketera_dbtools/provision.py:3-5,86-91`; `openspec/config.yaml:62-71` |
| Tablas | `snake_case`, singular, español del bounded context | Excepciones implementadas: `log_entry`, `outbox`, `fake_gw_cobro` | modelos de los cuatro servicios; `services/payments/payments/infrastructure/models.py:180-184` |
| Columnas | `snake_case`; `id` solo para PK local; referencias `<entidad>_id` | Excepción semántica: `event_id` es ID de mensaje, no referencia a `evento` | `services/identity/identity/domain/events.py:22`; `services/payments/payments/domain/eventos.py:12-19`; `openspec/config.yaml:97-104` |
| PK | `id` para entidad propia; business keys cuando ya son contrato | Implementado: `client_id`, `evento_id` en retención, `clave + operación`, pares de rol | `services/identity/identity/infrastructure/models.py:87,94-100`; `services/payments/payments/infrastructure/models.py:68-76,146-157` |
| FK | Solo dentro del mismo schema; nombrar `fk_<tabla>_<columna>` en futuras migraciones | Las FK actuales no tienen nombre explícito; no hay FK cross-schema | migraciones de identity y payments; `openspec/config.yaml:68-69` |
| `ON DELETE` | `CASCADE` cuando la fila no vive sin el padre; sin acción en ledger inmutable | Excepción: `asiento.transaccion_id` no declara `ondelete` | `services/identity/alembic/versions/6d1bab757700_initial_revision.py:82,92,107`; `services/payments/alembic/versions/9a8de93e42b9_pagos.py:218-221` |
| Índices | `ix_<tabla>_<columna[s]>` | Cumplido en la mayoría; `ix_log_entry_*` y `ix_asiento_cuenta_evento` son ejemplos | `packages/ticketera-logging/src/ticketera_logging/db.py:32-36`; `services/payments/payments/infrastructure/models.py:133-136` |
| UNIQUE | `uq_<tabla>_<columna[s]>` | Cumplido donde hay nombre; sin nombre: `email`, `token_hash` y `orden_id` | migraciones de identity y payments |
| CHECK | `ck_<tabla>_<regla>` | Implementado: `ck_asiento_debe_o_haber`, `ck_sector_capacidad_positiva`, `ck_sector_precio_no_negativo`, `ck_sector_asientos_por_fila`, `ck_asiento_numero_positivo`, `ck_evento_tipo` | `services/payments/alembic/versions/9a8de93e42b9_pagos.py:217`; `services/catalog/alembic/versions/b7e4c2a9d1f6_sectores_con_asientos.py:79-93`; `services/catalog/alembic/versions/e5b2c8d1f7a3_tipo_e_imagenes_del_evento.py:29` |
| Importes | `NUMERIC(p,2)` en BD, `Decimal` en dominio, `str` en JSON | Implementado en payments; planeado en catalog | `services/payments/payments/infrastructure/models.py:23-24,38-43`; `openspec/changes/etapa1-catalog-listar-eventos/design.md:120-125` |
| Timestamps | Campos nuevos con sufijo `_en`; sobre de eventos con `occurred_at`/`published_at` | Mezcla actual: `timestamp`, `ts`, `creada_en`, `actualizada_en`, `occurred_at`, `published_at` | `packages/ticketera-logging/src/ticketera_logging/db.py:39`; `services/payments/payments/infrastructure/models.py:101,114-117` |
| IDs entre servicios | Referencia por id + contrato HTTP/evento; nunca FK cross-schema | **IMPLEMENTADO EN DEV** en payments; planeado en catalog | `openspec/config.yaml:61,68-69`; `openspec/changes/etapa1-catalog-listar-eventos/design.md:73-75` |
| Defaults | Declarar `server_default` en BD cuando el valor deba existir fuera del ORM | Hoy hay defaults de ORM sin `server_default`; decisión pendiente | modelos y migraciones de identity/payments |
| DTOs | Pydantic en `presentation/api/`; dominio nunca expuesto directamente | **IMPLEMENTADO EN DEV** | `openspec/config.yaml:76-78`; `services/identity/identity/presentation/api/schemas.py`; `services/payments/payments/presentation/api/schemas.py` |
| API | REST JSON bajo `/api/v1`, OpenAPI completo | **IMPLEMENTADO EN DEV** | `openspec/config.yaml:75-82`; routers de los cuatro servicios |
| Nomenclatura del change de Catalog | Rutas técnicas en inglés; dominio/DTOs/campos JSON en español | Convención cerrada para ese change, no global | `openspec/changes/etapa1-catalog-listar-eventos/design.md:45-65` (solo en rama feature) |

## Excepciones que requieren consenso, no renombrado automático

Estas situaciones se documentan; no se propone modificarlas sin aprobación:

- `event_id` vs `evento_id` tienen significados distintos.
- `usuario_id` aparece en BD/FK y `user_id` en JWT, DTO, `Principal` y bitácora.
- `organizador_id` (catálogo planeado) y `owner_id` (payments implementado) **no se declaran
  equivalentes**; la relación queda pendiente de decisión.
- Las longitudes de ID observadas son 36, 64 y 128 según el campo; no hay una regla global vigente.
- Los nombres de FKs/UNIQUE sin nombre no se renombran en esta documentación.

## Reglas que ya son obligatorias en OpenSpec

Estas no son provisionales; están escritas en `openspec/config.yaml` y se conservan independientemente
de la skill de Claudio:

- Cada microservicio es dueño de sus datos y no accede directamente a la base de otro (`:48-50`).
- Cada servicio tiene su propio schema, usuario y tabla de versiones (`:62-67`).
- Quedan prohibidos queries, joins, foreign keys y vistas entre schemas (`:68-69`).
- Los servicios se comunican por API HTTP o eventos (`:72-74`, `:94-106`).
- Los cambios de estado que un cliente puede reintentar exigen `Idempotency-Key` (`:111-122`).
- Los logs incluyen `request_id` y, cuando aplica, `user_id` (`:152-180`).
