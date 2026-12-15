# Modelo de datos global

Documento de referencia del modelo de datos de tiketeAR (UNLP-Ticketera). Está escrito sobre la
rama `docs/modelo-de-datos`, creada desde `origin/dev` en el commit base
`b755930094991f2f9d395fab2f36a771eb84eb36` (`Merge pull request #28 from
cmeschidev/service/payments`) y actualizada por fast-forward al HEAD actual de `origin/dev`,
`af381e029500ce0163c84ba1cce23b3382f6599b`. Las citas `archivo:línea` se revalidaron contra
`af381e0`. La documentación no modifica código, migraciones ni specs.

La rama `feature/catalog/etapa1-catalog-listar-eventos` estaba en `9979b97` al momento de
redactar estos documentos y tiene tres commits que no están en `origin/dev`:
`4ff8150`, el merge `292f1e4` y `9979b97`. Por eso todo lo correspondiente a `catalog` se clasifica
por separado.

> Actualizado para la Etapa II (change `etapa2-catalog-gestion-sectores-asientos`): `catalog`
> incorpora las tablas `evento`, `sector` y `asiento` en `dev`, y las secciones de Catalog de estos
> documentos reflejan ese estado.

## Estados admitidos

Toda afirmación de estos documentos usa una de estas cuatro etiquetas:

| Etiqueta | Significado |
| --- | --- |
| **IMPLEMENTADO EN DEV** | Existe en el código, las migraciones o los contratos de `origin/dev` (`af381e0`). |
| **IMPLEMENTADO SOLO EN FEATURE** | Existe únicamente en `feature/catalog/etapa1-catalog-listar-eventos`; no está en `dev`. |
| **PLANIFICADO EN OPENSPEC** | Está descrito en un change de OpenSpec, pero no existe como tabla, migración ni endpoint implementado. |
| **PROPUESTA PENDIENTE DE APROBACIÓN** | Recomendación para consenso; no es una regla vigente ni autoriza cambios de código. |

No se usa “IMPLEMENTADO” sin calificador. En particular, las entidades de dominio `Evento`, `Sector`
y `Asiento` de Catalog **son tablas PostgreSQL** desde la Etapa II: `catalog.evento`,
`catalog.sector` y `catalog.asiento` existen en `dev` con sus migraciones. El resto de las
referencias a `catalog` en estos documentos se actualizó contra la rama
`feature/catalog/etapa2-catalog-gestion-sectores-asientos`.

## Índice

1. [`01-diccionario-de-datos.md`](./01-diccionario-de-datos.md) — tablas y columnas por schema.
2. [`02-convenciones-postgresql.md`](./02-convenciones-postgresql.md) — convenciones **provisionales**.
3. [`03-matriz-identificadores.md`](./03-matriz-identificadores.md) — IDs compartidos y nombres por servicio.
4. [`04-relaciones-entre-servicios.md`](./04-relaciones-entre-servicios.md) — FK reales, FK planeada y referencias lógicas.
5. [`05-decisiones-pendientes.md`](./05-decisiones-pendientes.md) — inconsistencias y consenso requerido.

## Fuentes consultadas

### Arquitectura y gobernanza

- `openspec/config.yaml:43-71` — monorepo, bounded contexts, base por servicio, prohibición de
  joins/FKs/vistas entre schemas.
- `openspec/config.yaml:75-82` — REST JSON bajo `/api/v1`, DTOs Pydantic, OpenAPI.
- `openspec/config.yaml:92-109` — lenguaje ubicuo, eventos de dominio, outbox, idempotencia de consumidores.
- `openspec/config.yaml:111-122` — unicidad en base, bloqueo y `Idempotency-Key`.
- `openspec/config.yaml:152-180` — logging estructurado, `request_id` y `user_id`.
- `openspec/specs/platform/service-databases/spec.md:22-34` — rol y schema por servicio.
- `packages/ticketera-dbtools/src/ticketera_dbtools/provision.py:1-5` y `:64-92` — creación del rol,
  creación del schema y `search_path`.
- `docker-compose.yml:37-49` — servicios aprovisionados: `identity,catalog,sales,payments`.

### Modelos y migraciones

- `packages/ticketera-logging/src/ticketera_logging/db.py:28-46` — modelo compartido `LogEntry`.
- `services/identity/identity/infrastructure/models.py:21-100`.
- `services/identity/alembic/versions/6d1bab757700_initial_revision.py:23-113`.
- `services/identity/alembic/versions/3afef2dbf93c_clientes_de_servicio.py:22-40`.
- `services/payments/payments/infrastructure/models.py:27-195`.
- `services/payments/alembic/versions/9a8de93e42b9_pagos.py:64-260`.
- `services/payments/alembic/versions/e8fd7cdec5a0_initial_revision.py:23-41`.
- `services/catalog/catalog/infrastructure/models.py:25-91` — tablas `evento`, `sector` y `asiento`.
- `services/sales/sales/infrastructure/models.py:1-4` — en `dev` solo registra `LogEntry`.
- `services/catalog/alembic/versions/a63b5652060a_initial_revision.py:23-41`.
- `services/catalog/alembic/versions/2f647bd02629_eventos_y_sectores.py:22-55`.
- `services/catalog/alembic/versions/b7e4c2a9d1f6_sectores_con_asientos.py:65-115`.
- `services/catalog/alembic/versions/a8d3f1c5e7b2_fin_del_evento.py`.
- `services/sales/alembic/versions/6cf94c69c60d_initial_revision.py:23-41`.

### Contratos y specs vigentes en `dev`

- `openspec/specs/identity/user-accounts/spec.md`, `identity/sessions/spec.md`,
  `identity/role-management/spec.md` e `identity/service-clients/spec.md`.
- `openspec/specs/payments/payment-intents/spec.md`, `payments/checkout/spec.md`,
  `payments/gateway-integration/spec.md`, `payments/ledger/spec.md`, `payments/simulator/spec.md`.
- `openspec/specs/catalog/service-base/spec.md` y `openspec/specs/sales/service-base/spec.md`:
  solo base del servicio; no definen entidades de negocio.
- `services/identity/identity/presentation/api/schemas.py:14-54`,
  `services/payments/payments/presentation/api/schemas.py:16-99`,
  `services/sales/sales/presentation/api/sesion.py:8-23`.

### Change activo solo en la rama de Catalog

Ruta consultada en el worktree principal, en modo lectura:

- `openspec/changes/etapa1-catalog-listar-eventos/proposal.md:16-45`.
- `openspec/changes/etapa1-catalog-listar-eventos/design.md:45-65` y `:67-128`.
- `openspec/changes/etapa1-catalog-listar-eventos/specs/catalog/event-catalog/spec.md:9-36`.
- `openspec/changes/etapa1-catalog-listar-eventos/tasks.md:12-41`.
- `services/catalog/catalog/domain/evento.py:46-93` y `services/catalog/catalog/domain/sector.py:29-47`.
- `services/catalog/catalog/application/use_cases.py:27-56`.

## Verificación de la skill PostgreSQL de Claudio

**Sigue sin estar disponible como skill de convenciones PostgreSQL.** En `origin/dev` (`af381e0`)
hay siete skills canónicas en `.agents/skills/`: `domain-modeling`, `grill-me`, `grilling`, `semver`,
`setup-matt-pocock-skills`, `skill-finder` y `to-spec`. `.claude/skills/` contiene las seis skills
`openspec-*` y siete punteros a esas skills; `.opencode/skills/` contiene las seis `openspec-*`.
Ninguna de las siete establece convenciones PostgreSQL, SQLModel ni Alembic. Por lo tanto:

- No se inventa el contenido de esa skill.
- `02-convenciones-postgresql.md` sigue siendo **PROPUESTA PENDIENTE DE APROBACIÓN**.
- Cuando la skill se incorpore, habrá que leerla, reemplazar la sección provisional por sus reglas
  oficiales y documentar las excepciones del código actual.

## Fuente funcional no leída directamente

`openspec/config.yaml:8-19` declara `docs/requerimientos.pdf` como fuente de verdad funcional. Ese
PDF no pudo leerse en la sesión de redacción, por lo que estos documentos **no citan requisitos
funcionales derivados de él**; solo lo mencionan como fuente declarada. Toda afirmación aquí se
apoya en archivos de texto accesibles del repositorio.

## Convención de lectura de tipos

- Los tipos PostgreSQL se infieren de los modelos SQLModel y de las migraciones Alembic.
- `TIMESTAMPTZ` corresponde a `DateTime(timezone=True)`.
- `VARCHAR(n)`/AutoString(n) se normalizan a `VARCHAR(n)`; `AutoString()` sin longitud se indica como `VARCHAR`.
- Se distingue **default ORM** de **default BD**. Por ejemplo, `activo=True` en el modelo es un
  default de Python: la migración no declara `server_default`, así que la columna en BD figura como
  `sin server_default`.
- `alembic_version` existe como tabla de control en cada schema, pero no es una entidad de dominio
  y no se detalla en el diccionario.
