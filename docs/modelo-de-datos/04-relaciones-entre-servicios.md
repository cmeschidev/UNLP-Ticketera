# 04 — Relaciones entre servicios

Regla arquitectónica vigente: **no hay foreign keys entre schemas**
(`openspec/config.yaml:62-71`). Las únicas FK son intra-schema. Las referencias entre servicios son
identificadores transportados en contratos HTTP/eventos; se representan como líneas discontinuas y
no implican integridad referencial en PostgreSQL.

## FK reales — IMPLEMENTADO EN DEV

| Servicio | FK | `ON DELETE` | Fuente |
| --- | --- | --- | --- |
| identity | `usuario_rol.usuario_id → usuario.id` | `CASCADE` | `services/identity/alembic/versions/6d1bab757700_initial_revision.py:88-94` |
| identity | `sesion_refresh.usuario_id → usuario.id` | `CASCADE` | íbid., `:76-84` |
| identity | `refresh_token.sesion_id → sesion_refresh.id` | `CASCADE` | íbid., `:98-110` |
| identity | `cliente_servicio_rol.client_id → cliente_servicio.client_id` | `CASCADE` | `services/identity/alembic/versions/3afef2dbf93c_clientes_de_servicio.py:34-40` |
| catalog | `sector.evento_id → evento.id` | `CASCADE` | `services/catalog/alembic/versions/2f647bd02629_eventos_y_sectores.py:42-55` |
| catalog | `asiento.sector_id → sector.id` | `CASCADE` | `services/catalog/alembic/versions/b7e4c2a9d1f6_sectores_con_asientos.py:87-98` |
| payments | `cobro.intento_id → intento_pago.id` | `CASCADE` | `services/payments/alembic/versions/9a8de93e42b9_pagos.py:229-242` |
| payments | `asiento.transaccion_id → transaccion.id` | Sin `ondelete` explícito | íbid., `:209-227` |
| payments | `liquidacion_linea.liquidacion_id → liquidacion.id` | `CASCADE` | íbid., `:248-255` |

## FK entre schemas — ninguna

Todas las FK de Catalog son intra-schema (`evento → sector → asiento`), por lo que no contradicen
`openspec/config.yaml`. No existe ni se propone una FK desde Catalog a identity, ni desde payments a
catalog/sales/identity. Las referencias `sector_evento_id` y `asiento_evento_id` de Sales son texto
sin FK física.

## Referencias lógicas por ID — sin FK

| Origen → destino | Campo(s) | Estado | Observación | Fuente |
| --- | --- | --- | --- | --- |
| payments → identity | `cliente_id`, `owner_id` | IMPLEMENTADO EN DEV | Se reciben como texto en `IntentoIn`; no se consulta ni se restringe contra `identity.usuario` | `services/payments/payments/presentation/api/schemas.py:32-43`; `openspec/config.yaml:58-61` |
| payments → catálogo | `evento_id`, `evento_nombre`, `fin_evento` | IMPLEMENTADO EN DEV | Snapshot recibido en `IntentoIn`, sin FK a catálogo | `services/payments/payments/presentation/api/schemas.py:37-40`; `docs/bitacora.md:422-423` |
| payments → sales | `orden_id` | IMPLEMENTADO EN DEV solo en payments | Existe en `intento_pago` y en eventos `payments.pago.*`; sales no implementa órdenes | `services/payments/payments/infrastructure/models.py:31`; `services/payments/payments/domain/eventos.py:22-40` |
| catalog → identity | `owner_id` | IMPLEMENTADO EN DEV | Texto sin FK; no se declara equivalencia con `usuario.id` | `services/catalog/catalog/infrastructure/models.py:35-46`; `openspec/config.yaml:58-61` |
| catalog → sales | `sector.id`, `asiento.id` | IMPLEMENTADO EN DEV | Sales los guarda como `sector_evento_id` y `asiento_evento_id` (texto, sin FK); los UUID5 de asientos coinciden con los que genera `sales.domain.listado` | `services/sales/sales/infrastructure/models.py`; `services/catalog/alembic/versions/b7e4c2a9d1f6_sectores_con_asientos.py:29-62` |
| identity / payments → consumidores | `event_id` | IMPLEMENTADO EN DEV | ID del mensaje/outbox; no es `evento_id` | `openspec/config.yaml:97-104`; modelos `outbox` |
| logs → servicio autenticador | `user_id` | IMPLEMENTADO EN DEV | Contexto de logging; no es FK | `packages/ticketera-logging/src/ticketera_logging/db.py:44-46` |

También hay columnas que parecen referencias pero **no tienen FK**, todas dentro de payments:

- `notificacion_gateway.intento_id` (`services/payments/payments/infrastructure/models.py:88`).
- `bitacora_intento.intento_id` (`services/payments/payments/infrastructure/models.py:98`).
- `outbox.intento_id` (`services/payments/payments/infrastructure/models.py:116`).
- `asiento.evento_id` (`services/payments/payments/infrastructure/models.py:143`).
- `retencion_evento.evento_id` es PK, no FK (`services/payments/payments/infrastructure/models.py:149`).
- `liquidacion_linea.evento_id` es parte de PK compuesta, no FK
  (`services/payments/payments/infrastructure/models.py:176`).

## Diagrama Mermaid

Leyenda:

- En el `erDiagram`, `||--o{` es FK real implementada en dev (línea continua) y `||..o{` es FK
  planeada en OpenSpec (línea discontinua; la cardinalidad sale del diseño de Catalog).
- Las referencias lógicas por id/contrato se muestran aparte en un `flowchart` con `-.->`:
  **no son FK** y no afirman una cardinalidad, porque no hay una regla verificada entre schemas.
- No se dibuja ninguna relación FK entre microservicios.

```mermaid
erDiagram
  USUARIO ||--o{ USUARIO_ROL : "FK"
  USUARIO ||--o{ SESION_REFRESH : "FK"
  SESION_REFRESH ||--o{ REFRESH_TOKEN : "FK"
  CLIENTE_SERVICIO ||--o{ CLIENTE_SERVICIO_ROL : "FK"

  EVENTO ||--o{ SECTOR : "FK"
  SECTOR ||--o{ ASIENTO_CATALOG : "FK"

  INTENTO_PAGO ||--o{ COBRO : "FK"
  TRANSACCION ||--o{ ASIENTO : "FK"
  LIQUIDACION ||--o{ LIQUIDACION_LINEA : "FK"
```

```mermaid
flowchart LR
  USUARIO -.->|owner_id, lógico; equivalencia no confirmada| EVENTO
  USUARIO -.->|cliente_id / owner_id, lógico| INTENTO_PAGO
  EVENTO -.->|evento_id + snapshot, lógico| INTENTO_PAGO
  EVENTO -.->|evento_id, lógico| RETENCION_EVENTO
  EVENTO -.->|evento_id, lógico| ASIENTO
  EVENTO -.->|evento_id, lógico| LIQUIDACION_LINEA
```

## Notas de alcance

- `platform` no es un microservicio con schema propio. En `services/` solo existen `catalog`,
  `identity`, `payments` y `sales`; las capacidades compartidas están en `packages/`
  (`ticketera-assets`, `ticketera-auth`, `ticketera-dbtools`, `ticketera-logging`). Ver
  `openspec/config.yaml:43-47` y `docker-compose.yml:37-49`.
- `sales` tiene tablas de dominio (`inventario_sector`, `inventario_asiento`, `reserva`, `orden`,
  `ticket`, etc.) y referencia los ids de Catalog como texto, sin FK entre schemas.
- `event_id` en `outbox` es el ID del mensaje de dominio; no debe unirse con `evento_id` ni con
  `Evento.id`.
- La equivalencia entre `owner_id` y `usuario.id` queda **pendiente de decisión**; el diagrama solo
  muestra que son identificadores usados por contextos distintos.
